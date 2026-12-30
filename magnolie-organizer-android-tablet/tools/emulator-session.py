#!/usr/bin/env python3
"""Bounded sole-slot emulator owner. Importing this module starts nothing."""
import argparse
from contextlib import contextmanager
import datetime
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
def sdk_root(environ=None):
    environ = os.environ if environ is None else environ
    roots = [Path(environ[name]).expanduser().resolve() for name in ('ANDROID_HOME', 'ANDROID_SDK_ROOT') if environ.get(name)]
    if len(set(roots)) > 1:
        raise ValueError('ANDROID_HOME and ANDROID_SDK_ROOT must identify the same SDK')
    return roots[0] if roots else Path.home() / '.local/share/android-sdk'


SDK = sdk_root()
STATE = ROOT / "artifacts/emulator-session.json"
RUNTIME = 20 * 60
BOOT = 3 * 60
TEST = 120
PROGRESS = 30
GRACE = 5
STAGES = ('basics', 'restart', 'layout', 'time', 'navigation', 'saf', 'fault', 'print', 'services', 'calendar-files', 'calendar-detached-files', 'calendar-detached-files-repeat', 'calendar-detached-files-reimport', 'calendar-watermarks', 'domains', 'timezone-interop', 'system-records', 'system-cancel',
          'saf-restart', 'fault-restart',
          'calendar-occurrence-save', 'calendar-occurrence-reopen', 'calendar-pair-repair',
          'calendar-same-uid-repair-save', 'calendar-same-uid-repair-reopen',
          'calendar-metadata-save', 'calendar-metadata-reopen',
          'contact-merge-save', 'contact-merge-reopen',
          'contact-trash-save', 'contact-trash-restore', 'contact-trash-reopen',
          'contact-photo-save', 'contact-photo-reopen', 'contact-photo-draft-save', 'contact-photo-draft-reopen',
          'contact-photo-choice-save', 'contact-photo-choice-reopen',
          'permissions', 'permissions-revoked', 'print-contacts', 'print-tasks', 'print-calendar',
          'handbook', 'print-lifecycle', 'print-saf-readback', 'print-renderer-loss', 'print-late-finish',
          'print-anniversaries', 'print-planner-month',
          'notifications', 'absolute-notifications', 'lockscreen-notifications', 'seed-reboot', 'verify-reboot')
FILE_RUN_STAGES = frozenset(('calendar-detached-files', 'calendar-detached-files-repeat', 'calendar-detached-files-reimport'))
CONTACT_PHOTO_CHOICE_STAGES = frozenset(('contact-photo-choice-save', 'contact-photo-choice-reopen'))
CALENDAR_METADATA_STAGES = frozenset(('calendar-metadata-save', 'calendar-metadata-reopen'))
RESTORE_STAGES = ('saf', 'saf-restart', 'fault', 'fault-restart')
CHECKPOINT_RECEIPT_TOKENS = {
    **dict.fromkeys(CONTACT_PHOTO_CHOICE_STAGES, 'contactPhotoChoiceRunToken'),
    **dict.fromkeys(('contact-merge-save', 'contact-merge-reopen'), 'contactMergeRunToken'),
    **dict.fromkeys(('contact-trash-save', 'contact-trash-restore', 'contact-trash-reopen'), 'contactTrashRunToken'),
    **dict.fromkeys(('contact-photo-save', 'contact-photo-reopen'), 'contactPhotoRunToken'),
    **dict.fromkeys(('contact-photo-draft-save', 'contact-photo-draft-reopen'), 'contactPhotoDraftRunToken'),
    'calendar-pair-repair': 'calendarRepairRunToken',
    **dict.fromkeys(('calendar-same-uid-repair-save', 'calendar-same-uid-repair-reopen'), 'calendarRepairRunToken'),
    'print-saf-readback': 'printSafRunToken',
}
HANDBOOK_PRINT_RUN_TOKEN = 'handbookPrintRunToken'


def checkpoint_receipt_token_name(stage, api):
    if stage == 'handbook' and api == 35:
        return HANDBOOK_PRINT_RUN_TOKEN
    return CHECKPOINT_RECEIPT_TOKENS.get(stage)


def stamp():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def identity(pid):
    """Linux boot/start-time/uid identity survives exec, unlike a command-name fence."""
    try:
        base = Path('/proc') / str(pid)
        fields = (base / 'stat').read_text().rsplit(')', 1)[1].split()
        return dict(pid=pid, start=fields[19], uid=base.stat().st_uid,
                    boot=Path('/proc/sys/kernel/random/boot_id').read_text().strip())
    except FileNotFoundError:
        return None


def exact_signal(expected, sig):
    """Pin PID before checking identity; never signal a recycled PID or process group."""
    if not expected:
        return False
    try:
        fd = os.pidfd_open(expected['pid'])
    except ProcessLookupError:
        return False
    try:
        if identity(expected['pid']) != expected:
            return False
        signal.pidfd_send_signal(fd, sig)
        return True
    except ProcessLookupError:
        return False
    finally:
        os.close(fd)


def zombie(pid):
    try:
        return (Path('/proc') / str(pid) / 'stat').read_text().rsplit(')', 1)[1].split()[0] == 'Z'
    except FileNotFoundError:
        return False


def require_available_port(port):
    # A previous owned server can be fully reaped while its accepted connections
    # remain in TIME_WAIT. Match normal server rebinding without permitting a
    # second active listener (SO_REUSEPORT is deliberately never enabled).
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(('127.0.0.1', port))
        except OSError as exc:
            raise RuntimeError(f'Owned loopback port {port} unavailable: errno={exc.errno}') from exc


def owns_adb_socket(expected):
    if not expected or identity(expected['pid']) != expected or zombie(expected['pid']):
        return False
    try:
        sockets = set()
        for fd in (Path('/proc') / str(expected['pid']) / 'fd').iterdir():
            try:
                sockets.add(os.readlink(fd))
            except FileNotFoundError:
                # ADB can close unrelated descriptors while /proc is enumerated.
                # A missing entry says nothing about the still-open listener.
                continue
        for line in Path('/proc/net/tcp').read_text().splitlines()[1:]:
            fields = line.split()
            if fields[1] == '0100007F:13AF' and fields[3] == '0A' and f'socket:[{fields[9]}]' in sockets:
                # 127.0.0.1:5039, LISTEN, owned fd inode; do not admit a
                # process that exited or changed identity during the scan.
                return identity(expected['pid']) == expected and not zombie(expected['pid'])
    except (FileNotFoundError, ProcessLookupError):
        pass
    return False


@contextmanager
def locks(paths):
    """Nonblocking, persistent-inode leases. Missing coordination roots fail closed."""
    held = []
    try:
        for path in sorted(set(map(Path, paths))):
            fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
            held.append(fd)
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
                raise RuntimeError(f'Unsafe lock: {path}')
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError(f'Coordination slot busy: {path}') from exc
            current = path.stat(follow_symlinks=False)
            if (info.st_dev, info.st_ino) != (current.st_dev, current.st_ino):
                raise RuntimeError(f'Lock inode changed: {path}')
        yield
    finally:
        for fd in reversed(held):
            os.close(fd)  # Do not unlink: other owners may already hold this inode.


def lock_paths(opts):
    return [opts.vm_root / 'sole-vm.lock', opts.session_root / 'sole-vm.lock',
            Path('/tmp/opencode/android-build.lock'), Path('/tmp/opencode/native-layout.lock'),
            Path('/tmp/opencode/magnolie-global-heavy.lock')]


def pin_two_cpus():
    """Keep the two-logical-CPU limit, preferring different physical cores."""
    allowed = sorted(os.sched_getaffinity(0))
    selected, seen = [], set()
    for cpu in allowed:
        topology = Path(f'/sys/devices/system/cpu/cpu{cpu}/topology')
        try:
            core = ((topology / 'physical_package_id').read_text().strip(),
                    (topology / 'core_id').read_text().strip())
        except OSError:
            core = ('unknown', str(cpu))
        if core not in seen:
            seen.add(core)
            selected.append(cpu)
        if len(selected) == 2:
            break
    selected += [cpu for cpu in allowed if cpu not in selected][:2-len(selected)]
    os.sched_setaffinity(0, selected)
    return selected


def memory_usage():
    try:
        relative = Path('/proc/self/cgroup').read_text().strip().split('::', 1)[1].lstrip('/')
        group = Path('/sys/fs/cgroup') / relative
        return {'memoryCurrentBytes': int((group / 'memory.current').read_text()),
                'memoryPeakBytes': int((group / 'memory.peak').read_text()),
                'cpuStat': dict((k, int(v)) for k, v in
                                (line.split() for line in (group / 'cpu.stat').read_text().splitlines())),
                'cpuPressure': (group / 'cpu.pressure').read_text().strip(),
                'hostCpuPressure': Path('/proc/pressure/cpu').read_text().strip()}
    except (OSError, ValueError, IndexError):
        return {}


class Deadline(RuntimeError):
    pass


class Stopped(RuntimeError):
    pass


