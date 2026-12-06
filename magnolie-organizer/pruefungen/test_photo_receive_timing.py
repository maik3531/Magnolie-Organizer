"""#753/#935: measurements preserve receiver, backup and context semantics."""
from contextlib import contextmanager
import json
from pathlib import Path
from threading import Event, Thread
from types import SimpleNamespace

import pytest

from photo_receive_timing import PhaseRecorder, PhotoReceiveTiming, install_receive_timing


def test_disabled_probe_never_reads_clock_or_repeats_original_call():
    def forbidden_clock():
        pytest.fail('An inactive probe read the clock')

    probe = PhaseRecorder(clock=forbidden_clock)
    token = object()
    calls = []

    def original(value, *, option):
        calls.append((value, option))
        return token

    assert probe.call('receive', original, token, option=True) is token
    assert calls == [(token, True)]


def test_nested_phases_report_inclusive_and_exclusive_time_separately():
    tick = [0]
    probe = PhaseRecorder(clock=lambda: tick[0])
    probe.start()

    def child():
        tick[0] = 15

    def parent():
        tick[0] = 5
        probe.call('preferences', child)
        tick[0] = 30

    probe.call('publication', parent)
    tick[0] = 40
    report = probe.snapshot()
    assert report['elapsed_ns'] == 40
    outer, inner = (report['phases'][key] for key in ('publication', 'preferences'))
    assert (outer['inclusive_ns'], outer['exclusive_ns']) == (30, 20)
    assert (inner['inclusive_ns'], inner['exclusive_ns']) == (10, 10)
    assert outer['started'] == outer['completed'] == inner['completed'] == 1
    assert outer['active'] == inner['active'] == 0
    assert report['active_spans'] == []


def test_snapshot_accounts_for_active_child_without_counting_it_twice():
    tick = [0]
    probe = PhaseRecorder(clock=lambda: tick[0])
    probe.start()
    captured = []

    def child():
        tick[0] = 20
        captured.append(probe.snapshot())
        tick[0] = 25

    def parent():
        tick[0] = 5
        probe.call('preferences', child)
        tick[0] = 35

    probe.call('publication', parent)
    report = captured[0]
    outer, inner = (report['phases'][key] for key in ('publication', 'preferences'))
    assert (outer['inclusive_ns'], outer['exclusive_ns']) == (20, 5)
    assert (inner['inclusive_ns'], inner['exclusive_ns']) == (15, 15)
    assert outer['completed'] == inner['completed'] == 0
    assert outer['active'] == inner['active'] == 1
    spans = {span['phase']: span for span in report['active_spans']}
    assert spans['publication']['lane'] == spans['preferences']['lane']
    assert spans['preferences']['depth'] == spans['publication']['depth'] + 1
    assert spans['publication']['self_ns'] == 5
    assert spans['preferences']['elapsed_ns'] == 15


def test_parallel_workers_are_not_nested_and_snapshot_does_not_wait_for_them():
    tick = [0]
    probe = PhaseRecorder(clock=lambda: tick[0])
    probe.start()
    entered = [Event(), Event()]
    release = Event()
    captured = []
    failures = []
    reported = Event()

    def work(index):
        entered[index].set()
        assert release.wait(3)

    def run(index):
        try:
            probe.call(('receiver', 'fixture')[index], work, index)
        except BaseException as error:
            failures.append(error)

    def capture():
        try:
            captured.append(probe.snapshot())
        except BaseException as error:
            failures.append(error)
        finally:
            reported.set()

    workers = [Thread(target=run, args=(index,), daemon=True) for index in range(2)]
    observer = Thread(target=capture, daemon=True)
    try:
        workers[0].start()
        assert entered[0].wait(1)
        tick[0] = 10
        workers[1].start()
        assert entered[1].wait(1)
        tick[0] = 20
        observer.start()
        assert reported.wait(1), 'Snapshot waited for a running product call'
        assert not release.is_set()
        report = captured[0]
        assert report['phases']['receiver']['exclusive_ns'] == 20
        assert report['phases']['fixture']['exclusive_ns'] == 10
        spans = report['active_spans']
        assert len(spans) == 2 and len({span['lane'] for span in spans}) == 2
        assert len({span['depth'] for span in spans}) == 1
    finally:
        tick[0] = 30
        release.set()
        for thread in (*workers, observer):
            if thread.ident is not None:
                thread.join(2)
                assert not thread.is_alive()
    assert not failures


