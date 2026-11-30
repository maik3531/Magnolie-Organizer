"""KDE Connect SFTP descriptions and the existing desktop's file-manager mount."""
import base64
import ctypes
import hashlib
import ipaddress
import os
import re
import shutil
import socket
import stat
import struct
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import quote

from cryptography.hazmat.primitives import serialization
from magnolie_kde_capacity import probe_multiplexed_capacity, unknown_capacity

PACKET = 'kdeconnect.sftp'
REQUEST = 'kdeconnect.sftp.request'
_STATX_MNT_ID_UNIQUE = 0x4000
_STATX = getattr(ctypes.CDLL(None), 'statx', None)
if _STATX is not None:
    _STATX.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_uint, ctypes.c_void_p)
    _STATX.restype = ctypes.c_int


class FilesystemError(RuntimeError):
    pass


@dataclass(frozen=True)
class SftpDescription:
    port: int
    user: str
    path: str
    password: str = field(repr=False)
    # Advertised roots are metadata, not mount identity or proof of capacity.
    storage_paths: tuple = field(default=(), repr=False, compare=False)
    storage_names: tuple = field(default=(), repr=False, compare=False)


def description(body):
    required = {'port', 'user', 'path', 'password'}
    optional = {'ip', 'multiPaths', 'pathNames'}
    if not isinstance(body, dict) or not required <= set(body) or set(body) - required - optional:
        raise FilesystemError('invalid_filesystem_description')
    if type(body['port']) is not int or not 1 <= body['port'] <= 65535:
        raise FilesystemError('invalid_filesystem_description')
    if not isinstance(body['user'], str) or not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}', body['user']):
        raise FilesystemError('invalid_filesystem_description')
    if (not isinstance(body['password'], str) or not 1 <= len(body['password']) <= 512 or
            any(not c.isprintable() for c in body['password'])):
        raise FilesystemError('invalid_filesystem_description')
    def path(value):
        return (isinstance(value, str) and 1 <= len(value) <= 4096 and value.startswith('/') and
            all(c.isprintable() for c in value) and '\\' not in value and
            not any(part in ('.', '..') for part in value.split('/')))
    if not path(body['path']):
        raise FilesystemError('invalid_filesystem_description')
    if 'multiPaths' in body:
        paths = body['multiPaths']
        if not isinstance(paths, list) or not 1 <= len(paths) <= 64 or not all(path(value) for value in paths):
            raise FilesystemError('invalid_filesystem_description')
    if 'pathNames' in body:
        names = body['pathNames']
        if (not isinstance(names, list) or 'multiPaths' not in body or len(names) != len(body['multiPaths']) or
                not all(isinstance(value, str) and 1 <= len(value) <= 256 and all(c.isprintable() for c in value) for value in names)):
            raise FilesystemError('invalid_filesystem_description')
    # The address always comes from the authenticated LAN connection, never from body.ip.
    return SftpDescription(body['port'], body['user'], '/' if 'multiPaths' in body else body['path'], body['password'],
        tuple(body.get('multiPaths', ())), tuple(body.get('pathNames', ())))


def uri(address, report):
    try:
        host = ipaddress.ip_address(address)
    except (ValueError, TypeError) as error:
        raise FilesystemError('filesystem_wifi_unavailable') from error
    if host.is_unspecified or host.is_multicast:
        raise FilesystemError('filesystem_wifi_unavailable')
    hostname = '[' + str(host).replace('%', '%25') + ']' if host.version == 6 else str(host)
    return 'sftp://%s@%s:%d%s' % (quote(report.user, safe=''), hostname, report.port, quote(report.path, safe='/'))


def host_fingerprints(certificate):
    public = certificate.public_key().public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH)
    blob = base64.b64decode(public.split()[1], validate=True)
    sha = 'SHA256:' + base64.b64encode(hashlib.sha256(blob).digest()).decode('ascii').rstrip('=')
    legacy = ':'.join('%02x' % value for value in hashlib.md5(blob, usedforsecurity=False).digest())
    return sha, legacy