class Owner:
    def __init__(self, state=None, state_path=None, runtime=RUNTIME, progress=PROGRESS):
        self.start = time.monotonic()
        self.deadline = self.start + runtime
        self.progress = progress
        self.next_progress = self.start
        self.signal = None
        self.children = []
        self.restore_attempts = {}  # Owner-local; never reconstruct from evidence on disk.
        self.state_path = state_path
        self.state = dict(state or {}, owner=identity(os.getpid()), ownerPid=os.getpid(),
                          startedUtc=stamp(), runtimeSeconds=runtime, children=[], events=[])

    def record(self, phase, **values):
        self.state.update(phase=phase, updatedUtc=stamp(), elapsedSeconds=round(time.monotonic()-self.start, 3), **values)
        event = dict(utc=self.state['updatedUtc'], elapsed=self.state['elapsedSeconds'], phase=phase, **values)
        self.state['events'].append(event)
        self.state['events'] = self.state['events'][-200:]
        if self.state_path:
            # Atomic publication; a reader must never observe half-written JSON.
            temp = None
            try:
                with tempfile.NamedTemporaryFile(mode='w', dir=self.state_path.parent, delete=False) as stream:
                    temp = Path(stream.name)
                    json.dump(self.state, stream, indent=2)
                    stream.write('\n')
                os.replace(temp, self.state_path)
            except OSError as exc:
                # A full disk must not prevent TERM/wait/KILL/reap in a finally block.
                self.state['stateWriteError'] = str(exc)
                print(f'[{stamp()}] state write failed: {exc}', file=sys.stderr, flush=True)
            finally:
                if temp:
                    try:
                        temp.unlink(missing_ok=True)
                    except OSError:
                        pass
        print(f"[{event['utc']}] elapsed={event['elapsed']:.1f}s {phase} {json.dumps(values)}", flush=True)
        self.next_progress = time.monotonic() + self.progress

    @contextmanager
    def signals(self):
        previous = {}
        def stop(sig, _frame):
            self.signal = self.signal or sig  # Do not interrupt spawn/registration or cleanup.
        try:
            for sig in (signal.SIGTERM, signal.SIGINT):
                previous[sig] = signal.signal(sig, stop)
            yield
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)

    def check(self, deadline=None):
        if self.signal:
            raise Stopped(signal.Signals(self.signal).name)
        if time.monotonic() >= min(self.deadline, deadline or self.deadline):
            raise Deadline('Deadline exceeded')
        if time.monotonic() >= self.next_progress:
            self.record(self.state.get('phase', 'running'), progress=True, **memory_usage())

    def spawn(self, args, label, **kwargs):
        self.check()
        child = subprocess.Popen([str(x) for x in args], **kwargs)
        item = dict(label=label, identity=identity(child.pid), pid=child.pid, exit=None)
        self.children.append((child, item))
        self.state['children'].append(item)
        self.record(label + '-started', pid=child.pid)
        return child

    def wait(self, child, timeout):
        deadline = min(self.deadline, time.monotonic() + timeout)
        while True:
            self.check(deadline)
            try:
                code = child.wait(timeout=min(0.25, max(0.001, deadline-time.monotonic())))
                for process, item in self.children:
                    if process is child:
                        item['exit'] = code
                self.record('child-exited', pid=child.pid, actualExit=code)
                return code
            except subprocess.TimeoutExpired:
                pass

    def stop_child(self, child, item):
        # poll()/wait() reap zombies; sending KILL to a zombie cannot reap it.
        if child.poll() is None:
            for sig in (signal.SIGTERM, signal.SIGKILL):
                sent = exact_signal(item['identity'], sig)
                self.record('cleanup', pid=child.pid, signal=signal.Signals(sig).name, identityMatched=sent)
                try:
                    child.wait(timeout=GRACE)
                    break
                except subprocess.TimeoutExpired:
                    continue
            else:
                raise RuntimeError(f"Owned PID {child.pid} did not reap within cleanup deadline")
        item['exit'] = child.wait(timeout=GRACE)
        self.record('child-reaped', pid=child.pid, actualExit=item['exit'])

    def close(self):
        errors = []
        for child, item in reversed(self.children):
            try:
                self.stop_child(child, item)
            except Exception as exc:
                errors.append(str(exc))
        if errors:
            raise RuntimeError('; '.join(errors))

    def command(self, args, timeout=30, env=None, input=None):
        # File-backed output avoids PIPE deadlocks and preserves bounded waits.
        with tempfile.TemporaryFile(mode='w+') as output, tempfile.TemporaryFile(mode='w+') as source:
            if input is not None:
                source.write(input)
                source.seek(0)
            child = self.spawn(args, 'command', env=env, stdin=source, stdout=output, stderr=subprocess.STDOUT)
            try:
                try:
                    code = self.wait(child, timeout)
                finally:
                    self.stop_child(child, next(item for p, item in self.children if p is child))
            except (Deadline, Stopped) as failure:
                # Preserve the original exception/status after exactly the same
                # child cleanup, including bytes written before a timeout.
                output.seek(0)
                failure.output = output.read()
                raise
            output.seek(0)
            text = output.read()
            if code:
                raise subprocess.CalledProcessError(code, args, output=text)
            return text


def idle(owner):
    for scope in ('qemu:///system', 'qemu:///session'):
        result = owner.command(['virsh', '-c', scope, 'list', '--name'], timeout=10)
        if result.strip():
            raise RuntimeError('Another VM is active: ' + result)
    result = owner.command(['ps', '-eo', 'pid=,comm=,args='], timeout=10)
    for line in result.splitlines():
        pid, name, *args = line.split(None, 2)
        if int(pid) == os.getpid():
            continue
        vm = name.startswith(('qemu-system', 'qemu-kvm', 'emulator', 'VBoxHeadless', 'vmware-vmx', 'crosvm'))
        heavy = re.search(r'GradleDaemon|Gradle Test Executor|GradleWrapperMain|KotlinCompileDaemon|dpkg-buildpackage|rpmbuild|flatpak-builder|autopkgtest', ' '.join(args))
        if vm or heavy:
            raise RuntimeError(f'Another VM/compiler is active: {line}')


def environment(run):
    env = os.environ.copy()
    env.update(ANDROID_HOME=str(SDK), ANDROID_SDK_ROOT=str(SDK), HOME=str(run / 'home'),
        ANDROID_USER_HOME=str(run / 'android-user'), ANDROID_AVD_HOME=str(run / 'avds'),
        ANDROID_EMULATOR_HOME=str(run / 'android-user'), ANDROID_ADB_SERVER_PORT='5039',
        ADB_SERVER_SOCKET='tcp:127.0.0.1:5039', ADB_MDNS_AUTO_CONNECT='', ADB_LIBUSB='0',
        JAVA_HOME=os.environ.get('JAVA_HOME', '/usr/lib/jvm/java-21-openjdk-amd64'), LIBGL_ALWAYS_SOFTWARE='1')
    return env


def live_state(path):
    state = json.loads(path.read_text())
    if state.get('phase') in ('finished', 'cleanup-failed') or not state.get('owner') or identity(state['owner']['pid']) != state['owner'] or zombie(state['owner']['pid']):
        raise RuntimeError('No identity-verified live session owner; stale state cannot authorize ADB or stop')
    return state


def adb(owner, state, args, timeout=30):
    server = state.get('adbIdentity')
    if not owns_adb_socket(server) or state.get('adbPort') != 5039:
        raise RuntimeError('The dedicated owned ADB server is absent')
    if not args or args[0] not in ('shell', 'exec-out', 'logcat', 'pull', 'push', 'install', 'get-state'):
        raise RuntimeError('Only device commands are accepted; server/transport overrides are forbidden')
    return owner.command([SDK / 'platform-tools/adb', '-P', '5039', '-s', 'emulator-5580', *args],
                         timeout=timeout, env=environment(Path(state['run'])))


def kvm_access_facts():
    facts = dict(processUid=os.geteuid(), processGid=os.getegid(), exists=False,
                 character=False, readable=False, writable=False)
    try:
        device = os.stat('/dev/kvm')
    except OSError:
        return facts
    facts.update(exists=True, character=stat.S_ISCHR(device.st_mode),
                 uid=device.st_uid, gid=device.st_gid, mode=stat.S_IMODE(device.st_mode),
                 readable=os.access('/dev/kvm', os.R_OK), writable=os.access('/dev/kvm', os.W_OK))
    return facts


def emulator_boot_failure_signature(output):
    # Fixed categories only: emulator logs can contain host paths and command
    # arguments. Never forward arbitrary lines from the combined session log.
    patterns = {
        'same_avd_running': r'(?:multiple emulators.*same AVD|another emulator.*(?:running|AVD)|AVD.*already running)',
        'avd_lock': r'(?:could not|cannot|failed to).*(?:lock|lockfile)|(?:lock|lockfile).*already',
        'address_in_use': r'address already in use|port.*(?:in use|already.*bound)|could not bind',
        'missing_image': r'(?:missing|cannot find|not found|does not exist).*(?:system image|kernel|system\.img)|broken AVD system path',
        'snapshot_failure': r'snapshot.*(?:failed|error|incompatible|cannot|could not)',
        'backend_failure': r'(?:EGL|OpenGL|Vulkan|renderer|graphics|GPU|backend).*(?:failed|error|unavailable|cannot|could not)',
        'kvm_permission_denied': r'(?:KVM|/dev/kvm)[^\n]*(?:permission denied|access denied)|(?:permission denied|access denied)[^\n]*(?:KVM|/dev/kvm)',
        'kvm_unavailable': r'(?:KVM|/dev/kvm)[^\n]*(?:not available|unavailable|not found|does not exist|no such file)|(?:cannot find|could not find|no such file)[^\n]*(?:KVM|/dev/kvm)',
        'kvm_busy': r'(?:KVM|/dev/kvm)[^\n]*(?:device or resource busy|already in use)|(?:device or resource busy)[^\n]*(?:KVM|/dev/kvm)',
        'hardware_accel_required': r'(?:x86_64|x86) emulation currently requires hardware acceleration',
        'disk_failure': r'no space left|not enough (?:disk|space)|disk.*(?:full|insufficient)',
        'emulator_fatal': r'\b(?:PANIC|FATAL)\s*:',
    }
    categories = sorted(name for name, pattern in patterns.items() if re.search(pattern, output, re.I))
    return dict(categories=categories, recognized=bool(categories))


def record_preboot_exit(owner, child, log):
    try:
        log.flush()
        with Path(log.name).open('rb') as source:
            source.seek(0, os.SEEK_END)
            source.seek(max(0, source.tell()-65536))
            technical = emulator_boot_failure_signature(source.read(65536).decode('utf-8', errors='replace'))
    except OSError:
        technical = dict(categories=[], recognized=False, diagnosticUnavailable=True)
    code = child.returncode or 1
    owner.record('emulator-preboot-exit', pid=child.pid, actualExit=child.returncode,
                 returnedExit=code, technical=technical)
    return code


def system_image(api, image):
    if api not in (26, 34, 35) or image not in ('google_apis', 'default'):
        raise ValueError('Only supported API and exact Google/AOSP image identifiers are allowed')
    if api == 26 and image != 'google_apis':
        raise ValueError('API26 comparison requires the verified Google APIs x86_64 package')
    return f'system-images;android-{api};{image};x86_64'


def validate_image_metadata(api, image, data):
    expected = {'AndroidVersion.ApiLevel': str(api), 'SystemImage.Abi': 'x86_64', 'SystemImage.TagId': image}
    if api == 26:
        expected['Pkg.Revision'] = '16'  # Exact official archive reference recorded below.
    rows = [line.split('=',1) for line in data.decode('utf-8').splitlines() if '=' in line]
    values = dict(rows)
    for key, value in expected.items():
        if values.get(key) != value or sum(row[0] == key for row in rows) != 1:
            raise RuntimeError('Installed SDK image metadata differs from requested API/ABI/tag')


def prepare(owner, opts):
    system_image(opts.api, opts.image)
    image_metadata = (SDK / f'system-images/android-{opts.api}/{opts.image}/x86_64/source.properties').read_bytes()
    validate_image_metadata(opts.api, opts.image, image_metadata)
    idle(owner)
    run = Path.home() / '.local/share/magnolie-testing/tablet-beta' / datetime.datetime.now().strftime('%Y%m%dT%H%M%S')
    run.mkdir(parents=True, exist_ok=False)
    for name in ('home', 'android-user', 'avds', 'evidence'):
        (run / name).mkdir()
    name = 'Magnolie_Tablet_Beta_' + run.name
    owner.command([SDK / 'cmdline-tools/latest/bin/avdmanager', 'create', 'avd', '--name', name,
        '--package', system_image(opts.api, opts.image), '--device', 'medium_tablet',
        '--path', run / 'avds' / (name + '.avd')], input='no\n', env=environment(run), timeout=BOOT)
    config = run / 'avds' / (name + '.avd') / 'config.ini'
    entries = dict(line.split('=', 1) for line in config.read_text().splitlines() if '=' in line)
    entries.update({'hw.lcd.width': '1280', 'hw.lcd.height': '800', 'hw.lcd.density': '160',
        'hw.ramSize': '2048', 'hw.cpu.ncore': '2', 'hw.keyboard': 'yes', 'hw.gpu.enabled': 'yes',
        'hw.gpu.mode': 'swiftshader', 'skin.name': '1280x800', 'showDeviceFrame': 'no', 'disk.dataPartition.size': '4G'})
    config.write_text(''.join(f'{k}={v}\n' for k, v in entries.items()))
    versions = {}
    for label, directory in {'systemImage': SDK / f'system-images/android-{opts.api}/{opts.image}/x86_64',
                             'emulator': SDK / 'emulator', 'platformTools': SDK / 'platform-tools',
                             'commandLineTools': SDK / 'cmdline-tools/latest'}.items():
        data = image_metadata if label == 'systemImage' else (directory / 'source.properties').read_bytes()
        versions[label] = dict(sourceProperties=data.decode(), sha256=hashlib.sha256(data).hexdigest())
    if opts.api == 26:
        versions['systemImage']['officialArchiveReference'] = json.loads((ROOT / 'tools/api26-system-image.json').read_text())
    versions['systemImage']['sdkPackage'] = system_image(opts.api, opts.image)
    versions['systemImage']['diagnosticComparison'] = opts.image == 'default'
    if 'contact-trash-save' in opts.test:
        versions = {name: {'sha256': entry['sha256']} for name, entry in versions.items()}
    (run / 'evidence/sdk-versions.json').write_text(json.dumps(versions, indent=2)+'\n')
    owner.state_path = opts.state
    owner.record('prepared', run=str(run), avd=name, serial='emulator-5580', adbPort=5039,
                 requestedApi=opts.api, systemImage=system_image(opts.api, opts.image), image=opts.image, compileApi=35, guestRamMiB=2048, cores=2, sdkVersions=versions)


