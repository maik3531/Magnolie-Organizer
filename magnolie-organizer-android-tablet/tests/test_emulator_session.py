"""Offline lifecycle regressions: fake processes/clocks, never an SDK executable."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('session', Path(__file__).resolve().parents[1] / 'tools/emulator-session.py')
session = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(session)


class AdbSocketOwnershipTests(unittest.TestCase):
    expected = dict(pid=42, start='owned-start', uid=1000, boot='owned-boot')
    tcp = 'header\n0: 0100007F:13AF 00000000:0000 0A 0:0 00:0 0 1000 0 123 1\n'

    def scan(self, links, tcp=None, identities=None, zombies=None):
        with patch.object(session, 'identity', side_effect=identities or [self.expected, self.expected]), \
             patch.object(session, 'zombie', side_effect=zombies or [False, False]), \
             patch.object(Path, 'iterdir', return_value=iter([Path('/proc/42/fd/7'), Path('/proc/42/fd/8')])), \
             patch.object(session.os, 'readlink', side_effect=links), \
             patch.object(Path, 'read_text', return_value=self.tcp if tcp is None else tcp):
            return session.owns_adb_socket(self.expected)

    def test_closed_unrelated_fd_does_not_hide_owned_listener(self):
        self.assertTrue(self.scan([FileNotFoundError(), 'socket:[123]']))

    def test_closed_listener_and_foreign_inode_are_not_admitted(self):
        self.assertFalse(self.scan(['pipe:[999]', FileNotFoundError()]))
        self.assertFalse(self.scan(['socket:[456]', 'pipe:[999]']))

    def test_exact_address_port_and_listen_state_remain_required(self):
        for tcp in [self.tcp.replace('13AF', '13AE'), self.tcp.replace('0100007F', '00000000'),
                    self.tcp.replace(' 0A ', ' 01 '), 'header\n']:
            with self.subTest(tcp=tcp):
                self.assertFalse(self.scan(['socket:[123]', 'pipe:[999]'], tcp=tcp))

    def test_identity_or_liveness_change_during_scan_is_rejected(self):
        self.assertFalse(self.scan(['socket:[123]', 'pipe:[999]'], identities=[self.expected, None]))
        changed = dict(self.expected, start='reused-pid')
        self.assertFalse(self.scan(['socket:[123]', 'pipe:[999]'], identities=[self.expected, changed]))
        self.assertFalse(self.scan(['socket:[123]', 'pipe:[999]'], zombies=[False, True]))

    def test_unknown_access_failure_does_not_grant_ownership(self):
        with self.assertRaises(PermissionError):
            self.scan([PermissionError('owned synthetic failure')])


class EmulatorBootDiagnosticTests(unittest.TestCase):
    def test_boot_failure_categories_are_fixed_and_do_not_emit_host_or_record_values(self):
        output = session.emulator_boot_failure_signature(
            'ERROR | Cannot launch multiple emulators with the same AVD /private/profile\n'
            'FATAL: private document title\nGPU backend failed /private/password\n'
            'Address already in use 5580\nCould not access KVM: Permission denied')
        self.assertEqual(output['categories'], ['address_in_use','backend_failure','emulator_fatal','kvm_permission_denied','same_avd_running'])
        self.assertTrue(output['recognized'])
        self.assertNotIn('private', json.dumps(output))
        self.assertEqual(session.emulator_boot_failure_signature('private document text'), {'categories':[], 'recognized':False})

    def test_kvm_signatures_distinguish_only_specific_errors(self):
        signatures = {
            'Could not access KVM: Permission denied': 'kvm_permission_denied',
            '/dev/kvm is not found': 'kvm_unavailable',
            'KVM: Device or resource busy': 'kvm_busy',
            'x86_64 emulation currently requires hardware acceleration': 'hardware_accel_required',
        }
        for message, category in signatures.items():
            self.assertEqual(session.emulator_boot_failure_signature(message)['categories'],[category])
        self.assertFalse(session.emulator_boot_failure_signature('KVM initialized; acceleration available')['recognized'])

    def test_kvm_facts_are_numeric_or_boolean_and_missing_is_explicit(self):
        with patch.object(session.os, 'stat', side_effect=FileNotFoundError):
            facts = session.kvm_access_facts()
        self.assertFalse(facts['exists']); self.assertFalse(facts['readable']); self.assertFalse(facts['writable'])
        device = os.stat_result((0o20660,0,0,0,12,34,0,0,0,0))
        with patch.object(session.os, 'stat', return_value=device), patch.object(session.os,'access',side_effect=[True,False]):
            facts = session.kvm_access_facts()
        self.assertTrue(facts['character']); self.assertEqual(facts['uid'],12); self.assertEqual(facts['gid'],34)
        self.assertEqual(facts['mode'],0o660); self.assertTrue(facts['readable']); self.assertFalse(facts['writable'])
        self.assertTrue(all(type(value) in (int,bool) for value in facts.values()))

    def test_preboot_exit_keeps_original_failure_and_reads_only_bounded_tail(self):
        with tempfile.NamedTemporaryFile(mode='w+') as log:
            log.write('PANIC: out-of-bound prefix\n'+'x'*70000+'\nAddress already in use\nprivate record')
            owner = unittest.mock.Mock()
            child = unittest.mock.Mock(pid=123, returncode=7)
            self.assertEqual(session.record_preboot_exit(owner,child,log),7)
            event = owner.record.call_args
            self.assertEqual(event.args, ('emulator-preboot-exit',))
            self.assertEqual(event.kwargs['actualExit'],7)
            self.assertEqual(event.kwargs['technical']['categories'],['address_in_use'])
            self.assertNotIn('private',json.dumps(event.kwargs))
            child.returncode=0
            self.assertEqual(session.record_preboot_exit(owner,child,log),1)


class PortAvailabilityTests(unittest.TestCase):
    def test_active_listener_rejected_even_with_address_reuse(self):
        with socket.socket() as server:
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server.bind(('127.0.0.1', 0))
            port = server.getsockname()[1]
            server.listen()
            with self.assertRaisesRegex(RuntimeError, f'port {port} unavailable: errno=98'):
                session.require_available_port(port)

    def test_closed_own_connection_time_wait_does_not_block_fresh_owner(self):
        with socket.socket() as server:
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server.bind(('127.0.0.1', 0))
            port = server.getsockname()[1]
            server.listen()
            with socket.create_connection(('127.0.0.1', port), timeout=1) as client:
                accepted, _ = server.accept()
                accepted.close()  # Server side actively closes, retaining TIME_WAIT.
                self.assertEqual(client.recv(1), b'')
        with socket.socket() as original_probe:
            with self.assertRaises(OSError) as error:
                original_probe.bind(('127.0.0.1', port))
            self.assertEqual(error.exception.errno, 98)
        session.require_available_port(port)


class Clock:
    now = 0.0
    def time(self):
        return self.now
    def sleep(self, seconds):
        self.now += seconds


class Process:
    def __init__(self, clock, exit=None, stubborn=False):
        self.pid = 7654321
        self.returncode = exit
        self.clock = clock
        self.waits = []
        self.stubborn = stubborn
        self.signals = []
        self.reaped = False

    def poll(self):
        if self.returncode is not None:
            self.reaped = True
        return self.returncode

    def wait(self, timeout=None):
        assert timeout is not None and timeout > 0, 'Unbounded wait regression'
        self.waits.append(timeout)
        if self.returncode is None:
            self.clock.sleep(timeout)
            raise subprocess.TimeoutExpired('fake', timeout)
        self.reaped = True
        return self.returncode

    def send(self, expected, sig):
        assert expected == {'pid': self.pid, 'start': 'owned'}
        self.signals.append(sig)
        if not self.stubborn or sig == signal.SIGKILL:
            self.returncode = -sig
        return True


class LifecycleTest(unittest.TestCase):
    def test_sdk_override_reaches_build_and_emulator_paths(self):
        self.assertEqual(session.sdk_root({'ANDROID_HOME':'/workspace/android-sdk'}), Path('/workspace/android-sdk'))
        self.assertEqual(session.sdk_root({'ANDROID_SDK_ROOT':'/workspace/android-sdk'}), Path('/workspace/android-sdk'))
        with self.assertRaisesRegex(ValueError, 'same SDK'):
            session.sdk_root({'ANDROID_HOME':'/workspace/one','ANDROID_SDK_ROOT':'/workspace/two'})

    def test_java_home_reaches_sdk_tools_and_input_ab_gradle(self):
        spec = importlib.util.spec_from_file_location('input_ab', session.ROOT / 'tools/input-ab.py')
        input_ab = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(input_ab)
        class BuildReached(Exception):
            pass
        for configured, expected in (({}, '/usr/lib/jvm/java-21-openjdk-amd64'),
                                     ({'JAVA_HOME': '/workspace/jdk21'}, '/workspace/jdk21')):
            with self.subTest(configured=configured), patch.dict(os.environ, configured, clear=True):
                self.assertEqual(session.environment(Path('/workspace/run'))['JAVA_HOME'], expected)
                with patch.object(input_ab, 'frozen_app'), patch.object(input_ab, 'test_inputs', return_value={}), \
                     patch.object(input_ab.tempfile, 'TemporaryDirectory') as temporary, \
                     patch.object(session.Owner, 'command', side_effect=['', '', '', BuildReached()]) as command, \
                     contextlib.redirect_stdout(io.StringIO()):
                    temporary.return_value.__enter__.return_value = '/workspace/temporary'
                    with self.assertRaises(BuildReached):
                        input_ab.build(session.Owner())
                    self.assertIn(':app:assembleDebugAndroidTest', command.call_args.args[0])
                    self.assertEqual(command.call_args.kwargs['env']['JAVA_HOME'], expected)

    def test_online_mode_preserves_bounded_serial_gradle_options(self):
        spec = importlib.util.spec_from_file_location('offline_checks', session.ROOT / 'tools/offline-checks.py')
        gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gate)
        default = gate.gradle_command([':app:testDebugUnitTest'], rerun=True)
        online = gate.gradle_command([':app:testDebugUnitTest'], online=True, rerun=True)
        self.assertIn('--offline', default)
        self.assertEqual([arg for arg in default if arg != '--offline'], online)
        self.assertIn('--no-daemon', online)
        self.assertIn('--max-workers=1', online)
        self.assertIn('--rerun-tasks', online)

    def test_domains_is_explicit_cold_component_stage(self):
        self.assertIn('domains', session.STAGES)
        self.assertIn('domains', session.COLD_START_STAGES)
        spec = importlib.util.spec_from_file_location('native_checks', session.ROOT / 'tools/native-checks.py')
        native = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(native)
        self.assertEqual(native.SUITES['domains'], ['domains'])
        self.assertNotIn('domains', native.SUITES['ui'])

    def test_timezone_interop_is_an_isolated_optional_stage(self):
        self.assertIn('timezone-interop',session.STAGES)
        self.assertIn('timezone-interop',session.COLD_START_STAGES)
        spec = importlib.util.spec_from_file_location('native_checks',session.ROOT/'tools/native-checks.py')
        native = importlib.util.module_from_spec(spec); spec.loader.exec_module(native)
        self.assertEqual(native.SUITES['timezone'],['timezone-interop'])
        for name in ('ui','services','files','domains'):
            self.assertNotIn('timezone-interop',native.SUITES[name])

    def test_api_default_and_explicit_supported_images(self):
        self.assertEqual(session.parser().parse_args(['prepare']).api,34)
        self.assertEqual(session.parser().parse_args(['run','--api','35']).api,35)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            session.parser().parse_args(['run','--api','36'])

    def test_image_selection_is_closed_and_package_is_fixed(self):
        self.assertEqual(session.parser().parse_args(['prepare']).image, 'google_apis')
        self.assertEqual(session.system_image(34, 'default'), 'system-images;android-34;default;x86_64')
        self.assertEqual(session.system_image(34, 'google_apis'), 'system-images;android-34;google_apis;x86_64')
        for invalid in ('../default', '/tmp/image', 'google_apis_playstore', 'default;x86'):
            with self.assertRaises(ValueError): session.system_image(34, invalid)
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                session.parser().parse_args(['prepare', '--image', invalid])

    def test_wrong_prepared_image_rejected_before_spawning_sdk(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)/'state.json'
            state.write_text(json.dumps({'requestedApi':34, 'image':'google_apis'}))
            opts = session.parser().parse_args(['run', '--image', 'default', '--state', str(state)])
            with patch.object(session, 'idle'), patch.object(session.subprocess, 'Popen') as spawn:
                with self.assertRaisesRegex(RuntimeError, 'Prepared image identifier differs'):
                    session.run_session(session.Owner(), opts)
                spawn.assert_not_called()

    def test_api26_package_and_strict_installed_metadata(self):
        self.assertEqual(session.parser().parse_args(['prepare','--api','26']).api,26)
        self.assertEqual(session.system_image(26,'google_apis'),'system-images;android-26;google_apis;x86_64')
        with self.assertRaises(ValueError): session.system_image(26,'default')
        valid = b'AndroidVersion.ApiLevel=26\nSystemImage.Abi=x86_64\nSystemImage.TagId=google_apis\nPkg.Revision=16\n'
        session.validate_image_metadata(26,'google_apis',valid)
        for invalid in (valid.replace(b'=26',b'=34'), valid.replace(b'Revision=16',b'Revision=17'), valid.replace(b'x86_64',b'x86'), valid.replace(b'google_apis',b'default'),valid+b'SystemImage.Abi=x86_64\n'):
            with self.assertRaises(RuntimeError): session.validate_image_metadata(26,'google_apis',invalid)

    def test_wrong_prepared_api_rejected_before_spawning_sdk(self):
        with tempfile.TemporaryDirectory() as tmp:
            state=Path(tmp)/'state.json'
            state.write_text(json.dumps({'requestedApi':34}))
            opts=session.parser().parse_args(['run','--api','35','--state',str(state)])
            with patch.object(session,'idle'), patch.object(session.subprocess,'Popen') as spawn:
                with self.assertRaisesRegex(RuntimeError,'Prepared image API differs'):
                    session.run_session(session.Owner(),opts)
                spawn.assert_not_called()

    def setUp(self):
        self.clock = Clock()
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(session.time, 'monotonic', self.clock.time))
        self.stack.enter_context(patch.object(session.time, 'sleep', self.clock.sleep))
        self.output = self.stack.enter_context(contextlib.redirect_stdout(io.StringIO()))

    def owner_child(self, **kwargs):
        owner = session.Owner()
        child = Process(self.clock, **kwargs)
        with patch.object(session.subprocess, 'Popen', return_value=child), patch.object(session, 'identity', return_value={'pid': child.pid, 'start': 'owned'}):
            owner.spawn(['fake-only'], 'emulator')
        return owner, child

    def test_default_deadline_and_progress(self):
        owner, child = self.owner_child()
        with self.assertRaises(session.Deadline):
            owner.wait(child, 999999)
        self.assertEqual(self.clock.now, 1200)
        times = [event['elapsed'] for event in owner.state['events']]
        self.assertTrue(all(b-a <= 60 for a, b in zip(times, times[1:])))
        self.assertIn('elapsed=30.0s', self.output.getvalue())
        with patch.object(session, 'exact_signal', side_effect=child.send):
            owner.close()
        self.assertTrue(child.reaped)

    def test_natural_failure_records_actual_exit(self):
        owner, child = self.owner_child(exit=17)
        self.assertEqual(owner.wait(child, 10), 17)
        with patch.object(session, 'exact_signal') as send:
            owner.close()
            send.assert_not_called()
        self.assertEqual(owner.state['children'][0]['exit'], 17)
        self.assertTrue(child.reaped)

    def test_term_then_kill_has_two_finite_waits(self):
        owner, child = self.owner_child(stubborn=True)
        with patch.object(session, 'exact_signal', side_effect=child.send):
            owner.close()
        self.assertEqual(child.signals, [signal.SIGTERM, signal.SIGKILL])
        self.assertTrue(child.reaped)
        self.assertEqual(owner.state['children'][0]['exit'], -signal.SIGKILL)
        self.assertLessEqual(self.clock.now, 10)

    def test_zombie_is_waited_not_signalled(self):
        owner, child = self.owner_child(exit=0)
        with patch.object(session, 'exact_signal') as send:
            owner.close()
            send.assert_not_called()
        self.assertTrue(child.reaped)

    def test_sigterm_and_sigint_restore_handlers_and_reap(self):
        for sig in (signal.SIGTERM, signal.SIGINT):
            owner, child = self.owner_child()
            original = signal.getsignal(sig)
            with owner.signals(), patch.object(session, 'exact_signal', side_effect=child.send):
                signal.getsignal(sig)(sig, None)
                with self.assertRaises(session.Stopped):
                    owner.wait(child, 100)
                owner.close()
            self.assertEqual(signal.getsignal(sig), original)
            self.assertTrue(child.reaped)

    def test_signal_during_spawn_still_registers_child(self):
        owner = session.Owner()
        child = Process(self.clock)
        def spawning(*args, **kwargs):
            signal.getsignal(signal.SIGTERM)(signal.SIGTERM, None)
            return child
        with owner.signals(), patch.object(session.subprocess, 'Popen', side_effect=spawning), patch.object(session, 'identity', return_value={'pid': child.pid, 'start': 'owned'}):
            owner.spawn(['fake'], 'child')
            with patch.object(session, 'exact_signal', side_effect=child.send):
                owner.close()
        self.assertTrue(child.reaped)

    def test_boot_timeout_is_three_minutes(self):
        self.assertEqual(session.parser().parse_args(['run']).boot_timeout, 180)
        owner, child = self.owner_child()
        with self.assertRaises(session.Deadline):
            owner.wait(child, session.BOOT)
        self.assertEqual(self.clock.now, 180)

    def test_two_cpu_limit_prefers_physical_cores_within_allowed_set(self):
        def topology(path, *args, **kwargs):
            return '0' if path.name == 'physical_package_id' else str(int(path.parent.parent.name[3:]) // 2)
        for allowed, expected in [({0,1,2,3}, [0,2]), ({1,3}, [1,3]), ({0,1}, [0,1]), ({3}, [3])]:
            with patch.object(session.os, 'sched_getaffinity', return_value=allowed), \
                    patch.object(session.os, 'sched_setaffinity') as pin, \
                    patch.object(session.Path, 'read_text', autospec=True, side_effect=topology):
                self.assertEqual(session.pin_two_cpus(), expected)
                pin.assert_called_once_with(0, expected)

    def test_each_instrument_test_is_bounded_and_single_selected(self):
        owner = session.Owner()
        results = ['INSTRUMENTATION_RESULT: stream='+json.dumps(dict(stage=name, passed=True))+'\nINSTRUMENTATION_CODE: -1' for name in ('basics', 'saf')]
        with patch.object(session, 'adb', side_effect=results) as adb, patch.object(session, 'prepare_test_process'):
            for name in ('basics', 'saf'):
                session.run_test(owner, {}, name, 12)
            self.assertEqual([call.args[-1] for call in adb.call_args_list], [12, 12])
            for name in ('unknown', 'basics,saf', '*'):
                with self.assertRaises(ValueError):
                    session.run_test(owner, {}, name, 12)

    def test_cold_stage_stop_is_scoped_verified_and_preserves_data(self):
        package=session.BETA_PACKAGE
        before='PID NAME\n42 '+package+'\n43 '+package+':service\n88 io.gitlab.maik3531.magnolienotes\n'
        empty='PID NAME\n88 io.gitlab.maik3531.magnolienotes\n'
        clock=Clock()
        with patch.object(session.time,'monotonic',clock.time), patch.object(session.time,'sleep',clock.sleep), \
             patch.object(session,'adb',side_effect=[before,'',before,empty]) as adb:
            owner=session.Owner(runtime=20)
            session.prepare_test_process(owner,{},'restart')
        commands=[call.args[2] for call in adb.call_args_list]
        self.assertEqual(commands,[['shell','ps','-A','-o','PID,NAME'],
                                  ['shell','am','force-stop',package],
                                  ['shell','ps','-A','-o','PID,NAME'],['shell','ps','-A','-o','PID,NAME']])
        self.assertEqual(owner.state['events'][-1]['targetPidsAfter'],[])
        self.assertTrue(all(0 < call.args[3] <= 5 for call in adb.call_args_list))
        self.assertNotIn('pm',str(commands))
        self.assertNotIn('clear',str(commands))
        self.assertNotIn('rm',str(commands))

    def test_cold_stage_wait_is_bounded_by_owner_deadline(self):
        clock=Clock()
        def output(owner,state,args,timeout):
            return '' if args[1:3]==['am','force-stop'] else 'PID NAME\n42 '+session.BETA_PACKAGE+'\n'
        with patch.object(session.time,'monotonic',clock.time), patch.object(session.time,'sleep',clock.sleep), \
             patch.object(session,'adb',side_effect=output):
            owner=session.Owner(runtime=1)
            with self.assertRaises(session.Deadline): session.prepare_test_process(owner,{},'layout')
        self.assertLessEqual(clock.now,1.1)
        self.assertNotEqual(owner.state.get('phase'),'stage-process-stopped')

    def test_cold_stage_read_errors_are_not_absent_processes(self):
        for output in ('', 'Permission denied', 'PID NAME\ninvalid row', 'error: device offline'):
            with patch.object(session,'adb',return_value=output) as adb:
                with self.assertRaises(RuntimeError): session.prepare_test_process(session.Owner(),{},'layout')
                self.assertEqual(adb.call_count,1)
        with patch.object(session,'adb',side_effect=['PID NAME\n','Security exception']) as adb:
            with self.assertRaises(RuntimeError): session.prepare_test_process(session.Owner(),{},'layout')
            self.assertEqual(adb.call_count,2)
        with patch.object(session,'adb',side_effect=subprocess.CalledProcessError(1,['ps'])):
            with self.assertRaises(subprocess.CalledProcessError): session.prepare_test_process(session.Owner(),{},'layout')

    @staticmethod
    def restore_receipt(stage, token, **changes):
        if stage == 'basics':
            return LifecycleTest.native_receipt(stage, sourceHash='c'*64)
        index = session.RESTORE_STAGES.index(stage)
        fields = dict(sourceHash='c'*64, process=41+index, checksCompleted=1,
                      restoreRunToken=token, checkpointSHA256=('a' if index < 2 else 'b')*64)
        fields.update(changes)
        return LifecycleTest.native_receipt(stage, **fields)

    def test_restore_cold_reopens_require_fresh_matching_evidence(self):
        stages = ['basics', 'saf', 'saf-restart', 'fault', 'fault-restart']
        with self.files_suite_session(self.restore_receipt, stages=stages, token_name='restoreRunToken',
                                      source_hash='c'*64) as (owner, opts, calls, cold):
            self.assertEqual(session.run_session(owner, opts), 0)
            token = owner.state['restoreRunToken']
            self.assertRegex(token, r'^[0-9a-f]{32}$')
            self.assertEqual(calls, [(stage, 120, None if stage == 'basics' else token) for stage in stages])
            self.assertEqual([x.args[2] for x in cold.call_args_list], ['basics', 'saf-restart', 'fault-restart'])
            for stage in stages[1:]:
                saved = json.loads((Path(owner.state['run'])/'evidence'/'restore-restart'/(stage+'.json')).read_text())
                self.assertEqual(saved, dict(stage=stage, sourceHash='c'*64, process=40+stages.index(stage),
                    checksCompleted=1, passed=True, restoreRunToken=token,
                    checkpointSHA256=('a' if stage.startswith('saf') else 'b')*64))

    def test_restore_rejects_replayed_or_mismatched_cold_process(self):
        stages = ['basics', 'saf', 'saf-restart', 'fault', 'fault-restart']
        for stage, old_pid in [('saf-restart', 41), ('fault-restart', 43)]:
            for delta in [dict(process=old_pid), dict(process=True), dict(checksCompleted=0),
                          dict(sourceHash='f'*64), dict(restoreRunToken='invalid'),
                          dict(checkpointSHA256='e'*64), dict(checkpointSHA256=None), dict(passed=False)]:
                def proof(current, token):
                    return self.restore_receipt(current, token, **(delta if current == stage else {}))
                with self.subTest(stage=stage, delta=delta), self.files_suite_session(
                        proof, stages=stages, token_name='restoreRunToken', source_hash='c'*64) as (owner, opts, calls, _):
                    with self.assertRaises(RuntimeError):
                        session.run_session(owner, opts)
                    self.assertEqual(calls[-1][0], stage)
                    self.assertNotIn(stage, [e['test'] for e in owner.state['events'] if e['phase']=='test-passed'])

    @contextlib.contextmanager
    def restore_owner(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(session, 'prepare_test_process'), \
             patch.object(session, 'adb') as adb:
            root = Path(temporary) / 'evidence' / 'restore-restart'
            root.mkdir(parents=True)
            token = 'a'*32
            state = dict(run=temporary, expectedSourceHash='c'*64, restoreRunToken=token)
            owner = session.Owner()

            def run(stage, *, current=owner, **changes):
                output = self.restore_receipt(stage, token, **changes)
                adb.return_value = output.replace('CODE: -1', 'CODE: 0') if changes.get('passed') is False else output
                session.run_test(current, state, stage, 12)

            yield run, root, owner, adb

    def test_restore_exact_success_and_failure_fields(self):
        failure = dict(passed=False, checkpointSHA256=None, failureLine=23, checksCompleted=0)
        for delta in [dict(extra='private'), dict(failureLine=None), dict(failure, extra='private'),
                      dict(failure, failureLine=True), dict(failure, checkpointSHA256='a'*64),
                      dict(passed=False, checkpointSHA256=None)]:
            with self.subTest(delta=delta), self.restore_owner() as (run, root, owner, _):
                with self.assertRaises(RuntimeError):
                    run('saf', **delta)
                self.assertEqual(list(root.iterdir()), [])
                self.assertNotEqual(owner.state['phase'], 'test-passed')
        for line in (None, 23):
            with self.subTest(line=line), self.restore_owner() as (run, root, owner, _):
                with self.assertRaises(RuntimeError):
                    run('saf', **dict(failure, failureLine=line))
                saved = json.loads((root / 'saf.json').read_text())
                self.assertIs(saved['passed'], False)
                self.assertEqual(saved['failureLine'], line)
                self.assertNotEqual(owner.state['phase'], 'test-passed')
                with self.assertRaises(RuntimeError):
                    run('saf-restart')

    def test_restore_requires_current_unchanged_save(self):
        for case in ('missing', 'old-owner', 'removed', 'extra', 'counter', 'process'):
            with self.subTest(case=case), self.restore_owner() as (run, root, owner, _):
                path = root / 'saf.json'
                if case != 'missing':
                    run('saf')
                    if case == 'removed':
                        path.unlink()
                    elif case != 'old-owner':
                        saved = json.loads(path.read_text())
                        saved.update({'extra': dict(extra=None), 'counter': dict(checksCompleted=True),
                                      'process': dict(process=99)}[case])
                        path.write_text(json.dumps(saved, indent=2)+'\n')
                with self.assertRaises(RuntimeError):
                    run('saf-restart', current=session.Owner() if case == 'old-owner' else owner)
                self.assertFalse((root / 'saf-restart.json').exists())

    def test_restore_never_overwrites_or_repeats_a_stage(self):
        for stage in session.RESTORE_STAGES:
            for case in ('existing', 'race', 'deleted'):
                with self.subTest(stage=stage, case=case), self.restore_owner() as (run, root, owner, adb):
                    if stage.endswith('-restart'):
                        run(stage.removesuffix('-restart'))
                    path = root / (stage + '.json')
                    if case == 'existing':
                        path.write_bytes(b'old')
                    elif case == 'race':
                        def competing_write(*args):
                            path.write_bytes(b'old')
                            return adb.return_value
                        adb.side_effect = competing_write
                    else:
                        run(stage)
                        path.unlink()
                    with self.assertRaises(RuntimeError):
                        run(stage)
                    if case == 'deleted':
                        self.assertFalse(path.exists())
                    else:
                        self.assertEqual(path.read_bytes(), b'old')

    def test_restore_missing_or_disordered_stages_are_not_launched(self):
        for stages in [['saf-restart'], ['fault-restart'], ['basics', 'fault', 'fault-restart', 'saf', 'saf-restart']]:
            with self.files_suite_session(self.restore_receipt, stages=stages, source_hash='c'*64) as (owner, opts, calls, _):
                with self.assertRaisesRegex(ValueError, 'isolated API34'):
                    session.run_session(owner, opts)
                self.assertEqual(calls, [])

    def test_cold_start_applies_to_self_contained_stages_not_existing_alarm_or_reboot_stages(self):
        token = 'a' * 32
        def proof(owner,state,args,timeout):
            stage=args[args.index('stage')+1]
            if stage == 'system-cancel':
                self.assertEqual(args[8:10], ['-e', 'runToken'])
                self.assertRegex(args[10], r'^[0-9a-f]{32}$')
                self.assertTrue(args[11].endswith('.ImportCancellationInstrumentation'))
                return self.cancellation_stream(self.cancellation_proof(args[10]))
            if stage in session.RESTORE_STAGES:
                self.assertEqual(args[8:11], ['-e', 'restoreRunToken', token])
                return self.restore_receipt(stage, token)
            if stage in ('contact-photo-choice-save', 'contact-photo-choice-reopen'):
                self.assertEqual(args[8:11], ['-e', 'contactPhotoChoiceRunToken', token])
                return self.photo_choice_receipt(stage, token)
            if stage == 'print-late-finish':
                self.assertEqual(len(args), 9)
                return self.late_print_receipt()
            if stage == 'calendar-pair-repair':
                self.assertEqual(args[8:11], ['-e', 'calendarRepairRunToken', token])
                return self.calendar_repair_receipt(stage, token)
            if stage in ('contact-merge-save', 'contact-merge-reopen'):
                self.assertEqual(args[8:11], ['-e', 'contactMergeRunToken', token])
                return self.contact_merge_receipt(stage, token)
            if stage == 'print-saf-readback':
                self.assertEqual(args[8:11], ['-e', 'printSafRunToken', token])
                return self.print_saf_receipt(token)
            if stage in session.CHECKPOINT_RECEIPT_TOKENS:
                self.assertEqual(args[8:11], ['-e', session.CHECKPOINT_RECEIPT_TOKENS[stage], token])
                return self.contact_picker_receipt(stage, token)
            if stage in session.CALENDAR_METADATA_STAGES:
                self.assertEqual(args[8:11], ['-e', 'calendarMetadataRunToken', token])
                return self.native_receipt(stage, token)
            if stage in ('calendar-detached-files', 'calendar-detached-files-repeat', 'calendar-detached-files-reimport'):
                self.assertEqual(args[8:11], ['-e', 'fileRunToken', token])
                return self.native_receipt(stage, token)
            self.assertEqual(len(args), 9)
            return self.native_receipt(stage)
        with tempfile.TemporaryDirectory() as temporary, \
             patch.object(session,'prepare_test_process') as prepare, patch.object(session,'adb',side_effect=proof):
            (Path(temporary) / 'evidence').mkdir()
            metadata = self.metadata_state()
            restore_owner = session.Owner()
            for stage in session.STAGES:
                state = {'fileRunToken':token, 'run':temporary,
                         'expectedSourceHash':'c'*64 if stage in (*session.CHECKPOINT_RECEIPT_TOKENS,
                             'print-late-finish', 'domains', 'system-records', *self.FILES_STAGES) else 'current'}
                if stage == 'system-cancel':
                    state.update(self.cancellation_state())
                if stage in session.CHECKPOINT_RECEIPT_TOKENS:
                    state[session.CHECKPOINT_RECEIPT_TOKENS[stage]] = token
                if stage in session.RESTORE_STAGES:
                    state.update(restoreRunToken=token, expectedSourceHash='c'*64)
                if stage in session.CALENDAR_METADATA_STAGES:
                    state = metadata
                    state['calendarMetadataRunToken'] = token
                owner = restore_owner if stage in session.RESTORE_STAGES else session.Owner()
                session.run_test(owner,state,stage,12)
        self.assertEqual([call.args[2] for call in prepare.call_args_list],
                         ['basics','restart','layout','time','navigation','calendar-files','calendar-detached-files','calendar-detached-files-repeat','calendar-detached-files-reimport','calendar-watermarks','domains','timezone-interop','system-cancel',
                           'saf-restart','fault-restart','calendar-occurrence-save','calendar-occurrence-reopen',
                           'calendar-same-uid-repair-save','calendar-same-uid-repair-reopen',
                          'calendar-metadata-save','calendar-metadata-reopen',
                          'contact-merge-save','contact-merge-reopen',
                          'contact-trash-save','contact-trash-restore','contact-trash-reopen',
                          'contact-photo-save','contact-photo-reopen','contact-photo-draft-save','contact-photo-draft-reopen',
                          'contact-photo-choice-save','contact-photo-choice-reopen',
                          'permissions','permissions-revoked','print-contacts','print-tasks','print-calendar',
                          'handbook','print-saf-readback','print-anniversaries','print-planner-month','lockscreen-notifications'])

    def test_native_suites_execute_through_owner_stage_contract(self):
        spec = importlib.util.spec_from_file_location('native_checks', session.ROOT / 'tools/native-checks.py')
        native = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(native)
        def proof(owner, state, args, timeout):
            stage = args[args.index('stage')+1]
            if stage == 'system-cancel':
                return self.cancellation_stream(self.cancellation_proof(args[args.index('runToken')+1]))
            if 'restoreRunToken' in args:
                return self.restore_receipt(stage, args[args.index('restoreRunToken')+1])
            if stage in ('saf', 'fault'):
                self.assertEqual(len(args), 9)
            if 'contactPhotoChoiceRunToken' in args:
                return self.photo_choice_receipt(stage, args[args.index('contactPhotoChoiceRunToken')+1])
            if stage == 'print-late-finish':
                return self.late_print_receipt()
            if stage == 'calendar-pair-repair':
                return self.calendar_repair_receipt(stage, args[args.index('calendarRepairRunToken')+1])
            if stage in ('contact-merge-save', 'contact-merge-reopen'):
                return self.contact_merge_receipt(stage, args[args.index('contactMergeRunToken')+1])
            if stage == 'print-saf-readback':
                return self.print_saf_receipt(args[args.index('printSafRunToken')+1])
            if stage in session.CHECKPOINT_RECEIPT_TOKENS:
                name = session.CHECKPOINT_RECEIPT_TOKENS[stage]
                return self.contact_picker_receipt(stage, args[args.index(name)+1])
            if stage in session.CALENDAR_METADATA_STAGES:
                return self.native_receipt(stage, args[args.index('calendarMetadataRunToken')+1])
            token = args[args.index('fileRunToken')+1] if 'fileRunToken' in args else None
            return self.native_receipt(stage, token)
        with tempfile.TemporaryDirectory() as temporary, patch.object(session, 'prepare_test_process'), \
             patch.object(session, 'adb', side_effect=proof):
            (Path(temporary) / 'evidence').mkdir()
            for stages in native.SUITES.values():
                metadata = self.metadata_state()
                restore_owner = session.Owner()
                for stage in stages:
                    owner = restore_owner if stages == native.SUITES['restore-restart'] else session.Owner()
                    state = {'expectedSourceHash':'c'*64 if stage in (*session.CHECKPOINT_RECEIPT_TOKENS,
                                 'print-late-finish', 'domains', 'system-records', *self.FILES_STAGES) else 'current',
                             'fileRunToken':'a'*32, 'run':temporary}
                    if stage == 'system-cancel':
                        state.update(self.cancellation_state())
                    if stage in session.CHECKPOINT_RECEIPT_TOKENS:
                        state[session.CHECKPOINT_RECEIPT_TOKENS[stage]] = 'a'*32
                    if stages == native.SUITES['restore-restart'] and stage in session.RESTORE_STAGES:
                        state.update(restoreRunToken='a'*32, expectedSourceHash='c'*64)
                    if stage in session.CALENDAR_METADATA_STAGES:
                        state = metadata
                        state['calendarMetadataRunToken'] = 'a'*32
                    session.run_test(owner, state, stage, 120)
                    self.assertEqual(owner.state['phase'], 'test-passed')

    def test_lockscreen_writes_only_bound_results_and_omits_raw_instrumentation_output(self):
        stage = 'lockscreen-notifications'
        for outcome in ('passed', 'failed', 'stale', 'timeout'):
            with self.subTest(outcome=outcome), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary) / 'evidence'
                root.mkdir()
                state = {'run': temporary, 'expectedSourceHash': 'current'}
                proof = {'stage': stage, 'sourceHash': 'old' if outcome == 'stale' else 'current',
                         'passed': outcome == 'passed', 'checks': []}
                code = -1 if outcome == 'passed' else 0
                raw = f'private debug output\nINSTRUMENTATION_RESULT: stream={json.dumps(proof)}\nINSTRUMENTATION_CODE: {code}\n'
                timeout = session.Deadline('timed out')
                timeout.output = raw
                stdout = io.StringIO()
                with patch.object(session, 'prepare_test_process'), \
                     patch.object(session, 'adb', return_value=raw,
                                  side_effect=timeout if outcome == 'timeout' else None), \
                     contextlib.redirect_stdout(stdout):
                    if outcome == 'passed':
                        session.run_test(session.Owner(), state, stage, 120)
                    else:
                        error = session.Deadline if outcome == 'timeout' else RuntimeError
                        with self.assertRaises(error):
                            session.run_test(session.Owner(), state, stage, 120)
                self.assertNotIn('private debug output', stdout.getvalue())
                receipt = root / 'lockscreen/lockscreen-notifications.json'
                if outcome in ('passed', 'failed'):
                    self.assertEqual(json.loads(receipt.read_text()), proof)
                else:
                    self.assertFalse(receipt.exists())

    @staticmethod
    def home_input(window='a123 com.google.android.apps.nexuslauncher/com.google.android.apps.nexuslauncher.NexusLauncherActivity'):
        return ("Input Dispatcher State:\n"
                "  DispatchEnabled: true\n"
                "  DispatchFrozen: false\n"
                "  FocusedDisplayId: 0\n"
                "  FocusedApplications:\n"
                "    displayId=0, name='ActivityRecord{synthetic launcher}'\n"
                "  FocusedWindows:\n"
                "    displayId=0, name='"+window+"'\n"
                "  FocusRequests:\n"
                "    displayId=0, name='"+window+"' result='OK'\n"
                "  TouchStates: <none>\n")

    @contextlib.contextmanager
    def files_suite_session(self, result_for_stage, *, device_response=None, api=34, stages=None,
                            token_name='fileRunToken', source_hash=None):
        """Use the real suite loop and receipt parser; replace SDK processes only."""
        spec = importlib.util.spec_from_file_location('native_checks', session.ROOT / 'tools/native-checks.py')
        native = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(native)
        with tempfile.TemporaryDirectory() as temporary, contextlib.ExitStack() as stack:
            run = Path(temporary)
            (run / 'evidence').mkdir()
            state = run / 'state.json'
            state.write_text(json.dumps(dict(run=str(run), avd='synthetic-only', serial='emulator-5580',
                                            adbPort=5039, requestedApi=api, image='google_apis')))
            opts = session.parser().parse_args(['run', '--state', str(state), '--runtime', '600', '--api', str(api)])
            opts.test = native.SUITES['files'] if stages is None else stages
            if source_hash is None:
                source_hash = 'c'*64 if any(stage in self.FILES_STAGES for stage in opts.test) else 'current'
            owner = session.Owner(runtime=600, state={'expectedSourceHash':source_hash})
            if any(stage in session.CALENDAR_METADATA_STAGES for stage in opts.test):
                owner.state.update(self.metadata_state())
            calls = []

            def adb(_owner, _state, args, timeout=30):
                if device_response is not None:
                    result = device_response(args, timeout)
                    if isinstance(result, Exception):
                        raise result
                    if result is not None:
                        return result
                if args[:3] == ['shell', 'am', 'instrument']:
                    stage = args[args.index('stage')+1]
                    token = None
                    active_token_name = 'calendarMetadataRunToken' if stage in session.CALENDAR_METADATA_STAGES else token_name
                    if active_token_name in args:
                        index = args.index(active_token_name)
                        self.assertEqual(args[index-1], '-e')
                        self.assertEqual(args.count(active_token_name), 1)
                        token = args[index+1]
                    calls.append((stage, timeout, token))
                    result = result_for_stage(stage, token)
                    if isinstance(result, Exception):
                        raise result
                    return result
                return {('shell','getprop','sys.boot_completed'):'1',
                        ('shell','getprop','ro.build.version.sdk'):str(api),
                        ('shell','getprop','ro.product.cpu.abi'):'x86_64',
                        ('shell','am','wait-for-broadcast-idle','--flush-broadcast-loopers'):
                            'Waiting for 2 loopers to drain...\nLoopers drained!\nAll broadcast queues are idle!\n',
                        ('shell','cmd','package','resolve-activity','--components','--user','current',
                         '-a','android.intent.action.MAIN','-c','android.intent.category.HOME'):
                            'com.google.android.apps.nexuslauncher/.NexusLauncherActivity\n',
                        ('shell','dumpsys','input'):self.home_input()}.get(tuple(args), '')

            for name in ('idle', 'require_available_port'):
                stack.enter_context(patch.object(session, name))
            stack.enter_context(patch.object(session, 'kvm_access_facts', return_value={}))
            stack.enter_context(patch.object(session, 'owns_adb_socket', return_value=True))
            stack.enter_context(patch.object(session, 'identity', return_value={'pid':7654321, 'start':'synthetic'}))
            stack.enter_context(patch.object(session, 'adb', side_effect=adb))
            stack.enter_context(patch.object(owner, 'spawn', side_effect=[
                unittest.mock.Mock(pid=7654321, poll=unittest.mock.Mock(return_value=None)),
                unittest.mock.Mock(pid=7654322, poll=unittest.mock.Mock(return_value=None))]))
            stack.enter_context(patch.object(session.subprocess, 'Popen', side_effect=AssertionError('No SDK process in host test')))
            cold = stack.enter_context(patch.object(session, 'prepare_test_process'))
            yield owner, opts, calls, cold

    def test_api34_file_boot_barriers_surround_unlock_and_install_with_one_budget(self):
        actions, budgets = [], []
        broadcast = ('shell', 'am', 'wait-for-broadcast-idle', '--flush-broadcast-loopers')
        focus = ('shell', 'dumpsys', 'input')
        unlock = ('shell', 'input', 'keyevent', '82')
        def device(args, timeout):
            actions.append(tuple(args))
            if tuple(args) == broadcast:
                budgets.append((self.clock.now, timeout))
        def install(owner, state):
            actions.append(('installed',))
            self.clock.sleep(30)
        with self.files_suite_session(self.native_receipt, device_response=device) as (owner, opts, calls, cold):
            self.assertEqual(session.run_session(owner, opts, after_boot=install), 0)
            barriers = [i for i, action in enumerate(actions) if action == broadcast]
            probes = [i for i, action in enumerate(actions) if action == focus]
            key, installed = actions.index(unlock), actions.index(('installed',))
            native = next(i for i, action in enumerate(actions) if action[:3] == ('shell', 'am', 'instrument'))
            self.assertEqual(len(barriers), 2)
            self.assertEqual(len(probes), 4)
            self.assertLess(barriers[0], probes[0])
            self.assertLess(probes[1], key)
            self.assertLess(key, installed)
            self.assertLess(installed, barriers[1])
            self.assertLess(barriers[1], probes[2])
            self.assertLess(probes[3], native)
            self.assertEqual([round(start+timeout, 3) for start, timeout in budgets], [180, 180])
            self.assertLess(budgets[1][1], budgets[0][1] - 30)
            self.assertEqual(owner.deadline, 600)
            self.assertEqual([event['checkpoint'] for event in owner.state['events']
                              if event['phase'] == 'file-boot-ready'], ['before-unlock', 'before-native-tests'])
            self.assertEqual(len(list((opts.state.parent/'evidence').glob('boot-*.txt'))), 6)
            self.assertTrue(all(call[1] == 120 for call in calls))

    def test_api34_domains_checks_home_before_unlock_and_after_install_on_one_budget(self):
        actions = []
        deadline = self.clock.now + 4

        def device(args, timeout):
            if 'wait-for-broadcast-idle' in args:
                actions.append('idle')
                self.assertEqual(self.clock.now + timeout, deadline)
            elif 'resolve-activity' in args:
                actions.append('resolve')
            elif args == ['shell', 'dumpsys', 'input']:
                actions.append('focus')
            elif args == ['shell', 'input', 'keyevent', '82']:
                actions.append('unlock')
                self.assertEqual(self.clock.now + timeout, deadline)
            elif args[:3] == ['shell', 'am', 'instrument']:
                actions.append('instrument')

        def install(owner, state):
            self.clock.sleep(2)
            actions.append('installed')

        with self.files_suite_session(self.native_receipt, api=34, stages=['domains'], source_hash='c'*64,
                                      device_response=device) as (owner, opts, calls, cold):
            opts.boot_timeout = 4
            self.assertEqual(session.run_session(owner, opts, after_boot=install), 0)
            ready = ['idle', 'resolve', 'focus', 'focus']
            self.assertEqual(actions, ready + ['unlock', 'installed'] + ready + ['instrument'])
            self.assertEqual(calls, [('domains', 120, None)])
            self.assertEqual(owner.deadline, 600)

    def test_api34_domains_unready_home_stops_at_original_deadline(self):
        missing = self.home_input().replace('  FocusedWindows:', '  FocusedWindows: <none>')
        for after_install in (False, True):
            actions, probes = [], []
            start = self.clock.now

            def device(args, timeout):
                if args[:3] == ['shell', 'input', 'keyevent']:
                    actions.append(tuple(args))
                if args == ['shell', 'dumpsys', 'input'] and ('installed' in actions) == after_install:
                    probes.append(self.clock.now + timeout)
                    return missing

            def install(owner, state):
                self.clock.sleep(2)
                actions.append('installed')

            with self.subTest(after_install=after_install), self.files_suite_session(
                    self.native_receipt, api=34, stages=['domains'], source_hash='c'*64,
                    device_response=device) as (owner, opts, calls, cold):
                opts.boot_timeout = 4
                with self.assertRaises(session.Deadline):
                    session.run_session(owner, opts, after_boot=install)
                self.assertTrue(probes)
                self.assertLessEqual(max(probes), start + opts.boot_timeout)
                self.assertEqual(self.clock.now, start + opts.boot_timeout)
                self.assertEqual(actions, [('shell', 'input', 'keyevent', '82'), 'installed'] if after_install else [])
                cold.assert_not_called()
                self.assertEqual(calls, [])
                self.assertFalse(any(event['phase'] == 'test' for event in owner.state['events']))

    def test_other_apis_and_suites_do_not_use_android14_file_boot_commands(self):
        for api, stages in ((26, ['calendar-files', 'calendar-detached-files', 'calendar-detached-files-repeat', 'calendar-detached-files-reimport']),
                            (35, ['calendar-files']), (34, ['basics']), (26, ['domains']), (35, ['domains'])):
            actions = []
            with self.subTest(api=api, stages=stages), self.files_suite_session(
                    self.native_receipt, api=api, stages=stages,
                    source_hash='c'*64 if stages == ['domains'] else None,
                    device_response=lambda args, timeout: actions.append(tuple(args))) as (owner, opts, calls, cold):
                self.assertEqual(session.run_session(owner, opts), 0)
                self.assertFalse(any('wait-for-broadcast-idle' in action or 'resolve-activity' in action
                                     or action == ('shell', 'dumpsys', 'input') for action in actions))
                self.assertFalse(any(event['phase'].startswith('file-boot-') for event in owner.state['events']))

    def test_file_boot_rejects_missing_broadcast_marker_and_command_failure(self):
        for response in ('', 'All broadcast queues are idle! trailing', 'prefix All broadcast queues are idle!',
                         'All broadcast queues are idle!\nError: late failure\n',
                         'Error: Unknown option: --flush-broadcast-loopers\n', 'Remote exception: synthetic\n',
                         subprocess.CalledProcessError(1, ['synthetic'], output='All broadcast queues are idle!\n'),
                         session.Deadline('broadcast wait timed out')):
            actions = []
            def device(args, timeout):
                actions.append(tuple(args))
                return response if 'wait-for-broadcast-idle' in args else None
            with self.subTest(response=response), self.files_suite_session(
                    self.native_receipt, device_response=device) as (owner, opts, calls, cold):
                expected = type(response) if isinstance(response, Exception) else RuntimeError
                with self.assertRaises(expected) as raised:
                    session.run_session(owner, opts)
                if isinstance(response, Exception):
                    self.assertIs(raised.exception, response)
                self.assertNotIn(('shell', 'input', 'keyevent', '82'), actions)
                self.assertFalse(any('resolve-activity' in action for action in actions))
                self.assertEqual(calls, [])
                cold.assert_not_called()
                self.assertFalse(owner.state.get('booted'))

    def test_file_boot_requires_exactly_one_resolved_home_component(self):
        for response in ('', 'No activity found\n', 'com.google.android.apps.nexuslauncher\n',
                         'priority=0\ncom.google.android.apps.nexuslauncher/.NexusLauncherActivity\n',
                         'com.example/.Home\ncom.example/.Other\n'):
            actions = []
            def device(args, timeout):
                actions.append(tuple(args))
                return response if 'resolve-activity' in args else None
            with self.subTest(response=response), self.files_suite_session(
                    self.native_receipt, device_response=device) as (owner, opts, calls, cold):
                with self.assertRaisesRegex(RuntimeError, 'exactly one native HOME'):
                    session.run_session(owner, opts)
                self.assertNotIn(('shell', 'dumpsys', 'input'), actions)
                self.assertNotIn(('shell', 'input', 'keyevent', '82'), actions)
                self.assertEqual(calls, [])

    def test_home_window_requires_current_dispatchable_exact_focus(self):
        home = 'com.google.android.apps.nexuslauncher/com.google.android.apps.nexuslauncher.NexusLauncherActivity'
        valid = self.home_input()
        self.assertIsNotNone(session.ready_home_window(valid, home))
        short = self.home_input('a123 com.google.android.apps.nexuslauncher/.NexusLauncherActivity')
        self.assertIsNotNone(session.ready_home_window(short, home))
        self.assertEqual(session.android_component('com.google.android.apps.nexuslauncher/.NexusLauncherActivity'), home)
        bad = [
            valid.replace('DispatchEnabled: true', 'DispatchEnabled: false'),
            valid.replace('DispatchFrozen: false', 'DispatchFrozen: true'),
            valid.replace('FocusedDisplayId: 0', 'FocusedDisplayId: 1'),
            valid.replace('  DispatchEnabled: true', '  DispatchEnabled: true\n  DispatchEnabled: true'),
            valid.replace("result='OK'", "result='NO_WINDOW'"),
            valid.replace('  FocusedWindows:', '  FocusedWindows: <none>'),
            valid.replace('  FocusRequests:', '  FocusRequests: <none>'),
            valid.replace('  FocusedWindows:', '  WindowHistory:'),
            valid.replace('    displayId=0, name=', '     displayId=0, name='),
            valid.replace('displayId=0, name=', 'displayId=1, name='),
            valid.replace("' result='OK'", "-different' result='OK'"),
            self.home_input('a123 Application Not Responding: com.google.android.apps.nexuslauncher'),
            self.home_input('a123 com.google.android.apps.nexuslauncher'),
            self.home_input('a123 com.example/com.example.Home'),
        ]
        for header in ('FocusedWindows', 'FocusRequests'):
            lines = valid.splitlines()
            index = lines.index('  '+header+':') + 1
            lines.insert(index, lines[index])
            bad.append('\n'.join(lines))
        for output in bad:
            with self.subTest(output=output):
                self.assertIsNone(session.ready_home_window(output, home))

    def test_file_boot_focus_needs_two_consecutive_identical_home_windows(self):
        first = self.home_input()
        second = first.replace('a123 ', 'b456 ')
        missing = first.replace('  FocusedWindows:', '  FocusedWindows: <none>')
        for sequence in ([first, second, second], [first, missing, first, first]):
            responses = list(sequence)
            probes_before_unlock = []
            unlocked = False
            def device(args, timeout):
                nonlocal unlocked
                if args == ['shell', 'input', 'keyevent', '82']:
                    unlocked = True
                if args == ['shell', 'dumpsys', 'input'] and not unlocked:
                    response = responses.pop(0)
                    probes_before_unlock.append(response)
                    return response
            with self.subTest(sequence=sequence), self.files_suite_session(
                    self.native_receipt, device_response=device) as (owner, opts, calls, cold):
                self.assertEqual(session.run_session(owner, opts), 0)
                self.assertEqual(probes_before_unlock, sequence)
                self.assertEqual(responses, [])

    def test_file_boot_focus_wait_obeys_original_boot_and_owner_deadlines(self):
        for boot_seconds, owner_seconds in ((2, 600), (180, 0.5)):
            start = self.clock.now
            actions, probes = [], []
            def device(args, timeout):
                actions.append(tuple(args))
                if args == ['shell', 'dumpsys', 'input']:
                    probes.append((self.clock.now, timeout))
                    return self.home_input().replace('  FocusedWindows:', '  FocusedWindows: <none>')
            with self.subTest(boot_seconds=boot_seconds, owner_seconds=owner_seconds), self.files_suite_session(
                    self.native_receipt, device_response=device) as (owner, opts, calls, cold):
                opts.boot_timeout = boot_seconds
                owner.deadline = start + owner_seconds
                with self.assertRaises(session.Deadline):
                    session.run_session(owner, opts)
                deadline = start + min(boot_seconds, owner_seconds)
                self.assertEqual(self.clock.now, deadline)
                self.assertTrue(probes)
                self.assertTrue(all(0 < timeout <= 5 and moment+timeout <= deadline for moment, timeout in probes))
                self.assertNotIn(('shell', 'input', 'keyevent', '82'), actions)
                self.assertEqual(calls, [])
                self.assertFalse(owner.state.get('booted'))

    def test_apk_installation_time_cannot_restart_the_boot_deadline(self):
        barriers = []
        def device(args, timeout):
            if 'wait-for-broadcast-idle' in args:
                barriers.append(timeout)
        with self.files_suite_session(self.native_receipt, device_response=device) as (owner, opts, calls, cold):
            def install(owned, state):
                self.clock.sleep(opts.boot_timeout)
            with self.assertRaises(session.Deadline):
                session.run_session(owner, opts, after_boot=install)
            self.assertEqual(len(barriers), 1)
            self.assertEqual(calls, [])
            cold.assert_not_called()
            self.assertEqual([event['checkpoint'] for event in owner.state['events']
                              if event['phase'] == 'file-boot-ready'], ['before-unlock'])

    def test_post_install_broadcast_failure_prevents_native_tests(self):
        barriers = []
        def device(args, timeout):
            if 'wait-for-broadcast-idle' in args:
                barriers.append(timeout)
                if len(barriers) == 2:
                    return 'Error: synthetic package broadcast failure\n'
        with self.files_suite_session(self.native_receipt, device_response=device) as (owner, opts, calls, cold):
            with self.assertRaisesRegex(RuntimeError, 'final success marker'):
                session.run_session(owner, opts)
            self.assertEqual(len(barriers), 2)
            self.assertEqual(calls, [])
            cold.assert_not_called()
            self.assertFalse(any(event['phase'] == 'test' for event in owner.state['events']))

    @staticmethod
    def metadata_state():
        candidate = dict(sourceHash='c'*64, applicationId=session.BETA_PACKAGE,
                         appSha256='a'*64, testApkSha256='b'*64)
        return dict(expectedSourceHash=candidate['sourceHash'], expectedCalendarMetadataBinding=candidate)

    @staticmethod
    def domains_checks():
        equal = dict(modelEqual=True, rgbaEqual=True, pngEqual=True, bitmapEqual=True)
        replay = dict(width=1600, height=960, pointCount=25, channelsPerComparison=6144000,
                      redo=equal.copy(), freshRedo=equal.copy())
        gesture = dict(schema=1, source='native-touchscreen', requestedDurationMs=420,
                       durationMs=487, shellOutputBlank=True,
                       cssTarget=dict(x1=400, x2=840, y=360), nativeTarget=dict(x1=800, x2=1680, y=768),
                       beforeInjection=dict(owned=True, nativeReady=True),
                       afterInjection=dict(owned=True, nativeReady=True))
        drawing = dict(strokeCount=1, pointCount=25, distinctPoints=24,
                       intendedExtent=0.55, strokeExtent=0.548, pixelChange=True, undoRedo=True,
                       pointer=dict(down=1, move=23, pressedMove=23, up=1, untrusted=0),
                       gesture=gesture, replay458=replay)
        return [
            dict(name='optional tabs and metric units configured through actual settings',
                 detail=dict(settingsThroughUi=True)),
            dict(name='actual health tables validate and persist vital glucose medication entries',
                 detail=dict(vitalRows=1, glucoseRows=1, medicationRows=1, invalidValueRejected=True,
                             discardPreserved=True, editPreserved=True)),
            dict(name='actual custom designer and appointment task text editors persist',
                 detail=dict(moduleTypes=['appointments', 'tasks', 'notes'], uiDesigner=True)),
            dict(name='native canvas stroke pixels and vectors survive actual Undo Redo controls',
                 detail=drawing),
            dict(name='complete native book and feature graph preserve all fields through save and reopen',
                 detail=dict(bookSHA256='b'*64, featureSHA256='f'*64)),
        ]

    @staticmethod
    def domains_receipt(**changes):
        checks = LifecycleTest.domains_checks()
        messages = [
            'NATIVE_STAGE_PROCESS stage=domains pid=14581 timestampMs=1798502400000',
            'DOMAIN_TIMING {"phase":"launch.begin","elapsedMs":0,"evaluations":0,"evaluationMs":0}',
            'STARTUP_TIMING {"acceptedBeforeDeadline":true,"observationError":null,"polls":22}',
            *('PASS '+check['name'] for check in checks),
            'DOMAIN_TIMING {"phase":"capture.end","elapsedMs":9721,"evaluations":63,"evaluationMs":651}',
        ]
        progress = ''.join(f'INSTRUMENTATION_STATUS: stream={line}\n\nINSTRUMENTATION_STATUS_CODE: 1\n'
                           for line in messages)
        proof = dict(stage='domains', passed=True, sourceHash='c'*64, error=None, checks=checks,
                     applicationId='io.gitlab.maik3531.magnolieorganizer.tablet.beta',
                     case='synthetic-private-domains', injector='async', sdk=35, startup=None)
        proof.update(changes)
        return progress+'INSTRUMENTATION_RESULT: stream='+json.dumps(proof, indent=2)+'\n\nINSTRUMENTATION_CODE: -1\n'

    def test_domains_accepts_only_one_exact_gl_block_between_capture_statuses(self):
        # #458: replace the fixture's final capture.end status, retaining its independent proof.
        status = 'INSTRUMENTATION_STATUS: stream='
        marker = 'INSTRUMENTATION_RESULT: stream='
        begin = (status+'DOMAIN_TIMING {"phase":"capture.begin","elapsedMs":54205,'
                 '"evaluations":27,"evaluationMs":34734}\n')
        end = (status+'DOMAIN_TIMING {"phase":"capture.end","elapsedMs":55144,'
               '"evaluations":29,"evaluationMs":34769}\n')
        code = '\nINSTRUMENTATION_STATUS_CODE: 1\n'
        position = 's_glBindAttribLocation: bind attrib 0 name position\n'
        color = 's_glBindAttribLocation: bind attrib 1 name color\n'
        local = 's_glBindAttribLocation: bind attrib 2 name localCoord\n'
        gl = position+color+local
        capture = begin+code+gl+end+code

        def receipt(block=capture, **changes):
            progress, result = self.domains_receipt(**changes).split(marker)
            return progress[:progress.rindex(status)]+block+marker+result

        source = 'c'*64
        replay = dict(points=25, width=1600, height=960, channelsPerComparison=6144000,
                      bookSHA256='b'*64, featureSHA256='f'*64)
        for newline in ('\n', '\r\n'):
            for label, output in (
                    ('original', self.domains_receipt()),
                    ('capture without GL', receipt(begin+code+end+code)),
                    ('capture with GL', receipt())):
                with self.subTest(case=label, newline=newline):
                    self.assertEqual(session.verify_domains(output.replace('\n', newline), source), replay)

        rejected_blocks = {
            'missing position': begin+code+color+local+end+code,
            'missing color': begin+code+position+local+end+code,
            'missing localCoord': begin+code+position+color+end+code,
            'wrong order': begin+code+color+position+local+end+code,
            'repeated line': begin+code+position+color+color+local+end+code,
            'repeated GL': begin+code+gl+gl+end+code,
            'two complete captures with GL': capture+capture,
            'changed attribute': capture.replace('localCoord', 'localCoords'),
            'prefix': begin+code+'other '+gl+end+code,
            'suffix': begin+code+gl.rstrip('\n')+' other\n'+end+code,
            'leading space': begin+code+' '+gl+end+code,
            'trailing space': capture.replace('color\n', 'color \n'),
            'foreign line': begin+code+position+'unexpected\n'+color+local+end+code,
            'extra blank before GL': begin+code+'\n'+gl+end+code,
            'extra blank after GL': begin+code+gl+'\n'+end+code,
            'before capture': gl+begin+code+end+code,
            'after capture': begin+code+end+code+gl,
            'inside begin status': begin+gl+code+end+code,
            'inside end status': begin+code+end+gl+code,
            'missing begin': gl+end+code,
            'missing end': begin+code+gl,
            'wrong begin phase': capture.replace('capture.begin', 'launch.begin'),
            'wrong end phase': capture.replace('capture.end', 'launch.end'),
            'missing phase': capture.replace('"phase":"capture.end",', ''),
            'reversed phases': end+code+gl+begin+code,
            'missing begin blank': begin+code[1:]+gl+end+code,
            'missing end blank': begin+code+gl+end+code[1:],
            'missing begin code': begin+'\n'+gl+end+code,
            'missing end code': begin+code+gl+end+'\n',
            'wrong begin code': begin+code.replace('1', '0')+gl+end+code,
            'wrong end code': begin+code+gl+end+code.replace('1', '0'),
            'changed code spacing': begin+code.replace(': 1', ':  1')+gl+end+code,
            'extra begin code': begin+code+code+gl+end+code,
            'wrong timing tag': capture.replace('DOMAIN_TIMING', 'OTHER_TIMING', 1),
            'invalid timing JSON': capture.replace('54205', 'invalid'),
            'duplicate phase': capture.replace('{"phase"', '{"phase":"launch.begin","phase"', 1),
            'begin error': capture.replace('54205', '54205,"error":"failed"'),
            'end error': capture.replace('55144', '55144,"error":"failed"'),
        }
        rejected = {label: receipt(block) for label, block in rejected_blocks.items()}
        rejected.update({
            'inside result': receipt().replace(marker, marker+gl),
            'after exit': receipt()+gl,
            'unsuccessful exit': receipt().replace('INSTRUMENTATION_CODE: -1', 'INSTRUMENTATION_CODE: 0'),
            'wrong source': receipt(sourceHash='a'*64),
            'missing save and reopen': receipt(checks=self.domains_checks()[:-1]),
        })
        for phase in ('redo', 'freshRedo'):
            checks = self.domains_checks()
            checks[3]['detail']['replay458'][phase]['rgbaEqual'] = False
            rejected[phase+' RGBA'] = receipt(checks=checks)
        checks = self.domains_checks()
        checks[4]['detail']['bookSHA256'] = 'b'*63
        rejected['invalid saved book digest'] = receipt(checks=checks)
        for label, output in rejected.items():
            for newline in ('\n', '\r\n'):
                with self.subTest(fault=label, newline=newline), self.assertRaises(ValueError):
                    session.verify_domains(output.replace('\n', newline), source)

    def test_domains_records_only_verified_replay_in_owner_and_pass_event(self):
        source = 'd'*64
        owner = session.Owner(state=dict(expectedSourceHash=source))
        initial = owner.state.copy()
        output = self.domains_receipt(sourceHash=source)
        replay = dict(points=25, width=1600, height=960, channelsPerComparison=6144000,
                      bookSHA256='b'*64, featureSHA256='f'*64)
        with patch.object(session, 'prepare_test_process') as prepare, \
             patch.object(session, 'adb', return_value=output) as adb, \
             contextlib.redirect_stdout(io.StringIO()) as stdout, contextlib.redirect_stderr(io.StringIO()) as stderr:
            session.run_test(owner, owner.state, 'domains', 37)
        prepare.assert_called_once_with(owner, owner.state, 'domains')
        adb.assert_called_once_with(owner, owner.state, [
            'shell', 'am', 'instrument', '-w', '-r', '-e', 'stage', 'domains',
            'io.gitlab.maik3531.magnolieorganizer.tablet.beta.test/'
            'io.gitlab.maik3531.magnolietabletbeta.NativeTabletInstrumentation'], 37)
        started, passed = owner.state['events']
        self.assertEqual(started, dict(phase='test', test='domains', testTimeoutSeconds=37,
                                       utc=started['utc'], elapsed=started['elapsed']))
        self.assertEqual(passed, dict(phase='test-passed', test='domains', sourceHash=source,
                                      drawingReplay=replay, utc=passed['utc'], elapsed=passed['elapsed']))
        self.assertEqual(owner.state, dict(initial, phase='test-passed', test='domains', testTimeoutSeconds=37,
                                           sourceHash=source, drawingReplay=replay, events=[started, passed],
                                           updatedUtc=passed['utc'], elapsedSeconds=passed['elapsed']))
        console = stdout.getvalue()+stderr.getvalue()
        for marker in ('INSTRUMENTATION_', 'synthetic-private-domains', 'native-touchscreen', '"checks"', '"replay458"'):
            self.assertNotIn(marker, console)

    def test_domains_requires_independent_source_before_any_action(self):
        states = [{}] + [dict(expectedSourceHash=value) for value in
                         (None, '', 'c'*63, 'c'*65, 'C'*64, 'g'*64, 'c'*64+'\n', 123, [], {})]
        for state in states:
            with self.subTest(state=state), patch.object(session, 'prepare_test_process') as prepare, \
                 patch.object(session, 'adb') as adb:
                owner = session.Owner()
                with self.assertRaisesRegex(ValueError, 'expectedSourceHash'):
                    session.run_test(owner, state, 'domains', 120)
                prepare.assert_not_called()
                adb.assert_not_called()
                self.assertEqual(owner.state['events'], [])

    def test_domains_rejects_contradictory_evidence_without_pass_event(self):
        valid = self.domains_receipt()
        marker = 'INSTRUMENTATION_RESULT: stream='
        rejected = {
            'stale projection': self.domains_receipt(sourceHash='a'*64),
            'wrong package': self.domains_receipt(applicationId='unrelated.app'),
            'wrong stage': self.domains_receipt(stage='basics'),
            'failed': self.domains_receipt(passed=False),
            'error despite pass': self.domains_receipt(error='synthetic failure'),
            'duplicate key': valid.replace(marker+'{', marker+'{"passed":false,', 1),
            'second stream': valid.replace(marker, marker+'{"passed":false}\n'+marker, 1),
            'conflicting codes': valid+'INSTRUMENTATION_CODE: 0\n',
            'abort despite pass': 'INSTRUMENTATION_ABORTED: synthetic\n'+valid,
            'startup failure': valid.replace('"acceptedBeforeDeadline":true', '"acceptedBeforeDeadline":false'),
            'wrong check order': self.domains_receipt(checks=self.domains_checks()[::-1]),
            'no save and reopen': self.domains_receipt(checks=self.domains_checks()[:-1]),
        }
        # Keep all five PASS lines and the final -1 while changing just one detail.
        for label, path, value in (
                ('untrusted', (3, 'pointer', 'untrusted'), 1),
                ('lost ownership', (3, 'gesture', 'afterInjection', 'owned'), False),
                ('missing undo redo', (3, 'undoRedo'), False),
                ('one channel short', (3, 'replay458', 'channelsPerComparison'), 6143999),
                ('point mismatch', (3, 'replay458', 'pointCount'), 24),
                ('redo model', (3, 'replay458', 'redo', 'modelEqual'), False),
                ('fresh model', (3, 'replay458', 'freshRedo', 'modelEqual'), False),
                ('redo bitmap', (3, 'replay458', 'redo', 'bitmapEqual'), False),
                ('fresh PNG', (3, 'replay458', 'freshRedo', 'pngEqual'), False),
                ('redo RGBA', (3, 'replay458', 'redo', 'rgbaEqual'), False),
                ('fresh RGBA', (3, 'replay458', 'freshRedo', 'rgbaEqual'), False),
                ('book digest', (4, 'bookSHA256'), 'b'*63),
                ('feature digest', (4, 'featureSHA256'), 'z'*64)):
            checks = self.domains_checks()
            detail = checks[path[0]]['detail']
            for key in path[1:-1]:
                detail = detail[key]
            detail[path[-1]] = value
            rejected[label] = self.domains_receipt(checks=checks)
        for label, output in rejected.items():
            owner = session.Owner(state=dict(expectedSourceHash='c'*64))
            with self.subTest(label=label), patch.object(session, 'prepare_test_process') as prepare, \
                 patch.object(session, 'adb', return_value=output) as adb, contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(RuntimeError):
                    session.run_test(owner, owner.state, 'domains', 120)
                prepare.assert_called_once_with(owner, owner.state, 'domains')
                adb.assert_called_once()
                self.assertEqual([event['phase'] for event in owner.state['events']], ['test'])
                self.assertNotIn('drawingReplay', owner.state)

    FILES_STAGES = ('calendar-files', 'calendar-detached-files', 'calendar-detached-files-repeat',
                    'calendar-detached-files-reimport')

    @classmethod
    def files_checks(cls, stage):
        # NativeTabletInstrumentation.calendarFiles / calendarDetachedFiles, in pass() order.
        phase = cls.FILES_STAGES.index(stage)
        if phase == 0:
            return [
                dict(name='calendar SAF cancellation leaves the entire canonical and saved book unchanged',
                     detail=True),
                dict(name='real ICS ACTION_OPEN_DOCUMENT merges three collections and source SHA in one native saved book',
                     detail=dict(collections=3, addedRecords=3, retainedAlarm=True)),
                dict(name='invalid later ICS component is rejected atomically through the real file picker',
                     detail=True),
                dict(name='real ICS ACTION_CREATE_DOCUMENT bytes parse after native completion without a password',
                     detail=dict(exportedBytes=1501, rawRecurrence=True, rawAlarm=True, elapsedMs=8241)),
            ]
        imports = (
            'six detached anniversary variants and an independent annual control reach the native saved book',
            'actual first native export is reimported into an empty calendar book',
            'actual second native export is reimported into an empty calendar book',
        )
        filename = 'native-947-0123abcd.ics' if phase == 1 else f'947-0123abcd-round-{phase-1}.ics'
        digests = ('1'*64, '2'*64, '3'*64)
        imported = dict(name=imports[phase-1], detail=dict(variants=6, appointments=18,
                        anniversaries=1 if phase == 1 else 0, file=filename, sourceSHA256=digests[phase-1]))
        if phase < 3:
            result = dict(name=f'detached calendar native export {phase} preserves the complete wire and saved book',
                          detail=dict(appointments=18, wireBytes=8901, sourceSHA256=digests[phase]))
        else:
            result = dict(name='detached instance identities and exceptions survive native book reopening',
                          detail=True)
        cleanup = dict(name='original synthetic records restored with fresh sync authority and detached SAF documents removed',
                       detail=dict(elapsedMs=35000))
        return [imported, result, cleanup]

    @staticmethod
    def synthetic_system_records():
        # Offline fixture only. No device output, provider access or real identifiers.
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
        denied = ['initial-permissions', 'denied-discovery', 'denied-contacts', 'denied-events']
        granted = ['fixture-contact-readback', 'authorized-discovery', 'contact-before', 'fixture-contact-readback',
                   'contact-recreated', 'fixture-contact-readback', 'contact-source-replaced', 'calendar-east-window',
                   'calendar-west-window', 'single-moved', 'series-before', 'fixture-series-readback',
                   'series-exception', 'cancelled-contacts', 'cancelled-events']
        permissions = [dict(operation=op, readContacts=op in granted, readCalendar=op in granted,
                            fixtureScopeActive=False, dropShellPermissionIdentityCompleted=True,
                            writeContacts=False, writeCalendar=False) for op in denied + granted]
        token = '00000000-0000-4000-8000-000000000001'
        common = dict(calendar_id='8', eventStatus='1', eventTimezone='UTC', allDay='0', rdate=None)
        master = dict(common, _id='20', _sync_id='fixture-series-' + token, rrule='FREQ=DAILY;COUNT=2',
                      dtstart='1901264400000', dtend=None, duration='PT1H', original_id=None,
                      original_sync_id=None, originalInstanceTime=None, originalAllDay=None)
        moved = dict(common, _id='21', _sync_id='fixture-exception-' + token, rrule=None, duration=None,
                     dtstart='1901275200000', dtend='1901278800000', original_id='20',
                     original_sync_id=master['_sync_id'], originalInstanceTime=master['dtstart'], originalAllDay='0')
        first = dict(recordId='android-event:' + 'a'*64, identityKind='recurring-instance', date='2030-04-01',
                     time='09:00', endDate='', endTime='10:00')
        second = dict(first, recordId='android-event:' + 'b'*64, date='2030-04-02')
        series = dict(linkage='synthetic-sync-adapter', beforeCount=2, afterCount=2, before=[first, second],
                      after=[dict(first, time='12:00', endTime='13:00'), second.copy()], providerEvents=[master, moved])
        cleanup = dict(requestedRawRows=2, requestedCalendars=2, remainingOwnedRawRows=0,
                       remainingOwnedCalendars=0, shellIdentityDropped=True, writePermissionsDenied=True)
        detail = dict(stage='system-records', passed=True, sdk=34, checks=names, syntheticFixtures=True,
                      productProviderWrites=False, contactsSourceIsolationTested=False, calendarSourceIsolationTested=True,
                      recurrenceFixtureUsesSyncMetadata=True, unsyncedLocalRecurrenceExceptionsTested=False,
                      permissionDialogsTested=False, livePermissionRevocationTested=False, saveAckTested=False,
                      inFlightCancellationTested=False, productPermissionChecks=permissions, cleanup=cleanup,
                      recurringException=series)
        return dict(stage='system-records', passed=True, sdk=34, sourceHash='c'*64, injector='async',
                    error=None, startup=None, applicationId='io.gitlab.maik3531.magnolieorganizer.tablet.beta',
                    model='Synthetic', brand='Synthetic', applicationLabel='Fixture',
                    checks=[dict(name=n, detail=True) for n in names] +
                           [dict(name='native Android system-provider smoke', detail=detail)])

    @staticmethod
    def cancellation_state():
        return dict(expectedSourceHash='c'*64, requestedApi=34, runtimeApi=34,
                    image='google_apis', runtimeAbi='x86_64')

    @staticmethod
    def cancellation_proof(token):
        return dict(stage='system-cancel', applicationId='io.gitlab.maik3531.magnolieorganizer.tablet.beta',
                    sdk=34, passed=True, sourceHash='c'*64, runToken=token, providerWrites=0, webView=True,
                    provider='synthetic-in-process', inFlightCancellationTested=True, resolverRestored=True,
                    systemProviderCancellationTested=False, importSaveAckTested=False,
                    cases=[dict(kind=k, bodyQueries=2, signalMatched=True, cancelMs=[0, 2000],
                                restartBeforeReturn=True, staleCancelIgnored=True, lateCursorsClosed=2,
                                lateWebReplyIgnored=True, bookUnchanged=True, vaultUnchanged=True, callbacks=0)
                           for k in ('events', 'contacts')])

    @staticmethod
    def cancellation_stream(proof):
        return 'INSTRUMENTATION_RESULT: stream=' + json.dumps(proof) + '\n\nINSTRUMENTATION_CODE: -1\n'

    def test_system_cancel_private_session_keeps_bound_receipt_and_runtime(self):
        self.assert_no_raw_device_evidence({'systemCancelReceiptOnly': True})
        for valid in (True, False):
            commands = []
            def response(stage, token):
                return self.cancellation_stream(self.cancellation_proof(token)) if valid else 'invalid'
            with self.subTest(valid=valid), self.files_suite_session(
                    response, stages=['system-cancel'], source_hash='c'*64, token_name='runToken',
                    device_response=lambda args, timeout: commands.append(tuple(args))) as (owner, opts, calls, cold):
                with contextlib.nullcontext() if valid else self.assertRaises(RuntimeError):
                    self.assertEqual(session.run_session(owner, opts), 0)
                state = json.loads(opts.state.read_text())
                self.assertIs(state['systemCancelReceiptOnly'], True)
                self.assertEqual((state['runtimeApi'], state['runtimeAbi']), (34, 'x86_64'))
                self.assertNotIn('webviewRuntime', state)
                self.assertNotIn(('shell', 'getprop'), commands)
                self.assertNotIn(('shell', 'dumpsys', 'webviewupdate'), commands)
                self.assertEqual(list((opts.state.parent / 'evidence').iterdir()), [])
                self.assertEqual(owner.spawn.call_count, 2)
                for call in owner.spawn.call_args_list:
                    self.assertEqual(call.kwargs['stdout'].name, session.os.devnull)
                cold.assert_called_once_with(owner, owner.state, 'system-cancel')
                token = state['cancellationRunToken']
                self.assertEqual(calls, [('system-cancel', 120, token)])
                passed = [e for e in state['events'] if e['phase'] == 'test-passed']
                if valid:
                    self.assertEqual(len(passed), 1)
                    self.assertEqual(passed[0]['cancellationReceipt'], self.cancellation_proof(token))
                    self.assertEqual(state['cancellationReceipt'], passed[0]['cancellationReceipt'])
                else:
                    self.assertFalse(passed)
                    self.assertNotIn('cancellationReceipt', state)

    def test_system_cancel_closed_shape_and_semantics(self):
        token = 'b'*32
        proof = self.cancellation_proof(token)

        def reject():
            with self.assertRaises(ValueError):
                session.system_cancel_result(self.cancellation_stream(proof), 'c'*64, token)

        for obj in [proof, *proof['cases']]:
            for key, original in list(obj.items()):
                with self.subTest(field=key, kind=obj.get('kind')):
                    del obj[key]
                    reject()
                    obj[key] = (not original if type(original) is bool else
                                original + 1 if type(original) is int else 'unexpected')
                    reject()
                    obj[key] = original
            obj['unexpected'] = True
            reject()
            del obj['unexpected']
        for values in ([], [0], [1, 2, 3], [0, -1], [2001, 0], [True, 1], [1, 0.0], [None, 1]):
            proof['cases'][0]['cancelMs'] = values
            reject()
        proof = self.cancellation_proof(token)
        a, b = proof['cases']
        for rows in ([a], [b, a], [a, a], [a, b, b]):
            proof['cases'] = rows
            reject()
        proof = self.cancellation_proof(token)
        proof['passed'] = 1
        reject()
        proof = self.cancellation_proof(token)
        proof['cases'][1]['callbacks'] = False
        reject()

    def test_system_cancel_requires_current_run_and_unambiguous_stream(self):
        proof = self.cancellation_proof('b'*32)
        good = self.cancellation_stream(proof)
        def run(output, accepted=False):
            owner = session.Owner(state=self.cancellation_state())
            with patch.object(session, 'prepare_test_process') as prepare, \
                 patch.object(session.secrets, 'token_hex', return_value='b'*32), \
                 patch.object(session, 'adb', return_value=output) as adb:
                with contextlib.nullcontext() if accepted else self.assertRaises(RuntimeError):
                    session.run_test(owner, owner.state, 'system-cancel', 600)
            prepare.assert_called_once_with(owner, owner.state, 'system-cancel')
            self.assertEqual(adb.call_args.args[-1], 120)
            self.assertEqual([e['phase'] for e in owner.state['events']], ['test', 'test-passed'] if accepted else ['test'])
            if accepted:
                self.assertEqual(owner.state['cancellationReceipt'], proof)
            else:
                self.assertNotIn('cancellationReceipt', owner.state)

        run(good.replace('\n', '\r\n'), True)
        run(good.replace('\n\n', '\n'), True)
        for bad in (good + good, good + 'extra', good.split('INSTRUMENTATION_CODE')[0],
                    'INSTRUMENTATION_ABORTED: X\n' + good, good.replace('-1\n', '0\n'),
                    good.replace('-1\n', '-1.0\n'), good.replace('c'*64, 'd'*64),
                    good.replace('b'*32, 'f'*32), good.replace('34', 'NaN'),
                    good.replace('"signalMatched": true', '"signalMatched": false, "signalMatched": true', 1),
                    good.replace('{', '['*2000, 1), self.native_receipt('system-records'),
                    self.cancellation_stream(dict(stage='system-cancel', passed=True, sourceHash='c'*64))):
            run(bad)
        self.run_system_records(good)

    def test_system_cancel_wrong_runtime_or_unbound_never_starts(self):
        with patch.object(session, 'prepare_test_process') as prepare, patch.object(session, 'adb') as adb:
            for field, value in (('expectedSourceHash', 'wrong'), ('runtimeApi', 35), ('requestedApi', 34.0),
                                 ('runtimeAbi', 'arm64-v8a'), ('image', 'default')):
                for missing in (True, False):
                    state = self.cancellation_state()
                    if missing:
                        del state[field]
                    else:
                        state[field] = value
                    with self.assertRaises(ValueError):
                        session.run_test(session.Owner(), state, 'system-cancel', 120)
            for stages in (['system-records', 'system-cancel'], ['system-cancel', 'system-cancel']):
                with self.files_suite_session(self.native_receipt, stages=stages) as (owner, opts, calls, _):
                    with self.assertRaisesRegex(ValueError, 'isolated API34'):
                        session.run_session(owner, opts)
                    self.assertFalse(calls)
            prepare.assert_not_called()
            adb.assert_not_called()

    def run_system_records(self, output, accepted=False):
        owner = session.Owner(state=dict(expectedSourceHash='c'*64, runtimeApi=34, requestedApi=34))
        with patch.object(session, 'adb', return_value=output) as adb, patch.object(session, 'prepare_test_process') as prepare, \
             contextlib.redirect_stdout(io.StringIO()):
            with contextlib.nullcontext() if accepted else self.assertRaises(RuntimeError):
                session.run_test(owner, owner.state, 'system-records', 37)
        prepare.assert_not_called()
        adb.assert_called_once()
        self.assertEqual([e['phase'] for e in owner.state['events']], ['test', 'test-passed'] if accepted else ['test'])
        if accepted:
            self.assertEqual(owner.state['sourceHash'], 'c'*64)

    def test_system_records_stream_and_binding(self):
        proof = self.synthetic_system_records()
        proof['webview'] = '123.0'
        lines = ['NATIVE_STAGE_PROCESS stage=system-records pid=42 timestampMs=1700000000000']
        lines.extend('PASS ' + check['name'] for check in proof['checks'])
        prefix = ''.join(f'INSTRUMENTATION_STATUS: stream={line}\n\nINSTRUMENTATION_STATUS_CODE: 1\n' for line in lines)
        result = 'INSTRUMENTATION_RESULT: stream=' + json.dumps(proof, indent=2) + '\n\nINSTRUMENTATION_CODE: -1\n'
        self.run_system_records((prefix + result).replace('\n', '\r\n'), accepted=True)
        for bad in (result + result, result + 'extra', result.replace('-1\n', '-1.0\n'),
                    'INSTRUMENTATION_CODE: -1\n' + result.replace('-1\n', '0\n'),
                    prefix.replace('PASS ', 'FAIL ', 1) + result, 'INSTRUMENTATION_ABORTED: x\n' + result,
                    result.replace('"writeContacts": false', '"writeContacts": true, "writeContacts": false', 1),
                    result.replace('"sdk": 34', '"sdk": NaN', 1), result.replace('{', '['*2000, 1)):
            self.run_system_records(bad)
        for source in (None, 'current', 'A'*64):
            with patch.object(session, 'adb') as adb, self.assertRaises(ValueError):
                session.run_test(session.Owner(), dict(expectedSourceHash=source), 'system-records', 37)
            adb.assert_not_called()

    def test_system_records_rejects_incomplete_or_contradictory_receipts(self):
        self.run_system_records('INSTRUMENTATION_RESULT: stream=' + json.dumps(dict(
            stage='system-records', sourceHash='c'*64, passed=True)) + '\nINSTRUMENTATION_CODE: -1')
        def reject():
            self.run_system_records('INSTRUMENTATION_RESULT: stream=' + json.dumps(proof) + '\nINSTRUMENTATION_CODE: -1')

        proof = self.synthetic_system_records()
        checks = proof['checks']
        detail = checks[-1]['detail']
        permissions = detail['productPermissionChecks']
        series = detail['recurringException']
        for container in (checks, detail['checks'], permissions):
            for i in range(len(container)):
                with self.subTest(length=len(container), index=i):
                    item = container.pop(i)
                    reject()
                    container.insert(i, item)
            container.reverse()
            reject()
            container.reverse()
        for obj in (detail, detail['cleanup'], permissions[0], permissions[-1]):
            for key, value in obj.items():
                if type(value) is bool:
                    with self.subTest(key=key, value=value):
                        obj[key] = not value
                        reject()
                        obj[key] = value
        for obj, key, bad in [(proof, 'error', 'failure'), (proof, 'sdk', 34.0), (proof, 'sourceHash', 'b'*64),
                              (checks[0], 'detail', 1), (checks[-1], 'name', 'other'), (detail, 'sdk', 35),
                              (detail['cleanup'], 'remainingOwnedRawRows', False), (detail, 'productProviderWrites', 0),
                              (permissions[4], 'readCalendar', False), (series['providerEvents'][1], 'original_id', 20),
                              (series['after'][0], 'recordId', 'android-event:' + 'd'*64), (series, 'afterCount', 1),
                              (checks[-1], 'detail', True)]:
            with self.subTest(key=key):
                old, obj[key] = obj[key], bad
                reject()
                obj[key] = old
        detail['syncTested'] = True
        reject()

    @staticmethod
    def native_receipt(stage, token=None, **changes):
        if stage == 'domains':
            return LifecycleTest.domains_receipt(**changes)
        proof = dict(stage=stage, passed=True, sourceHash='current')
        if stage == 'system-records':
            proof = LifecycleTest.synthetic_system_records()
        if stage in LifecycleTest.FILES_STAGES:
            proof.update(sourceHash='c'*64, error=None, checks=LifecycleTest.files_checks(stage),
                         applicationId='io.gitlab.maik3531.magnolieorganizer.tablet.beta')
        if stage in session.CALENDAR_METADATA_STAGES:
            candidate = LifecycleTest.metadata_state()['expectedCalendarMetadataBinding']
            proof.update(sourceHash=candidate['sourceHash'], applicationId=candidate['applicationId'],
                         process=43 if stage.endswith('reopen') else 42, checksCompleted=6,
                         calendarMetadataRunToken=token,
                         calendarMetadataBinding=dict(schema=1, fixtureHash='d'*64, case='legacy', runToken=token, **candidate))
        elif token is not None:
            proof['fileRunToken'] = token
        proof.update(changes)
        return 'INSTRUMENTATION_RESULT: stream='+json.dumps(proof)+'\nINSTRUMENTATION_CODE: -1'

    def test_calendar_metadata_suite_runs_save_then_reopen_in_cold_processes(self):
        with self.files_suite_session(self.native_receipt, stages=['calendar-metadata-save', 'calendar-metadata-reopen']) as (owner, opts, calls, cold):
            self.assertEqual(session.run_session(owner, opts), 0)
            token = owner.state['calendarMetadataRunToken']
            self.assertRegex(token, r'^[0-9a-f]{32}$')
            self.assertEqual(calls, [(stage, 120, token) for stage in opts.test])
            self.assertEqual([call.args[2] for call in cold.call_args_list], opts.test)
            self.assertEqual([(event['test'], event['sourceHash']) for event in owner.state['events']
                              if event['phase'] == 'test-passed'], [(stage, 'c'*64) for stage in opts.test])
            expected = owner.state['expectedCalendarMetadataBinding']
            for event in owner.state['events']:
                if event['phase'] == 'test-passed':
                    self.assertEqual(event['calendarMetadataBinding'],
                                     dict(schema=1, fixtureHash='d'*64, case='legacy', runToken=token, **expected))
            self.assertNotIn('fileRunToken', owner.state)

    def test_calendar_metadata_reopen_requires_a_current_successful_save_receipt(self):
        rejected = [
            ('missing', ''),
            ('wrong stage', self.native_receipt('calendar-metadata-reopen')),
            ('failed save', self.native_receipt('calendar-metadata-save', passed=False)),
            ('stale source', self.native_receipt('calendar-metadata-save', sourceHash='stale')),
            ('wrong exit', self.native_receipt('calendar-metadata-save').replace(
                'INSTRUMENTATION_CODE: -1', 'INSTRUMENTATION_CODE: 0')),
            ('timeout', session.Deadline('calendar metadata save timed out')),
        ]
        for label, rejected_receipt in rejected:
            with self.subTest(result=label), self.files_suite_session(
                    lambda stage, token: rejected_receipt if stage == 'calendar-metadata-save'
                    else self.native_receipt(stage, token), stages=['calendar-metadata-save', 'calendar-metadata-reopen']) as (owner, opts, calls, cold):
                expected_error = session.Deadline if isinstance(rejected_receipt, session.Deadline) else RuntimeError
                with self.assertRaises(expected_error):
                    session.run_session(owner, opts)
                self.assertEqual(calls, [('calendar-metadata-save', 120, owner.state['calendarMetadataRunToken'])])
                self.assertEqual([call.args[2] for call in cold.call_args_list], ['calendar-metadata-save'])
                self.assertFalse(any(event['phase'] == 'test-passed' for event in owner.state['events']))

    def test_calendar_metadata_requires_candidate_binding_before_native_side_effects(self):
        candidate = self.metadata_state()['expectedCalendarMetadataBinding']
        invalid = [{}, {'expectedSourceHash': 'c'*64},
                   dict(expectedSourceHash='e'*64, expectedCalendarMetadataBinding=candidate)]
        for field in candidate:
            missing = {key: value for key, value in candidate.items() if key != field}
            invalid.append(dict(expectedSourceHash='c'*64, expectedCalendarMetadataBinding=missing))
            for value in (None, '', 'not-a-candidate', 'A'*64):
                invalid.append(dict(expectedSourceHash='c'*64,
                                    expectedCalendarMetadataBinding={**candidate, field: value}))
        for stage in ('calendar-metadata-save', 'calendar-metadata-reopen'):
            for state in invalid:
                with self.subTest(stage=stage, state=state), \
                     patch.object(session, 'prepare_test_process') as cold, patch.object(session, 'adb') as adb:
                    owner = session.Owner()
                    with patch.object(owner, 'record') as record, self.assertRaisesRegex(ValueError, 'candidate-bound app/test APK hashes'):
                        session.run_test(owner, state, stage, 120)
                    cold.assert_not_called()
                    adb.assert_not_called()
                    record.assert_not_called()
        with self.files_suite_session(self.native_receipt, stages=['calendar-metadata-save', 'calendar-metadata-reopen']) as (owner, opts, calls, cold), \
             patch.object(session, 'idle') as idle:
            del owner.state['expectedCalendarMetadataBinding']
            with self.assertRaisesRegex(ValueError, 'candidate-bound app/test APK hashes'):
                session.run_session(owner, opts)
            idle.assert_not_called()
            owner.spawn.assert_not_called()
            cold.assert_not_called()
            self.assertEqual(calls, [])

    def test_calendar_metadata_rejects_missing_or_different_observed_apk_binding(self):
        candidate = self.metadata_state()['expectedCalendarMetadataBinding']
        run_token = 'f'*32
        binding = dict(schema=1, fixtureHash='d'*64, case='legacy', runToken=run_token, **candidate)
        invalid = [None, {}, [], {**binding, 'schema': True}, {**binding, 'case': 'another-case'}]
        for field in ('appSha256', 'testApkSha256', 'sourceHash', 'applicationId', 'fixtureHash', 'runToken'):
            invalid.append({key: value for key, value in binding.items() if key != field})
            for value in (None, '', 'invalid'):
                invalid.append({**binding, field: value})
        for field in ('appSha256', 'testApkSha256', 'sourceHash'):
            invalid.append({**binding, field: 'e'*64})
        invalid.append({**binding, 'applicationId': session.BETA_PACKAGE+'.test'})
        rejected = [dict(calendarMetadataBinding=value) for value in invalid]
        rejected.extend(dict(applicationId=value) for value in (None, '', session.BETA_PACKAGE+'.test'))
        rejected.append(dict(calendarMetadataRunToken='a'*32))
        stages = ['calendar-metadata-save', 'calendar-metadata-reopen']
        for failed_stage in stages:
            for changes in rejected:
                with self.subTest(stage=failed_stage, changes=changes), self.files_suite_session(
                        lambda stage, token: self.native_receipt(stage, token, **changes) if stage == failed_stage
                        else self.native_receipt(stage, token), stages=stages) as (owner, opts, calls, cold), \
                     patch.object(session.secrets, 'token_hex', return_value=run_token):
                    with self.assertRaisesRegex(RuntimeError, 'Native calendar metadata'):
                        session.run_session(owner, opts)
                    expected = stages[:stages.index(failed_stage)+1]
                    self.assertEqual([call[0] for call in calls], expected)
                    self.assertEqual([event['test'] for event in owner.state['events']
                                       if event['phase'] == 'test-passed'], expected[:-1])

    def test_calendar_metadata_rejects_reused_pid_changed_fixture_and_ambiguous_result(self):
        stages = ['calendar-metadata-save', 'calendar-metadata-reopen']
        for fault in ('pid', 'fixture', 'duplicate', 'trailer'):
            def reported(stage, token):
                result = self.native_receipt(stage, token)
                if stage == stages[0]:
                    return result
                if fault == 'pid':
                    return self.native_receipt(stage, token, process=42)
                if fault == 'fixture':
                    return result.replace('d'*64, 'e'*64)
                if fault == 'duplicate':
                    return result.replace('"process":', '"process":42,"process":')
                return result + '\nextra'

            with self.subTest(fault=fault), self.files_suite_session(reported, stages=stages) as (owner, opts, _, _):
                with self.assertRaises(RuntimeError):
                    session.run_session(owner, opts)
                self.assertEqual([e['test'] for e in owner.state['events'] if e['phase'] == 'test-passed'], stages[:1])

    def test_calendar_metadata_exports_only_bound_summary_on_success_failure_and_timeout(self):
        private = 'synthetic complete book or UI payload'
        stages = ['calendar-metadata-save', 'calendar-metadata-reopen']
        for outcome in ('passed', 'failed', 'timeout'):
            def reported(stage, token):
                result = self.native_receipt(stage, token, book=private,
                                             passed=outcome == 'passed', failureLine=123)
                marker = 'INSTRUMENTATION_RESULT: stream='
                proof = json.loads(result.split(marker)[1].split('\n')[0])
                proof['calendarMetadataBinding']['unapproved'] = private
                code = -1 if outcome == 'passed' else 0
                raw = f'{private}\n{marker}{json.dumps(proof)}\nINSTRUMENTATION_CODE: {code}\n'
                if outcome == 'timeout':
                    failure = session.Deadline('calendar deadline')
                    failure.output = raw
                    return failure
                return raw

            with self.subTest(outcome=outcome), self.files_suite_session(
                    reported, stages=stages) as (owner, opts, _, _), contextlib.redirect_stdout(io.StringIO()) as stdout:
                if outcome == 'passed':
                    self.assertEqual(session.run_session(owner, opts), 0)
                else:
                    error = session.Deadline if outcome == 'timeout' else RuntimeError
                    with self.assertRaises(error):
                        session.run_session(owner, opts)
                self.assertNotIn(private, stdout.getvalue())
                self.assertNotIn(private, json.dumps(owner.state))
                root = Path(owner.state['run']) / 'evidence'
                self.assertFalse(list(root.glob('session-*.log')))
                self.assertFalse((root / 'device-runtime.txt').exists())
                self.assertFalse((root / 'webview-runtime.txt').exists())
                receipts = sorted((root / 'calendar-metadata').glob('*.json'))
                self.assertEqual(len(receipts), {'passed': 2, 'failed': 1, 'timeout': 0}[outcome])
                for receipt in receipts:
                    summary = json.loads(receipt.read_text())
                    self.assertNotIn(private, receipt.read_text())
                    self.assertEqual(summary['calendarMetadataRunToken'], owner.state['calendarMetadataRunToken'])
                    self.assertIs(summary['passed'], outcome == 'passed')
                    if outcome == 'failed':
                        self.assertEqual(summary['failureLine'], 123)
                        self.assertNotIn('calendarMetadataBinding', summary)

    def run_files_proof(self, stage, output, *, accepted=False):
        owner = session.Owner(state=dict(expectedSourceHash='c'*64, fileRunToken='a'*32))
        with patch.object(session, 'prepare_test_process') as prepare, \
             patch.object(session, 'adb', return_value=output) as adb:
            if accepted:
                session.run_test(owner, owner.state, stage, 37)
            else:
                with self.assertRaises(RuntimeError):
                    session.run_test(owner, owner.state, stage, 37)
        prepare.assert_called_once_with(owner, owner.state, stage)
        adb.assert_called_once()
        events = owner.state['events']
        self.assertEqual([e['phase'] for e in events], ['test', 'test-passed'] if accepted else ['test'])
        if accepted:
            self.assertEqual(events[-1]['test'], stage)
            self.assertEqual(events[-1]['sourceHash'], 'c'*64)
            self.assertEqual(events[-1].get('fileRunToken'), None if stage == 'calendar-files' else 'a'*32)

    def test_files_proof_requires_expected_source_before_cold_start(self):
        states = [{}] + [dict(expectedSourceHash=value) for value in
                         (None, '', 'current', 'c'*63, 'c'*65, 'C'*64, 'g'*64, 'c'*64+'\n', 42, [], {})]
        for stage in self.FILES_STAGES:
            token = None if stage == 'calendar-files' else 'a'*32
            for source in states:
                state = dict(source, fileRunToken='a'*32)
                output = self.native_receipt(stage, token, sourceHash=source.get('expectedSourceHash'))
                with self.subTest(stage=stage, source=source), patch.object(session, 'prepare_test_process') as cold, \
                     patch.object(session, 'adb', return_value=output) as adb:
                    owner = session.Owner()
                    with self.assertRaisesRegex(ValueError, 'expectedSourceHash'):
                        session.run_test(owner, state, stage, 37)
                    cold.assert_not_called()
                    adb.assert_not_called()
                    self.assertEqual(owner.state['events'], [])

    def test_files_proof_session_requires_source_after_token_before_idle_or_spawn(self):
        for stages in (None, *([stage] for stage in self.FILES_STAGES)):
            detached = stages != ['calendar-files']
            cases = [({}, 'a'*32, 'expectedSourceHash')]
            cases.extend((dict(expectedSourceHash=value), 'a'*32, 'expectedSourceHash')
                         for value in (None, 'current', 'c'*63, 'C'*64, 'c'*64+'\n'))
            if detached:
                cases.append(({}, 'invalid', 'fileRunToken'))
            for source, token, reason in cases:
                with self.subTest(stages=stages, source=source, token=token), \
                     self.files_suite_session(self.native_receipt, stages=stages) as (owner, opts, calls, cold), \
                     patch.object(session.secrets, 'token_hex', return_value=token) as generated, \
                     patch.object(session, 'idle', side_effect=AssertionError('unexpected idle')) as idle, \
                     patch.object(owner, 'record') as record:
                    owner.state.pop('expectedSourceHash', None)
                    owner.state.update(source)
                    with self.assertRaisesRegex(ValueError, reason):
                        session.run_session(owner, opts)
                    if detached:
                        generated.assert_called_once_with(16)
                    else:
                        generated.assert_not_called()
                    idle.assert_not_called()
                    owner.spawn.assert_not_called()
                    session.adb.assert_not_called()
                    cold.assert_not_called()
                    record.assert_not_called()
                    self.assertEqual(calls, [])

    def test_files_proof_accepts_android_progress_pretty_json_and_time_boundaries(self):
        for stage in self.FILES_STAGES:
            token = None if stage == 'calendar-files' else 'a'*32
            for newline, elapsed in (('\n', 0), ('\r\n', 120000 if token is None else 119999)):
                checks = self.files_checks(stage)
                checks[-1]['detail']['elapsedMs'] = elapsed
                checks.insert(0, dict(name='synthetic launch', detail=True))
                checks.insert(2, dict(name='synthetic save', detail=dict(saved=True)))
                progress = [f'NATIVE_STAGE_PROCESS stage={stage} pid=123 timestampMs=1798502400000',
                            'STARTUP_TIMING {"acceptedBeforeDeadline":true,"observationError":null}',
                            *('PASS '+check['name'] for check in checks)]
                status = ''.join('INSTRUMENTATION_STATUS: stream='+line+'\n\nINSTRUMENTATION_STATUS_CODE: 1\n'
                                 for line in progress)
                marker = 'INSTRUMENTATION_RESULT: stream='
                proof = json.loads(self.native_receipt(stage, token, checks=checks).split(marker)[1].splitlines()[0])
                output = status+marker+json.dumps(proof, indent=2)+'\n\nINSTRUMENTATION_CODE: -1\n'
                with self.subTest(stage=stage, elapsed=elapsed):
                    self.run_files_proof(stage, output.replace('\n', newline), accepted=True)

    def test_files_proof_allows_only_one_exact_api34_gl_sequence_immediately_before_result(self):
        # #947, API 34, run 48975549340, job 150636060868: identical on all four stages.
        position = 's_glBindAttribLocation: bind attrib 0 name position\n'
        color = 's_glBindAttribLocation: bind attrib 1 name color\n'
        local = 's_glBindAttribLocation: bind attrib 2 name localCoord\n'
        gl = position+color+local
        for stage in self.FILES_STAGES:
            status = ('INSTRUMENTATION_STATUS: stream=PASS '+self.files_checks(stage)[-1]['name']+
                      '\n\nINSTRUMENTATION_STATUS_CODE: 1\n')
            result = self.native_receipt(stage, None if stage == 'calendar-files' else 'a'*32)
            for newline in ('\n', '\r\n'):
                for prefix in ('', gl):
                    with self.subTest(stage=stage, newline=newline, gl=bool(prefix)):
                        self.run_files_proof(stage, (status+prefix+result).replace('\n', newline), accepted=True)
            rejected = {
                'first only': status+position+result,
                'missing first': status+color+local+result,
                'missing middle': status+position+local+result,
                'missing last': status+position+color+result,
                'wrong order': status+color+position+local+result,
                'repeated line': status+position+color+color+local+result,
                'repeated sequence': status+gl+gl+result,
                'changed attribute': status+gl.replace('localCoord', 'localCoords')+result,
                'foreign line': status+position+'unrelated output\n'+color+local+result,
                'foreign prefix': status+'unrelated output\n'+gl+result,
                'before status': gl+status+result,
                'blank line before result': status+gl+'\n'+result,
                'inside result': status+result.replace('\nINSTRUMENTATION_CODE:', '\n'+gl+'INSTRUMENTATION_CODE:'),
                'after code': status+result+'\n'+gl,
            }
            for label, output in rejected.items():
                with self.subTest(stage=stage, fault=label):
                    self.run_files_proof(stage, output)

    def test_files_proof_rejects_ambiguous_instrumentation(self):
        marker, code = 'INSTRUMENTATION_RESULT: stream=', 'INSTRUMENTATION_CODE: -1'
        for stage in self.FILES_STAGES:
            valid = self.native_receipt(stage, None if stage == 'calendar-files' else 'a'*32)
            rejected = {
                'embedded result': 'INSTRUMENTATION_STATUS: stream='+valid,
                'extra result field': 'INSTRUMENTATION_RESULT: other=value\n'+valid,
                'second stream': valid.replace('\n'+code, '\n'+valid),
                'contradictory stream': valid.replace('\n'+code, '\n'+marker+'{"passed":false}\n'+code),
                'two JSON values': valid.replace('\n'+code, '\n{}\n'+code),
                'failure before result': 'INSTRUMENTATION_FAILED: synthetic\n'+valid,
                'aborted before result': 'INSTRUMENTATION_ABORTED: synthetic\n'+valid,
                'early success': code+'\n'+valid,
                'early failure': 'INSTRUMENTATION_CODE: 0\n'+valid,
                'late failure': valid+'\nINSTRUMENTATION_CODE: 0',
                'failure masked by status text': 'INSTRUMENTATION_STATUS: stream='+code+'\n'+valid.replace(code, 'INSTRUMENTATION_CODE: 0'),
                'inline code': valid.replace('\n'+code, ' '+code),
                'split code': valid.replace(': -1', ':\n-1'),
                'code suffix': valid+'.0',
                'after code': valid+'\ntrailing data',
                'status after result': valid.replace('\n'+code, '\nINSTRUMENTATION_STATUS_CODE: 1\n'+code),
            }
            for label, output in rejected.items():
                with self.subTest(stage=stage, fault=label):
                    self.run_files_proof(stage, output)

    def test_files_proof_rejects_ambiguous_json_and_wrong_identity(self):
        for stage in self.FILES_STAGES:
            token = None if stage == 'calendar-files' else 'a'*32
            valid = self.native_receipt(stage, token)
            rejected = {
                'duplicate passed': valid.replace('{', '{"passed":false,', 1),
                'duplicate check name': valid.replace('"name":', '"name":"other","name":', 1),
                'duplicate nested key': valid.replace('"elapsedMs":', '"elapsedMs":-1,"elapsedMs":', 1),
                'missing error': valid.replace('"error": null, ', ''),
                'non-null error': self.native_receipt(stage, token, error=False),
                'missing package': valid.replace(', "applicationId": "io.gitlab.maik3531.magnolieorganizer.tablet.beta"', ''),
                'wrong package': self.native_receipt(stage, token, applicationId='io.gitlab.maik3531.magnolieorganizer.tablet.beta.test'),
                'non-boolean pass': self.native_receipt(stage, token, passed=1),
                'stale projection': self.native_receipt(stage, token, sourceHash='d'*64),
                'wrong stage': valid.replace(stage, 'basics', 1),
            }
            for number in ('NaN', 'Infinity', '-Infinity', '1e999'):
                rejected[number] = valid.replace('{', '{"startup":{"value":'+number+'},', 1)
            if token is None:
                rejected['unexpected token'] = self.native_receipt(stage, fileRunToken='a'*32)
                rejected['null token'] = self.native_receipt(stage, fileRunToken=None)
            for label, output in rejected.items():
                with self.subTest(stage=stage, fault=label):
                    self.run_files_proof(stage, output)

    def test_files_proof_requires_each_named_check_once_in_order(self):
        for stage in self.FILES_STAGES:
            token = None if stage == 'calendar-files' else 'a'*32
            checks = self.files_checks(stage)
            rejected = {'empty': [], 'null': None, 'object': checks[0], 'reversed': checks[::-1]}
            for i, check in enumerate(checks):
                rejected[f'missing {i}'] = checks[:i]+checks[i+1:]
                rejected[f'duplicate {i}'] = checks[:i]+[check]+checks[i:]
                rejected[f'near match {i}'] = checks[:i]+[dict(check, name=check['name']+'!')]+checks[i+1:]
                rejected[f'missing detail {i}'] = checks[:i]+[dict(name=check['name'])]+checks[i+1:]
            for extra in (None, 'launch', {}, dict(name='launch'), dict(name='', detail=True),
                          dict(name='   ', detail=True), dict(name=1, detail=True)):
                rejected[f'invalid extra {extra}'] = [extra]+checks
            for label, changed in rejected.items():
                with self.subTest(stage=stage, fault=label):
                    self.run_files_proof(stage, self.native_receipt(stage, token, checks=changed))

    def test_files_proof_rejects_wrong_detail_values_and_types(self):
        invalid = {
            'collections': (2, 3.0), 'addedRecords': (4, '3'),
            'retainedAlarm': (False, 1), 'rawRecurrence': (False, 1), 'rawAlarm': (False, 1),
            'exportedBytes': (0, -1, True, 1.5), 'wireBytes': (0, -1, True, 1.5),
            'variants': (5, 6.0), 'appointments': (17, 18.0),
            'sourceSHA256': ('b'*63, 'B'*64, 'g'*64, 'b'*64+'\n', 1),
            'file': ('', None, 42), 'elapsedMs': (-1, False, 1.5, '0'),
        }
        for stage in self.FILES_STAGES:
            token = None if stage == 'calendar-files' else 'a'*32
            for i, check in enumerate(self.files_checks(stage)):
                detail = check['detail']
                changes = [('detail', value) for value in (None, False, 1, {})]
                if isinstance(detail, dict):
                    for key, expected in detail.items():
                        if key == 'anniversaries':
                            values = (1-expected, bool(expected), float(expected))
                        else:
                            values = invalid[key]
                        if key == 'elapsedMs' and token is not None:
                            values += (120000,)
                        changes.append(('missing '+key, {k: v for k, v in detail.items() if k != key}))
                        changes.extend((key, dict(detail, **{key: v})) for v in values)
                for field, value in changes:
                    checks = self.files_checks(stage)
                    checks[i]['detail'] = value
                    with self.subTest(stage=stage, check=i, field=field, value=value):
                        self.run_files_proof(stage, self.native_receipt(stage, token, checks=checks))

    def test_files_suite_runs_four_cold_stages_with_bound_native_receipts(self):
        with self.files_suite_session(self.native_receipt) as (owner, opts, calls, cold):
            self.assertEqual(session.run_session(owner, opts), 0)
            expected = ['calendar-files', 'calendar-detached-files', 'calendar-detached-files-repeat', 'calendar-detached-files-reimport']
            token = owner.state['fileRunToken']
            self.assertRegex(token, r'^[0-9a-f]{32}$')
            self.assertEqual(calls, [(expected[0], 120, None), (expected[1], 120, token),
                                     (expected[2], 120, token), (expected[3], 120, token)])
            self.assertEqual([call.args[2] for call in cold.call_args_list], expected)
            self.assertEqual([event['test'] for event in owner.state['events']
                              if event['phase'] == 'test-passed'], expected)
            self.assertEqual([event.get('fileRunToken') for event in owner.state['events']
                              if event['phase'] == 'test-passed'], [None, token, token, token])
            self.assertEqual(json.loads(opts.state.read_text())['fileRunToken'], token)
            self.assertEqual(owner.state['runtimeSeconds'], 600)

    def test_files_suite_requires_each_detached_receipt_before_continuing(self):
        rejected = [
            ('missing', lambda stage, token: ''),
            ('wrong stage', lambda stage, token: self.native_receipt(stage, token).replace(stage, 'calendar-files', 1)),
            ('failed', lambda stage, token: self.native_receipt(stage, token, passed=False)),
            ('stale source', lambda stage, token: self.native_receipt(stage, token, sourceHash='d'*64)),
            ('wrong exit', lambda stage, token: self.native_receipt(stage, token).replace('INSTRUMENTATION_CODE: -1', 'INSTRUMENTATION_CODE: 0')),
            ('missing token', lambda stage, token: self.native_receipt(stage)),
            ('null token', lambda stage, token: self.native_receipt(stage, token, fileRunToken=None)),
            ('invalid token', lambda stage, token: self.native_receipt(stage, token, fileRunToken='invalid')),
            ('other run token', lambda stage, token: self.native_receipt(stage, token,
                fileRunToken=('f' if token[0] != 'f' else 'e') + token[1:])),
        ]
        for failed_stage in ('calendar-detached-files', 'calendar-detached-files-repeat', 'calendar-detached-files-reimport'):
            for label, rejected_receipt in rejected:
                with self.subTest(stage=failed_stage, result=label), self.files_suite_session(
                        lambda stage, token: rejected_receipt(stage, token) if stage == failed_stage else self.native_receipt(stage, token)
                        ) as (owner, opts, calls, cold):
                    expected = opts.test[:opts.test.index(failed_stage)+1]
                    opts.test = opts.test + ['domains']
                    with self.assertRaises(RuntimeError):
                        session.run_session(owner, opts)
                    self.assertEqual([call[0] for call in calls], expected)
                    self.assertTrue(all(call[1] == 120 for call in calls))
                    self.assertEqual([event['test'] for event in owner.state['events']
                                      if event['phase'] == 'test-passed'], expected[:-1])

    def test_files_suite_missing_first_receipt_does_not_continue(self):
        with self.files_suite_session(lambda _stage, _token: '') as (owner, opts, calls, cold):
            with self.assertRaises(RuntimeError):
                session.run_session(owner, opts)
            self.assertEqual(calls, [('calendar-files', 120, None)])
            self.assertFalse(any(event['phase'] == 'test-passed' for event in owner.state['events']))

    def test_files_suite_each_detached_timeout_stops_before_following_stage(self):
        for failed_stage in ('calendar-detached-files', 'calendar-detached-files-repeat', 'calendar-detached-files-reimport'):
            failure = session.Deadline('detached file stage timeout')
            failure.output = 'INSTRUMENTATION_STATUS: stream=START '+failed_stage+'\n'
            with self.subTest(stage=failed_stage), self.files_suite_session(
                    lambda stage, token: failure if stage == failed_stage else self.native_receipt(stage, token)
                    ) as (owner, opts, calls, cold):
                expected = opts.test[:opts.test.index(failed_stage)+1]
                opts.test = opts.test + ['domains']
                with self.assertRaises(session.Deadline) as raised:
                    session.run_session(owner, opts)
                self.assertIs(raised.exception, failure)
                self.assertEqual([call[0] for call in calls], expected)
                self.assertTrue(all(call[1] == 120 for call in calls))
                self.assertEqual([event['test'] for event in owner.state['events']
                                  if event['phase'] == 'test-passed'], expected[:-1])

    def test_file_tokens_are_generated_once_per_session_and_never_reused(self):
        tokens = []
        with patch.object(session.secrets, 'token_hex', wraps=session.secrets.token_hex) as generated:
            for _ in range(2):
                with self.files_suite_session(self.native_receipt) as (owner, opts, calls, cold):
                    owner.state['fileRunToken'] = '0' * 32
                    prepared = json.loads(opts.state.read_text())
                    prepared['fileRunToken'] = '0' * 32
                    opts.state.write_text(json.dumps(prepared))
                    self.assertEqual(session.run_session(owner, opts), 0)
                    tokens.append(owner.state['fileRunToken'])
                    self.assertEqual([call[2] for call in calls], [None, tokens[-1], tokens[-1], tokens[-1]])
            self.assertEqual([call.args for call in generated.call_args_list], [(16,), (16,)])
        self.assertEqual(len(set(tokens)), 2)
        self.assertNotIn('0' * 32, tokens)

    def test_other_file_stage_does_not_create_or_send_a_run_token(self):
        with self.files_suite_session(self.native_receipt) as (owner, opts, calls, cold), \
             patch.object(session.secrets, 'token_hex') as generated:
            opts.test = ['calendar-files']
            self.assertEqual(session.run_session(owner, opts), 0)
            generated.assert_not_called()
            self.assertNotIn('fileRunToken', owner.state)
            self.assertEqual(calls, [('calendar-files', 120, None)])

    def test_detached_stages_reject_missing_or_invalid_tokens_before_side_effects(self):
        invalid_states = [{}, *({'fileRunToken': value} for value in (
            None, '', 'a' * 31, 'a' * 33, 'A' * 32, 'g' * 32, 'a' * 32 + '\n', 123, [], {}))]
        for stage in ('calendar-detached-files', 'calendar-detached-files-repeat', 'calendar-detached-files-reimport'):
            for state in invalid_states:
                with self.subTest(stage=stage, state=state):
                    owner = session.Owner()
                    with patch.object(session, 'prepare_test_process') as cold, \
                         patch.object(session, 'adb') as adb, patch.object(owner, 'record') as record:
                        with self.assertRaisesRegex(ValueError, 'fileRunToken'):
                            session.run_test(owner, state, stage, 120)
                        cold.assert_not_called()
                        adb.assert_not_called()
                        record.assert_not_called()

    def test_session_rejects_an_invalid_generated_token_before_starting(self):
        for invalid in (None, '', 'invalid'):
            with self.subTest(token=invalid), self.files_suite_session(self.native_receipt) as (owner, opts, calls, cold), \
                 patch.object(session.secrets, 'token_hex', return_value=invalid) as generated, \
                 patch.object(session, 'idle') as idle, patch.object(owner, 'record') as record:
                with self.assertRaisesRegex(ValueError, 'fileRunToken'):
                    session.run_session(owner, opts)
                generated.assert_called_once_with(16)
                idle.assert_not_called()
                owner.spawn.assert_not_called()
                cold.assert_not_called()
                record.assert_not_called()
                self.assertEqual(calls, [])

    def test_isolated_file_followup_uses_new_token_and_preserves_predecessor_failure(self):
        for stage in ('calendar-detached-files-repeat', 'calendar-detached-files-reimport'):
            with self.subTest(stage=stage), self.files_suite_session(
                    lambda stage, token: self.native_receipt(stage, token, passed=False, reason='Predecessor receipt missing')
                    ) as (owner, opts, calls, cold):
                opts.test = [stage]
                owner.state['fileRunToken'] = '0' * 32
                with self.assertRaisesRegex(RuntimeError, 'did not report success'):
                    session.run_session(owner, opts)
                token = owner.state['fileRunToken']
                self.assertRegex(token, r'^[0-9a-f]{32}$')
                self.assertNotEqual(token, '0' * 32)
                self.assertEqual(calls, [(stage, 120, token)])
                self.assertEqual([call.args[2] for call in cold.call_args_list], [stage])
                self.assertEqual([event['checkpoint'] for event in owner.state['events']
                                  if event['phase'] == 'file-boot-ready'], ['before-unlock', 'before-native-tests'])
                self.assertFalse(any(event['phase'] == 'test-passed' for event in owner.state['events']))

    @staticmethod
    def photo_choice_receipt(stage, token, **changes):
        proof = dict(stage=stage, passed=True, sourceHash='c'*64, contactPhotoChoiceRunToken=token,
                     process=42, checksCompleted=6, checkpointSHA256='d'*64)
        proof.update(changes)
        return 'INSTRUMENTATION_RESULT: stream='+json.dumps(proof)+'\nINSTRUMENTATION_CODE: -1'

    @staticmethod
    def contact_merge_receipt(stage, token, **changes):
        proof = dict(stage=stage, passed=True, sourceHash='c'*64, contactMergeRunToken=token,
                     process=43 if stage.endswith('reopen') else 42, checksCompleted=6, checkpointSHA256='d'*64)
        proof.update(changes)
        code = -1 if proof['passed'] else 0
        return 'INSTRUMENTATION_RESULT: stream='+json.dumps(proof)+f'\nINSTRUMENTATION_CODE: {code}\n'

    @staticmethod
    def contact_picker_receipt(stage, token, **changes):
        token_name = session.CHECKPOINT_RECEIPT_TOKENS[stage]
        digest_name = 'draftPhotosSHA256' if stage.startswith('contact-photo-draft-') else 'checkpointSHA256'
        process = {'contact-trash-restore': 43, 'contact-trash-reopen': 44}.get(
            stage, 43 if stage.endswith('reopen') else 42)
        proof = dict(stage=stage, passed=True, sourceHash='c'*64, process=process, checksCompleted=6,
                     **{token_name:token, digest_name:'d'*64})
        proof.update(changes)
        code = -1 if proof['passed'] else 0
        return 'INSTRUMENTATION_RESULT: stream='+json.dumps(proof)+f'\nINSTRUMENTATION_CODE: {code}\n'

    def test_local_contact_picker_suites_keep_only_their_own_bound_photo_proof(self):
        private = 'synthetic image or contact UI'
        for suite, digest_name in (('contact-photo', 'checkpointSHA256'),
                                   ('contact-photo-draft', 'draftPhotosSHA256')):
            stages = [suite+'-save', suite+'-reopen']
            token_name = session.CHECKPOINT_RECEIPT_TOKENS[stages[0]]
            other_digest = 'checkpointSHA256' if digest_name == 'draftPhotosSHA256' else 'draftPhotosSHA256'
            for outcome in ('passed', 'failed', 'other-digest', 'timeout'):
                def reported(stage, token):
                    changes = dict(passed=outcome != 'failed', failureLine=123, screenshot=private,
                                   **{other_digest:'e'*64})
                    if outcome == 'other-digest':
                        changes[digest_name] = None
                    raw = private+'\n'+self.contact_picker_receipt(stage, token, **changes)
                    if outcome == 'timeout':
                        failure = session.Deadline('photo picker deadline')
                        failure.output = raw
                        return failure
                    return raw

                with self.subTest(suite=suite, outcome=outcome), self.files_suite_session(
                        reported, stages=stages, token_name=token_name,
                        source_hash='c'*64) as (owner, opts, calls, cold), contextlib.redirect_stdout(io.StringIO()) as stdout:
                    if outcome == 'passed':
                        self.assertEqual(session.run_session(owner, opts), 0)
                    else:
                        error = session.Deadline if outcome == 'timeout' else RuntimeError
                        with self.assertRaises(error):
                            session.run_session(owner, opts)
                    token = owner.state[token_name]
                    completed = stages if outcome == 'passed' else stages[:1]
                    self.assertEqual(calls, [(stage, 120, token) for stage in completed])
                    self.assertEqual([call.args[2] for call in cold.call_args_list], completed)
                    self.assertNotIn(private, stdout.getvalue())
                    root = Path(owner.state['run']) / 'evidence'
                    self.assertFalse((root / 'device-runtime.txt').exists())
                    self.assertFalse((root / 'webview-runtime.txt').exists())
                    receipts = {file.stem: json.loads(file.read_text())
                                for file in (root / suite).glob('*.json')}
                    expected = completed if outcome in ('passed', 'failed') else []
                    self.assertEqual(set(receipts), set(expected))
                    for index, stage in enumerate(expected):
                        passed = outcome == 'passed'
                        self.assertEqual(receipts[stage], dict(
                            stage=stage, sourceHash='c'*64, passed=passed, process=42+index, checksCompleted=6,
                            **{token_name:token}, **({digest_name:'d'*64} if passed else {'failureLine':123})))

    def test_contact_merge_keeps_bound_receipts_and_never_opens_after_a_failed_save(self):
        stages = ['contact-merge-save', 'contact-merge-reopen']
        private = 'synthetic merged contact fields or image'
        for outcome in ('passed', 'failed', 'stale', 'timeout'):
            def reported(stage, token):
                raw = private+'\n'+self.contact_merge_receipt(
                    stage, token, passed=outcome != 'failed', failureLine=123, screenshot=private,
                    contactMergeRunToken=('f' if token[0] != 'f' else 'e')+token[1:] if outcome == 'stale' else token)
                if outcome == 'timeout':
                    failure = session.Deadline('contact merge deadline')
                    failure.output = raw
                    return failure
                return raw

            with self.subTest(outcome=outcome), self.files_suite_session(
                    reported, stages=stages, token_name='contactMergeRunToken',
                    source_hash='c'*64) as (owner, opts, calls, cold), contextlib.redirect_stdout(io.StringIO()) as stdout:
                if outcome == 'passed':
                    self.assertEqual(session.run_session(owner, opts), 0)
                else:
                    error = session.Deadline if outcome == 'timeout' else RuntimeError
                    with self.assertRaises(error):
                        session.run_session(owner, opts)
                completed = stages if outcome == 'passed' else stages[:1]
                token = owner.state['contactMergeRunToken']
                self.assertEqual(calls, [(stage, 120, token) for stage in completed])
                self.assertEqual([call.args[2] for call in cold.call_args_list], completed)
                self.assertNotIn(private, stdout.getvalue())
                root = Path(owner.state['run']) / 'evidence'
                self.assertFalse((root / 'device-runtime.txt').exists())
                self.assertFalse((root / 'webview-runtime.txt').exists())
                summaries = {file.stem: json.loads(file.read_text())
                             for file in (root / 'contact-merge').glob('*.json')}
                expected = completed if outcome in ('passed', 'failed') else []
                self.assertEqual(set(summaries), set(expected))
                for index, stage in enumerate(expected):
                    passed = outcome == 'passed'
                    self.assertEqual(summaries[stage], dict(
                        stage=stage, sourceHash='c'*64, contactMergeRunToken=token,
                        passed=passed, process=42+index, checksCompleted=6,
                        **({'checkpointSHA256':'d'*64} if passed else {'failureLine':123})))

    def test_contact_trash_requires_an_isolated_ordered_run(self):
        self.assert_no_raw_device_evidence({'contactTrashRunToken': 'a'*32})
        stages = ['contact-trash-save', 'contact-trash-restore', 'contact-trash-reopen']
        for invalid in (stages[1:], stages[::-1], stages + ['basics']):
            with self.subTest(stages=invalid), self.files_suite_session(None, stages=invalid) as (owner, opts, _, _):
                with self.assertRaisesRegex(ValueError, 'isolated save'):
                    session.run_session(owner, opts)
                owner.spawn.assert_not_called()

    def test_contact_trash_keeps_bound_receipts_and_stops_on_error(self):
        stages = ['contact-trash-save', 'contact-trash-restore', 'contact-trash-reopen']
        private = 'synthetic contact Trash screen or UI text'
        for outcome in ('passed', 'failed', 'stale', 'different-checkpoint', 'same-process', 'timeout',
                        'wrong-source', 'ambiguous', 'reused-save-pid'):
            def reported(stage, token):
                changes = dict(screen=private)
                if stage == stages[1]:
                    if outcome == 'failed':
                        changes.update(passed=False, failureLine=123)
                    if outcome == 'stale':
                        changes['contactTrashRunToken'] = ('f' if token[0] != 'f' else 'e')+token[1:]
                    if outcome == 'different-checkpoint':
                        changes['checkpointSHA256'] = 'e'*64
                    if outcome == 'same-process':
                        changes['process'] = 42
                    if outcome == 'wrong-source':
                        changes['sourceHash'] = 'e'*64
                if stage == stages[2] and outcome == 'reused-save-pid':
                    changes['process'] = 42
                raw = private+'\n'+self.contact_picker_receipt(stage, token, **changes)
                if stage == stages[1] and outcome == 'ambiguous':
                    return raw.replace('"passed": true', '"passed": false, "passed": true')
                if stage == stages[1] and outcome == 'timeout':
                    failure = session.Deadline(private)
                    failure.output = raw
                    return failure
                return raw

            with self.subTest(outcome=outcome), self.files_suite_session(
                    reported, stages=stages, token_name='contactTrashRunToken',
                    source_hash='c'*64) as (owner, opts, calls, cold), contextlib.redirect_stdout(io.StringIO()) as stdout:
                if outcome == 'passed':
                    self.assertEqual(session.run_session(owner, opts), 0)
                else:
                    error = session.Deadline if outcome == 'timeout' else RuntimeError
                    with self.assertRaises(error) as caught:
                        session.run_session(owner, opts)
                    self.assertNotIn(private, str(caught.exception))
                    self.assertFalse(getattr(caught.exception, 'output', None))
                token = owner.state['contactTrashRunToken']
                completed = stages if outcome in ('passed', 'reused-save-pid') else stages[:2]
                self.assertEqual(calls, [(stage, 120, token) for stage in completed])
                self.assertEqual([call.args[2] for call in cold.call_args_list], completed)
                self.assertNotIn(private, stdout.getvalue())
                self.assertNotIn(private, json.dumps(owner.state))
                root = Path(owner.state['run']) / 'evidence'
                self.assertFalse(list(root.glob('session-*.log')))
                self.assertFalse((root / 'device-runtime.txt').exists())
                self.assertFalse((root / 'webview-runtime.txt').exists())
                receipts = {file.stem: json.loads(file.read_text())
                            for file in (root / 'contact-trash').glob('*.json')}
                expected = completed if outcome in ('passed', 'failed') else completed[:-1]
                self.assertEqual(set(receipts), set(expected))
                for position, stage in enumerate(expected):
                    passed = position == 0 or outcome != 'failed'
                    self.assertEqual(receipts[stage], dict(
                        stage=stage, sourceHash='c'*64, passed=passed, process=42+position, checksCompleted=6,
                        contactTrashRunToken=token, **({'checkpointSHA256':'d'*64} if passed else {'failureLine':123})))

    @staticmethod
    def calendar_repair_receipt(stage, token, **changes):
        proof = dict(stage=stage, passed=True, sourceHash='c'*64, process=42, checksCompleted=6,
                     calendarRepairRunToken=token, checkpointSHA256='d'*64)
        proof.update(changes)
        code = -1 if proof['passed'] else 0
        return 'INSTRUMENTATION_RESULT: stream='+json.dumps(proof)+f'\nINSTRUMENTATION_CODE: {code}\n'

    def test_calendar_repair_exports_only_a_source_and_run_bound_checkpoint_receipt(self):
        stage = 'calendar-pair-repair'
        token_name = 'calendarRepairRunToken'
        private = 'synthetic calendar UI or image payload'
        for outcome in ('passed', 'failed', 'stale-source', 'timeout'):
            def reported(stage, token):
                raw = private+'\n'+self.calendar_repair_receipt(
                    stage, token, passed=outcome != 'failed', failureLine=123, screenshot=private,
                    sourceHash='e'*64 if outcome == 'stale-source' else 'c'*64)
                if outcome == 'timeout':
                    failure = session.Deadline('calendar repair deadline')
                    failure.output = raw
                    return failure
                return raw

            with self.subTest(outcome=outcome), self.files_suite_session(
                    reported, stages=[stage], token_name=token_name,
                    source_hash='c'*64) as (owner, opts, calls, _), contextlib.redirect_stdout(io.StringIO()) as stdout:
                if outcome == 'passed':
                    self.assertEqual(session.run_session(owner, opts), 0)
                else:
                    error = session.Deadline if outcome == 'timeout' else RuntimeError
                    with self.assertRaises(error):
                        session.run_session(owner, opts)
                token = owner.state[token_name]
                self.assertEqual(calls, [(stage, 120, token)])
                self.assertNotIn(private, stdout.getvalue())
                root = Path(owner.state['run']) / 'evidence'
                self.assertFalse((root / 'device-runtime.txt').exists())
                self.assertFalse((root / 'webview-runtime.txt').exists())
                file = root / stage / (stage+'.json')
                if outcome in ('passed', 'failed'):
                    passed = outcome == 'passed'
                    self.assertEqual(json.loads(file.read_text()), dict(
                        stage=stage, sourceHash='c'*64, passed=passed, process=42, checksCompleted=6,
                        **{token_name:token}, **({'checkpointSHA256':'d'*64} if passed else {'failureLine':123})))
                else:
                    self.assertFalse(file.exists())

    def test_calendar_same_uid_repair_requires_the_same_checkpoint_in_a_new_process(self):
        suite = 'calendar-same-uid-repair'
        stages = [suite+'-save', suite+'-reopen']
        token_name = 'calendarRepairRunToken'
        private = 'synthetic same-UID record or image payload'
        for outcome in ('passed', 'same-process', 'different-checkpoint', 'failed-save'):
            def reported(stage, token):
                reopening = stage == stages[1]
                return private+'\n'+self.calendar_repair_receipt(
                    stage, token, process=43 if reopening and outcome != 'same-process' else 42,
                    checkpointSHA256='e'*64 if reopening and outcome == 'different-checkpoint' else 'd'*64,
                    passed=outcome != 'failed-save', screenshot=private)

            with self.subTest(outcome=outcome), self.files_suite_session(
                    reported, stages=stages, token_name=token_name,
                    source_hash='c'*64) as (owner, opts, calls, cold), contextlib.redirect_stdout(io.StringIO()) as stdout:
                if outcome == 'passed':
                    self.assertEqual(session.run_session(owner, opts), 0)
                else:
                    with self.assertRaises(RuntimeError):
                        session.run_session(owner, opts)
                completed = stages[:1] if outcome == 'failed-save' else stages
                self.assertEqual(calls, [(stage, 120, owner.state[token_name]) for stage in completed])
                self.assertEqual([call.args[2] for call in cold.call_args_list], completed)
                self.assertNotIn(private, stdout.getvalue())
                evidence = Path(owner.state['run']) / 'evidence'
                self.assertFalse((evidence / 'device-runtime.txt').exists())
                self.assertEqual((evidence / suite / (stages[1]+'.json')).exists(), outcome == 'passed')

    @staticmethod
    def late_print_receipt(**changes):
        events = [dict(event=event, elapsedNs=when) for event, when in (
            ('write-owned', 10), ('renderer-gone', 20), ('owner-released', 30), ('finish-retired', 60))]
        proof = dict(stage='print-late-finish', sourceHash='c'*64, passed=True, process=42,
                     checksCompleted=6, events=events, cancelledAtNs=50)
        proof.update(changes)
        code = -1 if proof['passed'] else 0
        return 'INSTRUMENTATION_RESULT: stream='+json.dumps(proof)+f'\nINSTRUMENTATION_CODE: {code}'

    def test_late_print_exports_only_ordered_callback_metadata(self):
        private = 'synthetic UI text or image payload'
        stage = 'print-late-finish'
        for outcome in ('passed', 'failed', 'stale', 'wrong-order', 'timeout'):
            def reported(_stage, _token):
                raw = private+'\n'+self.late_print_receipt(
                    sourceHash='e'*64 if outcome == 'stale' else 'c'*64, passed=outcome != 'failed',
                    cancelledAtNs=65 if outcome == 'wrong-order' else 50, failureLine=123, screenshot=private)
                if outcome == 'timeout':
                    failure = session.Deadline('print deadline')
                    failure.output = raw
                    return failure
                return raw

            with self.subTest(outcome=outcome), self.files_suite_session(
                    reported, stages=[stage], source_hash='c'*64) as (owner, opts, _, _):
                stdout = io.StringIO()
                with contextlib.redirect_stdout(stdout):
                    if outcome == 'passed':
                        session.run_session(owner, opts)
                    else:
                        error = session.Deadline if outcome == 'timeout' else RuntimeError
                        with self.assertRaises(error):
                            session.run_session(owner, opts)
                self.assertNotIn(private, stdout.getvalue())
                root = Path(owner.state['run']) / 'evidence'
                self.assertFalse((root / 'device-runtime.txt').exists())
                self.assertFalse((root / 'webview-runtime.txt').exists())
                self.assertNotIn('webviewRuntime', owner.state)
                self.assertIs(json.loads(opts.state.read_text())['printLateFinishReceiptOnly'], True)
                evidence = root / stage / (stage+'.json')
                if outcome in ('passed', 'failed'):
                    summary = json.loads(evidence.read_text())
                    self.assertNotIn(private, evidence.read_text())
                    self.assertIs(summary['passed'], outcome == 'passed')
                    self.assertEqual(summary['sourceHash'], 'c'*64)
                    if summary['passed']:
                        self.assertEqual(summary['cancelledAtNs'], 50)
                        self.assertEqual([item['elapsedNs'] for item in summary['events']], [10, 20, 30, 60])
                    else:
                        self.assertEqual(summary['failureLine'], 123)
                        self.assertNotIn('events', summary)
                else:
                    self.assertFalse(evidence.exists())

    @staticmethod
    def late_print_success(history):
        return dict(stage='print-late-finish', sourceHash='c'*64, passed=True, process=42,
                    checksCompleted=6, cancelledAtNs=50, screenshot='private',
                    events=[dict(event=name, elapsedNs=when, detail='private') for name, when in history])

    def test_late_print_rejects_invalid_callback_history_before_saving_success(self):
        owned = [('layout-owned', 5), ('write-owned', 10)]
        gone = [('renderer-gone', 20)]
        released = [('owner-released', 30)]
        prefix = owned + gone + released
        finish = [('finish-retired', 60)]
        retired, rejected = 'write-retired', 'write-rejected'
        cases = {
            'swapped milestones': owned + released + gone + finish,
            'backwards owned time': owned[::-1] + gone + released + finish,
            'backwards pair time': prefix + [(retired, 42), (rejected, 41)] + finish,
            'no owned write': [('layout-owned', 5)] + gone + released + finish,
            'pair before loss': owned + [(retired, 12), (rejected, 13)] + gone + released + finish,
            'pair before release': owned + gone + [(retired, 21), (rejected, 22)] + released + finish,
            'pair across release': owned + gone + [(retired, 21)] + released + [(rejected, 31)] + finish,
            'pair after finish': prefix + finish + [(retired, 61), (rejected, 62)],
            'pair across finish': prefix + [(retired, 41)] + finish + [(rejected, 61)],
            'missing rejection': prefix + [(retired, 41)] + finish,
            'missing retirement': prefix + [(rejected, 41)] + finish,
            'reversed pair': prefix + [(rejected, 41), (retired, 42)] + finish,
            'overlapping pairs': prefix + [(retired, 41), (retired, 42), (rejected, 43), (rejected, 44)] + finish,
            'incomplete second pair': prefix + [(retired, 41), (rejected, 42), (retired, 43)] + finish,
            'extra rejection': prefix + [(retired, 41), (rejected, 42), (rejected, 43)] + finish,
        }
        for event in ('layout-owned', 'write-owned'):
            cases[event+' before release'] = owned + gone + [(event, 25)] + released + finish
            cases[event+' after release'] = prefix + [(event, 35)] + finish
            cases[event+' after finish'] = prefix + finish + [(event, 65)]
        for case, history in cases.items():
            with self.subTest(case=case), patch.object(session, 'save_restricted_receipt') as save:
                proof = self.late_print_success(history)
                with self.assertRaises(RuntimeError):
                    session.record_print_late_finish(dict(expectedSourceHash='c'*64), proof, ['-1'])
                save.assert_not_called()

    def test_late_print_preserves_optional_adjacent_write_pairs_in_reduced_receipt(self):
        prefix = [('layout-owned', 5), ('write-owned', 10), ('renderer-gone', 20), ('owner-released', 30)]
        first = [('write-retired', 35), ('write-rejected', 40)]
        second = [('write-retired', 43), ('write-rejected', 45)]
        tied_pair = [('write-retired', 42), ('write-rejected', 42)]
        touching = [('write-retired', 40), ('write-rejected', 45)]
        for pairs in ([], first, first + second, tied_pair, first + touching):
            with self.subTest(pairs=pairs), patch.object(session, 'save_restricted_receipt') as save:
                history = prefix + pairs + [('finish-retired', 60)]
                state = dict(expectedSourceHash='c'*64)
                session.record_print_late_finish(state, self.late_print_success(history), ['-1'])
                save.assert_called_once_with(state, 'print-late-finish', dict(
                    stage='print-late-finish', sourceHash='c'*64, passed=True, process=42,
                    checksCompleted=6, cancelledAtNs=50,
                    events=[dict(event=name, elapsedNs=when) for name, when in history]))

    def test_late_print_requires_source_binding_before_starting(self):
        with self.files_suite_session(self.late_print_receipt, stages=['print-late-finish']) as (owner, opts, _, _):
            with self.assertRaisesRegex(ValueError, 'bound source snapshot'):
                session.run_session(owner, opts)
            owner.spawn.assert_not_called()

    print_saf_metadata = dict(pdfSHA256='d'*64, pdfBytes=10042, androidApi=35,
                              webViewVersion='124.0.6367.219', appVersion='2.0.30')

    def print_saf_receipt(self, token, **changes):
        proof = dict(stage='print-saf-readback', passed=True, process=42, checksCompleted=5, sourceHash='c'*64,
                     printSafRunToken=token, pdfReadback=self.print_saf_metadata)
        proof.update(changes)
        code = -1 if proof['passed'] else 0
        return f'INSTRUMENTATION_RESULT: stream={json.dumps(proof)}\nINSTRUMENTATION_CODE: {code}\n'

    def test_saf_print_exports_only_a_source_and_run_bound_pdf_receipt(self):
        stage, token_name = 'print-saf-readback', 'printSafRunToken'
        metadata = self.print_saf_metadata
        private = 'synthetic PDF text or screenshot'
        for outcome in ('passed', 'failed', 'stale', 'wrong-source', 'missing-hash', 'bad-api',
                        'invalid-version', 'timeout'):
            def reported(_selector, token):
                readback = dict(metadata, text=private)
                if outcome == 'missing-hash':
                    del readback['pdfSHA256']
                if outcome == 'bad-api':
                    readback['androidApi'] = 34
                if outcome == 'invalid-version':
                    readback['webViewVersion'] = private
                reported_token = ('f' if token[0] != 'f' else 'e')+token[1:] if outcome == 'stale' else token
                raw = private+'\n'+self.print_saf_receipt(
                    reported_token, passed=outcome != 'failed', failureLine=123,
                    sourceHash=('e' if outcome == 'wrong-source' else 'c')*64, pdfReadback=readback, screenshot=private)
                if outcome == 'timeout':
                    failure = session.Deadline('print readback deadline')
                    failure.output = raw
                    return failure
                return raw

            with self.subTest(outcome=outcome), self.files_suite_session(
                    reported, api=35, stages=[stage], token_name=token_name,
                    source_hash='c'*64) as (owner, opts, calls, cold), contextlib.redirect_stdout(io.StringIO()) as stdout:
                if outcome == 'passed':
                    self.assertEqual(session.run_session(owner, opts), 0)
                else:
                    error = session.Deadline if outcome == 'timeout' else RuntimeError
                    with self.assertRaises(error):
                        session.run_session(owner, opts)
                token = owner.state[token_name]
                self.assertEqual(calls, [(stage, 120, token)])
                self.assertEqual([call.args[2] for call in cold.call_args_list], [stage])
                self.assertNotIn(private, stdout.getvalue())
                root = Path(owner.state['run']) / 'evidence'
                self.assertFalse((root / 'device-runtime.txt').exists())
                self.assertFalse((root / 'webview-runtime.txt').exists())
                summary = root / stage / (stage+'.json')
                if outcome in ('passed', 'failed'):
                    passed = outcome == 'passed'
                    self.assertEqual(json.loads(summary.read_text()), dict(
                        stage=stage, sourceHash='c'*64, passed=passed, process=42, checksCompleted=5,
                        printSafRunToken=token, **({'pdfReadback':metadata} if passed else {'failureLine':123})))
                else:
                    self.assertFalse(summary.exists())

    def test_saf_print_rejects_api34_before_starting(self):
        with self.files_suite_session(None, api=34, stages=['print-saf-readback'],
                                      source_hash='c'*64) as (owner, opts, _, _):
            with self.assertRaisesRegex(ValueError, 'requires API35'):
                session.run_session(owner, opts)
            owner.spawn.assert_not_called()

    def test_api35_handbook_requires_a_bound_a4_receipt_and_keeps_only_metadata(self):
        private = 'synthetic protected handbook content'
        token_name = 'handbookPrintRunToken'
        metadata = dict(sha256='d'*64, bytes=2_000_000, pages=37)
        for outcome in ('passed', 'failed', 'missing', 'wrong-source', 'wrong-run', 'unsupported-pages',
                        'oversized', 'invalid-hash', 'duplicate', 'duplicate-field', 'extra-result',
                        'short-checks', 'command-error', 'timeout'):
            def reported(stage, token):
                proof = dict(stage=stage, sourceHash='c'*64, passed=outcome != 'failed', process=42,
                             checksCompleted=6, failureLine=123, handbookPrintRunToken=token,
                             handbookPdf=dict(metadata, content=private), content=private)
                if outcome == 'missing':
                    del proof['handbookPdf']
                elif outcome == 'wrong-source':
                    proof['sourceHash'] = 'e'*64
                elif outcome == 'wrong-run':
                    proof[token_name] = f'{int(token, 16) ^ 1:032x}'
                elif outcome == 'unsupported-pages':
                    proof['handbookPdf']['pages'] = 0
                elif outcome == 'oversized':
                    proof['handbookPdf']['bytes'] = 64 * 1024**2 + 1
                elif outcome == 'invalid-hash':
                    proof['handbookPdf']['sha256'] = private
                elif outcome == 'short-checks':
                    proof['checksCompleted'] = 4
                marker = 'INSTRUMENTATION_RESULT: stream='
                raw = f'{private}\n{marker}{json.dumps(proof)}\nINSTRUMENTATION_CODE: {-1 if proof["passed"] else 0}\n'
                if outcome == 'duplicate':
                    return raw + raw
                if outcome == 'duplicate-field':
                    return raw.replace('"pages":', '"pages": 0, "pages":')
                if outcome == 'extra-result':
                    return raw.replace('INSTRUMENTATION_CODE:', '{}\nINSTRUMENTATION_CODE:')
                if outcome == 'command-error':
                    return subprocess.CalledProcessError(1, ['synthetic'], output=raw)
                if outcome == 'timeout':
                    failure = session.Deadline(private)
                    failure.output = raw
                    return failure
                return raw

            with self.subTest(outcome=outcome), self.files_suite_session(
                    reported, api=35, stages=['handbook'], token_name=token_name,
                    source_hash='c'*64) as (owner, opts, calls, cold), contextlib.redirect_stdout(io.StringIO()) as stdout:
                if outcome == 'passed':
                    self.assertEqual(session.run_session(owner, opts), 0)
                else:
                    error = session.Deadline if outcome == 'timeout' else RuntimeError
                    with self.assertRaises(error) as failure:
                        session.run_session(owner, opts)
                    self.assertNotIn(private, str(failure.exception))
                    self.assertFalse(getattr(failure.exception, 'output', None))
                token = owner.state[token_name]
                self.assertEqual(calls, [('handbook', 120, token)])
                self.assertEqual([call.args[2] for call in cold.call_args_list], ['handbook'])
                self.assertNotIn(private, stdout.getvalue())
                evidence = Path(owner.state['run']) / 'evidence'
                self.assertFalse(list(evidence.glob('*.log')))
                self.assertFalse((evidence / 'device-runtime.txt').exists())
                self.assertFalse((evidence / 'webview-runtime.txt').exists())
                summary = evidence / 'handbook' / 'handbook.json'
                if outcome in ('passed', 'failed'):
                    passed = outcome == 'passed'
                    self.assertEqual(json.loads(summary.read_text()), dict(
                        stage='handbook', sourceHash='c'*64, passed=passed, process=42, checksCompleted=6,
                        handbookPrintRunToken=token,
                        **({'handbookPdf': metadata} if passed else {'failureLine': 123})))
                else:
                    self.assertFalse(summary.exists())

    def test_native_notification_budget_only_for_single_api34_google_live_stage(self):
        spec = importlib.util.spec_from_file_location('native_checks', session.ROOT / 'tools/native-checks.py')
        native = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(native)
        live = ['notifications']
        self.assertEqual(native.SUITES['notifications'], live)
        for suite in native.SUITES:
            for api in (26, 34, 35):
                for image in ('google_apis', 'default'):
                    for stages, limit, runtime in ((native.SUITES[suite], 120, 600), (live, 120, 600),
                                                   (live + ['seed-reboot'], 120, 600), ([], 120, 600),
                                                   (live, 60, 600), (live, 180, 600), (live, 120, 300)):
                        with self.subTest(suite=suite, api=api, image=image, stages=stages, limit=limit, runtime=runtime):
                            config = native.session.parser().parse_args([
                                'run', '--runtime', str(runtime), '--api', str(api), '--image', image,
                                '--test-timeout', str(limit), '--boot-timeout', '180', '--progress', '30'])
                            config.test = list(stages)
                            expected = dict(vars(config), test=list(stages))
                            native.configure_notification_budget(config, suite)
                            if (suite == 'notifications' and stages == live and api == 34 and
                                    image == 'google_apis' and limit == 120 and runtime == 600):
                                expected['test_timeout'] = 360
                            self.assertEqual(vars(config), expected)
                            self.assertEqual(native.session.TEST, 120)

    def test_native_handbook_budget_only_for_isolated_api35_google_print(self):
        spec = importlib.util.spec_from_file_location('native_checks', session.ROOT / 'tools/native-checks.py')
        native = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(native)
        for suite in native.SUITES:
            for api in (26, 34, 35):
                for image in ('google_apis', 'default'):
                    with self.subTest(suite=suite, api=api, image=image):
                        config = native.session.parser().parse_args(['run', '--runtime', '600', '--api', str(api),
                                                                    '--image', image, '--progress', '30'])
                        config.test = native.SUITES[suite]
                        before = vars(config).copy()
                        native.configure_print_budget(config, suite)
                        if (suite, api, image) == ('handbook', 35, 'google_apis'):
                            before['test_timeout'] = 270
                        self.assertEqual(vars(config), before)

    def test_native_handbook_budget_preserves_mixed_stages_and_shorter_deadlines(self):
        spec = importlib.util.spec_from_file_location('native_checks', session.ROOT / 'tools/native-checks.py')
        native = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(native)
        for stages, limit in ((['basics', 'handbook'], 120), (['handbook'], 60)):
            config = native.session.parser().parse_args(['run', '--api', '35', '--test-timeout', str(limit)])
            config.test = stages
            native.configure_print_budget(config, 'handbook')
            self.assertEqual(config.test_timeout, limit)

    def test_handbook_progress_requires_complete_ordered_status_lines(self):
        status = 'INSTRUMENTATION_STATUS_CODE: '
        first = status + '101\r\n'
        second = status + '102\n'
        for raw, expected in (('', 0), (second, 0), ('other ' + first, 0), (status + '1\n' + first + second, 2),
                              (first + second[:-1], 1), (first + first + second, 1),
                              (first + status + '103\n' + second, 1), (first + status + '102 extra\n', 1),
                              (''.join(f'{status}{n}\n' for n in range(101, 125)), 20)):
            with self.subTest(raw=raw):
                self.assertEqual(session.handbook_progress_count(raw), expected)

    def test_other_stages_and_older_readers_ignore_handbook_markers(self):
        for stage, api in (('handbook', 26), ('handbook', 34), ('layout', 35)):
            owner = session.Owner(state={'requestedApi': api})
            failure = session.Deadline('synthetic')
            failure.output = 'INSTRUMENTATION_STATUS_CODE: 101\n'
            with patch.object(session, 'prepare_test_process'), patch.object(session, 'adb', side_effect=failure), \
                    contextlib.redirect_stdout(io.StringIO()), self.assertRaises(session.Deadline) as raised:
                session.run_test(owner, owner.state, stage, 120)
            self.assertIs(raised.exception, failure)
            self.assertNotIn('handbookProgressCount', owner.state)

    def test_handbook_progress_is_deadline_only_and_never_a_receipt(self):
        markers = ''.join(f'INSTRUMENTATION_STATUS_CODE: {n}\n' for n in range(101, 121))
        private = 'synthetic private output'
        for outcome in ('deadline', 'stop', 'markers-only', 'receipt'):
            def reported(stage, token):
                if outcome == 'receipt':
                    proof = dict(stage=stage, sourceHash='c'*64, passed=True, process=42, checksCompleted=6,
                                 handbookPrintRunToken=token, handbookPdf=dict(sha256='d'*64, pages=2, bytes=1234))
                    return markers + f'INSTRUMENTATION_RESULT: stream={json.dumps(proof)}\nINSTRUMENTATION_CODE: -1\n'
                if outcome == 'markers-only':
                    return markers + 'INSTRUMENTATION_CODE: -1\n'
                failure = session.Deadline(private) if outcome == 'deadline' else session.Stopped(private)
                failure.output = private + '\nINSTRUMENTATION_STATUS_CODE: 1\n' + markers
                return failure

            with self.subTest(outcome=outcome), self.files_suite_session(
                    reported, api=35, stages=['handbook'], token_name='handbookPrintRunToken',
                    source_hash='c'*64) as (owner, opts, _, _), contextlib.redirect_stdout(io.StringIO()) as stdout:
                if outcome == 'receipt':
                    self.assertEqual(session.run_session(owner, opts), 0)
                else:
                    error = {'deadline': session.Deadline, 'stop': session.Stopped, 'markers-only': RuntimeError}[outcome]
                    with self.assertRaises(error):
                        session.run_session(owner, opts)
                    self.assertFalse((Path(owner.state['run']) / 'evidence/handbook/handbook.json').exists())
                    self.assertFalse(any(e['phase'] == 'test-passed' for e in owner.state['events']))
                events = [e for e in owner.state['events'] if e['phase'] == 'handbook-deadline-progress']
                self.assertEqual([e['handbookProgressCount'] for e in events], [20] if outcome == 'deadline' else [])
                for forbidden in (private, 'INSTRUMENTATION_STATUS_CODE'):
                    self.assertNotIn(forbidden, stdout.getvalue() + opts.state.read_text())

    def test_older_handbook_stages_still_accept_the_reader_result(self):
        def reported(stage, _token):
            proof = dict(stage=stage, passed=True, sourceHash='c'*64)
            return f'INSTRUMENTATION_RESULT: stream={json.dumps(proof)}\nINSTRUMENTATION_CODE: -1\n'

        for api in (26, 34):
            with self.subTest(api=api), self.files_suite_session(
                    reported, api=api, stages=['handbook'], token_name='handbookPrintRunToken',
                    source_hash='c'*64) as (owner, opts, calls, _), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(session.run_session(owner, opts), 0)
                self.assertEqual(calls, [('handbook', 120, None)])
                self.assertNotIn('handbookPrintRunToken', owner.state)
                evidence = Path(owner.state['run']) / 'evidence'
                self.assertFalse((evidence / 'handbook' / 'handbook.json').exists())

    def test_calendar_metadata_requires_isolated_ordered_stages(self):
        for stages in (['calendar-metadata-reopen'], ['calendar-metadata-save', 'basics'],
                       ['calendar-metadata-reopen', 'calendar-metadata-save']):
            with self.subTest(stages=stages), self.files_suite_session(None, stages=stages) as (owner, opts, _, _):
                with self.assertRaisesRegex(ValueError, 'isolated save'):
                    session.run_session(owner, opts)
                owner.spawn.assert_not_called()

    def test_calendar_metadata_cannot_collect_raw_device_evidence(self):
        self.assert_no_raw_device_evidence({'calendarMetadataRunToken': 'a'*32})

    def test_api35_handbook_run_cannot_collect_raw_device_evidence(self):
        self.assert_no_raw_device_evidence({'handbookPrintRunToken': 'a'*32})

    def assert_no_raw_device_evidence(self, state):
        for args in (['collect'], ['adb', 'pull'], ['adb', 'logcat'], ['test', 'handbook']):
            with self.subTest(args=args), patch.object(session, 'live_state', return_value=state), \
                    patch.object(session, 'adb') as adb, patch.object(session, 'request_stop'), \
                    contextlib.redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(session.main(args), 1)
                adb.assert_not_called()
                self.assertIn('Native evidence is limited to the stage receipts', stdout.getvalue())

    def test_api35_handbook_requires_one_isolated_stage(self):
        for stages in (['handbook', 'handbook'], ['basics', 'handbook']):
            with self.subTest(stages=stages), self.files_suite_session(
                    None, api=35, stages=stages, source_hash='c'*64) as (owner, opts, _, _):
                with self.assertRaisesRegex(ValueError, 'one isolated stage'):
                    session.run_session(owner, opts)
                owner.spawn.assert_not_called()

    def photo_choice_session(self, result_for_stage=None, **options):
        return self.files_suite_session(result_for_stage or self.photo_choice_receipt,
            stages=['contact-photo-choice-save', 'contact-photo-choice-reopen'],
            token_name='contactPhotoChoiceRunToken', source_hash='c'*64, **options)

    def test_contact_photo_choice_suite_is_explicit_and_runs_two_bound_stages(self):
        spec = importlib.util.spec_from_file_location('native_checks', session.ROOT / 'tools/native-checks.py')
        native = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(native)
        expected = ['contact-photo-choice-save', 'contact-photo-choice-reopen']
        self.assertEqual(native.SUITES['contact-photo-choice'], expected)
        self.assertTrue(all(not set(expected).intersection(stages) for name, stages in native.SUITES.items()
                            if name != 'contact-photo-choice'))
        with self.photo_choice_session() as (owner, opts, calls, cold):
            self.assertEqual(session.run_session(owner, opts), 0)
            token = owner.state['contactPhotoChoiceRunToken']
            self.assertRegex(token, r'^[0-9a-f]{32}$')
            self.assertEqual(calls, [(stage, 120, token) for stage in expected])
            self.assertEqual([call.args[2] for call in cold.call_args_list], expected)
            receipts = [event for event in owner.state['events'] if event['phase'] == 'test-passed']
            self.assertEqual([event['test'] for event in receipts], expected)
            self.assertTrue(all(event['sourceHash'] == 'c'*64 and
                                event['contactPhotoChoiceRunToken'] == token for event in receipts))
            self.assertEqual(json.loads(opts.state.read_text())['contactPhotoChoiceRunToken'], token)
            self.assertEqual(owner.state['runtimeSeconds'], 600)
            self.assertNotIn('fileRunToken', owner.state)

    def test_contact_photo_choice_retains_only_bound_metadata_on_success_and_failure(self):
        private = 'synthetic UI text or image payload'
        for outcome in ('passed', 'failed', 'stale', 'timeout'):
            def reported(stage, token):
                if outcome == 'timeout':
                    failure = session.Deadline('photo deadline')
                    failure.output = private
                    return failure
                result = self.photo_choice_receipt(
                    stage, token, passed=outcome != 'failed', failureLine=123,
                    sourceHash='e'*64 if outcome == 'stale' else 'c'*64, ui=private, error=private)
                if outcome == 'failed':
                    result = result.replace('CODE: -1', 'CODE: 0')
                return private+'\n'+result
            with self.subTest(outcome=outcome), self.photo_choice_session(reported) as (owner, opts, _, _):
                stdout = io.StringIO()
                with contextlib.redirect_stdout(stdout):
                    if outcome == 'passed':
                        session.run_session(owner, opts)
                    else:
                        error = session.Deadline if outcome == 'timeout' else RuntimeError
                        with self.assertRaises(error):
                            session.run_session(owner, opts)
                self.assertNotIn(private, stdout.getvalue())
                evidence = Path(owner.state['run']) / 'evidence'
                self.assertFalse((evidence / 'device-runtime.txt').exists())
                self.assertFalse((evidence / 'webview-runtime.txt').exists())
                self.assertNotIn('webviewRuntime', owner.state)
                files = sorted((evidence / 'contact-photo-choice').glob('*.json'))
                self.assertEqual(len(files), {'passed': 2, 'failed': 1, 'stale': 0, 'timeout': 0}[outcome])
                for file in files:
                    summary = json.loads(file.read_text())
                    self.assertEqual(summary, dict(
                        stage=file.stem, sourceHash='c'*64, contactPhotoChoiceRunToken=owner.state['contactPhotoChoiceRunToken'],
                        passed=outcome=='passed', process=42, checksCompleted=6,
                        **({'checkpointSHA256': 'd'*64} if outcome == 'passed' else {'failureLine': 123}),
                    ))

    def test_contact_photo_choice_each_stage_uses_verified_cold_process_without_data_reset(self):
        calls = []
        counts = {}
        token = 'a'*32
        def adb(owner, state, args, timeout):
            calls.append(tuple(args))
            if args[:2] == ['shell', 'ps']:
                counts['ps'] = counts.get('ps', 0) + 1
                return ('PID NAME\n42 '+session.BETA_PACKAGE+'\n43 '+session.BETA_PACKAGE+':worker\n'
                        if counts['ps'] % 2 else 'PID NAME\n99 unrelated.app\n')
            if args[:3] == ['shell', 'am', 'force-stop']:
                return ''
            self.assertEqual(args[:3], ['shell', 'am', 'instrument'])
            self.assertEqual(calls[-2][:2], ('shell', 'ps'))
            self.assertEqual(counts['ps'] % 2, 0)
            return self.photo_choice_receipt(args[args.index('stage')+1], token)
        owner = session.Owner()
        state = {'expectedSourceHash':'c'*64, 'contactPhotoChoiceRunToken':token}
        with patch.object(session, 'adb', side_effect=adb):
            for stage in ('contact-photo-choice-save', 'contact-photo-choice-reopen'):
                session.run_test(owner, state, stage, 120)
        self.assertEqual([args[1:3] for args in calls],
            [('ps', '-A'), ('am', 'force-stop'), ('ps', '-A'), ('am', 'instrument')]*2)
        stopped = [event for event in owner.state['events'] if event['phase'] == 'stage-process-stopped']
        self.assertEqual([event['test'] for event in stopped],
                         ['contact-photo-choice-save', 'contact-photo-choice-reopen'])
        self.assertTrue(all(event['targetPidsAfter'] == [] for event in stopped))
        self.assertNotIn('clear', str(calls))

    def test_contact_photo_choice_rejects_bad_receipts_before_following_stage(self):
        receipt = self.photo_choice_receipt
        rejected = [
            ('missing', lambda stage, token: ''),
            ('wrong stage', lambda stage, token: receipt('calendar-occurrence-save', token)),
            ('failed', lambda stage, token: receipt(stage, token, passed=False)),
            ('nonboolean success', lambda stage, token: receipt(stage, token, passed='true')),
            ('stale source', lambda stage, token: receipt(stage, token, sourceHash='d'*64)),
            ('null source', lambda stage, token: receipt(stage, token, sourceHash=None)),
            ('wrong exit', lambda stage, token: receipt(stage, token).replace('CODE: -1', 'CODE: 0')),
            ('extra exit', lambda stage, token: receipt(stage, token)+'\nINSTRUMENTATION_CODE: 0'),
            ('duplicate result', lambda stage, token: receipt(stage, token)+'\n'+receipt(stage, token)),
            ('missing token', lambda stage, token: self.native_receipt(stage, sourceHash='c'*64)),
            ('wrong token field', lambda stage, token: self.native_receipt(stage, token, sourceHash='c'*64)),
            ('null token', lambda stage, token: receipt(stage, token, contactPhotoChoiceRunToken=None)),
            ('invalid token', lambda stage, token: receipt(stage, token, contactPhotoChoiceRunToken='invalid')),
            ('other run token', lambda stage, token: receipt(stage, token,
                contactPhotoChoiceRunToken=('f' if token[0] != 'f' else 'e')+token[1:])),
            ('nonobject result', lambda stage, token: 'INSTRUMENTATION_RESULT: stream=[]\nINSTRUMENTATION_CODE: -1'),
        ]
        for failed_stage in ('contact-photo-choice-save', 'contact-photo-choice-reopen'):
            for label, rejected_receipt in rejected:
                with self.subTest(stage=failed_stage, result=label), self.photo_choice_session(
                        lambda stage, token: rejected_receipt(stage, token) if stage == failed_stage
                        else receipt(stage, token)) as (owner, opts, calls, cold):
                    expected = opts.test[:opts.test.index(failed_stage)+1]
                    opts.test = opts.test + ['domains']
                    with self.assertRaises(RuntimeError):
                        session.run_session(owner, opts)
                    self.assertEqual([call[0] for call in calls], expected)
                    self.assertTrue(all(call[1] == 120 for call in calls))
                    self.assertEqual([event['test'] for event in owner.state['events']
                                      if event['phase'] == 'test-passed'], expected[:-1])

    def test_contact_photo_choice_tokens_are_new_per_session_and_ignore_old_state(self):
        tokens = []
        with patch.object(session.secrets, 'token_hex', wraps=session.secrets.token_hex) as generated:
            for _ in range(2):
                with self.photo_choice_session() as (owner, opts, calls, cold):
                    owner.state['contactPhotoChoiceRunToken'] = '0'*32
                    prepared = json.loads(opts.state.read_text())
                    prepared['contactPhotoChoiceRunToken'] = '0'*32
                    opts.state.write_text(json.dumps(prepared))
                    self.assertEqual(session.run_session(owner, opts), 0)
                    tokens.append(owner.state['contactPhotoChoiceRunToken'])
                    self.assertEqual([call[2] for call in calls], [tokens[-1], tokens[-1]])
            self.assertEqual([call.args for call in generated.call_args_list], [(16,), (16,)])
        self.assertEqual(len(set(tokens)), 2)
        self.assertNotIn('0'*32, tokens)

    def test_contact_photo_choice_does_not_add_tokens_to_unrelated_stages(self):
        with self.photo_choice_session(self.native_receipt) as (owner, opts, calls, cold), \
             patch.object(session.secrets, 'token_hex') as generated:
            opts.test = ['domains']
            self.assertEqual(session.run_session(owner, opts), 0)
            generated.assert_not_called()
            self.assertNotIn('contactPhotoChoiceRunToken', owner.state)
            self.assertEqual(calls, [('domains', 120, None)])

    def test_contact_photo_choice_requires_token_and_source_before_any_adb_operation(self):
        invalid_values = (None, '', 'a'*31, 'a'*33, 'A'*32, 'g'*32, 'a'*32+'\n', 123, [], {})
        states = [('contactPhotoChoiceRunToken', {'expectedSourceHash':'c'*64})]
        states += [('contactPhotoChoiceRunToken', {'expectedSourceHash':'c'*64,
                    'contactPhotoChoiceRunToken':value}) for value in invalid_values]
        states += [('expectedSourceHash', {'contactPhotoChoiceRunToken':'a'*32})]
        states += [('expectedSourceHash', {'contactPhotoChoiceRunToken':'a'*32,
                    'expectedSourceHash':value}) for value in
                    (None, '', 'c'*63, 'c'*65, 'C'*64, 'g'*64, 'c'*64+'\n', 123, [], {})]
        for stage in ('contact-photo-choice-save', 'contact-photo-choice-reopen'):
            for field, state in states:
                with self.subTest(stage=stage, field=field, state=state):
                    owner = session.Owner()
                    with patch.object(session, 'prepare_test_process') as cold, \
                         patch.object(session, 'adb') as adb, patch.object(owner, 'record') as record:
                        with self.assertRaisesRegex(ValueError, field):
                            session.run_test(owner, state, stage, 120)
                        cold.assert_not_called()
                        adb.assert_not_called()
                        record.assert_not_called()

    def test_contact_photo_choice_session_requires_source_before_starting(self):
        for invalid in (None, '', 'current', 'c'*63, 'C'*64):
            with self.subTest(source=invalid), self.photo_choice_session() as (owner, opts, calls, cold), \
                 patch.object(session.secrets, 'token_hex') as generated, \
                 patch.object(session, 'idle') as idle, patch.object(owner, 'record') as record:
                owner.state['expectedSourceHash'] = invalid
                with self.assertRaisesRegex(ValueError, 'expectedSourceHash'):
                    session.run_session(owner, opts)
                generated.assert_not_called()
                idle.assert_not_called()
                owner.spawn.assert_not_called()
                cold.assert_not_called()
                record.assert_not_called()
                self.assertEqual(calls, [])

    def test_contact_photo_choice_session_rejects_invalid_generated_token(self):
        for invalid in (None, '', 'invalid'):
            with self.subTest(token=invalid), self.photo_choice_session() as (owner, opts, calls, cold), \
                 patch.object(session.secrets, 'token_hex', return_value=invalid) as generated, \
                 patch.object(session, 'idle') as idle, patch.object(owner, 'record') as record:
                with self.assertRaisesRegex(ValueError, 'contactPhotoChoiceRunToken'):
                    session.run_session(owner, opts)
                generated.assert_called_once_with(16)
                idle.assert_not_called()
                owner.spawn.assert_not_called()
                cold.assert_not_called()
                record.assert_not_called()
                self.assertEqual(calls, [])

    def test_contact_photo_choice_timeout_preserves_failure_and_stops_followups(self):
        for failed_stage in ('contact-photo-choice-save', 'contact-photo-choice-reopen'):
            for failure in (session.Deadline('photo timeout'), session.Stopped('photo interruption')):
                failure.output = 'INSTRUMENTATION_STATUS: stream=START '+failed_stage+'\n'
                with self.subTest(stage=failed_stage, failure=type(failure)), self.photo_choice_session(
                        lambda stage, token: failure if stage == failed_stage
                        else self.photo_choice_receipt(stage, token)) as (owner, opts, calls, cold):
                    expected = opts.test[:opts.test.index(failed_stage)+1]
                    opts.test = opts.test + ['domains']
                    with self.assertRaises(type(failure)) as raised:
                        session.run_session(owner, opts)
                    self.assertIs(raised.exception, failure)
                    self.assertEqual([call[0] for call in calls], expected)
                    self.assertEqual([event['test'] for event in owner.state['events']
                                      if event['phase'] == 'test-passed'], expected[:-1])

    def test_contact_photo_choice_cannot_start_if_target_process_stop_is_unverified(self):
        for output in ('Security exception', 'Permission denied'):
            with self.subTest(output=output), patch.object(session, 'adb', side_effect=[
                    'PID NAME\n42 '+session.BETA_PACKAGE+'\n', output]) as adb:
                owner = session.Owner()
                with self.assertRaisesRegex(RuntimeError, 'force-stop'):
                    session.run_test(owner, {'expectedSourceHash':'c'*64,
                        'contactPhotoChoiceRunToken':'a'*32}, 'contact-photo-choice-save', 120)
                self.assertEqual(adb.call_count, 2)
                self.assertNotIn('instrument', str(adb.call_args_list))
                self.assertFalse(any(event['phase'] == 'test' for event in owner.state['events']))

    def test_contact_photo_choice_isolated_reopen_cannot_reuse_previous_receipt(self):
        with self.photo_choice_session(lambda stage, token:
                self.photo_choice_receipt(stage, '0'*32)) as (owner, opts, calls, cold):
            opts.test = ['contact-photo-choice-reopen']
            owner.state['contactPhotoChoiceRunToken'] = '0'*32
            with self.assertRaisesRegex(RuntimeError, 'contactPhotoChoiceRunToken'):
                session.run_session(owner, opts)
            token = owner.state['contactPhotoChoiceRunToken']
            self.assertRegex(token, r'^[0-9a-f]{32}$')
            self.assertNotEqual(token, '0'*32)
            self.assertEqual(calls, [('contact-photo-choice-reopen', 120, token)])
            self.assertFalse(any(event['phase'] == 'test-passed' for event in owner.state['events']))

    def test_timeout_preserves_partial_tempfile_output_and_original_exception(self):
        for failure in (session.Deadline('original deadline'), session.Stopped('original stop')):
            owner=session.Owner(); child=object(); item={'identity': {'pid': 42}}
            def spawn(args,label,**kwargs):
                owner.children.append((child,item))
                kwargs['stdout'].write('INSTRUMENTATION_STATUS: stream=PHASE navigation-fixture-start\n')
                kwargs['stdout'].flush()
                return child
            with patch.object(owner,'spawn',side_effect=spawn), patch.object(owner,'wait',side_effect=failure), \
                 patch.object(owner,'stop_child') as cleanup:
                with self.assertRaises(type(failure)) as raised: owner.command(['synthetic'],timeout=1)
            self.assertIs(raised.exception,failure)
            self.assertIn('PHASE navigation-fixture-start',failure.output)
            cleanup.assert_called_once_with(child,item)

    def test_instrument_timeout_prints_bounded_partial_output_without_passing(self):
        failure=session.Deadline('original deadline')
        failure.output='x'*20000+'\nINSTRUMENTATION_STATUS: stream=PHASE trusted-tab-switch-1\n'
        owner=session.Owner(); captured=io.StringIO()
        with patch.object(session,'prepare_test_process'), patch.object(session,'adb',side_effect=failure), \
             contextlib.redirect_stdout(captured):
            with self.assertRaises(session.Deadline) as raised: session.run_test(owner,{},'layout',12)
        self.assertIs(raised.exception,failure)
        self.assertIn('trusted-tab-switch-1',captured.getvalue())
        self.assertLess(len(captured.getvalue()),16500)
        self.assertNotEqual(owner.state.get('phase'),'test-passed')

    def test_instrument_exit_zero_without_success_is_failure(self):
        with patch.object(session, 'adb', return_value='INSTRUMENTATION_FAILED'), patch.object(session, 'prepare_test_process'):
            with self.assertRaises(RuntimeError):
                session.run_test(session.Owner(), {}, 'basics', 12)

    def test_pid_reuse_fence_uses_pidfd(self):
        with patch.object(session.os, 'pidfd_open', return_value=88), patch.object(session.os, 'close') as close, patch.object(session, 'identity', return_value={'pid': 42, 'start': 'different'}), patch.object(session.signal, 'pidfd_send_signal') as send:
            self.assertFalse(session.exact_signal({'pid': 42, 'start': 'old'}, signal.SIGKILL))
            send.assert_not_called()
            close.assert_called_once_with(88)

    def test_server_not_created_by_owner_cannot_be_used(self):
        with patch.object(session, 'owns_adb_socket', return_value=False), patch.object(session.Owner, 'command') as command:
            with self.assertRaises(RuntimeError):
                session.adb(session.Owner(), {'adbPort': 5039}, ['get-state'])
            command.assert_not_called()

    def test_adb_server_management_and_transport_override_rejected(self):
        with patch.object(session, 'owns_adb_socket', return_value=True), patch.object(session.Owner, 'command') as command:
            for args in (['kill-server'], ['start-server'], ['-P', '5037', 'shell']):
                with self.assertRaises(RuntimeError):
                    session.adb(session.Owner(), {'adbPort': 5039}, args)
            command.assert_not_called()

    def test_main_permission_required_before_any_process_or_lock(self):
        with patch.object(session.subprocess, 'Popen') as process, patch.object(session, 'locks') as locks:
            with self.assertRaises(SystemExit):
                session.main(['run'])
            process.assert_not_called()
            locks.assert_not_called()

    def test_bad_deadline_values_rejected(self):
        for value in ('0', '-1', 'nan', 'inf'):
            with self.assertRaises(Exception):
                session.positive(value)
        for args in (['run', '--progress', '61'], ['run', '--runtime', '1201'], ['run', '--boot-timeout', '181'],
                     ['run', '--main-slot-granted', '--test-timeout', '121']):
            with self.assertRaises(SystemExit):
                session.main(args)

    def test_native_proof_must_match_installed_candidate(self):
        output = 'INSTRUMENTATION_RESULT: stream='+json.dumps(dict(stage='basics', passed=True,
            sourceHash='old'))+'\nINSTRUMENTATION_CODE: -1'
        with patch.object(session, 'adb', return_value=output), patch.object(session, 'prepare_test_process'):
            with self.assertRaisesRegex(RuntimeError, 'different source snapshot'):
                session.run_test(session.Owner(), {'expectedSourceHash': 'new'}, 'basics', 120)

    def test_startup_milestones_only_allow_fixed_numeric_telemetry(self):
        spec = importlib.util.spec_from_file_location('native_checks', session.ROOT / 'tools/native-checks.py')
        native = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(native)
        line = '11-08 12:00:00.000 111 222 D MagnolieStartup: event=VAULT_OPEN_END pid=111 generation=1 elapsedRealtimeMs=123 sinceCreateMs=12'
        output = native.startup_milestones(line+'\n'+line+' private record\n'+line.replace('VAULT_OPEN_END','PRIVATE_VALUE'))
        self.assertEqual(output, line.split('MagnolieStartup: ')[1])
        self.assertLessEqual(len(native.startup_milestones((line+'\n')*100)), 6000)
        self.assertLessEqual(len(native.startup_milestones((line+'\n')*100).splitlines()), 48)

    def test_calendar_receipts_are_visible_without_admitting_arbitrary_native_payloads(self):
        spec = importlib.util.spec_from_file_location('native_checks', session.ROOT / 'tools/native-checks.py')
        native = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(native)
        receipt = '11-08 12:00:00.000 111 222 I TabletNativeTest: CALENDAR_RECEIPT {"phase":"legacy-os-offset-diagnostic","detail":{"expectedOffsetSeconds":3600,"actualOffsetMilliseconds":3600000,"matches":true}}'
        private = '11-08 12:00:00.001 111 222 I TabletNativeTest: PRIVATE_RECORD synthetic private text'
        self.assertEqual(native.technical_failure_log(receipt+'\n'+private), receipt)
        self.assertEqual(native.technical_failure_log(receipt.replace('TabletNativeTest', 'OtherApp')), '')
        for stage in ('calendar-detached-files', 'calendar-detached-files-repeat', 'calendar-detached-files-reimport'):
            detached_start = '11-08 12:00:00.002 111 222 I TabletNativeTest: START '+stage
            self.assertEqual(native.technical_failure_log(detached_start+'\n'+private), detached_start)
        self.assertLessEqual(len(native.technical_failure_log((receipt+'\n')*500)), 16000)
        self.assertLessEqual(len(native.technical_failure_log((receipt+'\n')*500).splitlines()), 160)

    def test_native_failure_output_retains_technical_stack_and_is_bounded(self):
        spec = importlib.util.spec_from_file_location('native_checks', session.ROOT / 'tools/native-checks.py')
        native = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(native)
        log = ('11-08 12:00:00.000 111 222 E AndroidRuntime: FATAL EXCEPTION: main\n'
               '11-08 12:00:00.001 111 222 E AndroidRuntime: at package.Class.method(Class.kt:42)\n'
               '11-08 12:00:00.002 111 222 I TabletNativeTest: synthetic document text\n'
               '11-08 12:00:00.003 111 222 W ActivityManager: unrelated warning')
        output = native.technical_failure_log(log)
        self.assertIn('FATAL EXCEPTION', output)
        self.assertIn('Class.kt:42', output)
        self.assertNotIn('synthetic document text', output)
        self.assertNotIn('unrelated warning', output)
        progress = native.technical_failure_log('11-08 12:00:00.000 111 222 I TabletNativeTest: PHASE navigation-fixture-ready\n11-08 12:00:00.001 111 222 I TabletNativeTest: PHASE trusted-tab-switch-7')
        self.assertIn('navigation-fixture-ready',progress)
        self.assertIn('trusted-tab-switch-7',progress)
        metadata = native.technical_failure_log(
            '11-08 12:00:00.000 111 222 I TabletNativeTest: START calendar-metadata-save\n'
            '11-08 12:00:00.001 111 222 I TabletNativeTest: START calendar-metadata-reopen\n'
            '11-08 12:00:00.002 111 222 I TabletNativeTest: providerMetadaten: synthetic record values')
        self.assertEqual(metadata, '')
        self.assertLessEqual(len(native.technical_failure_log(log*500)), 16000)
        self.assertLessEqual(len(native.technical_failure_log(log*500).splitlines()), 160)
        exit_info = 'process=synthetic.package reason=4 (CRASH) status=0 importance=100 pss=123 rss=456 description=private text'
        signature = native.exit_info_signature(exit_info)
        self.assertIn('reason=4 (CRASH)', signature)
        self.assertIn('rss=456', signature)
        self.assertNotIn('process=', signature)
        self.assertNotIn('private text', signature)
        self.assertLessEqual(len(native.exit_info_signature(exit_info*500)), 3000)
        correlated = native.exit_info_signature('timestamp=2026-11-08 12:26:10.123 pid=5432 reason=12 (DEPENDENCY DIED) description=private')
        self.assertIn('timestamp=2026-11-08 12:26:10.123', correlated)
        self.assertIn('pid=5432', correlated)
        self.assertIn('reason=12 (DEPENDENCY DIED)', correlated)
        self.assertNotIn('private', correlated)

    def test_system_dependency_diagnostics_are_scoped_and_do_not_return_records(self):
        spec = importlib.util.spec_from_file_location('native_checks', session.ROOT / 'tools/native-checks.py')
        native = importlib.util.module_from_spec(spec); spec.loader.exec_module(native)
        package=session.BETA_PACKAGE
        log=('11-08 12:00:00.000 100 200 I ActivityManager: Killing 3086:'+package+'/u0a12: depends on provider com.android.webview\n'
             '11-08 12:00:00.001 100 200 I ActivityManager: Killing 4000:unrelated.notes/u0a15: cached\n'
             '11-08 12:00:00.002 100 200 I ActivityManager: Killing 4001:'+package+'.test/u0a16: cached\n'
             '11-08 12:00:00.003 100 200 I ActivityManager: '+package+' private record text\n'
             '11-08 12:00:00.004 100 200 I WebViewUpdateService: Current WebView package changed: com.android.webview')
        summary=native.system_dependency_log(log)
        self.assertIn('Killing 3086:',summary)
        self.assertIn('WebView package changed',summary)
        self.assertNotIn('unrelated.notes',summary)
        self.assertNotIn(package+'.test',summary)
        self.assertNotIn('private record text',summary)
        self.assertLessEqual(len(native.system_dependency_log(log*500)),8000)
        state='Current WebView package (name, version): (com.android.webview, 113.0)\nNumber of relros started: 2\nNumber of relros finished: 1\nWebView package dirty: true\nprivate document title: unrelated'
        readiness=native.provider_readiness(state)
        self.assertIn('relros finished: 1',readiness)
        self.assertIn('package dirty: true',readiness)
        self.assertNotIn('private document',readiness)
        descriptions=('timestamp=2026-11-08 12:00:00.000 pid=3086 reason=12 (DEPENDENCY DIED)\n'
                      'description=depends on provider com.android.webview/.Provider in dying proc com.android.webview private words\n'
                      'timestamp=2026-11-08 11:59:00.000 reason=4 (CRASH)\ndescription=private record com.private.document')
        result=native.dependency_exit_descriptions(descriptions)
        self.assertIn('com.android.webview/.Provider',result)
        self.assertNotIn('private words',result)
        self.assertNotIn('com.private.document',result)
        self.assertLessEqual(len(native.dependency_exit_descriptions(descriptions*500)),2000)

    def test_gms_lifecycle_signature_excludes_all_free_text_and_unrelated_processes(self):
        spec = importlib.util.spec_from_file_location('native_checks', session.ROOT / 'tools/native-checks.py')
        native = importlib.util.module_from_spec(spec); spec.loader.exec_module(native)
        output=('ACTIVITY MANAGER PROCESS EXIT INFO\nApplicationExitInfo #0:\n'
                'timestamp=2026-11-08 14:10:17.800 pid=123 realUid=1000\n'
                'process=com.google.android.gms.persistent reason=1 (EXIT_SELF) status=0\n'
                'description=unrelated@example.test token=not-for-output\n'
                'ApplicationExitInfo #1:\ntimestamp=2026-11-08 14:00:00.000 pid=999\n'
                'process=com.google.android.gms.other reason=4 (CRASH) status=9\n')
        data=json.loads(native.gms_exit_signature(output))
        self.assertTrue(data['available'])
        self.assertEqual(data['records'],[dict(timestamp='2026-11-08 14:10:17.800',pid=123,reason=1,status=0)])
        self.assertNotIn('unrelated@example.test',native.gms_exit_signature(output))
        self.assertNotIn('not-for-output',native.gms_exit_signature(output))
        self.assertNotIn('realUid',native.gms_exit_signature(output))
        self.assertLessEqual(len(native.gms_exit_signature(output*500)),2000)
        self.assertFalse(json.loads(native.gms_exit_signature('Permission denied'))['available'])
        process=json.loads(native.gms_process_signature('PID NAME\n123 com.google.android.gms.persistent\n999 unrelated.app\n124 com.google.android.gms.persistent.extra'))
        self.assertEqual(process['pids'],[123])
        self.assertFalse(json.loads(native.gms_process_signature('error: offline'))['available'])

    def test_next_suite_requires_main_before_process_or_lock(self):
        spec = importlib.util.spec_from_file_location('native_checks', session.ROOT / 'tools/native-checks.py')
        native = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(native)
        with patch.object(native.session.subprocess, 'Popen') as process, patch.object(native.session, 'locks') as locks:
            for suite in ('ui', 'services', 'contact-photo-choice'):
                with self.assertRaises(SystemExit):
                    native.main(['--suite', suite])
            process.assert_not_called()
            locks.assert_not_called()

    def test_debug_runner_matches_selected_suite_and_exact_manifest_target(self):
        spec = importlib.util.spec_from_file_location('native_checks', session.ROOT / 'tools/native-checks.py')
        native = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(native)
        owner = unittest.mock.Mock()
        apk = Path('/synthetic/test.apk')
        package = 'io.gitlab.maik3531.magnolieorganizer.tablet.beta'
        prefix = 'io.gitlab.maik3531.magnolietabletbeta.'
        normal = prefix + 'NativeTabletInstrumentation'
        cancel = prefix + 'ImportCancellationInstrumentation'
        def manifest(runner, target=package, count=1):
            entry = f'<instrumentation android:name="{runner}" android:targetPackage="{target}"/>'
            return (f'<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="{package}.test">'
                    f'<application android:name="{cancel}"/>{entry * count}</manifest>')
        with patch.object(native.session, 'SDK', Path('/synthetic/android-sdk')):
            for suite in native.SUITES:
                runner = cancel if suite == 'system-cancel' else normal
                owner.command.return_value = manifest(runner)
                self.assertEqual(native.check_test_runner(owner, apk, suite), runner)
                owner.command.assert_called_with(
                    [Path('/synthetic/android-sdk/cmdline-tools/latest/bin/apkanalyzer'), 'manifest', 'print', apk],
                    timeout=30)
                owner.command.return_value = manifest(normal if runner == cancel else cancel)
                with self.assertRaises(RuntimeError):
                    native.check_test_runner(owner, apk, suite)
            for xml in ('<manifest', manifest(cancel, count=0), manifest(cancel, count=2),
                        manifest(cancel + 'Other'), manifest(cancel, package + '.other'),
                        manifest(cancel).replace('.test"', '.other"'),
                        manifest(cancel).replace('android:targetPackage', 'targetPackage')):
                owner.command.return_value = xml
                with self.subTest(xml=xml), self.assertRaises(RuntimeError):
                    native.check_test_runner(owner, apk, 'system-cancel')

    def test_wrong_debug_runner_stops_before_guest_preparation(self):
        spec = importlib.util.spec_from_file_location('native_checks', session.ROOT / 'tools/native-checks.py')
        native = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(native)
        with patch.object(native, 'os'), patch.object(native.session, 'pin_two_cpus'), \
                patch.object(native.session, 'locks'), patch.object(native.session, 'idle'), \
                patch.object(native.session, 'memory_usage', return_value={}), \
                patch.object(native.session, 'Owner') as factory, \
                patch.object(native.session, 'prepare') as prepare, patch.object(native.session, 'run_session') as run, \
                patch.object(Path, 'read_text', side_effect=['0::/', '1024', '100000 100000', '{}', '{}', '{}']), \
                patch.object(native, 'candidate_files', return_value=[Path('app.apk'), Path('test.apk')]), \
                patch.object(native, 'check_test_runner', side_effect=RuntimeError('mismatch')) as check:
            owner = factory.return_value
            owner.state = {}
            self.assertEqual(native.main(['--main-slot-granted', '--suite', 'system-cancel']), 1)
            check.assert_called_once_with(owner, Path('test.apk'), 'system-cancel')
            prepare.assert_not_called()
            run.assert_not_called()
            owner.close.assert_called_once_with()

    def test_next_suite_rejects_stale_source_and_tampered_apks(self):
        spec = importlib.util.spec_from_file_location('native_checks', session.ROOT / 'tools/native-checks.py')
        native = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(native)
        with tempfile.TemporaryDirectory(dir='/tmp/opencode') as temp, patch.object(native, 'ROOT', Path(temp)):
            artifacts = Path(temp) / 'artifacts'
            artifacts.mkdir()
            for name in ('app.apk', 'test.apk'):
                (artifacts / name).write_bytes(b'private fake APK')
            digest = native.hashlib.sha256(b'private fake APK').hexdigest()
            candidate = dict(stale=False, signing='debug only', sourceHash='current',
                applicationId='io.gitlab.maik3531.magnolieorganizer.tablet.beta',
                instrumentationTestOnly=True, apkAssetsVerified=True,
                name='app.apk', testApk='test.apk', sha256=digest, testApkSha256=digest)
            self.assertEqual(len(native.candidate_files(candidate, {'sourceHash': 'current'})), 2)
            for change in ({'stale': True}, {'sourceHash': 'old'}, {'name': '../app.apk'}):
                with self.assertRaises(RuntimeError):
                    native.candidate_files(dict(candidate, **change), {'sourceHash': 'current'})
            (artifacts / 'test.apk').write_bytes(b'tampered')
            with self.assertRaisesRegex(RuntimeError, 'hash mismatch'):
                native.candidate_files(candidate, {'sourceHash': 'current'})

    def test_failure_stops_other_owned_children(self):
        owner, first = self.owner_child()
        second = Process(self.clock, exit=3)
        second.pid += 1
        owner.children.append((second, dict(identity={'pid': second.pid}, pid=second.pid, exit=None)))
        with patch.object(session, 'exact_signal', side_effect=first.send):
            owner.close()
        self.assertTrue(first.reaped and second.reaped)

    def test_lock_conflict_never_starts_process_and_releases_partial_locks(self):
        with tempfile.TemporaryDirectory(dir='/tmp/opencode') as temp:
            a, b = Path(temp) / 'a.lock', Path(temp) / 'b.lock'
            with session.locks([b]), patch.object(session.subprocess, 'Popen') as process:
                with self.assertRaises(RuntimeError):
                    with session.locks([a, b]):
                        process(['never'])
                process.assert_not_called()
                with session.locks([a]):
                    pass
            inode = b.stat().st_ino
            with session.locks([a, b]):
                pass
            self.assertEqual(b.stat().st_ino, inode)

    def test_both_existing_vm_locks_and_heavy_lock_are_required(self):
        opts = session.parser().parse_args(['run', '--vm-root', '/root-vm', '--session-root', '/session-vm'])
        self.assertEqual(set(session.lock_paths(opts)), {Path('/root-vm/sole-vm.lock'), Path('/session-vm/sole-vm.lock'),
            Path('/tmp/opencode/android-build.lock'), Path('/tmp/opencode/native-layout.lock'),
            Path('/tmp/opencode/magnolie-global-heavy.lock')})

    def test_raw_qemu_and_gradle_rejected(self):
        for line in ('12 qemu-system-x86 /usr/bin/qemu-system-x86_64 -m 2048', '15 java java GradleDaemon'):
            owner = session.Owner()
            with patch.object(owner, 'command', side_effect=['', '', line]):
                with self.assertRaises(RuntimeError):
                    session.idle(owner)

    def test_legacy_stale_state_cannot_stop_anything(self):
        with tempfile.TemporaryDirectory(dir='/tmp/opencode') as temp:
            path = Path(temp) / 'state.json'
            path.write_text(json.dumps(dict(ownerPid=1160425, emulatorPid=1160584)))
            with patch.object(session, 'exact_signal') as send:
                with self.assertRaises(RuntimeError):
                    session.live_state(path)
                send.assert_not_called()

    def test_failed_state_write_cannot_skip_wait_and_reap(self):
        owner, child = self.owner_child(stubborn=True)
        owner.state_path = Path('/nonexistent/session.json')
        with patch.object(session.tempfile, 'NamedTemporaryFile', side_effect=OSError('disk full')), patch.object(session, 'exact_signal', side_effect=child.send), contextlib.redirect_stderr(io.StringIO()):
            owner.close()
        self.assertTrue(child.reaped)
        self.assertEqual(owner.state['children'][0]['exit'], -signal.SIGKILL)

    def test_main_timeout_reaps_emulator_and_server_before_releasing_locks(self):
        events=[]
        processes=[]
        def spawn(*args, **kwargs):
            child=Process(self.clock, stubborn=True)
            child.pid += len(processes)
            processes.append(child)
            return child
        def send(expected,sig):
            child=next(p for p in processes if p.pid==expected['pid'])
            return child.send(expected,sig)
        def run(owner,opts):
            owner.spawn(['fake-adb'], 'adb5039')
            child=owner.spawn(['fake-emulator'], 'emulator')
            return owner.wait(child,99999)
        @contextlib.contextmanager
        def locks(_):
            events.append('locked')
            yield
            self.assertTrue(all(p.reaped for p in processes))
            events.append('released-after-reap')
        with patch.object(session,'locks',locks), patch.object(session,'run_session',run), patch.object(session.subprocess,'Popen',spawn), patch.object(session,'identity',side_effect=lambda pid:dict(pid=pid,start='owned')), patch.object(session,'exact_signal',send):
            self.assertEqual(session.main(['run','--main-slot-granted','--runtime','1']),124)
        self.assertEqual(events,['locked','released-after-reap'])
        self.assertEqual(len(processes),2)

    def test_missing_coordination_root_fails_without_starting_child(self):
        with tempfile.TemporaryDirectory(dir='/tmp/opencode') as temp, patch.object(session.subprocess,'Popen') as process:
            with self.assertRaises(FileNotFoundError):
                with session.locks([Path(temp)/'missing-root/sole-vm.lock']):
                    process(['never'])
            process.assert_not_called()


if __name__ == '__main__':
    unittest.main(verbosity=2)