def test_return_and_exception_identity_survive_instrumentation():
    tick = [0]
    probe = PhaseRecorder(clock=lambda: tick[0])
    probe.start()
    token = object()
    failure = RuntimeError('synthetic operation failed')
    calls = []

    def original(value, *, fail):
        calls.append((value, fail))
        tick[0] += 7
        if fail:
            raise failure
        return value

    assert probe.call('receive', original, token, fail=False) is token
    with pytest.raises(RuntimeError) as raised:
        probe.call('receive', original, token, fail=True)
    assert raised.value is failure
    assert calls == [(token, False), (token, True)]
    row = probe.snapshot()['phases']['receive']
    assert row['started'] == row['completed'] == 2
    assert row['errors'] == 1 and row['inclusive_ns'] == 14


def test_report_does_not_capture_arguments_return_values_or_exception_text():
    probe = PhaseRecorder(clock=lambda: 0)
    probe.start()
    private = 'PRIVATE-photo-path-device-id-key-and-content'
    payload = {'path': private, 'bytes': private.encode()}

    def success(value):
        return value

    def failure(value):
        raise ValueError(value['path'])

    assert probe.call('publish', success, payload) is payload
    with pytest.raises(ValueError):
        probe.call('publish', failure, payload)
    encoded = json.dumps(probe.snapshot(), sort_keys=True)
    assert private not in encoded
    assert 'ValueError' not in encoded
    assert probe.snapshot()['phases']['publish']['errors'] == 1


def test_freeze_keeps_deadline_snapshot_before_running_call_and_teardown_finish():
    tick = [0]
    clock_allowed = [True]

    def clock():
        assert clock_allowed[0], 'Frozen measurement read a teardown clock'
        return tick[0]

    probe = PhaseRecorder(clock=clock)
    probe.start()
    captured = []
    token = object()

    def publication():
        tick[0] = 12
        captured.append(probe.freeze())
        clock_allowed[0] = False
        tick[0] = 99
        return token

    assert probe.call('publish', publication) is token
    assert probe.call('teardown', lambda: token) is token
    report = probe.snapshot()
    assert report == captured[0]
    assert report['elapsed_ns'] == 12
    assert report['phases']['publish']['completed'] == 0
    assert report['phases']['publish']['active'] == 1
    assert report['active_spans'][0]['elapsed_ns'] == 12
    assert 'teardown' not in report['phases']
    # A caller cannot accidentally mutate the retained evidence.
    captured[0]['phases']['publish']['inclusive_ns'] = -1
    report['active_spans'].clear()
    stable = probe.snapshot()
    assert stable['phases']['publish']['inclusive_ns'] == 12
    assert len(stable['active_spans']) == 1


def test_repeated_phase_aggregates_calls_errors_and_worst_duration():
    tick = [0]
    probe = PhaseRecorder(clock=lambda: tick[0])
    probe.start()

    def checkpoint(duration, fail):
        tick[0] += duration
        if fail:
            raise LookupError('fixture failure')

    probe.call('mapping', checkpoint, 3, False)
    with pytest.raises(LookupError):
        probe.call('mapping', checkpoint, 11, True)
    probe.call('mapping', checkpoint, 5, False)
    row = probe.snapshot()['phases']['mapping']
    assert row['started'] == row['completed'] == 3
    assert row['active'] == 0 and row['errors'] == 1
    assert row['inclusive_ns'] == row['exclusive_ns'] == 19
    assert row['max_ns'] == 11


