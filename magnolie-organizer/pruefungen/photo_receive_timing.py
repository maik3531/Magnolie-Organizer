"""Opt-in, test-only receive/backup measurements for #753/#935.

Only fixed phase names, counts and monotonic durations are recorded. Arguments,
results, exception text, paths, peer identifiers and photo contents are not kept.
No product getter/lock is used to capture a running call. Inclusive times overlap;
even exclusive times from different threads must not be added as wall time.
"""
from copy import deepcopy
from dataclasses import dataclass
from functools import wraps
import json
from pathlib import Path
import threading
import time


@dataclass
class _Span:
    phase: str
    started_ns: int
    children_ns: int = 0


class _MeasuredContext:
    """Measure actual context entry/exit, never the suspended with-body."""

    def __init__(self, recorder, phase, context):
        self._recorder, self._phase, self._context = recorder, phase, context

    def __enter__(self):
        return self._recorder.call(self._phase + '.enter', self._context.__enter__)

    def __exit__(self, *exc):
        return self._recorder.call(self._phase + '.exit', self._context.__exit__, *exc)


class PhaseRecorder:
    """One measurement window, with thread-local nesting and a frozen cutoff."""

    def __init__(self, clock=time.perf_counter_ns):
        self._clock = clock
        self._lock = threading.Lock()
        self._enabled = False
        self._started_ns = None
        self._phases = {}
        self._stacks = {}
        self._lanes = {}
        self._marks = {}
        self._events = {}
        self._frozen = None

    def start(self):
        with self._lock:
            if self._started_ns is not None:
                raise RuntimeError('measurement window already started')
            self._started_ns = self._clock()
            self._enabled = True

    def mark(self, phase):
        with self._lock:
            if self._enabled and phase not in self._marks:
                self._marks[phase] = self._clock() - self._started_ns

    def event(self, name):
        with self._lock:
            if self._enabled:
                self._events[name] = self._events.get(name, 0) + 1
                if name not in self._marks:
                    self._marks[name] = self._clock() - self._started_ns

    def call(self, phase, function, *args, **kwargs):
        if not self._enabled:
            return function(*args, **kwargs)
        thread = threading.get_ident()
        with self._lock:
            if self._enabled:
                stack = self._stacks.setdefault(thread, [])
                self._lanes.setdefault(thread, len(self._lanes) + 1)
                span = _Span(phase, self._clock())
                stack.append(span)
                row = self._phases.setdefault(phase, dict(started=0, completed=0,
                    errors=0, active=0, inclusive_ns=0, exclusive_ns=0, max_ns=0))
                row['started'] += 1
            else:
                span = None
        # Neither the original call nor its I/O runs under the recorder lock.
        if span is None:
            return function(*args, **kwargs)
        failed = False
        try:
            return function(*args, **kwargs)
        except BaseException:
            failed = True
            raise
        finally:
            with self._lock:
                if self._enabled:
                    elapsed = self._clock() - span.started_ns
                    stack.pop()
                    if stack:
                        stack[-1].children_ns += elapsed
                    row['completed'] += 1
                    row['errors'] += int(failed)
                    row['inclusive_ns'] += elapsed
                    row['exclusive_ns'] += elapsed - span.children_ns
                    row['max_ns'] = max(row['max_ns'], elapsed)

    def context(self, phase, context):
        return _MeasuredContext(self, phase, context)

    def _snapshot_locked(self):
        now = self._clock() if self._started_ns is not None else None
        rows = deepcopy(self._phases)
        active = []
        for thread, stack in self._stacks.items():
            for depth, span in enumerate(stack):
                elapsed = now - span.started_ns
                child = now - stack[depth + 1].started_ns if depth + 1 < len(stack) else 0
                own = elapsed - span.children_ns - child
                row = rows[span.phase]
                row['active'] += 1
                row['inclusive_ns'] += elapsed
                row['exclusive_ns'] += own
                row['max_ns'] = max(row['max_ns'], elapsed)
                active.append(dict(lane=self._lanes[thread], depth=depth,
                    phase=span.phase, elapsed_ns=elapsed, self_ns=own))
        return dict(elapsed_ns=None if now is None else now - self._started_ns,
            phases=rows, active_spans=active, marks_ns=dict(self._marks), events=dict(self._events))

    def snapshot(self):
        with self._lock:
            return deepcopy(self._frozen) if self._frozen is not None else self._snapshot_locked()

    def freeze(self):
        with self._lock:
            if self._frozen is None:
                self._frozen = self._snapshot_locked()
                self._enabled = False
            return deepcopy(self._frozen)