def file_run_token(state):
    token = state.get('fileRunToken')
    if not isinstance(token, str) or not re.fullmatch(r'[0-9a-f]{32}', token):
        raise ValueError('Detached file stages require a valid 32-character fileRunToken')
    return token


def checkpoint_receipt_run_token(state, name):
    token = state.get(name)
    if not isinstance(token, str) or not re.fullmatch(r'[0-9a-f]{32}', token):
        raise ValueError(f'Checkpoint stages require a valid 32-character {name}')
    return token


def checkpoint_receipt_source_hash(state):
    source = state.get('expectedSourceHash')
    if not isinstance(source, str) or not re.fullmatch(r'[0-9a-f]{64}', source):
        raise ValueError('Checkpoint stages require a valid expectedSourceHash')
    return source


def android_component(value):
    match = re.fullmatch(r'([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)/(\.?[A-Za-z_$][A-Za-z0-9_.$]*)', value)
    if not match:
        return None
    package, activity = match.groups()
    return package + '/' + (package + activity if activity.startswith('.') else activity)


def ready_home_window(output, home):
    """Require the actual Android 14 input window, not a focused app or ANR title."""
    lines = output.splitlines()
    for field, expected in (('DispatchEnabled', 'true'), ('DispatchFrozen', 'false'), ('FocusedDisplayId', '0')):
        found = [line for line in lines if line.lstrip().startswith(field + ':')]
        if found != ['  ' + field + ': ' + expected]:
            return None

    def section(name, pattern):
        headers = [i for i, line in enumerate(lines) if line.lstrip().startswith(name + ':')]
        if len(headers) != 1 or lines[headers[0]] != '  ' + name + ':':
            return None
        rows = {}
        for line in lines[headers[0]+1:]:
            if not line.strip():
                continue
            if len(line) - len(line.lstrip(' ')) <= 2:
                break
            match = re.fullmatch(pattern, line)
            if not match or int(match[1]) in rows:
                return None
            rows[int(match[1])] = match.groups()[1:]
        return rows

    windows = section('FocusedWindows', r"    displayId=(\d+), name='([^']+)'")
    requests = section('FocusRequests', r"    displayId=(\d+), name='([^']+)' result='([^']+)'")
    if not windows or not requests or 0 not in windows or 0 not in requests:
        return None
    name = windows[0][0]
    if requests[0] != (name, 'OK'):
        return None
    window = re.fullmatch(r'[0-9a-f]+ (.+)', name)
    return name if window and android_component(window[1]) == home else None


def boot_budget(owner, deadline, maximum=None):
    owner.check(deadline)
    remaining = min(owner.deadline, deadline) - time.monotonic()
    if remaining <= 0:
        raise Deadline('Original boot deadline exceeded')
    return remaining if maximum is None else min(maximum, remaining)


def wait_file_boot_ready(owner, state, deadline, checkpoint):
    """Android 14 file-suite readiness, using only the original boot budget."""
    owner.record('file-boot-readiness', checkpoint=checkpoint,
                 remainingBootSeconds=round(boot_budget(owner, deadline), 3))
    evidence = Path(state['run']) / 'evidence'
    output = adb(owner, state, ['shell', 'am', 'wait-for-broadcast-idle', '--flush-broadcast-loopers'],
                 boot_budget(owner, deadline))
    (evidence / ('boot-' + checkpoint + '-broadcast.txt')).write_text(output)
    lines = [line for line in output.splitlines() if line.strip()]
    if not lines or lines[-1] != 'All broadcast queues are idle!':
        raise RuntimeError('Broadcast-idle command did not report its final success marker')
    output = adb(owner, state, ['shell', 'cmd', 'package', 'resolve-activity', '--components', '--user', 'current',
                 '-a', 'android.intent.action.MAIN', '-c', 'android.intent.category.HOME'], boot_budget(owner, deadline, 10))
    (evidence / ('boot-' + checkpoint + '-home.txt')).write_text(output)
    components = [line.strip() for line in output.splitlines() if line.strip()]
    home = android_component(components[0]) if len(components) == 1 else None
    if not home:
        raise RuntimeError('Cannot resolve exactly one native HOME component')
    previous = None
    while True:
        output = adb(owner, state, ['shell', 'dumpsys', 'input'], boot_budget(owner, deadline, 5))
        (evidence / ('boot-' + checkpoint + '-input.txt')).write_text(output)
        window = ready_home_window(output, home)
        remaining = boot_budget(owner, deadline)
        if window is not None and window == previous:
            owner.record('file-boot-ready', checkpoint=checkpoint, homeComponent=home,
                         inputWindow=window, remainingBootSeconds=round(remaining, 3))
            return
        previous = window
        time.sleep(min(0.25, remaining))


def run_session(owner, opts, after_boot=None, run_tests=None):
    cancel_only = 'system-cancel' in opts.test
    if cancel_only:
        if list(opts.test) != ['system-cancel'] or opts.api != 34 or opts.image != 'google_apis':
            raise ValueError('system-cancel requires the isolated API34 google_apis suite')
        checkpoint_receipt_source_hash(owner.state)
        owner.state['systemCancelReceiptOnly'] = True
    if 'print-saf-readback' in opts.test and opts.api != 35:
        raise ValueError('print-saf-readback requires API35')
    checkpoint_tokens = dict.fromkeys(token for stage in opts.test
                                      if (token := checkpoint_receipt_token_name(stage, opts.api)) is not None)
    restore_only = any(stage in opts.test for stage in ('saf-restart', 'fault-restart'))
    if restore_only:
        if tuple(opts.test) != ('basics', *RESTORE_STAGES) or opts.api != 34 or opts.image != 'google_apis':
            raise ValueError('Restore restart requires the isolated API34 google_apis suite')
        checkpoint_tokens['restoreRunToken'] = None
    handbook_only = HANDBOOK_PRINT_RUN_TOKEN in checkpoint_tokens
    trash_only = 'contactTrashRunToken' in checkpoint_tokens
    if trash_only and list(opts.test) != ['contact-trash-save', 'contact-trash-restore', 'contact-trash-reopen']:
        raise ValueError('Contact Trash requires isolated save, restore and reopen stages')
    if handbook_only and list(opts.test) != ['handbook']:
        raise ValueError('API35 handbook requires one isolated stage')
    print_receipt_only = 'print-late-finish' in opts.test
    calendar_receipts_only = any(selector in CALENDAR_METADATA_STAGES for selector in opts.test)
    if calendar_receipts_only and list(opts.test) != ['calendar-metadata-save', 'calendar-metadata-reopen']:
        raise ValueError('Calendar metadata requires isolated save and reopen stages')
    if print_receipt_only:
        late_print_source_hash(owner.state)
        owner.state['printLateFinishReceiptOnly'] = True
    if checkpoint_tokens:
        checkpoint_receipt_source_hash(owner.state)
        # A cold reopen must belong to this session's completed save.
        for name in checkpoint_tokens:
            owner.state[name] = secrets.token_hex(16)
            checkpoint_receipt_run_token(owner.state, name)
    if calendar_receipts_only:
        calendar_metadata_candidate(owner.state)
        owner.state['calendarMetadataRunToken'] = secrets.token_hex(16)
        calendar_metadata_run_token(owner.state)
    if any(selector in FILE_RUN_STAGES for selector in opts.test):
        # A new owner session must never reuse a prior round's file receipt.
        owner.state['fileRunToken'] = secrets.token_hex(16)
        file_run_token(owner.state)
    if any(selector == 'calendar-files' or selector in FILE_RUN_STAGES for selector in opts.test):
        checkpoint_receipt_source_hash(owner.state)
    idle(owner)
    state = json.loads(opts.state.read_text())
    if state.get('requestedApi', state.get('runtimeApi')) != opts.api:
        raise RuntimeError('Prepared image API differs from requested API')
    if state.get('image', 'google_apis') != opts.image:
        raise RuntimeError('Prepared image identifier differs from requested image')
    run = Path(state['run'])
    owner.state.update({k: state[k] for k in ('run', 'avd', 'serial', 'adbPort')})
    owner.state.update(requestedApi=opts.api, image=opts.image, systemImage=system_image(opts.api, opts.image),
                       sdkVersions=(owner.state if trash_only else state).get('sdkVersions', {}))
    owner.state_path = opts.state
    owner.record('starting', locks=[str(p) for p in lock_paths(opts)], bootSeconds=opts.boot_timeout,
                 testSeconds=opts.test_timeout, permission='main-slot-granted')
    for port in (5039, 5580, 5581):
        require_available_port(port)
    env = environment(run)
    # A foreground server is a direct waitable child. Never use global kill-server,
    # start-server, pkill or a server selected by port alone.
    log_path = Path(os.devnull) if handbook_only or calendar_receipts_only or trash_only or restore_only or cancel_only else run / 'evidence' / ('session-' + str(time.time_ns()) + '.log')
    with log_path.open('w') as log:
        # Server-side -L does not accept a hostname in this SDK. Without -a,
        # tcp:5039 binds loopback; owns_adb_socket still requires 127.0.0.1.
        server = owner.spawn([SDK / 'platform-tools/adb', '-L', 'tcp:5039',
            '--one-device', 'MagnolieTabletSyntheticOnly', 'server', 'nodaemon'], 'adb5039', env=env, stdout=log, stderr=subprocess.STDOUT)
        owner.record('adb-starting', adbIdentity=identity(server.pid))
        ready = time.monotonic() + 15
        while True:
            owner.check(ready)
            if server.poll() is not None:
                raise RuntimeError(f'Owned ADB server exited: {server.returncode}')
            if owns_adb_socket(owner.state['adbIdentity']):
                break
            time.sleep(0.2)
        owner.record('kvm-access-before-emulator', **kvm_access_facts())
        child = owner.spawn([SDK / 'emulator/emulator', '-avd', state['avd'], '-port', '5580', '-cores', '2',
            '-memory', '2048', '-gpu', 'swangle', '-no-audio', '-no-snapshot', '-no-boot-anim',
            '-no-window', '-no-metrics', '-feature', '-Vulkan', '-camera-back', 'none', '-camera-front', 'none'],
            'emulator', env=env, stdout=log, stderr=subprocess.STDOUT)
        owner.record('booting', emulatorPid=child.pid, emulatorIdentity=identity(child.pid))
        boot_deadline = min(owner.deadline, time.monotonic() + opts.boot_timeout)
        while True:
            owner.check(boot_deadline)
            if child.poll() is not None:
                return record_preboot_exit(owner, child, log)
            try:
                remaining = boot_deadline - time.monotonic()
                if adb(owner, owner.state, ['shell', 'getprop', 'sys.boot_completed'], min(10, remaining)).strip() == '1':
                    break
            except subprocess.CalledProcessError:
                pass
            time.sleep(1)
        file_readiness = opts.api == 34 and any(selector in ('calendar-files', 'domains') or selector in FILE_RUN_STAGES
                                                for selector in opts.test)
        if file_readiness:
            wait_file_boot_ready(owner, owner.state, boot_deadline, 'before-unlock')
        adb(owner, owner.state, ['shell', 'input', 'keyevent', '82'],
            timeout=boot_budget(owner, boot_deadline, 10) if file_readiness else 10)
        owner.record('ready', booted=True)
        actual_api = adb(owner, owner.state, ['shell', 'getprop', 'ro.build.version.sdk'], 20).strip()
        actual_abi = adb(owner, owner.state, ['shell', 'getprop', 'ro.product.cpu.abi'], 20).strip()
        if trash_only and (actual_api != str(opts.api) or actual_abi != 'x86_64'):
            raise RuntimeError('Unexpected contact Trash runtime')
        runtime = dict(runtimeApi=int(actual_api), runtimeAbi=actual_abi)
        if not (checkpoint_tokens or print_receipt_only or calendar_receipts_only or cancel_only):
            webview = adb(owner, owner.state, ['shell', 'dumpsys', 'webviewupdate'], 20)
            properties = adb(owner, owner.state, ['shell', 'getprop'], 20)
            (run / 'evidence/webview-runtime.txt').write_text(webview)
            (run / 'evidence/device-runtime.txt').write_text(properties)
            runtime['webviewRuntime'] = webview
        owner.record('actual-runtime', **runtime)
        if actual_abi != 'x86_64':
            raise RuntimeError('Actual runtime ABI differs from requested x86_64')
        if int(actual_api) != opts.api:
            raise RuntimeError('Actual runtime API differs from requested API')
        if after_boot:
            after_boot(owner, owner.state)
        if file_readiness:
            wait_file_boot_ready(owner, owner.state, boot_deadline, 'before-native-tests')
        if run_tests:
            return run_tests(owner, owner.state)
        if opts.test:
            for selector in opts.test:
                run_test(owner, owner.state, selector, opts.test_timeout)
            return 0
        # External bounded commands may use this session until its hard deadline.
        return owner.wait(child, max(0.001, owner.deadline-time.monotonic()))


