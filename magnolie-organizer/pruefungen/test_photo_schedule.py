"""No sleeps, background workers, personal settings or automatic filesystem I/O."""
from dataclasses import replace
from pathlib import Path
import sys
from threading import Event
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
from magnolie_file_transfer import NativeTransferBinding, TransferError
from magnolie_photo_schedule import NativePhotoRun, NativePhotoSyncScope, PhotoSyncSchedule


class Fixture:
    def __init__(self):
        self.now = 100
        self.scope = NativePhotoSyncScope(NativeTransferBinding("sender_fixture_01", "receiver_fixture_01",
            "d" * 64, "e" * 64, "f" * 64, "0" * 64), "a" * 64, object())
        self.reads = 0
        self.schedule = PhotoSyncSchedule(self.current, lambda: self.now)

    def current(self):
        self.reads += 1
        return self.scope


def test_manual_default_does_not_read_sources_or_schedule_anything_and_sync_now_reuses_progress():
    f = Fixture()
    assert f.schedule.mode == "manual" and f.schedule.active is None and f.reads == 0
    assert f.schedule.cancellation_requested(None)
    f.schedule.hint_changed()
    assert f.schedule.take_due() is None and f.reads == 0
    run = f.schedule.request_now()
    assert run.trigger == "manual" and f.schedule.active is run
    assert f.schedule.request_now() is run
    assert not f.schedule.cancellation_requested(run)
    assert f.schedule.finished(run)
    assert f.schedule.take_due() is None and f.schedule.active is None


def test_explicit_automatic_runs_are_bounded_coalesced_and_never_overlap():
    f = Fixture()
    f.schedule.set_mode("automatic")
    first = f.schedule.take_due()
    assert first.trigger == "automatic"
    for _ in range(20):
        f.schedule.hint_changed()
        assert f.schedule.take_due() is None and f.schedule.request_now() is first
    assert f.schedule.finished(first)
    assert f.schedule.take_due() is None
    f.now += 999
    assert f.schedule.take_due() is None
    f.now += 1
    second = f.schedule.take_due()
    assert second is not first and f.schedule.active is second
    assert f.schedule.finished(second)
    f.now += PhotoSyncSchedule.INTERVAL_MS - 1
    assert f.schedule.take_due() is None
    f.now += 1
    assert f.schedule.take_due() is not None


def test_automatic_to_manual_stops_repeats_without_resetting_or_cancelling_accepted_work():
    f = Fixture()
    f.schedule.set_mode("automatic")
    run = f.schedule.take_due()
    original = run.scope
    f.schedule.hint_changed()
    f.schedule.set_mode("manual")
    assert f.schedule.active is run and not f.schedule.cancellation_requested(run)
    assert run.scope is original
    assert f.schedule.finished(run)
    f.now += 10 * PhotoSyncSchedule.INTERVAL_MS
    f.schedule.hint_changed()
    assert f.schedule.take_due() is None
    assert f.schedule.request_now().trigger == "manual"


def test_offline_revocation_scope_changes_request_cancel_but_hold_active_until_real_worker_end():
    for change in ("offline", "owner", "key", "permission", "source", "destination"):
        f = Fixture()
        f.schedule.set_mode("automatic")
        run = f.schedule.take_due()
        old = f.scope
        if change == "offline":
            f.scope = None
        elif change == "owner":
            f.scope = replace(old, owner=object())
        elif change == "source":
            f.scope = replace(old, source_epoch="b" * 64)
        else:
            field = {"key": "sender_identity_sha256", "permission": "permission_epoch", "destination": "destination_token"}[change]
            f.scope = replace(old, binding=replace(old.binding, **{field: "b" * 64}))
        assert f.schedule.cancellation_requested(run)
        assert f.schedule.take_due() is None and f.schedule.active is run
        assert f.schedule.request_now() is run  # The caller displays cancellation/progress, not a second run.
        assert f.schedule.finished(run)
        if change == "offline":
            f.now += PhotoSyncSchedule.INTERVAL_MS
            assert f.schedule.take_due() is None
            with pytest.raises(TransferError, match="not_ready"):
                f.schedule.request_now()
            f.scope = old
            assert f.schedule.take_due() is not None


def test_forged_duplicate_and_late_end_callbacks_cannot_release_another_native_run():
    f = Fixture()
    first = f.schedule.request_now()
    forged = NativePhotoRun(first.id, first.scope, first.trigger)
    assert not f.schedule.finished(forged) and f.schedule.active is first
    assert f.schedule.cancellation_requested(forged)
    assert f.schedule.finished(first) and not f.schedule.finished(first)
    second = f.schedule.request_now()
    assert not f.schedule.finished(first) and f.schedule.active is second