class PhotoReceiveTiming(PhaseRecorder):
    def __init__(self):
        super().__init__()
        self.report = None

    def checkpoint(self, *, deadline_met, automatic_mode):
        # Call before an assertion can enter fixture cleanup. Do not call
        # session.snapshot(), receiver.progress(), or any authority check here.
        snapshot = self.freeze()
        events = snapshot['events']
        wait_started = snapshot['marks_ns'].get('deadline_wait_started')
        self.report = dict(format=2, issue=935, related_issues=[753, 921], scope='synthetic-wifi-photo-receive',
            clock='perf_counter_ns', limit_seconds=12, checkpoint_reached=True,
            deadline_event='activity_ended', deadline_met=deadline_met,
            wait_elapsed_ns=None if wait_started is None else snapshot['elapsed_ns'] - wait_started,
            automatic_mode=automatic_mode, chunk_requests=events.get('chunk_request', 0),
            saved_messages=events.get('saved_message', 0), peer_errors=events.get('peer_error', 0),
            end_requests=events.get('end_request', 0),
            end_responses_dispatched=events.get('end_response_dispatched', 0),
            source_end_confirmed=events.get('source_end_confirmed', 0),
            backup_started=events.get('backup_started', 0), backup_returned=events.get('backup_returned', 0),
            activity_started=events.get('activity_started', 0), activity_ended=events.get('activity_ended', 0),
            status_requests=events.get('status', 0), discover_requests=events.get('discover', 0), timing=snapshot)

    def write(self, output):
        if self.report is None:
            # An earlier failure must not appear as a completed deadline probe.
            self.report = dict(format=2, issue=935, related_issues=[753, 921], scope='synthetic-wifi-photo-receive',
                clock='perf_counter_ns', limit_seconds=12, deadline_event='activity_ended', deadline_met=None,
                checkpoint_reached=False, timing=self.freeze())
        Path(output).write_text(json.dumps(self.report, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def install_receive_timing(monkeypatch, recorder):
    """Wrap exact methods for this fixture; preserve original calls/exceptions."""
    from magnolie_file_desktop_connection import NativeDesktopFileConnection, NativePhotoAlbumWorker
    from magnolie_file_receive import NativeFileReceiveOperation
    from magnolie_photo_preferences import ProtectedPhotoPreferences
    from magnolie_photo_mappings import ProtectedPhotoMappings
    from magnolie_media_backups import NativeMediaBackups, NativeMediaBackupLocations
    from magnolie_media_retention import NativeMediaBackupCopyPermit, NativeMediaRetention
    import magnolie_media_backups as backup_module
    import magnolie_media_backup_codec as codec_module
    import test_file_desktop_album_worker as peer_fixture
    from test_media_transport import PeerWire

    points = [
        (NativeDesktopFileConnection, '_receive_chunk', 'connection.receive_chunk'),
        (NativeDesktopFileConnection, 'accept_pending_offer', 'connection.accept_pending_offer'),
        (NativeDesktopFileConnection, 'review_pending_photos', 'connection.review_pending_photos'),
        (NativeDesktopFileConnection, 'request_next_chunk', 'connection.request_next_chunk'),
        (NativeDesktopFileConnection, 'publish_received', 'connection.publish_received'),
        (NativeDesktopFileConnection, '_commit_saved_media', 'connection.commit_saved_media'),
        (NativeDesktopFileConnection, '_receive_binding', 'connection.receive_binding'),
        (NativeDesktopFileConnection, '_receiving_policy', 'connection.receiving_policy'),
        (NativeDesktopFileConnection, '_verify_catalog_witness', 'connection.catalog_witness'),
        (NativeDesktopFileConnection, 'finish_saved_receive', 'connection.finish_saved_receive'),
        (NativeFileReceiveOperation, 'receive_chunk_message', 'receiver.receive_chunk'),
        (NativeFileReceiveOperation, 'publish_completed', 'receiver.publish_completed'),
        (NativeFileReceiveOperation, 'commit_saved_receipts', 'receiver.commit_saved_receipts'),
        (NativeFileReceiveOperation, 'saved_receipt_message', 'receiver.saved_receipt_message'),
        (ProtectedPhotoPreferences, 'read', 'preferences.read'),
        (ProtectedPhotoPreferences, '_sync', 'preferences.sync'),
        (ProtectedPhotoMappings, 'checkpoint', 'mappings.checkpoint'),
        (ProtectedPhotoMappings, 'validate_availability', 'mappings.validate_availability'),
        (ProtectedPhotoMappings, '_sync', 'mappings.sync'),
        (NativePhotoAlbumWorker, '_wait', 'worker.wait_and_call'),
        (NativePhotoAlbumWorker, '_end_source', 'worker.end_source'),
        (NativePhotoAlbumWorker, '_backup_completed_versions', 'worker.backup_completed_versions'),
        (NativePhotoAlbumWorker, '_require_book', 'worker.require_book'),
        (NativeMediaBackups, '__init__', 'backup.init'),
        (NativeMediaBackups, 'save_from_mappings', 'backup.save'),
        (NativeMediaBackups, '_current', 'backup.current'),
        (NativeMediaBackups, '_require_native', 'backup.native_guard'),
        (NativeMediaBackups, '_verify', 'backup.catalog_verify'),
        (NativeMediaBackups, '_commit', 'backup.commit'),
        (NativeMediaBackups, '_ensure_native_owner', 'backup.native_owner'),
        (NativeMediaBackups, '_record', 'backup.record'),
        (NativeMediaBackups, '_verify_object', 'backup.object_verify'),
        (NativeMediaBackups, 'close', 'backup.close'),
        (NativeMediaBackupLocations, '__init__', 'backup.locations_init'),
        (NativeMediaBackupLocations, 'read', 'backup.locations_read'),
        (NativeMediaBackupLocations, 'choose', 'backup.locations_choose'),
        (NativeMediaBackupCopyPermit, 'require_current', 'backup.copy_permit_current'),
        (NativeMediaRetention, 'saved_book_version', 'retention.saved_book_version'),
        (NativeMediaRetention, '_read', 'retention.read'),
        (NativeMediaRetention, '_book_file', 'retention.book_file'),
        (PeerWire, 'receive', 'peer.receive'),
        (PeerWire, 'send', 'peer.deliver'),
    ]
    # Resolve inherited _sync before patching either class; otherwise the
    # mapping sync would also be counted as a preference sync.
    originals = [(owner, name, label, getattr(owner, name)) for owner, name, label in points]
    for owner, name, label, original in originals:
        def make_wrapper(owner, label, original):
            @wraps(original)
            def measured(self, *args, **kwargs):
                if type(self) is not owner:
                    return original(self, *args, **kwargs)
                if label == 'worker.backup_completed_versions':
                    recorder.event('backup_started')
                result = recorder.call(label, original, self, *args, **kwargs)
                if label == 'worker.backup_completed_versions':
                    # A returned loop may also have had no versions to save.
                    # Product success remains the original test's assertion.
                    recorder.event('backup_returned')
                elif label == 'worker.end_source' and getattr(result, 'run_ended', False) is True:
                    recorder.event('source_end_confirmed')
                return result
            return measured
        monkeypatch.setattr(owner, name, make_wrapper(owner, label, original))
    context_points = [
        (NativeMediaBackups, '_operation', 'backup.operation'),
        (NativeMediaBackups, '_saved_file', 'backup.saved_file'),
        (ProtectedPhotoMappings, 'saved_record_lease', 'mappings.saved_record_lease'),
        (NativeMediaRetention, 'active_copy_permit', 'backup.active_copy_permit'),
    ]
    for owner, name, label in context_points:
        def make_context_wrapper(owner, label, original):
            @wraps(original)
            def measured(self, *args, **kwargs):
                context = original(self, *args, **kwargs)
                return recorder.context(label, context) if type(self) is owner else context
            return measured
        monkeypatch.setattr(owner, name, make_context_wrapper(owner, label, getattr(owner, name)))
    # Patch only these module-local aliases, not global filesystem/SQLite calls.
    # copy_unique calls the codec's own verify_raw; keep that nested work visible.
    functions = [
        (backup_module, 'verify_raw', 'backup.verify_raw'),
        (backup_module, 'copy_unique', 'backup.copy_unique'),
        (codec_module, 'verify_raw', 'backup.codec_verify_raw'),
    ]
    for owner, name, label in functions:
        def make_function_wrapper(label, original):
            @wraps(original)
            def measured(*args, **kwargs):
                return recorder.call(label, original, *args, **kwargs)
            return measured
        monkeypatch.setattr(owner, name, make_function_wrapper(label, getattr(owner, name)))
    # Only the synthetic peer's local select alias; no global socket/I/O hook.
    original_select = peer_fixture.select
    monkeypatch.setattr(peer_fixture, 'select',
        lambda *args, **kwargs: recorder.call('peer.wait_readable', original_select, *args, **kwargs))