BETA_PACKAGE = 'io.gitlab.maik3531.magnolieorganizer.tablet.beta'
COLD_START_STAGES = frozenset(('basics', 'restart', 'layout', 'time', 'navigation', 'calendar-files', 'calendar-detached-files', 'calendar-detached-files-repeat', 'calendar-detached-files-reimport', 'calendar-watermarks', 'domains',
                              'saf-restart', 'fault-restart',
                              'calendar-occurrence-save', 'calendar-occurrence-reopen',
                              'calendar-same-uid-repair-save', 'calendar-same-uid-repair-reopen',
                              'calendar-metadata-save', 'calendar-metadata-reopen',
                              'contact-merge-save', 'contact-merge-reopen',
                              'contact-trash-save', 'contact-trash-restore', 'contact-trash-reopen',
                              'contact-photo-save', 'contact-photo-reopen', 'contact-photo-draft-save', 'contact-photo-draft-reopen',
                              'contact-photo-choice-save', 'contact-photo-choice-reopen',
                              'timezone-interop', 'system-cancel', 'permissions', 'permissions-revoked',
                              'print-contacts', 'print-tasks', 'print-calendar', 'print-saf-readback',
                              'handbook', 'print-anniversaries', 'print-planner-month', 'lockscreen-notifications'))


def target_processes(owner, state, timeout):
    output = adb(owner, state, ['shell', 'ps', '-A', '-o', 'PID,NAME'], timeout)
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if not lines or lines[0].split() not in (['PID', 'NAME'], ['PID', 'CMD']):
        raise RuntimeError('Cannot verify target-process termination: invalid ps header')
    matches = []
    for line in lines[1:]:
        fields = line.split(None, 1)
        if len(fields) != 2 or not fields[0].isdigit() or int(fields[0]) <= 0:
            raise RuntimeError('Cannot verify target-process termination: invalid ps row')
        pid, name = int(fields[0]), fields[1]
        if name == BETA_PACKAGE or name.startswith(BETA_PACKAGE+':'):
            matches.append(pid)
    return sorted(matches)


def prepare_test_process(owner, state, selector):
    # am instrument can return before the previous instrumentation's process and
    # UiAutomation dependencies finish shutting down. Require a verified cold
    # target process before each stage; retain all app data and Keystore keys.
    deadline = min(owner.deadline, time.monotonic()+10)
    def budget():
        owner.check(deadline)
        return max(0.001, min(5, deadline-time.monotonic()))
    before = target_processes(owner, state, budget())
    owner.record('stage-process-stop', test=selector, targetPidsBefore=before)
    output = adb(owner, state, ['shell', 'am', 'force-stop', BETA_PACKAGE], budget())
    if output.strip():
        raise RuntimeError('Cannot verify target-process termination: force-stop reported output')
    while True:
        remaining = target_processes(owner, state, budget())
        if not remaining:
            owner.record('stage-process-stopped', test=selector, targetPidsAfter=[])
            return
        owner.check(deadline)
        time.sleep(min(0.1, max(0, deadline-time.monotonic())))


def restricted_stage_receipt(selector, source, proof, codes):
    if not isinstance(proof, dict) or proof.get('stage') != selector:
        raise RuntimeError('Native result belongs to a different stage')
    if proof.get('sourceHash') != source:
        raise RuntimeError('Native stage tested a different source snapshot')
    passed = proof.get('passed')
    process, checks = proof.get('process'), proof.get('checksCompleted')
    failure_line = proof.get('failureLine')
    if type(passed) is not bool or codes != (['-1'] if passed else ['0']) \
            or type(process) is not int or process <= 0 or type(checks) is not int or checks < 0:
        raise RuntimeError('Native stage did not report a valid result')
    receipt = dict(stage=selector, sourceHash=source, passed=passed, process=process, checksCompleted=checks)
    if not passed and type(failure_line) is int and failure_line > 0:
        receipt['failureLine'] = failure_line
    return receipt


def save_restricted_receipt(state, directory, receipt):
    if state.get('run'):
        evidence = Path(state['run']) / 'evidence' / directory
        evidence.mkdir(exist_ok=True)
        (evidence / (receipt['stage'] + '.json')).write_text(json.dumps(receipt, indent=2)+'\n')


def begin_restore_stage(owner, state, selector):
    if selector not in RESTORE_STAGES or not state.get('run'):
        raise RuntimeError('Restore evidence requires a current run')
    directory = Path(state['run']) / 'evidence' / 'restore-restart'
    path = directory / (selector + '.json')
    if directory.is_symlink() or os.path.lexists(path) or path in owner.restore_attempts:
        raise RuntimeError('Restore evidence already exists or was attempted')
    if selector.endswith('-restart'):
        previous = directory / (selector.removesuffix('-restart') + '.json')
        saved = owner.restore_attempts.get(previous)
        if saved is None or not previous.is_file() or previous.is_symlink():
            raise RuntimeError('No verified restore checkpoint')
    elif os.path.lexists(directory / (selector + '-restart.json')):
        raise RuntimeError('Restore restart evidence already exists')
    # Even an interrupted or malformed restart consumes this attempt.
    owner.restore_attempts[path] = None
    return path


def record_restore_receipt(owner, state, selector, token, proof, codes, path):
    receipt = restricted_stage_receipt(selector, checkpoint_receipt_source_hash(state), proof, codes)
    if proof.get('restoreRunToken') != token:
        raise RuntimeError('Native stage did not report the current restoreRunToken')
    fields = {'stage', 'sourceHash', 'passed', 'process', 'checksCompleted', 'restoreRunToken', 'checkpointSHA256'}
    digest = proof.get('checkpointSHA256')
    if receipt['passed']:
        if (set(proof) != fields or not receipt['checksCompleted'] or not isinstance(digest, str)
                or not re.fullmatch(r'[0-9a-f]{64}', digest)):
            raise RuntimeError('Invalid restore success receipt')
    elif (set(proof) != fields | {'failureLine'} or digest is not None
          or (proof['failureLine'] is not None and type(proof['failureLine']) is not int)):
        raise RuntimeError('Invalid restore failure receipt')
    if selector.endswith('-restart'):
        previous_stage = selector.removesuffix('-restart')
        previous = path.with_name(previous_stage + '.json')
        saved = owner.restore_attempts[previous]
        try:
            unchanged = not previous.is_symlink() and previous.is_file() and previous.read_bytes() == saved
        except OSError:
            unchanged = False
        if not unchanged:
            raise RuntimeError('Restore checkpoint missing or changed')
        # Only bytes from a validated, successful save in this owner are retained.
        checkpoint = json.loads(saved)
        if (checkpoint['stage'] != previous_stage or checkpoint['sourceHash'] != receipt['sourceHash']
                or checkpoint['restoreRunToken'] != token or checkpoint['process'] == receipt['process']
                or (receipt['passed'] and checkpoint['checkpointSHA256'] != digest)):
            raise RuntimeError('Restore reopen does not match the previous process checkpoint')
    data = (json.dumps(proof, indent=2) + '\n').encode()
    try:
        path.parent.mkdir(exist_ok=True)
        with path.open('xb') as stream:
            stream.write(data)
    except OSError:
        raise RuntimeError('Cannot create fresh restore evidence') from None
    if not receipt['passed']:
        raise RuntimeError('Native restore stage did not report success')
    owner.restore_attempts[path] = data