def test_deadline_report_preserves_pre_cleanup_counts_and_active_phase(tmp_path):
    probe = PhotoReceiveTiming()
    probe.start()
    private = 'PRIVATE-content-received-after-deadline'
    for event in ('chunk_request', 'activity_started', 'status', 'discover'):
        probe.event(event)
    probe.mark('deadline_wait_started')

    def publishing(payload):
        probe.checkpoint(deadline_met=False, automatic_mode=True)
        # Teardown and a later completion cannot rewrite the failing boundary.
        probe.event('saved_message')
        probe.event('activity_ended')
        probe.event('peer_error')
        return payload

    assert probe.call('publish', publishing, private) is private
    probe.call('late_cleanup', lambda: None)
    output = tmp_path / 'photo-receive-timing.json'
    probe.write(output)
    report = json.loads(output.read_text(encoding='utf-8'))
    assert report['limit_seconds'] == 12 and report['deadline_met'] is False
    assert report['checkpoint_reached'] is True
    assert report['deadline_event'] == 'activity_ended'
    assert report['chunk_requests'] == 1 and report['saved_messages'] == 0
    assert report['peer_errors'] == 0
    assert report['activity_started'] == 1 and report['activity_ended'] == 0
    assert report['status_requests'] == report['discover_requests'] == 1
    phase = report['timing']['phases']['publish']
    assert phase['active'] == 1 and phase['completed'] == 0
    timing = report['timing']
    assert timing['events']['chunk_request'] == 1
    assert timing['events'].get('saved_message', 0) == 0
    assert timing['events'].get('activity_ended', 0) == 0
    assert timing['events'].get('peer_error', 0) == 0
    assert report['wait_elapsed_ns'] == timing['elapsed_ns'] - timing['marks_ns']['deadline_wait_started']
    assert 'late_cleanup' not in report['timing']['phases']
    assert private not in output.read_text(encoding='utf-8')


def test_failure_before_deadline_checkpoint_is_not_reported_as_pass_or_timeout(tmp_path):
    probe = PhotoReceiveTiming()
    probe.start()
    probe.event('activity_started')
    output = tmp_path / 'early-failure.json'
    probe.write(output)
    report = json.loads(output.read_text(encoding='utf-8'))
    assert report['deadline_met'] is None
    assert report['checkpoint_reached'] is False
    assert report['timing']['events']['activity_started'] == 1
    probe.event('activity_ended')
    probe.write(output)
    assert json.loads(output.read_text(encoding='utf-8')) == report


def test_installed_wrappers_keep_preference_and_mapping_sync_separate(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'bin'))
    from magnolie_photo_preferences import ProtectedPhotoPreferences
    from magnolie_photo_mappings import ProtectedPhotoMappings

    tick = [0]
    probe = PhaseRecorder(clock=lambda: tick[0])
    preferences = object.__new__(ProtectedPhotoPreferences)
    mappings = object.__new__(ProtectedPhotoMappings)
    token = object()
    calls = []
    actual_sync = ProtectedPhotoPreferences._sync

    def synthetic_sync(owner):
        calls.append(owner)
        tick[0] += 4
        return token

    with monkeypatch.context() as patch:
        patch.setattr(ProtectedPhotoPreferences, '_sync', synthetic_sync)
        install_receive_timing(patch, probe)
        probe.start()
        assert preferences._sync() is token
        assert mappings._sync() is token
        assert calls == [preferences, mappings]
        phases = probe.snapshot()['phases']
        assert set(phases) == {'preferences.sync', 'mappings.sync'}
        for row in phases.values():
            assert row['started'] == row['completed'] == 1
            assert row['inclusive_ns'] == row['exclusive_ns'] == 4
    assert ProtectedPhotoPreferences._sync is actual_sync
    assert '_sync' not in ProtectedPhotoMappings.__dict__


def test_context_measures_enter_and_exit_without_counting_the_body():
    tick = [0]
    probe = PhaseRecorder(clock=lambda: tick[0])
    token = object()
    calls = []

    @contextmanager
    def original():
        calls.append('enter')
        tick[0] += 3
        try:
            yield token
        finally:
            calls.append('exit')
            tick[0] += 5

    probe.start()
    measured = probe.context('backup.saved_file', original())
    assert not calls and not probe.snapshot()['phases']
    with measured as value:
        assert value is token
        tick[0] += 100
        assert calls == ['enter']
        assert probe.snapshot()['active_spans'] == []
    assert calls == ['enter', 'exit']
    report = probe.snapshot()
    assert report['elapsed_ns'] == 108
    assert set(report['phases']) == {'backup.saved_file.enter', 'backup.saved_file.exit'}
    for label, duration in (('enter', 3), ('exit', 5)):
        phase = report['phases']['backup.saved_file.' + label]
        assert phase['started'] == phase['completed'] == 1
        assert phase['errors'] == phase['active'] == 0
        assert phase['inclusive_ns'] == phase['exclusive_ns'] == duration


