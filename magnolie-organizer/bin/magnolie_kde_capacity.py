"""Read-only, path-bound SFTP capacity evidence (never local SSHFS statvfs).

The stream must belong to the authenticated phone. The native adapter below
opens a subsystem on the mount's private OpenSSH master, with all connection
fallbacks disabled. It never receives, stores or forwards a password.
"""
import ipaddress
import json
import os
import selectors
import stat
import struct
import subprocess
import time


MAX_PACKET = 65536
MAX_RESULT = 32768  # Leave headroom within the existing 64 KiB desktop IPC reply.
MAX_PATHS = 64
MAX_UINT64 = (1 << 64) - 1
STATVFS = 'statvfs@openssh.com'
SPACE = 'space-available'


class CapacityError(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def _measurement(path, scope, reason, *, source=None, values=None):
    values = values or {}
    known = sum(values.get(name) is not None for name in ('total', 'free', 'available', 'used'))
    return {'state': 'known' if known == 4 else 'partial' if known else 'unknown',
            'reason': reason, 'scope': scope, 'path': path, 'source': source,
            'storage_kind': 'unknown',
            **{name + '_bytes': str(values[name]) if values.get(name) is not None else None
               for name in ('total', 'free', 'available', 'used')}}


def _bounded(result):
    # Escaped JSON is a conservative bound even when the IPC encoder emits UTF-8.
    if len(json.dumps(result, ensure_ascii=True, separators=(',', ':')).encode('ascii')) <= MAX_RESULT:
        return result
    value = _measurement(None, 'mounted_path', 'result_too_large')
    value.update(paths=[], omitted_paths=len(result.get('paths', ())))
    return value


def _canonical(path):
    return (isinstance(path, str) and 1 <= len(path) <= 4096 and path.startswith('/') and
            all(c.isprintable() for c in path) and '\\' not in path and
            '//' not in path and not any(part in ('.', '..') for part in path.split('/')))


def _paths(report):
    # Do not invent a measurement for the virtual root or walk up to a parent.
    offered = report.storage_paths or (() if report.path == '/' else (report.path,))
    if len(offered) > MAX_PATHS:
        raise CapacityError('unmapped_path')
    result = []
    mount = report.path.rstrip('/') or '/'
    for path in offered:
        if path not in result:
            result.append(path)
    return [(path, _canonical(report.path) and _canonical(path) and path != '/' and
             (mount == '/' or path.rstrip('/') == mount or path.startswith(mount + '/')))
            for path in result]


def unknown_capacity(report, reason):
    result = _measurement(report.path, 'mounted_path', reason)
    try:
        paths = _paths(report)
    except CapacityError:
        paths = []
    result['paths'] = [_measurement(path, 'advertised_path', reason) for path, _ in paths]
    return _bounded(result)


class _Packet:
    def __init__(self, data):
        self.data, self.offset = data, 0

    def take(self, size):
        if size < 0 or self.offset + size > len(self.data):
            raise CapacityError('invalid_response')
        result = self.data[self.offset:self.offset + size]
        self.offset += size
        return result

    def uint32(self):
        return struct.unpack('>I', self.take(4))[0]

    def string(self):
        return self.take(self.uint32())

    def end(self):
        if self.offset != len(self.data):
            raise CapacityError('invalid_response')


def _string(value):
    return struct.pack('>I', len(value)) + value


def _check(current):
    if not current():
        raise CapacityError('source_changed')


def _read(reader, length, current):
    result = bytearray()
    while len(result) < length:
        _check(current)
        part = reader.read(length - len(result))
        if not part or len(part) > length - len(result):
            raise CapacityError('invalid_response')
        result.extend(part)
    return bytes(result)


def _receive(reader, current):
    size, = struct.unpack('>I', _read(reader, 4, current))
    if not 5 <= size <= MAX_PACKET:
        raise CapacityError('invalid_response')
    return _Packet(_read(reader, size, current))


def _send(writer, payload, current):
    if len(payload) > MAX_PACKET:
        raise CapacityError('unmapped_path')
    frame = struct.pack('>I', len(payload)) + payload
    while frame:
        _check(current)
        written = writer.write(frame)
        if not isinstance(written, int) or not 0 < written <= len(frame):
            raise CapacityError('transport_unavailable')
        frame = frame[written:]
    writer.flush()


def _supported(data, second):
    packet = _Packet(data)
    packet.take(20)  # Five uint32 capability masks / maximum read length.
    if second:
        packet.take(4)  # Two uint16 block vectors.
        count = packet.uint32()
        if count > 128:
            raise CapacityError('invalid_response')
        for _ in range(count):
            packet.string()  # Attribute extensions do not grant requests.
        count = packet.uint32()
        if count > 128:
            raise CapacityError('invalid_response')
        names = [packet.string() for _ in range(count)]
    else:
        names = []
        while packet.offset < len(data):
            if len(names) >= 128:
                raise CapacityError('invalid_response')
            names.append(packet.string())
    packet.end()
    return set(names)


def _negotiate(reader, writer, current):
    _send(writer, b'\x01' + struct.pack('>I', 3), current)
    packet = _receive(reader, current)
    if packet.take(1) != b'\x02' or packet.uint32() != 3:
        raise CapacityError('invalid_response')
    extensions = {}
    count = 0
    while packet.offset < len(packet.data):
        name, value = packet.string(), packet.string()
        count += 1
        if count > 128:
            raise CapacityError('invalid_response')
        # OpenSSH explicitly permits advertising multiple versions of a name.
        extensions.setdefault(name, []).append(value)
    names = set()
    for key, second in ((b'supported', False), (b'supported2', True)):
        for value in extensions.get(key, ()):
            names.update(_supported(value, second))
    methods = []
    if b'2' in extensions.get(STATVFS.encode('ascii'), ()):
        methods.append(STATVFS)
    if SPACE.encode('ascii') in names:
        methods.append(SPACE)
    return methods


def _statvfs(packet):
    fields = struct.unpack('>11Q', packet.take(88))
    packet.end()
    _, unit, blocks, free, available, _, _, _, _, _, _ = fields
    if not unit or not blocks or free > blocks or available > free or blocks > MAX_UINT64 // unit:
        raise CapacityError('invalid_values')
    return dict(total=blocks * unit, free=free * unit, available=available * unit,
                used=(blocks - free) * unit)


def _space(packet):
    total, free, user_total, user_free, _ = struct.unpack('>4QI', packet.take(36))
    packet.end()
    # In this extension *every* zero value denotes unknown, including free.
    total, free, user_total, user_free = (value or None for value in (total, free, user_total, user_free))
    if (total is not None and free is not None and free > total or
            user_total is not None and user_free is not None and user_free > user_total or
            user_free is not None and free is not None and user_free > free or
            user_free is not None and total is not None and user_free > total):
        raise CapacityError('invalid_values')
    # Device capacity and account quota are different domains. Do not substitute
    # one for the other or add capacity across roots sharing the same filesystem.
    return dict(total=total, free=free, available=user_free,
                used=total - free if total is not None and free is not None else None)


def _request(reader, writer, path, method, identifier, current):
    _send(writer, b'\xc8' + struct.pack('>I', identifier) + _string(method.encode('ascii')) +
          _string(path.encode('utf-8')), current)
    packet = _receive(reader, current)
    kind = packet.take(1)
    if packet.uint32() != identifier:
        raise CapacityError('invalid_response')
    if kind == b'\x65':
        code = packet.uint32()
        packet.string()  # Server text is untrusted; never return it or log it.
        packet.string()
        packet.end()
        if code == 0:
            raise CapacityError('invalid_response')
        return None, {8: 'extension_unsupported', 3: 'permission_denied', 2: 'path_unavailable'}.get(code, 'remote_error')
    if kind != b'\xc9':
        raise CapacityError('invalid_response')
    try:
        values = _statvfs(packet) if method == STATVFS else _space(packet)
    except CapacityError as error:
        if error.reason != 'invalid_values':
            raise
        return None, error.reason
    return values, None if all(value is not None for value in values.values()) else 'partial_values' if any(
        value is not None for value in values.values()) else 'no_capacity_values'


def probe_stream_capacity(reader, writer, report, current):
    """Probe a source-bound SFTP stream; its I/O adapter must enforce a deadline.

    Bytes are decimal strings, so values beyond JavaScript's exact integer range
    survive IPC. A successful reply identifies the remote filesystem of a path,
    never proves its physical Android storage type or a whole-phone total.
    """
    try:
        _check(current)
        paths = _paths(report)
        if not any(mapped for _, mapped in paths):
            return unknown_capacity(report, 'virtual_root' if report.path == '/' else 'unmapped_path')
        methods = _negotiate(reader, writer, current)
        measurements = []
        identifier = 0
        for path, mapped in paths:
            _check(current)
            if not mapped:
                measurements.append(_measurement(path, 'advertised_path', 'unmapped_path'))
                continue
            measurement = _measurement(path, 'advertised_path', 'extension_unsupported')
            for method in methods:
                identifier += 1
                values, reason = _request(reader, writer, path, method, identifier, current)
                measurement = _measurement(path, 'advertised_path', reason, source=method, values=values)
                if reason != 'extension_unsupported':
                    break
            measurements.append(measurement)
        _check(current)
        result = _measurement(report.path, 'mounted_path', 'virtual_root' if report.path == '/' else 'unmapped_path')
        if report.path != '/':
            match = next((item for item in measurements if item['path'] == report.path), None)
            if match:
                result = dict(match, scope='mounted_path')
        result['paths'] = measurements
        return _bounded(result)
    except CapacityError as error:
        return unknown_capacity(report, error.reason)
    except (OSError, UnicodeError, ValueError, struct.error):
        return unknown_capacity(report, 'invalid_response')


class _ProcessStream:
    def __init__(self, process, current, deadline):
        self.process, self.current, self.deadline = process, current, deadline
        os.set_blocking(process.stdout.fileno(), False)
        os.set_blocking(process.stdin.fileno(), False)

    def _ready(self, descriptor, event):
        with selectors.DefaultSelector() as selector:
            selector.register(descriptor, event)
            while True:
                _check(self.current)
                remaining = self.deadline - time.monotonic()
                if remaining <= 0:
                    raise CapacityError('timeout')
                if selector.select(min(remaining, 0.1)):
                    return

    def read(self, length):
        self._ready(self.process.stdout, selectors.EVENT_READ)
        return os.read(self.process.stdout.fileno(), length)

    def write(self, value):
        self._ready(self.process.stdin, selectors.EVENT_WRITE)
        return os.write(self.process.stdin.fileno(), value)

    def flush(self):
        pass  # Unbuffered pipes.


def probe_multiplexed_capacity(ssh, control_path, address, report, current, *, timeout=5.0):
    """Linux adapter. Missing/changed masters cannot fall back to another login."""
    process = None
    try:
        _check(current)
        if not any(mapped for _, mapped in _paths(report)):
            return unknown_capacity(report, 'virtual_root' if report.path == '/' else 'unmapped_path')
        host = ipaddress.ip_address(address)
        if host.is_multicast or host.is_unspecified or not ssh or not control_path:
            return unknown_capacity(report, 'authenticated_transport_unavailable')
        metadata = os.stat(control_path, follow_symlinks=False)
        parent = os.stat(os.path.dirname(control_path), follow_symlinks=False)
        if (not stat.S_ISSOCK(metadata.st_mode) or metadata.st_uid != os.geteuid() or
                not stat.S_ISDIR(parent.st_mode) or parent.st_uid != os.geteuid() or parent.st_mode & 0o077):
            return unknown_capacity(report, 'authenticated_transport_unavailable')
        # ProxyCommand is used only if mux reuse fails, and exits without making
        # a connection. No fallback can use an agent, password, config or key.
        arguments = [ssh, '-S', control_path, '-F', '/dev/null', '-T', '-o', 'ControlMaster=no',
                     '-o', 'ProxyCommand=false', '-o', 'BatchMode=yes', '-o', 'PasswordAuthentication=no',
                     '-o', 'PubkeyAuthentication=no', '-o', 'KbdInteractiveAuthentication=no',
                     '-o', 'ClearAllForwardings=yes', '-o', 'PermitLocalCommand=no',
                     '-p', str(report.port), '-l', report.user, '-s', str(host), 'sftp']
        deadline = time.monotonic() + max(0.05, min(float(timeout), 5.0))
        process = subprocess.Popen(arguments, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, bufsize=0, start_new_session=True)
        stream = _ProcessStream(process, current, deadline)
        result = probe_stream_capacity(stream, stream, report, current)
        _check(current)
        process.stdin.close()
        # Failure/timeout results are already conservative; terminate only this
        # owned subsystem process, never the mount's master or another process.
        if any(item['state'] != 'unknown' for item in result['paths']):
            try:
                code = process.wait(timeout=max(0.01, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                return unknown_capacity(report, 'timeout')
            if code != 0:
                return unknown_capacity(report, 'authenticated_transport_unavailable')
        _check(current)
        after = os.stat(control_path, follow_symlinks=False)
        if (metadata.st_dev, metadata.st_ino) != (after.st_dev, after.st_ino):
            return unknown_capacity(report, 'source_changed')
        return result
    except CapacityError as error:
        return unknown_capacity(report, error.reason)
    except (OSError, ValueError, TypeError):
        return unknown_capacity(report, 'authenticated_transport_unavailable')
    finally:
        if process is not None:
            if process.poll() is None:
                try:
                    process.terminate()
                except ProcessLookupError:
                    pass
                try:
                    process.wait(timeout=0.25)
                except subprocess.TimeoutExpired:
                    try:
                        process.kill()
                    except ProcessLookupError:
                        pass
                    process.wait(timeout=1)
            for pipe in (process.stdin, process.stdout):
                if pipe is not None:
                    pipe.close()