def test_close_requests_cancellation_but_does_not_fabricate_worker_completion():
    f = Fixture()
    run = f.schedule.request_now()
    f.schedule.close()
    assert f.schedule.active is run and f.schedule.cancellation_requested(run)
    with pytest.raises(TransferError, match="closed"):
        f.schedule.request_now()
    assert f.schedule.finished(run) and f.schedule.active is None
    assert not f.schedule.finished(run)


def test_invalid_modes_and_monotonic_clock_rollback_do_not_enable_background_work():
    f = Fixture()
    for mode in (True, "auto", None, ""):
        with pytest.raises(TransferError, match="invalid_mode"):
            f.schedule.set_mode(mode)
    assert f.schedule.mode == "manual"
    run = f.schedule.request_now()
    f.now -= 1
    with pytest.raises(TransferError, match="clock_changed"):
        f.schedule.finished(run)
    assert f.schedule.active is run


def test_scoped_change_is_credited_once_after_actual_worker_end():
    f = Fixture()
    owner = object()
    f.schedule.set_mode("automatic")
    first = f.schedule.take_due()
    for _ in range(3):
        f.schedule.hint_changed(change_owner=owner)
    assert f.schedule.take_due(change_owner=owner) is None
    assert f.schedule.finished(first)
    f.now += PhotoSyncSchedule.DEBOUNCE_MS
    assert f.schedule.take_due(change_owner=object()) is None
    next_run = f.schedule.take_due(change_owner=owner)
    assert next_run.scope is first.scope and next_run.change_owner is owner
    assert f.schedule.finished(next_run)
    f.now += PhotoSyncSchedule.INTERVAL_MS
    assert f.schedule.take_due(change_owner=owner) is None
    assert f.schedule.take_due().change_owner is None


@pytest.mark.parametrize("part", ["owner", "source_epoch", "binding"])
def test_source_hint_cannot_advance_a_different_reader_policy_or_grant(part):
    f = Fixture()
    f.schedule.set_mode("automatic")
    assert f.schedule.finished(f.schedule.take_due())
    old = f.scope
    f.schedule.hint_changed(scope=old)
    replacements = {"owner": object(), "source_epoch": "b" * 64,
                    "binding": replace(old.binding, permission_epoch="c" * 64)}
    f.scope = replace(old, **{part: replacements[part]})
    f.now += PhotoSyncSchedule.DEBOUNCE_MS
    assert f.schedule.take_due() is None
    f.now += PhotoSyncSchedule.INTERVAL_MS - PhotoSyncSchedule.DEBOUNCE_MS
    assert f.schedule.take_due().scope is f.scope


def test_current_source_hint_coalesces_during_a_worker_and_waits_for_its_exact_end():
    f = Fixture()
    f.schedule.set_mode("automatic")
    first = f.schedule.take_due()
    f.schedule.hint_changed(scope=first.scope)
    f.now += PhotoSyncSchedule.DEBOUNCE_MS
    f.schedule.hint_changed(scope=replace(first.scope))
    assert f.schedule.take_due() is None and not f.schedule.cancellation_requested(first)
    assert f.schedule.finished(first)
    active_scope = f.scope
    f.scope = None  # The current reader is temporarily busy.
    assert f.schedule.take_due() is None
    f.scope = active_scope
    next_run = f.schedule.take_due()
    assert next_run is not first and next_run.scope is active_scope
    assert f.schedule.finished(next_run)
    f.now += PhotoSyncSchedule.DEBOUNCE_MS
    assert f.schedule.take_due() is None


def test_source_hint_does_not_change_manual_mode_or_survive_switching_through_manual():
    f = Fixture()
    f.schedule.hint_changed(scope=f.scope)
    assert f.reads == 0 and f.schedule.take_due() is None
    f.schedule.set_mode("automatic")
    assert f.schedule.finished(f.schedule.take_due())
    f.schedule.hint_changed(scope=f.scope)
    f.schedule.set_mode("manual")
    f.schedule.set_mode("automatic")
    assert f.schedule.finished(f.schedule.take_due())
    f.now += PhotoSyncSchedule.DEBOUNCE_MS
    assert f.schedule.take_due() is None


def _queued_watch(f, current, *, watch=None, media_type="images"):
    f.schedule.hint_changed(scope=f.scope, media_type=media_type,
                            source_watch=watch if watch is not None else object(), watch_current=current)


def _after_initial_scan():
    f = Fixture()
    f.scope = replace(f.scope, source_intent=object())
    f.schedule.set_mode("automatic")
    assert f.schedule.finished(f.schedule.take_due())
    return f


def test_busy_watch_waits_for_the_original_reader_not_for_an_interval_or_a_new_hint():
    f = _after_initial_scan()
    states = iter([None, True])
    watch = object()
    _queued_watch(f, lambda: next(states), watch=watch)
    f.now += PhotoSyncSchedule.DEBOUNCE_MS - 1
    _queued_watch(f, lambda: pytest.fail("duplicate replaced the watch"), watch=watch)
    assert f.schedule.take_due() is None
    f.now += 1
    assert f.schedule.take_due() is None
    run = f.schedule.take_due()
    assert run.scope is f.scope and f.schedule.finished(run)
    f.now += PhotoSyncSchedule.DEBOUNCE_MS
    assert f.schedule.take_due() is None