@pytest.mark.parametrize('suppress', [False, True])
def test_context_preserves_body_exception_identity_traceback_and_suppression(suppress):
    probe = PhaseRecorder(clock=lambda: 0)
    probe.start()
    token = object()
    failure = LookupError('PRIVATE context body')
    body_tracebacks = []
    calls = []

    class Original:
        def __enter__(self):
            calls.append('enter')
            return token

        def __exit__(self, kind, value, traceback):
            calls.append((kind, value, traceback))
            return suppress

    def exercise():
        with probe.context('mapping.lease', Original()) as value:
            assert value is token
            try:
                raise failure
            except LookupError as error:
                body_tracebacks.append(error.__traceback__)
                raise

    if suppress:
        exercise()
    else:
        with pytest.raises(LookupError) as raised:
            exercise()
        assert raised.value is failure
    assert calls == ['enter', (LookupError, failure, body_tracebacks[0])]
    report = probe.snapshot()
    assert report['phases']['mapping.lease.enter']['errors'] == 0
    assert report['phases']['mapping.lease.exit']['errors'] == 0
    assert 'PRIVATE context body' not in json.dumps(report)


@pytest.mark.parametrize('failure_at', ['enter', 'exit'])
def test_context_preserves_enter_and_exit_exceptions_and_never_retries(failure_at):
    probe = PhaseRecorder(clock=lambda: 0)
    probe.start()
    failure = OSError('PRIVATE context failure')
    calls = []

    class Original:
        def __enter__(self):
            calls.append('enter')
            if failure_at == 'enter':
                raise failure
            return self

        def __exit__(self, *exc):
            calls.append(('exit', exc))
            raise failure

    with pytest.raises(OSError) as raised:
        with probe.context('backup.operation', Original()):
            calls.append('body')
    assert raised.value is failure
    expected = ['enter'] if failure_at == 'enter' else ['enter', 'body', ('exit', (None, None, None))]
    assert calls == expected
    report = probe.snapshot()
    phase = report['phases']['backup.operation.' + failure_at]
    assert phase['started'] == phase['completed'] == phase['errors'] == 1
    assert not report['active_spans']
    if failure_at == 'enter':
        assert 'backup.operation.exit' not in report['phases']
    assert 'PRIVATE context failure' not in json.dumps(report)


def test_disabled_context_preserves_exact_exit_result_without_reading_clock():
    def forbidden_clock():
        pytest.fail('A disabled context probe read the clock')

    probe = PhaseRecorder(clock=forbidden_clock)
    token = object()
    exit_result = object()
    exception = RuntimeError('PRIVATE context argument')
    traceback = object()
    calls = []

    class Original:
        def __enter__(self):
            calls.append('enter')
            return token

        def __exit__(self, *args):
            calls.append(args)
            return exit_result

    measured = probe.context('backup.operation', Original())
    assert measured.__enter__() is token
    assert measured.__exit__(RuntimeError, exception, traceback) is exit_result
    assert calls == ['enter', (RuntimeError, exception, traceback)]


def test_freeze_during_context_entry_keeps_the_active_backup_boundary():
    tick = [0]
    probe = PhaseRecorder(clock=lambda: tick[0])
    probe.start()
    captured = []
    token = object()

    @contextmanager
    def original():
        tick[0] = 12
        captured.append(probe.freeze())
        tick[0] = 30
        yield token
        tick[0] = 40

    def backup():
        tick[0] = 2
        with probe.context('backup.saved_file', original()) as value:
            assert value is token

    probe.call('backup.save', backup)
    report = probe.snapshot()
    assert report == captured[0]
    assert report['elapsed_ns'] == 12
    phases = report['phases']
    assert phases['backup.save']['active'] == phases['backup.saved_file.enter']['active'] == 1
    assert phases['backup.save']['exclusive_ns'] == 2
    assert phases['backup.saved_file.enter']['exclusive_ns'] == 10
    assert phases['backup.save']['completed'] == phases['backup.saved_file.enter']['completed'] == 0
    assert 'backup.saved_file.exit' not in phases
    assert [span['phase'] for span in report['active_spans']] == ['backup.save', 'backup.saved_file.enter']