def record_checkpoint_receipt(state, selector, token_name, token, proof, codes):
    if token_name == 'restoreRunToken':
        raise RuntimeError('Restore evidence requires an owner')
    receipt = restricted_stage_receipt(selector, checkpoint_receipt_source_hash(state), proof, codes)
    if proof.get(token_name) != token:
        raise RuntimeError(f'Native stage did not report the current {token_name}')
    receipt[token_name] = token
    if selector == 'handbook':
        if receipt['passed']:
            receipt['handbookPdf'] = handbook_pdf_metadata(proof.get('handbookPdf'), receipt['checksCompleted'])
        save_restricted_receipt(state, selector, receipt)
        return
    if selector == 'print-saf-readback':
        if receipt['passed']:
            receipt['pdfReadback'] = print_saf_metadata(proof.get('pdfReadback'), receipt['checksCompleted'])
        save_restricted_receipt(state, selector, receipt)
        return
    if receipt['passed']:
        digest_name = 'draftPhotosSHA256' if token_name == 'contactPhotoDraftRunToken' else 'checkpointSHA256'
        digest = proof.get(digest_name)
        if receipt['checksCompleted'] == 0 or not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest):
            raise RuntimeError(f'Native success lacks its {digest_name}')
        receipt[digest_name] = digest
    suite = selector.removesuffix('-save').removesuffix('-reopen')
    if selector == 'calendar-same-uid-repair-reopen' and receipt['passed']:
        previous = Path(state['run']) / 'evidence' / suite / (suite + '-save.json')
        try:
            saved = json.loads(previous.read_text())
        except (OSError, ValueError):
            raise RuntimeError('No verified same-UID repair checkpoint before reopening') from None
        if (saved.get('passed') is not True or saved.get('sourceHash') != receipt['sourceHash']
                or saved.get(token_name) != token or saved.get('checkpointSHA256') != receipt['checkpointSHA256']
                or saved.get('process') == receipt['process']):
            raise RuntimeError('Same-UID repair reopen does not match the saved encrypted checkpoint')
    if token_name == 'contactTrashRunToken':
        suite = 'contact-trash'
        stages = ('contact-trash-save', 'contact-trash-restore', 'contact-trash-reopen')
        for previous_stage in stages[:stages.index(selector)]:
            previous_path = Path(state['run']) / 'evidence' / suite / (previous_stage + '.json')
            try:
                previous = json.loads(previous_path.read_text(), object_pairs_hook=unique_receipt_fields)
            except (OSError, ValueError):
                raise RuntimeError('No verified contact Trash checkpoint from the previous stage') from None
            if (not isinstance(previous, dict) or previous.get('passed') is not True
                    or previous.get('sourceHash') != receipt['sourceHash']
                    or previous.get('stage') != previous_stage or previous.get(token_name) != token
                    or (receipt['passed'] and previous.get('checkpointSHA256') != receipt['checkpointSHA256'])
                    or previous.get('process') == receipt['process']):
                raise RuntimeError('Contact Trash stage does not match the previous encrypted checkpoint')
    save_restricted_receipt(state, suite, receipt)


def unique_receipt_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError('Duplicate receipt field')
    return fields


def handbook_progress_count(output):
    # am instrument -r: only complete, consecutive empty-Bundle status codes.
    count = 0
    for line in re.finditer(r'(?m)^INSTRUMENTATION_STATUS_CODE:([^\n]*)\n', output):
        code = line[1].removesuffix('\r')
        if code == ' 1':  # Existing process/startup status, unrelated to print progress.
            continue
        if code != f' {101 + count}':
            break
        count += 1
        if count == 20:
            break
    return count


def handbook_pdf_metadata(proof, checks):
    if not isinstance(proof, dict) or checks < 5:
        raise RuntimeError('Native handbook A4 PDF readback did not complete')
    digest, size, pages = (proof.get(key) for key in ('sha256', 'bytes', 'pages'))
    if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest) or \
            type(size) is not int or not 0 < size <= 64 * 1024**2 or type(pages) is not int or pages <= 0:
        raise RuntimeError('Native handbook A4 PDF readback has invalid metadata')
    return dict(sha256=digest, bytes=size, pages=pages)


def print_saf_metadata(proof, checks):
    if not isinstance(proof, dict) or checks < 5:
        raise RuntimeError('Native SAF PDF readback did not complete')
    digest, size, api = (proof.get(key) for key in ('pdfSHA256', 'pdfBytes', 'androidApi'))
    webview, app = proof.get('webViewVersion'), proof.get('appVersion')
    if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest) or \
            type(size) is not int or not 5 <= size < 750000 or type(api) is not int or api != 35 or \
            not isinstance(webview, str) or not re.fullmatch(r'\d{1,6}(?:\.\d{1,6}){3}', webview) or \
            not isinstance(app, str) or not re.fullmatch(r'[0-9][0-9A-Za-z.+-]{0,63}', app):
        raise RuntimeError('Native SAF PDF readback has invalid metadata')
    return dict(pdfSHA256=digest, pdfBytes=size, androidApi=api, webViewVersion=webview, appVersion=app)


def late_print_source_hash(state):
    source = state.get('expectedSourceHash')
    if not isinstance(source, str) or not re.fullmatch(r'[0-9a-f]{64}', source):
        raise ValueError('Native print result requires a bound source snapshot')
    return source


def record_print_late_finish(state, proof, codes):
    receipt = restricted_stage_receipt('print-late-finish', late_print_source_hash(state), proof, codes)
    if receipt['passed']:
        events = proof.get('events')
        cancel = proof.get('cancelledAtNs')
        allowed = ('layout-owned', 'write-owned', 'renderer-gone', 'owner-released',
                   'write-retired', 'write-rejected', 'finish-retired')
        if receipt['checksCompleted'] == 0 or type(cancel) is not int or cancel <= 0 or \
                not isinstance(events, list) or not 1 <= len(events) <= 800:
            raise RuntimeError('Native print success lacks its callback timeline')
        approved = []
        for item in events:
            if not isinstance(item, dict) or item.get('event') not in allowed or \
                    type(item.get('elapsedNs')) is not int or item['elapsedNs'] <= 0 or \
                    (approved and item['elapsedNs'] < approved[-1]['elapsedNs']):
                raise RuntimeError('Native print timeline contains an invalid event')
            approved.append(dict(event=item['event'], elapsedNs=item['elapsedNs']))
        def times(event):
            return [item['elapsedNs'] for item in approved if item['event'] == event]
        renderer, released, finish = (times(event) for event in ('renderer-gone', 'owner-released', 'finish-retired'))
        if len(renderer) != 1 or len(released) != 1 or len(finish) != 1 or \
                not renderer[0] < released[0] < cancel <= finish[0] or \
                not any(written < renderer[0] for written in times('write-owned')):
            raise RuntimeError('Native print timeline did not show a late Finish after release and cancellation')
        names = [item['event'] for item in approved]
        gone = names.index('renderer-gone')
        late = names[gone + 2:-1]
        if any(name not in ('layout-owned', 'write-owned') for name in names[:gone]) or \
                names[gone + 1:gone + 2] != ['owner-released'] or \
                late != ['write-retired', 'write-rejected'] * (len(late) // 2) or \
                names[-1] != 'finish-retired':
            raise RuntimeError('Native print timeline contains an invalid callback sequence')
        receipt.update(events=approved, cancelledAtNs=cancel)
    save_restricted_receipt(state, 'print-late-finish', receipt)


def calendar_metadata_candidate(state):
    expected = state.get('expectedCalendarMetadataBinding')
    fields = {'sourceHash', 'applicationId', 'appSha256', 'testApkSha256'}
    if not isinstance(expected, dict) or set(expected) != fields or \
            expected.get('applicationId') != BETA_PACKAGE or \
            expected.get('sourceHash') != state.get('expectedSourceHash') or \
            any(not isinstance(expected.get(key), str) or not re.fullmatch(r'[0-9a-f]{64}', expected[key])
                for key in ('sourceHash', 'appSha256', 'testApkSha256')):
        raise ValueError('Calendar metadata stages require candidate-bound app/test APK hashes; '
                         'use native-checks.py --suite calendar-metadata-reopen')
    return expected.copy()


def calendar_metadata_run_token(state):
    token = state.get('calendarMetadataRunToken')
    if not isinstance(token, str) or not re.fullmatch(r'[0-9a-f]{32}', token):
        raise ValueError('Calendar metadata stages require a valid calendarMetadataRunToken')
    return token


def verify_calendar_metadata_binding(proof, expected, token):
    binding = proof.get('calendarMetadataBinding')
    if not isinstance(binding, dict) or type(binding.get('schema')) is not int or binding['schema'] != 1 or \
            not isinstance(binding.get('fixtureHash'), str) or not re.fullmatch(r'[0-9a-f]{64}', binding['fixtureHash']):
        raise RuntimeError('Native calendar metadata stage did not report a valid APK/fixture binding')
    if any(binding.get(key) != value for key, value in expected.items()) or \
            proof.get('sourceHash') != expected['sourceHash'] or \
            proof.get('applicationId') != expected['applicationId']:
        raise RuntimeError('Native calendar metadata stage tested a different APK, source or application')
    if binding.get('case') != 'legacy':
        raise RuntimeError('Native calendar metadata stage reported a different test case')
    if binding.get('runToken') != token:
        raise RuntimeError('Native calendar metadata stage reported a different run')
    return dict(schema=1, fixtureHash=binding['fixtureHash'], case='legacy', runToken=token, **expected)


def record_calendar_metadata(state, selector, expected, token, proof, codes):
    receipt = restricted_stage_receipt(selector, expected['sourceHash'], proof, codes)
    if proof.get('calendarMetadataRunToken') != token:
        raise RuntimeError('Native calendar metadata stage reported a different run')
    receipt['calendarMetadataRunToken'] = token
    binding = None
    if receipt['passed']:
        if receipt['checksCompleted'] == 0:
            raise RuntimeError('Native calendar metadata stage did not report completed checks')
        binding = verify_calendar_metadata_binding(proof, expected, token)
        if selector == 'calendar-metadata-save':
            state['calendarMetadataSave'] = dict(binding=binding, process=receipt['process'])
        else:
            saved = state.get('calendarMetadataSave', {})
            if saved.get('binding') != binding or saved.get('process') == receipt['process']:
                raise RuntimeError('Native calendar metadata requires the same fixture in a fresh process')
        receipt['calendarMetadataBinding'] = binding
    save_restricted_receipt(state, 'calendar-metadata', receipt)
    return binding


def verify_domains(output, expected_source):
    """#458: Validate supplied domains stdout against an independent projection hash."""
    def require(ok):
        if not ok:
            raise ValueError()

    def unique(pairs):
        obj = {}
        for key, value in pairs:
            require(key not in obj)
            obj[key] = value
        return obj

    def finite(token):
        number = float(token)
        require(math.isfinite(number))
        return number

    def digest(value):
        require(type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value))
        return value

    def integer(value, minimum=1):
        require(type(value) is int and value >= minimum)
        return value

    def number(value):
        require(type(value) in (int, float))
        return value

    def fields(obj, **expected):
        require(type(obj) is dict)
        for key, value in expected.items():
            require(type(obj[key]) is type(value) and obj[key] == value)

    names = (
        "optional tabs and metric units configured through actual settings",
        "actual health tables validate and persist vital glucose medication entries",
        "actual custom designer and appointment task text editors persist",
        "native canvas stroke pixels and vectors survive actual Undo Redo controls",
        "complete native book and feature graph preserve all fields through save and reopen",
    )
    decoder = json.JSONDecoder(object_pairs_hook=unique, parse_float=finite,
                               parse_constant=finite)
    try:
        require(type(output) is str)
        digest(expected_source)
        marker = "INSTRUMENTATION_RESULT: stream="
        require(output.count(marker) == output.count("INSTRUMENTATION_CODE:") == 1)
        prefix, payload = output.split(marker)
        require(not prefix or prefix.endswith("\n"))
        # Optional progress messages emitted by NativeTabletInstrumentation.
        lines = prefix.replace("\r\n", "\n").split("\n")
        if "s_glBindAttribLocation:" in output:
            require(output.count("s_glBindAttribLocation:") == 3)
            gl = ["s_glBindAttribLocation: bind attrib 0 name position",
                  "s_glBindAttribLocation: bind attrib 1 name color",
                  "s_glBindAttribLocation: bind attrib 2 name localCoord"]
            i = lines.index(gl[0])
            require(i >= 3 and i + 6 < len(lines) and lines[i:i + 3] == gl)
            timing_prefix = "INSTRUMENTATION_STATUS: stream=DOMAIN_TIMING "
            for j, phase in ((i - 3, "capture.begin"), (i + 3, "capture.end")):
                require(lines[j + 1:j + 3] == ["", "INSTRUMENTATION_STATUS_CODE: 1"])
                require(lines[j].startswith(timing_prefix) and "\r" not in lines[j])
                body = lines[j][len(timing_prefix):]
                require(body.startswith("{") and body.endswith("}"))
                fields(decoder.decode(body), phase=phase)
            # Keep both timing records for the usual error checks below.
            del lines[i:i + 3]
        for line in lines:
            line = line.rstrip(" \t\r")
            if not line or re.fullmatch(r"INSTRUMENTATION_STATUS_CODE:[ \t]*1", line):
                continue
            status = "INSTRUMENTATION_STATUS: stream="
            require(line.startswith(status))
            message = line[len(status):]
            if re.fullmatch(r"NATIVE_STAGE_PROCESS stage=domains pid=[1-9][0-9]* timestampMs=[0-9]+", message):
                continue
            tag, _, body = message.partition(" ")
            if tag == "PASS":
                require(body in names)
                continue
            require(tag in ("DOMAIN_TIMING", "STARTUP_TIMING"))
            timing = decoder.decode(body)
            require(type(timing) is dict and timing.get("error") is None)
            if tag == "STARTUP_TIMING":
                fields(timing, acceptedBeforeDeadline=True, observationError=None)

        payload = payload.lstrip(" \t\r\n")
        proof, end = decoder.raw_decode(payload)
        require(re.fullmatch(r"[ \t\r\n]*\nINSTRUMENTATION_CODE:[ \t]*-1[ \t\r\n]*",
                             payload[end:]))
        fields(proof, sourceHash=expected_source, stage="domains", passed=True, error=None,
               applicationId="io.gitlab.maik3531.magnolieorganizer.tablet.beta")
        checks = proof["checks"]
        require(type(checks) is list and len(checks) == len(names))
        for check, name in zip(checks, names):
            fields(check, name=name)
            require(type(check["detail"]) is dict)
        settings, health, custom, drawing, saved = (c["detail"] for c in checks)
        fields(settings, settingsThroughUi=True)
        fields(health, vitalRows=1, glucoseRows=1, medicationRows=1,
               invalidValueRejected=True, discardPreserved=True, editPreserved=True)
        fields(custom, moduleTypes=["appointments", "tasks", "notes"], uiDesigner=True)

        gesture = drawing["gesture"]
        fields(gesture, schema=1, source="native-touchscreen", requestedDurationMs=420,
               shellOutputBlank=True)
        integer(gesture["durationMs"], 0)
        for phase in ("beforeInjection", "afterInjection"):
            fields(gesture[phase], owned=True, nativeReady=True)
        for key in ("cssTarget", "nativeTarget"):
            target = gesture[key]
            require(number(target["x2"]) > number(target["x1"]))
            number(target["y"])
            if key == "nativeTarget":
                require(target["x1"] >= 0 and target["y"] >= 0)

        fields(drawing, strokeCount=1, pixelChange=True, undoRedo=True)
        points = integer(drawing["pointCount"], 3)
        require(integer(drawing["distinctPoints"], 3) <= points)
        intended = number(drawing["intendedExtent"])
        # domain-scenarios.js: x1 = 20%, x2 = 75% of the CSS canvas.
        require(math.isclose(intended, 0.55, rel_tol=0, abs_tol=1e-12))
        require(intended * 0.5 <= number(drawing["strokeExtent"]) <= 1)
        pointer = drawing["pointer"]
        fields(pointer, untrusted=0)
        integer(pointer["down"])
        integer(pointer["up"])
        require(integer(pointer["pressedMove"]) <= integer(pointer["move"]))

        replay = drawing["replay458"]
        require(type(replay) is dict and replay.keys() == {
            "width", "height", "pointCount", "channelsPerComparison", "redo", "freshRedo"
        })
        width, height = integer(replay["width"]), integer(replay["height"])
        require(width * height <= 4 * 1024 * 1024)
        channels = width * height * 4
        fields(replay, pointCount=points, channelsPerComparison=channels)
        for phase in ("redo", "freshRedo"):
            fields(replay[phase], modelEqual=True, rgbaEqual=True, pngEqual=True,
                   bitmapEqual=True)
            require(replay[phase].keys() == {"modelEqual", "rgbaEqual", "pngEqual", "bitmapEqual"})
        return dict(points=points, width=width, height=height,
                    channelsPerComparison=channels, bookSHA256=digest(saved["bookSHA256"]),
                    featureSHA256=digest(saved["featureSHA256"]))
    except (ValueError, KeyError, TypeError, IndexError, OverflowError, RecursionError):
        pass
    raise ValueError()