def test_stale_image_watch_does_not_consume_a_live_video_hint():
    f = _after_initial_scan()
    _queued_watch(f, lambda: False)
    _queued_watch(f, lambda: True, media_type="video")
    f.now += PhotoSyncSchedule.DEBOUNCE_MS
    run = f.schedule.take_due()
    assert f.schedule.finished(run)
    assert f.schedule.take_due() is None


def test_same_settings_with_new_intent_cannot_inherit_debounced_hint():
    f = _after_initial_scan()
    _queued_watch(f, lambda: pytest.fail("consulted a previous reader"))
    f.scope = replace(f.scope, source_intent=object())
    f.now += PhotoSyncSchedule.DEBOUNCE_MS
    assert f.schedule.take_due() is None
    f.now += PhotoSyncSchedule.INTERVAL_MS - PhotoSyncSchedule.DEBOUNCE_MS
    assert f.schedule.take_due().scope is f.scope


@pytest.mark.parametrize("event", ["manual", "close", "replacement", "non_boolean", "nested_run"])
def test_watch_callback_must_not_advance_a_displaced_owner(event):
    f = _after_initial_scan()
    nested = []

    def current():
        if event == "manual":
            f.schedule.set_mode("manual")
        elif event == "close":
            f.schedule.close()
        elif event == "replacement":
            _queued_watch(f, lambda: True)
        elif event == "non_boolean":
            return 1
        else:
            nested.append(f.schedule.request_now())
        return True

    _queued_watch(f, current)
    f.now += PhotoSyncSchedule.DEBOUNCE_MS
    assert f.schedule.take_due() is None, "displaced watch started an automatic run"
    if event == "nested_run":
        assert f.schedule.active is nested[0] and f.schedule.finished(nested[0])
    assert f.schedule.active is None
    if event == "replacement":
        f.now += PhotoSyncSchedule.DEBOUNCE_MS - 1
        assert f.schedule.take_due() is None
        f.now += 1
        assert f.schedule.take_due().scope is f.scope


@pytest.mark.parametrize("automatic", [False, True])
def test_scope_callback_must_not_replace_a_concurrently_admitted_manual_run(automatic):
    f = Fixture()
    nested = []

    def current():
        f.schedule._current_scope = f.current
        nested.append(f.schedule.request_now())
        return f.scope

    f.schedule._current_scope = current
    if automatic:
        f.schedule.set_mode("automatic")
        assert f.schedule.take_due() is None, "stale scope started a parallel automatic run"
    else:
        assert f.schedule.request_now() is nested[0], "stale scope replaced a manual run"
    assert f.schedule.active is nested[0] and f.schedule.finished(nested[0])


@pytest.mark.parametrize("private_media", [False, True])
def test_native_receive_hint_expires_when_identical_settings_are_renegotiated(private_media):
    from magnolie_file_desktop_connection import NativePhotoDesktopSession
    from magnolie_media_sync import create
    from magnolie_media_transport import NativeMediaIntent

    f = Fixture()
    media_settings = create("11111111-1111-4111-8111-111111111111")
    token = NativeMediaIntent(media_settings)
    transport = SimpleNamespace(
        requires_safe_return=lambda: False,
        intent_for=lambda kind, to_phone=False: token if kind == "images" and not to_phone else None,
    )
    connection = SimpleNamespace(
        _media_support=object() if private_media else None, _media_transport=transport,
        _media_sending_state={}, _media_receiving_state={"photos": True}, _status_changed=None, _closed=Event(),
        _private_automatic_output=lambda: None, _private_receive_kinds=lambda: ("images",),
        _receiving_policy=lambda **_: SimpleNamespace(policy=SimpleNamespace(pending_automatic_receive=None)),
        _receive_binding=lambda **_: f.scope.binding,
        _configured_receive_binding=lambda kind: f.scope.binding,
    )
    session = NativePhotoDesktopSession(connection)
    schedule = PhotoSyncSchedule(session._schedule_scope_owned, lambda: f.now)
    schedule.set_mode("automatic")
    initial = schedule.take_due()
    assert schedule.finished(initial)
    schedule.hint_changed(scope=initial.scope)
    token = NativeMediaIntent(media_settings)
    new_scope = session._schedule_scope_owned()
    assert new_scope.binding == initial.scope.binding and new_scope.source_epoch == initial.scope.source_epoch
    assert new_scope.owner is initial.scope.owner and new_scope.source_intent is token
    f.now += PhotoSyncSchedule.DEBOUNCE_MS
    assert schedule.take_due() is None
    schedule.hint_changed(scope=new_scope)
    f.now += PhotoSyncSchedule.DEBOUNCE_MS
    assert schedule.take_due().scope.source_intent is token