@pytest.mark.parametrize('result_kind', ['confirmed', 'unconfirmed', 'truthy', 'missing', 'error'])
def test_installed_end_probe_counts_only_explicit_success_and_preserves_return(monkeypatch, result_kind):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'bin'))
    from magnolie_file_desktop_connection import NativePhotoAlbumWorker

    probe = PhaseRecorder(clock=lambda: 0)
    worker = object.__new__(NativePhotoAlbumWorker)
    failure = RuntimeError('PRIVATE END failure')
    result = object() if result_kind == 'missing' else SimpleNamespace(
        run_ended={'confirmed': True, 'truthy': 1}.get(result_kind, False))
    calls = []
    original = NativePhotoAlbumWorker._end_source

    def synthetic_end(owner):
        calls.append(owner)
        if result_kind == 'error':
            raise failure
        return result

    with monkeypatch.context() as patch:
        patch.setattr(NativePhotoAlbumWorker, '_end_source', synthetic_end)
        install_receive_timing(patch, probe)
        probe.start()
        if result_kind == 'error':
            with pytest.raises(RuntimeError) as raised:
                worker._end_source()
            assert raised.value is failure
        else:
            assert worker._end_source() is result
    assert calls == [worker]
    assert NativePhotoAlbumWorker._end_source is original
    report = probe.snapshot()
    assert report['events'].get('source_end_confirmed', 0) == int(result_kind == 'confirmed')
    assert ('source_end_confirmed' in report['marks_ns']) == (result_kind == 'confirmed')
    assert 'PRIVATE END failure' not in json.dumps(report)


@pytest.mark.parametrize('fail', [False, True])
def test_installed_backup_probe_distinguishes_entry_from_successful_return(monkeypatch, fail):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'bin'))
    from magnolie_file_desktop_connection import NativePhotoAlbumWorker

    probe = PhaseRecorder(clock=lambda: 0)
    worker = object.__new__(NativePhotoAlbumWorker)
    token = object()
    failure = RuntimeError('PRIVATE backup failure')
    observed = []
    original = NativePhotoAlbumWorker._backup_completed_versions

    def synthetic_backup(owner):
        observed.append((owner, probe.snapshot()))
        if fail:
            raise failure
        return token

    with monkeypatch.context() as patch:
        patch.setattr(NativePhotoAlbumWorker, '_backup_completed_versions', synthetic_backup)
        install_receive_timing(patch, probe)
        probe.start()
        if fail:
            with pytest.raises(RuntimeError) as raised:
                worker._backup_completed_versions()
            assert raised.value is failure
        else:
            assert worker._backup_completed_versions() is token
    assert len(observed) == 1 and observed[0][0] is worker
    entered = observed[0][1]
    assert entered['events']['backup_started'] == 1
    assert entered['events'].get('backup_returned', 0) == 0
    assert entered['phases']['worker.backup_completed_versions']['active'] == 1
    assert NativePhotoAlbumWorker._backup_completed_versions is original
    report = probe.snapshot()
    assert report['events']['backup_started'] == 1
    assert report['events'].get('backup_returned', 0) == int(not fail)
    phase = report['phases']['worker.backup_completed_versions']
    assert phase['started'] == phase['completed'] == 1
    assert phase['errors'] == int(fail)
    assert 'PRIVATE backup failure' not in json.dumps(report)