def files_result(output, selector, source):
    def require(condition):
        if not condition:
            raise ValueError('Invalid native calendar file result')

    def finite(text):
        value = float(text)
        require(math.isfinite(value))
        return value

    marker = 'INSTRUMENTATION_RESULT: stream='
    require(isinstance(output, str))
    output = output.replace('\r\n', '\n')
    require('\r' not in output and output.count('INSTRUMENTATION_RESULT:') == 1
            and output.count('INSTRUMENTATION_CODE:') == 1
            and not re.search(r'INSTRUMENTATION_(?:FAILED|ABORTED)\b', output))
    prefix, separator, payload = output.partition(marker)
    require(separator and (not prefix or prefix.endswith('\n')))
    gl_lines = ('s_glBindAttribLocation: bind attrib 0 name position\n'
                's_glBindAttribLocation: bind attrib 1 name color\n'
                's_glBindAttribLocation: bind attrib 2 name localCoord\n')
    if prefix.endswith(gl_lines):
        prefix = prefix[:-len(gl_lines)]
        require(not prefix or prefix.endswith('\n'))
    for line in prefix.split('\n'):
        if line.strip(' \t'):
            require(re.fullmatch(r'INSTRUMENTATION_STATUS: [^=\n]+=[^\n]*', line)
                    or re.fullmatch(r'INSTRUMENTATION_STATUS_CODE:[ \t]*(?:0|1|2)[ \t]*', line))
    decoder = json.JSONDecoder(object_pairs_hook=unique_receipt_fields,
                               parse_float=finite, parse_constant=finite)
    payload = payload.lstrip(' \t\n')
    proof, end = decoder.raw_decode(payload)
    require(re.fullmatch(r'[ \t\n]*\nINSTRUMENTATION_CODE:[ \t]*-1[ \t]*\n?', payload[end:]))
    require(isinstance(proof, dict) and proof.get('sourceHash') == source
            and 'error' in proof and proof['error'] is None
            and proof.get('applicationId') == 'io.gitlab.maik3531.magnolieorganizer.tablet.beta')
    require(selector != 'calendar-files' or 'fileRunToken' not in proof)

    def number(value, minimum=0):
        return type(value) is int and value >= minimum

    def text(value):
        return isinstance(value, str) and bool(value.strip())

    def fields(detail, **expected):
        require(isinstance(detail, dict))
        for key, value in expected.items():
            actual = detail.get(key)
            require(type(actual) is type(value) and actual == value)

    def wire(detail):
        fields(detail, appointments=18)
        digest = detail.get('sourceSHA256')
        require(isinstance(digest, str) and re.fullmatch(r'[0-9a-f]{64}', digest))

    cleanup = 'original synthetic records restored with fresh sync authority and detached SAF documents removed'
    names = {
        'calendar-files': (
            'calendar SAF cancellation leaves the entire canonical and saved book unchanged',
            'real ICS ACTION_OPEN_DOCUMENT merges three collections and source SHA in one native saved book',
            'invalid later ICS component is rejected atomically through the real file picker',
            'real ICS ACTION_CREATE_DOCUMENT bytes parse after native completion without a password'),
        'calendar-detached-files': (
            'six detached anniversary variants and an independent annual control reach the native saved book',
            'detached calendar native export 1 preserves the complete wire and saved book', cleanup),
        'calendar-detached-files-repeat': (
            'actual first native export is reimported into an empty calendar book',
            'detached calendar native export 2 preserves the complete wire and saved book', cleanup),
        'calendar-detached-files-reimport': (
            'actual second native export is reimported into an empty calendar book',
            'detached instance identities and exceptions survive native book reopening', cleanup),
    }
    checks = proof.get('checks')
    require(isinstance(checks, list))
    specific = []
    for check in checks:
        require(isinstance(check, dict) and set(check) == {'name', 'detail'} and text(check['name']))
        name, detail = check['name'], check['detail']
        require(detail is not None and (not isinstance(detail, str) or text(detail))
                and (not isinstance(detail, (dict, list)) or detail))
        if any(name in stage_names for stage_names in names.values()):
            specific.append((name, detail))
    require(tuple(name for name, _ in specific) == names[selector])
    if selector == 'calendar-files':
        cancel, merge, invalid, export = (detail for _, detail in specific)
        require(cancel is True and invalid is True)
        fields(merge, collections=3, addedRecords=3, retainedAlarm=True)
        fields(export, rawRecurrence=True, rawAlarm=True)
        require(number(export.get('exportedBytes'), 1) and number(export.get('elapsedMs')))
    else:
        imported, exported, restored = (detail for _, detail in specific)
        require(isinstance(restored, dict) and number(restored.get('elapsedMs')) and restored['elapsedMs'] < 120000)
        wire(imported)
        fields(imported, variants=6, anniversaries=1 if selector == 'calendar-detached-files' else 0)
        require(text(imported.get('file')))
        if selector == 'calendar-detached-files-reimport':
            require(exported is True)
        else:
            wire(exported)
            require(number(exported.get('wireBytes'), 1))
    return proof