def mount_source_name(value):
    """Display metadata only; never let a peer add FUSE options or a path."""
    if not isinstance(value, str):
        return ''
    name = ' '.join(''.join(c if c.isprintable() and c not in ',\\/=:' else ' '
        for c in value).split())[:64].rstrip()
    return name if any(c.isalnum() for c in name) else ''


def _mount_id(path):
    """Identify the mount reached by this path, including a stacked replacement."""
    try:
        descriptor = os.open(path, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            if _STATX is not None:
                data = ctypes.create_string_buffer(256)
                # AT_EMPTY_PATH | AT_STATX_DONT_SYNC: query this descriptor
                # without needing a fresh server-side stat of remote files.
                if _STATX(descriptor, b'', 0x5000, _STATX_MNT_ID_UNIQUE, data) == 0:
                    fields, = struct.unpack_from('=I', data, 0)
                    if fields & _STATX_MNT_ID_UNIQUE:
                        identifier, = struct.unpack_from('=Q', data, 144)
                        if identifier:
                            return 'unique', identifier
            with open(f'/proc/self/fdinfo/{descriptor}', encoding='ascii') as info:
                for line in info:
                    if line.startswith('mnt_id:'):
                        return 'legacy', int(line.split(':', 1)[1])
        finally:
            os.close(descriptor)
    except (OSError, ValueError):
        return None
    return None


class SshfsBrowser:
    """Own mounts; strict phone-certificate host keys and no password in argv or URI."""
    def __init__(self, directory):
        self.directory = os.path.join(directory, 'filesystem')
        self.lock = threading.RLock()
        self.sessions = {}

    @staticmethod
    def available():
        try:
            from gi.repository import Gio
            return bool(shutil.which('sshfs') and (shutil.which('fusermount3') or shutil.which('fusermount')) and
                Gio.AppInfo.get_default_for_type('inode/directory', False) is not None)
        except (ImportError, RuntimeError):
            return False

    @staticmethod
    def _show(path, current):
        from gi.repository import Gio
        app = Gio.AppInfo.get_default_for_type('inode/directory', False)
        if app is None or not current() or not app.launch_uris([Gio.File.new_for_path(path).get_uri()], None):
            raise FilesystemError('filesystem_file_manager_unavailable')

    def _session_directory(self):
        # GIO displays non-hidden mounts below HOME. A fresh, private directory
        # keeps two identically named phones apart and needs no registration.
        home = os.path.expanduser('~')
        if os.path.isabs(home) and home != '/' and not any(part.startswith('.') for part in home.split('/')):
            # Ordinary mount IDs may be recycled immediately after a native
            # unmount. Keep the previous private path on older kernels.
            identity = _mount_id(home)
            if identity is not None and identity[0] == 'unique':
                try:
                    return tempfile.mkdtemp(prefix='Magnolie-', dir=home)
                except OSError:
                    pass
        os.makedirs(self.directory, mode=0o700, exist_ok=True)
        if os.path.islink(self.directory) or not os.path.isdir(self.directory):
            raise FilesystemError('filesystem_mount_unavailable')
        os.chmod(self.directory, 0o700)
        return tempfile.mkdtemp(prefix='phone-', dir=self.directory)

    @staticmethod
    def _owns_directory(entry):
        if entry['directory_fd'] is None:
            return False
        try:
            opened = os.fstat(entry['directory_fd'])
            named = os.stat(entry['directory'], follow_symlinks=False)
            return (opened.st_dev, opened.st_ino) == (named.st_dev, named.st_ino)
        except OSError:
            return False

    @classmethod
    def _owns_mount(cls, entry):
        mount = entry['mount']
        return (entry['mount_id'] is not None and cls._owns_directory(entry) and
                os.path.ismount(mount) and _mount_id(mount) == entry['mount_id'])

    @staticmethod
    def _control_path(directory):
        """Optional Linux mux, tested before changing the working mount route."""
        path = os.path.join(directory, '.capacity-ssh')
        # OpenSSH temporarily appends a random suffix when binding the socket.
        # Keep the existing mount path if the OS/sandbox cannot support mux.
        if not shutil.which('ssh') or len(os.fsencode(path)) + 18 >= 104:
            return None
        probe = path + '.probe'
        identity = None
        available = False
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as channel:
                channel.bind(probe)
                created = os.stat(probe, follow_symlinks=False)
                identity = created.st_dev, created.st_ino
            available = True
        except OSError:
            pass
        finally:
            if identity is not None:
                try:
                    named = os.stat(probe, follow_symlinks=False)
                    if identity == (named.st_dev, named.st_ino):
                        os.unlink(probe)
                    else:
                        available = False
                except OSError:
                    available = False
        return path if available else None

    @staticmethod
    def _control_identity(entry):
        if not entry.get('control'):
            return None
        try:
            info = os.stat(entry['control'], follow_symlinks=False)
            if stat.S_ISSOCK(info.st_mode) and info.st_uid == os.geteuid():
                return info.st_dev, info.st_ino
        except OSError:
            pass
        return None

    @classmethod
    def _capacity_mount_current(cls, entry):
        # A repeated ismount()/lstat() can issue a remote FUSE getattr and block
        # past the probe's deadline. The recorded mount was already confirmed;
        # compare its non-synchronising kernel identity instead.
        return (entry['process'].poll() is None and entry['mount_id'] is not None and
                cls._owns_directory(entry) and _mount_id(entry['mount']) == entry['mount_id'])

    def _capacity(self, entry, address, report, current):
        def same_source():
            return (current() and self._capacity_mount_current(entry) and
                    entry.get('control_identity') is not None and
                    self._control_identity(entry) == entry['control_identity'])
        if not entry.get('control_identity'):
            return unknown_capacity(report, 'authenticated_transport_unavailable')
        return probe_multiplexed_capacity(shutil.which('ssh'), entry['control'], address, report, same_source)

    def open(self, source, address, report, certificate, current, *, device_name=None):
        # Validates IP, port, username and path before constructing a native argument list.
        uri(address, report)
        public = certificate.public_key().public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH)
        endpoint = address, report.port, report.user, report.path, public
        with self.lock:
            if not current() or not self.available():
                raise FilesystemError('filesystem_source_changed')
            previous = self.sessions.get(source)
            if (previous and previous['endpoint'] == endpoint and previous['process'].poll() is None and
                    self._owns_mount(previous)):
                self._show(previous['mount'], lambda: current() and self._owns_mount(previous))
                capacity = self._capacity(previous, address, report, current)
                if not current() or not self._capacity_mount_current(previous):
                    raise FilesystemError('filesystem_source_changed')
                return {'ok': True, 'state': 'opened', 'capacity': capacity}
            if previous:
                self._cleanup(previous)
                self.sessions.pop(source, None)
            label = mount_source_name(device_name)
            # Mount basenames are display names in GIO. Leading dots hide
            # entries, and a filesystem name has a byte limit.
            name = label.lstrip('. ').encode('utf-8')[:192].decode('utf-8', errors='ignore').rstrip()
            directory = self._session_directory()
            mount = os.path.join(directory, name or 'Magnolie')
            known = os.path.join(directory, '.known_hosts')
            host = str(ipaddress.ip_address(address))
            host_entry = host if report.port == 22 else '[%s]:%d' % (host, report.port)
            remote = report.user + '@' + ('[' + host + ']' if ':' in host else host) + ':' + report.path
            known_option = 'UserKnownHostsFile="' + known.replace('\\', '\\\\').replace('"', '\\"').replace(',', '\\,') + '"'
            arguments = [shutil.which('sshfs'), remote, mount, '-p', str(report.port), '-f', '-s', '-F', '/dev/null',
                '-o', 'password_stdin', '-o', 'StrictHostKeyChecking=yes', '-o', known_option,
                '-o', 'GlobalKnownHostsFile=/dev/null', '-o', 'PreferredAuthentications=password',
                '-o', 'PubkeyAuthentication=no', '-o', 'NumberOfPasswordPrompts=1', '-o', 'ConnectTimeout=5',
                '-o', 'ServerAliveInterval=10', '-o', 'ServerAliveCountMax=2']
            # sshfs inserts its default fsname before the caller's FUSE options.
            # This is only a mount-table source, never a session/host-key identity.
            if label:
                arguments.extend(['-o', 'fsname=' + label])
            entry = {'directory': directory, 'mount': mount, 'known': known, 'process': None,
                     'endpoint': endpoint, 'mount_id': None, 'directory_fd': None,
                     'control': None, 'control_identity': None}
            try:
                directory_fd = os.open(directory, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW)
                entry['directory_fd'] = directory_fd
                parent_mount = _mount_id(directory)
                if parent_mount is None or not self._owns_directory(entry):
                    raise FilesystemError('filesystem_mount_unavailable')
                control = self._control_path(directory)
                entry['control'] = control
                if control:
                    option = 'ControlPath="' + control.replace('%', '%%').replace('\\', '\\\\').replace('"', '\\"').replace(',', '\\,') + '"'
                    arguments.extend(['-o', 'ControlMaster=auto', '-o', option, '-o', 'ControlPersist=no'])
                os.mkdir(os.path.basename(mount), 0o700, dir_fd=directory_fd)
                known_fd = os.open('.known_hosts', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory_fd)
                with open(known_fd, 'wb') as file:
                    file.write(host_entry.encode('ascii') + b' ' + public + b'\n')
                process = subprocess.Popen(arguments, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, start_new_session=True)
                entry['process'] = process
                process.stdin.write(report.password.encode('utf-8') + b'\n')
                process.stdin.close()
                deadline = time.monotonic() + 15
                wait = threading.Event()
                while not os.path.ismount(mount):
                    if not current():
                        raise FilesystemError('filesystem_source_changed')
                    if process.poll() is not None:
                        raise FilesystemError('filesystem_mount_failed')
                    if time.monotonic() >= deadline:
                        raise FilesystemError('filesystem_mount_timeout')
                    wait.wait(0.05)
                mount_id = _mount_id(mount)
                if (mount_id is None or mount_id[0] != parent_mount[0] or mount_id == parent_mount or
                        process.poll() is not None or not self._owns_directory(entry)):
                    raise FilesystemError('filesystem_mount_unavailable')
                entry['mount_id'] = mount_id
                entry['control_identity'] = self._control_identity(entry)
                self._show(mount, lambda: current() and self._owns_mount(entry))
                capacity = self._capacity(entry, address, report, current)
                if not current() or not self._capacity_mount_current(entry):
                    raise FilesystemError('filesystem_source_changed')
                self.sessions[source] = entry
                return {'ok': True, 'state': 'opened', 'capacity': capacity}
            except Exception:
                self._cleanup(entry)
                raise

    @classmethod
    def _cleanup(cls, entry):
        mount, process, directory_fd = entry['mount'], entry['process'], entry['directory_fd']
        try:
            if cls._owns_mount(entry):
                executable = shutil.which('fusermount3') or shutil.which('fusermount')
                if executable:
                    try:
                        subprocess.run([executable, '-u', '-z', mount], stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=False)
                    except (OSError, subprocess.TimeoutExpired):
                        pass
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)
            if cls._owns_directory(entry) and not os.path.ismount(mount):
                # Never recursively remove a mount or follow a replaced directory.
                try:
                    if (entry.get('control_identity') is not None and
                            cls._control_identity(entry) == entry['control_identity']):
                        os.unlink(os.path.basename(entry['control']), dir_fd=directory_fd)
                    for remove, name in ((os.rmdir, os.path.basename(mount)), (os.unlink, '.known_hosts')):
                        try:
                            remove(name, dir_fd=directory_fd)
                        except FileNotFoundError:
                            pass
                    if cls._owns_directory(entry):
                        os.rmdir(entry['directory'])
                except OSError:
                    pass
        finally:
            if directory_fd is not None:
                os.close(directory_fd)

    def close(self, source=None):
        with self.lock:
            for key in list(self.sessions):
                if source is None or key == source:
                    self._cleanup(self.sessions.pop(key))