def test_installed_backup_context_executes_original_generator_once_and_restores_it(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'bin'))
    from magnolie_media_backups import NativeMediaBackups

    probe = PhaseRecorder(clock=lambda: 0)
    owner = object.__new__(NativeMediaBackups)
    token = object()
    calls = []
    original = NativeMediaBackups._saved_file

    @contextmanager
    def synthetic_saved_file(instance, mapping, current):
        calls.append(('enter', instance, mapping, current))
        try:
            yield token
        finally:
            calls.append('exit')

    mapping, current = object(), object()
    with monkeypatch.context() as patch:
        patch.setattr(NativeMediaBackups, '_saved_file', synthetic_saved_file)
        install_receive_timing(patch, probe)
        probe.start()
        manager = owner._saved_file(mapping, current)
        assert not calls
        with manager as value:
            assert value is token
        assert calls == [('enter', owner, mapping, current), 'exit']
    assert NativeMediaBackups._saved_file is original
    phases = probe.snapshot()['phases']
    assert set(phases) == {'backup.saved_file.enter', 'backup.saved_file.exit'}
    assert all(row['started'] == row['completed'] == 1 for row in phases.values())


def test_installed_backup_and_codec_aliases_count_actual_calls_without_double_wrapping(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'bin'))
    import magnolie_media_backups as backups
    import magnolie_media_backup_codec as codec

    probe = PhaseRecorder(clock=lambda: 0)
    token = object()
    calls = []
    originals = (backups.verify_raw, backups.copy_unique, codec.verify_raw)

    def verify(*args, **kwargs):
        calls.append(('verify', args, kwargs))
        return token

    def copy(*args, **kwargs):
        calls.append(('copy', args, kwargs))
        assert codec.verify_raw(token, candidate=True) is token
        return token

    with monkeypatch.context() as patch:
        patch.setattr(backups, 'verify_raw', verify)
        patch.setattr(codec, 'verify_raw', verify)
        patch.setattr(backups, 'copy_unique', copy)
        install_receive_timing(patch, probe)
        probe.start()
        assert backups.verify_raw(token, candidate=False) is token
        assert backups.copy_unique(token, mode=token) is token
    assert (backups.verify_raw, backups.copy_unique, codec.verify_raw) == originals
    assert calls == [
        ('verify', (token,), {'candidate': False}),
        ('copy', (token,), {'mode': token}),
        ('verify', (token,), {'candidate': True}),
    ]
    phases = probe.snapshot()['phases']
    assert set(phases) == {'backup.verify_raw', 'backup.copy_unique', 'backup.codec_verify_raw'}
    assert all(row['started'] == row['completed'] == 1 for row in phases.values())


def test_backup_report_freezes_confirmed_end_and_active_guard_before_late_completion(tmp_path):
    probe = PhotoReceiveTiming()
    tick = [0]
    probe._clock = lambda: tick[0]
    probe.start()
    probe.mark('deadline_wait_started')
    for name in ('activity_started', 'chunk_request', 'saved_message', 'end_request',
                 'end_response_dispatched', 'source_end_confirmed', 'backup_started'):
        probe.event(name)

    def guarded_copy():
        tick[0] = 12_000_000_000
        probe.checkpoint(deadline_met=False, automatic_mode=True)
        tick[0] = 30_000_000_000
        probe.event('backup_returned')
        probe.event('activity_ended')

    def save():
        tick[0] = 2_000_000_000
        probe.call('backup.copy_permit_current', guarded_copy)

    probe.call('backup.save', save)
    output = tmp_path / 'backup-checkpoint.json'
    probe.write(output)
    report = json.loads(output.read_text(encoding='utf-8'))
    assert report['format'] == 2 and report['issue'] == 935
    assert report['related_issues'] == [753, 921]
    assert report['limit_seconds'] == 12 and report['deadline_met'] is False
    assert report['checkpoint_reached'] is True and report['wait_elapsed_ns'] == 12_000_000_000
    for name in ('end_requests', 'end_responses_dispatched', 'source_end_confirmed', 'backup_started'):
        assert report[name] == 1
    assert report['saved_messages'] == report['chunk_requests'] == 1
    assert report['backup_returned'] == report['activity_ended'] == report['peer_errors'] == 0
    phases = report['timing']['phases']
    assert phases['backup.save']['active'] == phases['backup.copy_permit_current']['active'] == 1
    assert phases['backup.save']['exclusive_ns'] == 2_000_000_000
    assert phases['backup.copy_permit_current']['exclusive_ns'] == 10_000_000_000
    assert [span['phase'] for span in report['timing']['active_spans']] == ['backup.save', 'backup.copy_permit_current']