def system_records_result(output, source):
    """#791: only the API34 synthetic provider smoke emitted by NativeTabletInstrumentation."""
    def require(ok):
        if not ok:
            raise ValueError('Invalid native system-records result')

    names = [
        'real provider reads require runtime READ permissions',
        'real discovery finds the local contact source and both fixture calendars',
        'real contact Data rows project name, phone type and birthday',
        'same SOURCE_ID survives a genuinely different raw row; rowBinding changes',
        'changed SOURCE_ID on the same row yields a different record with the same rowBinding',
        'selected calendar only; timed half-open bounds and all-day UTC date bounds',
        'all-day selection also keeps the final selected date in a western instant window',
        'moving one actual Events row preserves single-event identity',
        'real RRULE expansion and moved exception preserve the original instance identity',
        'Android CancellationSignal rejects both reads before querying',
        'owned fixture IDs removed; fixture WRITE permissions absent after cleanup',
    ]
    final = 'native Android system-provider smoke'
    require(isinstance(output, str) and output.count('INSTRUMENTATION_RESULT:') == 1
            and output.count('INSTRUMENTATION_CODE:') == 1
            and not re.search(r'INSTRUMENTATION_(?:FAILED|ABORTED)\b', output))
    # Validate the stream as received; a truncated Bundle cannot supply a complete receipt.
    output = output.replace('\r\n', '\n')
    prefix, marker, payload = output.partition('INSTRUMENTATION_RESULT: stream=')
    require(marker and '\r' not in output)
    if prefix:
        status = r'INSTRUMENTATION_STATUS: stream={}\n\n?INSTRUMENTATION_STATUS_CODE: 1\n'
        process = r'NATIVE_STAGE_PROCESS stage=system-records pid=[1-9][0-9]* timestampMs=[1-9][0-9]*'
        require(re.fullmatch(status.format(process) + ''.join(
            status.format(re.escape('PASS ' + name)) for name in names + [final]), prefix))
    payload = payload.lstrip(' \t\n')
    proof, end = json.JSONDecoder(object_pairs_hook=unique_receipt_fields).raw_decode(payload)
    require(re.fullmatch(r'[ \t\n]*\nINSTRUMENTATION_CODE:[ \t]*-1[ \t]*\n?', payload[end:]))
    require(isinstance(proof, dict))
    checks = proof['checks']
    require(isinstance(checks, list) and len(checks) == len(names) + 1)
    detail = checks[-1]['detail']
    series = detail['recurringException']
    rows = series['providerEvents']
    require(isinstance(rows, list) and len(rows) == 2)
    master, moved = rows
    calendar, parent, exception = master['calendar_id'], master['_id'], moved['_id']
    for value in (calendar, parent, exception):
        require(re.fullmatch(r'[1-9][0-9]*', value) and int(value) < 2**63)
    require(parent != exception)
    sync = master['_sync_id']
    match = re.fullmatch(r'fixture-series-([0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})', sync)
    require(match)
    # Cursor.getString columns, including numeric values; absent values use JSONObject.NULL.
    common = dict(calendar_id=calendar, allDay='0', eventTimezone='UTC', eventStatus='1', rdate=None)
    events = [dict(common, _id=parent, _sync_id=sync, original_id=None, original_sync_id=None,
                   originalInstanceTime=None, originalAllDay=None, dtstart='1901264400000', dtend=None,
                   duration='PT1H', rrule='FREQ=DAILY;COUNT=2'),
              dict(common, _id=exception, _sync_id='fixture-exception-' + match[1], original_id=parent,
                   original_sync_id=sync, originalInstanceTime='1901264400000', originalAllDay='0',
                   dtstart='1901275200000', dtend='1901278800000', duration=None, rrule=None)]
    before = series['before']
    require(isinstance(before, list) and len(before) == 2)
    ids = {slot['date']: slot['recordId'] for slot in before}
    require(len(set(ids.values())) == 2 and all(re.fullmatch(r'android-event:[0-9a-f]{64}', i) for i in ids.values()))

    def slots(key, hour):
        actual = series[key]
        require(isinstance(actual, list) and len(actual) == 2)
        expected = [dict(recordId=ids[date], identityKind='recurring-instance', date=date,
                         time=f'{start:02}:00', endDate='', endTime=f'{start+1:02}:00')
                    for date, start in [('2030-04-01', hour), ('2030-04-02', 9)]]
        require(sorted(actual, key=lambda slot: slot['date']) == expected)
        return actual

    recurrence = dict(linkage='synthetic-sync-adapter', beforeCount=2, afterCount=2,
                      before=slots('before', 9), after=slots('after', 12), providerEvents=events)
    operations = ('initial-permissions denied-discovery denied-contacts denied-events '
                  'fixture-contact-readback authorized-discovery contact-before fixture-contact-readback '
                  'contact-recreated fixture-contact-readback contact-source-replaced calendar-east-window '
                  'calendar-west-window single-moved series-before fixture-series-readback series-exception '
                  'cancelled-contacts cancelled-events').split()
    permissions = [dict(operation=op, dropShellPermissionIdentityCompleted=True, fixtureScopeActive=False,
                        writeContacts=False, writeCalendar=False, readContacts=i >= 4, readCalendar=i >= 4)
                   for i, op in enumerate(operations)]
    cleanup = dict(requestedRawRows=2, requestedCalendars=2, remainingOwnedRawRows=0,
                   remainingOwnedCalendars=0, shellIdentityDropped=True, writePermissionsDenied=True)
    receipt = dict(stage='system-records', sdk=34, passed=True, syntheticFixtures=True,
                   productProviderWrites=False, contactsSourceIsolationTested=False,
                   calendarSourceIsolationTested=True, recurrenceFixtureUsesSyncMetadata=True,
                   unsyncedLocalRecurrenceExceptionsTested=False, permissionDialogsTested=False,
                   livePermissionRevocationTested=False, saveAckTested=False, inFlightCancellationTested=False,
                   checks=names, productPermissionChecks=permissions, cleanup=cleanup, recurringException=recurrence)
    expected = dict(stage='system-records', passed=True, sourceHash=source, sdk=34, error=None,
                    injector='async', startup=None, applicationId=BETA_PACKAGE,
                    checks=[dict(name=name, detail=True) for name in names] + [dict(name=final, detail=receipt)])
    # JSONObject.put removes a null WebView version; no case is passed by run_test.
    for key in ('model', 'brand', 'applicationLabel', 'webview'):
        if key != 'webview' or key in proof:
            require(isinstance(proof[key], str) and proof[key].strip())
            expected[key] = proof[key]
    # Closed shape; JSON comparison keeps booleans, integers and floats distinct.
    require(json.dumps(proof, sort_keys=True) == json.dumps(expected, sort_keys=True))
    return proof


def system_cancel_result(output, source, token):
    """Only the isolated API34 WebView runner with an in-process synthetic provider."""
    def require(ok):
        if not ok:
            raise ValueError('Invalid native system-cancel result')

    require(isinstance(source, str) and re.fullmatch('[a-f0-9]{64}', source))
    require(isinstance(token, str) and re.fullmatch('[a-f0-9]{32}', token))
    require(isinstance(output, str) and len(output) <= 8192)
    stream = re.fullmatch(r'INSTRUMENTATION_RESULT: stream=([^\r\n]+)\n\n?INSTRUMENTATION_CODE: -1\n?',
                          output.replace('\r\n', '\n'))
    require(stream)
    proof = json.loads(stream[1], object_pairs_hook=unique_receipt_fields)
    require(isinstance(proof, dict) and isinstance(proof.get('cases'), list) and len(proof['cases']) == 2)
    cases = []
    for case, kind in zip(proof['cases'], ('events', 'contacts')):
        require(isinstance(case, dict))
        times = case.get('cancelMs')
        require(isinstance(times, list) and len(times) == 2 and
                all(type(ms) is int and 0 <= ms <= 2000 for ms in times))
        cases.append(dict(kind=kind, bodyQueries=2, signalMatched=True, cancelMs=times,
                          restartBeforeReturn=True, staleCancelIgnored=True, lateCursorsClosed=2,
                          lateWebReplyIgnored=True, bookUnchanged=True, vaultUnchanged=True, callbacks=0))
    expected = dict(stage='system-cancel', applicationId=BETA_PACKAGE, sdk=34, passed=True,
                    sourceHash=source, runToken=token, cases=cases, providerWrites=0, webView=True,
                    provider='synthetic-in-process', inFlightCancellationTested=True, resolverRestored=True,
                    systemProviderCancellationTested=False, importSaveAckTested=False)
    require(json.dumps(proof, sort_keys=True) == json.dumps(expected, sort_keys=True))
    return proof


def run_system_cancel(owner, state, timeout):
    source = checkpoint_receipt_source_hash(state)
    if any(type(state.get(k)) is not int or state[k] != 34 for k in ('requestedApi', 'runtimeApi')) or \
            state.get('image') != 'google_apis' or state.get('runtimeAbi') != 'x86_64':
        raise ValueError('system-cancel requires API34 google_apis x86_64')
    token = secrets.token_hex(16)
    prepare_test_process(owner, state, 'system-cancel')
    timeout = min(timeout, 120)
    owner.record('test', test='system-cancel', testTimeoutSeconds=timeout, cancellationRunToken=token)
    command = ['shell', 'am', 'instrument', '-w', '-r', '-e', 'stage', 'system-cancel', '-e', 'runToken', token,
               BETA_PACKAGE + '.test/io.gitlab.maik3531.magnolietabletbeta.ImportCancellationInstrumentation']
    output = adb(owner, state, command, timeout)
    try:
        proof = system_cancel_result(output, source, token)
    except (ValueError, RecursionError):
        # On CI expose only the test's error class and source line, never guest data.
        failure = re.search(r'"passed":false,"error":"([A-Za-z0-9_]{1,64})","line":([0-9]{1,5})', output[:8192])
        if failure:
            probe = re.search(r'"probe":"([A-Za-z0-9:-]{1,96})"', output[:8192])
            print('CANCEL791 failure', failure[1], 'line', failure[2], probe[1] if probe else '-', flush=True)
        raise RuntimeError('Native system-cancel proof did not verify') from None
    owner.record('test-passed', test='system-cancel', sourceHash=source, cancellationReceipt=proof)


def run_test(owner, state, selector, timeout):
    if selector == 'system-cancel':
        return run_system_cancel(owner, state, timeout)
    if selector not in STAGES:
        raise ValueError('Select one existing native stage: ' + ', '.join(STAGES))
    metadata_candidate = calendar_metadata_candidate(state) if selector in CALENDAR_METADATA_STAGES else None
    metadata_token = calendar_metadata_run_token(state) if metadata_candidate is not None else None
    token = file_run_token(state) if selector in FILE_RUN_STAGES else None
    files_source = (checkpoint_receipt_source_hash(state)
                    if selector == 'calendar-files' or selector in FILE_RUN_STAGES else None)
    checkpoint_token_name = checkpoint_receipt_token_name(selector, state.get('requestedApi', state.get('runtimeApi')))
    # Legacy storage runs have no handoff. Only a paired restart uses a nonce.
    if selector in RESTORE_STAGES and (selector.endswith('-restart') or 'restoreRunToken' in state):
        checkpoint_token_name = 'restoreRunToken'
    checkpoint_token = None
    if checkpoint_token_name is not None:
        checkpoint_token = checkpoint_receipt_run_token(state, checkpoint_token_name)
        checkpoint_receipt_source_hash(state)
    if checkpoint_token_name == 'restoreRunToken':
        restore_path = begin_restore_stage(owner, state, selector)
    if selector == 'print-late-finish':
        late_print_source_hash(state)
    restricted_receipt = checkpoint_token is not None or metadata_token is not None or selector == 'print-late-finish'
    receipt_only = restricted_receipt or selector == 'lockscreen-notifications' or 'restoreRunToken' in state
    if selector == 'domains':
        owner.state.pop('drawingReplay', None)
        domains_source = checkpoint_receipt_source_hash(state)
    if selector == 'system-records':
        records_source = checkpoint_receipt_source_hash(state)
        for key in ('requestedApi', 'runtimeApi'):
            if key in state and (type(state[key]) is not int or state[key] != 34):
                raise ValueError('system-records requires API34')
        receipt_only = True
    if selector in COLD_START_STAGES:
        prepare_test_process(owner, state, selector)
    owner.record('test', test=selector, testTimeoutSeconds=timeout)
    command = ['shell', 'am', 'instrument', '-w', '-r', '-e', 'stage', selector]
    if token is not None:
        command.extend(['-e', 'fileRunToken', token])
    if checkpoint_token is not None:
        command.extend(['-e', checkpoint_token_name, checkpoint_token])
    if metadata_token is not None:
        command.extend(['-e', 'calendarMetadataRunToken', metadata_token])
    command.append('io.gitlab.maik3531.magnolieorganizer.tablet.beta.test/io.gitlab.maik3531.magnolietabletbeta.NativeTabletInstrumentation')
    try:
        output = adb(owner, state, command, timeout)
    except (Deadline, Stopped) as failure:
        if 'restoreRunToken' in state:
            raise type(failure)('Restore instrumentation interrupted') from None
        if checkpoint_token_name == 'contactTrashRunToken':
            raise type(failure)('Contact Trash instrumentation interrupted') from None
        if metadata_token is not None:
            raise type(failure)('Calendar instrumentation interrupted') from None
        if checkpoint_token_name == HANDBOOK_PRINT_RUN_TOKEN:
            if isinstance(failure, Deadline):
                owner.record('handbook-deadline-progress',
                             handbookProgressCount=handbook_progress_count(getattr(failure, 'output', '') or ''))
            raise type(failure)('Handbook instrumentation interrupted') from None
        if not receipt_only:
            print('PARTIAL_INSTRUMENTATION_OUTPUT\n'+str(getattr(failure, 'output', ''))[-16000:], flush=True)
        raise
    except subprocess.CalledProcessError:
        if restricted_receipt:
            raise RuntimeError('Native instrumentation command failed') from None
        raise
    if selector == 'domains':
        try:
            replay = verify_domains(output, domains_source)
        except ValueError:
            # Keep native failure diagnostics separate from rejected success reports.
            codes = re.findall(r'(?m)^INSTRUMENTATION_CODE:[ \t]*(-?\d+)[ \t]*\r?$', output)
            aborted = re.search(r'(?m)^INSTRUMENTATION_(?:FAILED|ABORTED):', output)
            if not receipt_only and (codes == ['0'] or (not codes and aborted)):
                print(output[-16000:], flush=True)
            raise RuntimeError('Native domains proof did not verify') from None
        owner.record('test-passed', test=selector, sourceHash=domains_source, drawingReplay=replay)
        return
    if not receipt_only:
        print(output, flush=True)
    marker = 'INSTRUMENTATION_RESULT: stream='
    if restricted_receipt and output.count(marker) != 1:
        raise RuntimeError('Native stage did not report one result')
    try:
        payload = output.split(marker, 1)[1].lstrip()
        if checkpoint_token_name in (HANDBOOK_PRINT_RUN_TOKEN, 'contactTrashRunToken', 'restoreRunToken') or metadata_token is not None:
            proof, end = json.JSONDecoder(object_pairs_hook=unique_receipt_fields).raw_decode(payload)
            if not re.fullmatch(r'\s*INSTRUMENTATION_CODE:[ \t]*(?:-1|0)\s*', payload[end:]):
                raise ValueError('Unexpected result trailer')
        elif selector == 'system-records':
            try:
                proof = system_records_result(output, records_source)
            except (KeyError, TypeError, RecursionError):
                raise ValueError('Invalid system-records receipt') from None
        elif files_source is not None:
            try:
                proof = files_result(output, selector, files_source)
            except RecursionError:
                raise ValueError('Excessive calendar result nesting') from None
        else:
            proof, _ = json.JSONDecoder().raw_decode(payload)
    except (ValueError, IndexError):
        raise RuntimeError('Native stage did not report a JSON result') from None
    expected_source = state.get('expectedSourceHash')
    if selector == 'lockscreen-notifications' and expected_source:
        if not isinstance(proof, dict) or proof.get('sourceHash') != expected_source or proof.get('stage') != selector:
            raise RuntimeError('Lock-screen result did not match the current stage and source snapshot')
        evidence = Path(state['run']) / 'evidence' / 'lockscreen'
        evidence.mkdir(exist_ok=True)
        (evidence / 'lockscreen-notifications.json').write_text(json.dumps(proof, indent=2)+'\n')
    metadata_binding = None
    if restricted_receipt:
        codes = re.findall(r'(?m)^INSTRUMENTATION_CODE:[ \t]*(-?\d+)[ \t]*\r?$', output)
        if checkpoint_token_name == 'restoreRunToken':
            record_restore_receipt(owner, state, selector, checkpoint_token, proof, codes, restore_path)
        elif checkpoint_token is not None:
            record_checkpoint_receipt(state, selector, checkpoint_token_name, checkpoint_token, proof, codes)
        elif metadata_token is not None:
            metadata_binding = record_calendar_metadata(state, selector, metadata_candidate, metadata_token, proof, codes)
        else:
            record_print_late_finish(state, proof, codes)
    if not isinstance(proof, dict) or proof.get('stage') != selector or proof.get('passed') is not True or not re.search(r'INSTRUMENTATION_CODE:\s*-1\b', output):
        raise RuntimeError('Native stage did not report success')
    if expected_source and proof.get('sourceHash') != expected_source:
        raise RuntimeError('Native stage tested a different source snapshot')
    if token is not None and proof.get('fileRunToken') != token:
        raise RuntimeError('Native file stage did not report the current fileRunToken')
    owner.record('test-passed', test=selector, sourceHash=proof.get('sourceHash'),
                 **({'fileRunToken': token} if token is not None else {}),
                 **({checkpoint_token_name: checkpoint_token} if checkpoint_token is not None else {}),
                 **({'calendarMetadataBinding': metadata_binding} if metadata_binding is not None else {}))


def request_stop(state, timeout=30):
    if not exact_signal(state.get('owner'), signal.SIGTERM):
        raise RuntimeError('Owner identity changed; refusing stop')
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if identity(state['owner']['pid']) != state['owner'] or zombie(state['owner']['pid']):
            return
        # A caller cannot reap an unrelated parent. The owner reaps its children.
        time.sleep(0.2)
    raise Deadline('Owner did not finish cleanup within stop deadline')


def positive(value):
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise argparse.ArgumentTypeError('Must be a finite positive number')
    return result


def parser():
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument('action', choices=['prepare', 'run', 'wait', 'collect', 'stop', 'adb', 'test'])
    result.add_argument('--state', type=Path, default=STATE)
    result.add_argument('--image', choices=('google_apis', 'default'), default='google_apis',
                        help='default is an independent AOSP diagnostic; never Google acceptance')
    result.add_argument('--api', type=int, choices=(26, 34, 35), default=34)
    result.add_argument('--vm-root', type=Path, default=ROOT.parents[1] / 'Test-VMs-20260912')
    result.add_argument('--session-root', type=Path, default=Path(os.environ.get('SESS', str(Path.home() / '.local/share/magnolie-testing/vms/rebuild-20260912'))))
    result.add_argument('--main-slot-granted', action='store_true', help='Only after explicit main-owner sole-slot permission')
    result.add_argument('--runtime', type=positive, default=RUNTIME)
    result.add_argument('--boot-timeout', type=positive, default=BOOT)
    result.add_argument('--test-timeout', type=positive, default=TEST)
    result.add_argument('--progress', type=positive, default=PROGRESS)
    result.add_argument('--test', action='append', default=[])
    result.add_argument('args', nargs='*', help='Use -- before device arguments')
    return result


def main(argv=None):
    opts = parser().parse_args(argv)
    if opts.progress > 60 or opts.runtime > RUNTIME or opts.boot_timeout > BOOT or opts.test_timeout > TEST:
        raise SystemExit('Progress <=60s, runtime <=1200s, boot <=180s and test <=120s required')
    if opts.action == 'run' and not opts.main_slot_granted:
        raise SystemExit('Main-owner sole-slot permission is required; no emulator started')
    owner = Owner(runtime=opts.runtime, progress=opts.progress)
    code = 1
    external = None
    with owner.signals():
        @contextmanager
        def scope():
            if opts.action in ('prepare', 'run'):
                with locks(lock_paths(opts)):
                    yield
            else:
                yield
        # Hold leases through child termination, wait/reap and final state publication.
        with scope():
            try:
                if opts.action == 'prepare':
                    prepare(owner, opts)
                    code = 0
                elif opts.action == 'run':
                    code = run_session(owner, opts)
                else:
                    external = live_state(opts.state)
                    if (external.get(HANDBOOK_PRINT_RUN_TOKEN) or external.get('calendarMetadataRunToken')
                            or external.get('contactTrashRunToken') or external.get('systemCancelReceiptOnly')) \
                            and opts.action in ('adb', 'test', 'collect'):
                        raise RuntimeError('Native evidence is limited to the stage receipts')
                    if opts.action == 'stop':
                        request_stop(external)
                    elif opts.action == 'wait':
                        deadline = time.monotonic() + opts.boot_timeout
                        while not live_state(opts.state).get('booted'):
                            owner.check(deadline)
                            time.sleep(0.25)
                    elif opts.action == 'adb':
                        print(adb(owner, external, opts.args, opts.test_timeout), flush=True)
                    elif opts.action == 'test':
                        if not opts.args:
                            raise ValueError('Specify individual native test stages')
                        for selector in opts.args:
                            run_test(owner, external, selector, opts.test_timeout)
                    elif opts.action == 'collect':
                        if any(external.get(name) for name in CHECKPOINT_RECEIPT_TOKENS.values()) \
                                or external.get('printLateFinishReceiptOnly'):
                            raise RuntimeError('Native evidence is limited to the stage receipts')
                        out = Path(external['run']) / 'evidence'
                        for name, args in {'alarms': ['shell', 'dumpsys', 'alarm'], 'notifications': ['shell', 'dumpsys', 'notification'],
                                           'webview': ['shell', 'dumpsys', 'webviewupdate'], 'logcat': ['logcat', '-d', '-v', 'threadtime']}.items():
                            (out / (name + '.txt')).write_text(adb(owner, external, args, opts.test_timeout))
                        package = 'io.gitlab.maik3531.magnolieorganizer.tablet.beta'
                        print(adb(owner, external, ['pull', '/sdcard/Android/data/' + package + '/files/native-evidence',
                                                  str(out)], opts.test_timeout), flush=True)
                    code = 0
            except Stopped as exc:
                code = 128 + owner.signal
                owner.record('interrupted', reason=str(exc))
            except Deadline as exc:
                code = 124
                owner.record('timeout', reason=str(exc))
            except Exception as exc:
                owner.record('failed', reason=str(exc))
            finally:
                try:
                    owner.close()
                    if external and code and opts.action != 'stop':
                        request_stop(external)
                    owner.record('finished', exitCode=code)
                except Exception as exc:
                    code = 1
                    owner.record('cleanup-failed', reason=str(exc), exitCode=code)
    return code


if __name__ == '__main__':
    sys.exit(main())
