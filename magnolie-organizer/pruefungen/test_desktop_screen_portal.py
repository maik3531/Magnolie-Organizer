"""Passive portal probing with actual GLib variants, no session creation."""

import sys
import unittest
from pathlib import Path

from gi.repository import Gio, GLib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'bin'))
from magnolie_desktop_screen_portal import (
    DesktopScreenProvider, read_desktop_screen_preflight, read_desktop_screen_provider,
)


def uint(value):
    return GLib.Variant('u', value)


def dbus_error(name):
    return Gio.DBusError.new_for_dbus_error('org.freedesktop.DBus.Error.' + name, 'controlled failure')


class Bus:
    def __init__(self, *, names=(':1.9', ':1.9'), screen=None, remote=None, introspection=None, observed=None):
        self.names = iter(names)
        self.fields = {'ScreenCast': screen, 'RemoteDesktop': remote}
        self.introspection = introspection
        self.observed = observed
        self.calls = []

    def call_sync(self, destination, path, interface, member, parameters, result, flags, timeout, cancellable):
        name = None if parameters is None else parameters.unpack()[0]
        self.calls.append((destination, path, interface, member, name))
        assert flags == Gio.DBusCallFlags.NO_AUTO_START and 0 < timeout <= 350
        if self.observed is not None:
            self.observed(self.calls[-1])
        if member == 'GetNameOwner':
            assert destination == interface == 'org.freedesktop.DBus' and name == 'org.freedesktop.portal.Desktop'
            owner = next(self.names)
            if isinstance(owner, GLib.Error):
                raise owner
            if owner is not None:
                return GLib.Variant('(s)', (owner,))
        elif member == 'Introspect':
            assert destination == ':1.9' and path == '/org/freedesktop/portal/desktop'
            assert interface == 'org.freedesktop.DBus.Introspectable' and parameters is None
            if isinstance(self.introspection, GLib.Error):
                raise self.introspection
            if self.introspection is not None:
                return GLib.Variant('(s)', (self.introspection,))
        else:
            assert destination == ':1.9' and path == '/org/freedesktop/portal/desktop'
            assert member == 'GetAll' and interface == 'org.freedesktop.DBus.Properties'
            fields = self.fields[name.rsplit('.', 1)[-1]]
            if isinstance(fields, GLib.Error):
                raise fields
            if isinstance(fields, GLib.Variant):
                return fields
            if fields is not None:
                return GLib.Variant('(a{sv})', (fields,))
        raise GLib.Error('controlled unavailable interface or owner')


class TestDesktopScreenPortal(unittest.TestCase):
    def test_missing_portal_never_activates_service(self):
        bus = Bus(names=(None,))
        self.assertEqual(read_desktop_screen_provider(bus), DesktopScreenProvider())
        self.assertEqual(len(bus.calls), 1)

    def test_existing_screen_without_virtual_does_not_grant_input(self):
        bus = Bus(screen={'version': uint(5), 'AvailableSourceTypes': uint(3)})
        self.assertEqual(read_desktop_screen_provider(bus), DesktopScreenProvider(':1.9', 3, False, 0, 5))

    def test_virtual_is_not_fallback_to_regular_screen(self):
        for version, candidate in ((2, False), (3, True)):
            with self.subTest(version=version):
                bus = Bus(screen={'version': uint(version), 'AvailableSourceTypes': uint(4)})
                self.assertEqual(read_desktop_screen_provider(bus), DesktopScreenProvider(':1.9', 0, candidate, 0, version))

    def test_remote_devices_and_unknown_bits_do_not_imply_viewing(self):
        bus = Bus(remote={'version': uint(2), 'AvailableDeviceTypes': uint(0x80000002)})
        self.assertEqual(read_desktop_screen_provider(bus), DesktopScreenProvider(':1.9', 0, False, 2))

    def test_wrong_signature_and_missing_fields_fail_closed_separately(self):
        bus = Bus(screen={'version': uint(5), 'AvailableSourceTypes': GLib.Variant('i', 7)},
                  remote={'AvailableDeviceTypes': uint(7)})
        self.assertEqual(read_desktop_screen_provider(bus), DesktopScreenProvider(':1.9'))

    def test_replaced_owner_or_cancelled_probe_has_no_candidates(self):
        fields = {'version': uint(5), 'AvailableSourceTypes': uint(7)}
        self.assertEqual(read_desktop_screen_provider(Bus(names=(':1.9', ':1.10'), screen=fields)), DesktopScreenProvider())
        cancel = Gio.Cancellable()
        cancel.cancel()
        self.assertEqual(read_desktop_screen_provider(Bus(screen=fields), cancel), DesktopScreenProvider())


class TestDesktopScreenPreflight(unittest.TestCase):
    def test_bus_and_portal_absence_have_different_reasons(self):
        self.assertEqual(read_desktop_screen_preflight(None).mode_status(), 'no_session_bus')
        for reason in ('NameHasNoOwner', 'ServiceUnknown'):
            with self.subTest(reason=reason):
                bus = Bus(names=(dbus_error(reason),))
                result = read_desktop_screen_preflight(bus)
                self.assertEqual(result.status, 'portal_not_running')
                self.assertEqual(result.provider, DesktopScreenProvider())
                self.assertEqual(len(bus.calls), 1)

    def test_screenshot_or_input_support_cannot_replace_screencast(self):
        bus = Bus(screen=dbus_error('UnknownInterface'),
                  remote={'version': uint(2), 'AvailableDeviceTypes': uint(7)})
        result = read_desktop_screen_preflight(bus)
        self.assertEqual(result.mode_status('monitor'), 'screencast_missing')
        self.assertEqual(result.mode_status('window'), 'screencast_missing')
        self.assertEqual(result.provider.mirror_sources, 0)
        self.assertEqual(result.provider.input_devices, 7)  # Existing independent API preserved.
        self.assertEqual({call[3] for call in bus.calls}, {'GetNameOwner', 'GetAll'})

    def test_invalid_args_need_exact_introspection_not_an_error_text_guess(self):
        cases = (
            ('<node><interface name="org.freedesktop.portal.Screenshot"/></node>', 'screencast_missing'),
            ('<node><interface name="org.freedesktop.portal.ScreenCast"/></node>', 'probe_failed'),
            ('<node><interface name="org.freedesktop.portal.ScreenCastOther"/></node>', 'screencast_missing'),
            ('<node>', 'probe_failed'),
            (' ' * 65537, 'probe_failed'),
        )
        for xml, status in cases:
            with self.subTest(status=status, xml=xml[:100]):
                bus = Bus(screen=dbus_error('InvalidArgs'), introspection=xml)
                result = read_desktop_screen_preflight(bus)
                self.assertEqual(result.mode_status(), status)
                self.assertEqual(result.provider.mirror_sources, 0)
                self.assertEqual(len(bus.calls), 5)
                self.assertEqual({call[3] for call in bus.calls}, {'GetNameOwner', 'GetAll', 'Introspect'})

    def test_introspection_failure_is_not_proof_that_screencast_is_absent(self):
        for error, status in (('UnknownInterface', 'probe_failed'), ('UnknownMethod', 'probe_failed'),
                              ('NoReply', 'probe_timeout'), ('AccessDenied', 'probe_denied')):
            with self.subTest(error=error):
                result = read_desktop_screen_preflight(Bus(screen=dbus_error('InvalidArgs'),
                    introspection=dbus_error(error)))
                self.assertEqual(result.mode_status(), status)

    def test_timeout_denial_and_generic_failures_are_distinct(self):
        for error, status in (('NoReply', 'probe_timeout'), ('Timeout', 'probe_timeout'),
                              ('TimedOut', 'probe_timeout'), ('AccessDenied', 'probe_denied'),
                              ('AuthFailed', 'probe_denied'), ('Failed', 'probe_failed')):
            with self.subTest(error=error):
                for bus in (Bus(screen=dbus_error(error)), Bus(names=(dbus_error(error),))):
                    result = read_desktop_screen_preflight(bus)
                    self.assertEqual(result.mode_status(), status)
                    self.assertEqual(result.provider.mirror_sources, 0)

    def test_io_errors_are_classified_without_localized_message_text(self):
        for code, status in ((Gio.IOErrorEnum.TIMED_OUT, 'probe_timeout'),
                              (Gio.IOErrorEnum.PERMISSION_DENIED, 'probe_denied'),
                              (Gio.IOErrorEnum.CANCELLED, 'cancelled'),
                              (Gio.IOErrorEnum.CLOSED, 'probe_failed')):
            with self.subTest(code=code):
                error = GLib.Error.new_literal(Gio.io_error_quark(), 'beliebiger Text', code)
                self.assertEqual(read_desktop_screen_preflight(Bus(screen=error)).mode_status(), status)

    def test_only_exact_unsigned_properties_can_establish_candidates(self):
        invalid = (GLib.Variant('b', True), GLib.Variant('s', '3'),
                   GLib.Variant('i', 3), GLib.Variant('t', 3), GLib.Variant('i', -1))
        for key in ('version', 'AvailableSourceTypes'):
            for value in (None, *invalid):
                with self.subTest(key=key, value=value):
                    fields = {'version': uint(5), 'AvailableSourceTypes': uint(3)}
                    if value is None:
                        fields.pop(key)
                    else:
                        fields[key] = value
                    result = read_desktop_screen_preflight(Bus(screen=fields))
                    self.assertEqual(result.mode_status(), 'invalid_properties')
                    self.assertEqual(result.provider.mirror_sources, 0)
        for fields in (GLib.Variant('(s)', ('wrong outer signature',)),
                       {'version': uint(0), 'AvailableSourceTypes': uint(3)}):
            with self.subTest(fields=fields):
                result = read_desktop_screen_preflight(Bus(screen=fields))
                self.assertEqual(result.mode_status(), 'invalid_properties')
                self.assertEqual(result.provider.mirror_sources, 0)

    def test_monitor_window_and_virtual_sources_are_separate(self):
        for mask, monitor, window, virtual in ((0, False, False, False), (1, True, False, False),
                (2, False, True, False), (3, True, True, False), (4, False, False, True),
                (7, True, True, True), (0x80000001, True, False, False),
                (0x80000000, False, False, False)):
            with self.subTest(mask=mask):
                result = read_desktop_screen_preflight(Bus(screen={
                    'version': uint(5), 'AvailableSourceTypes': uint(mask)}))
                self.assertEqual(result.mode_status('monitor'), 'available' if monitor else 'source_unavailable')
                self.assertEqual(result.mode_status('window'), 'available' if window else 'source_unavailable')
                self.assertEqual(result.provider.mirror_sources, mask & 3)
                self.assertEqual(result.provider.extended_output, virtual)

    def test_old_versions_are_announced_but_not_usable_by_current_sender(self):
        for version in (1, 2, 3, 5, 6, 100):
            with self.subTest(version=version):
                result = read_desktop_screen_preflight(Bus(screen={
                    'version': uint(version), 'AvailableSourceTypes': uint(3)}))
                self.assertEqual(result.provider.screen_version, version)
                self.assertEqual(result.provider.mirror_sources, 3)
                self.assertEqual(result.mode_status(), 'version_unsupported' if version < 3 else 'available')

    def test_virtual_mode_cannot_be_approved_by_passive_preflight(self):
        result = read_desktop_screen_preflight(Bus(screen={
            'version': uint(6), 'AvailableSourceTypes': uint(7)}))
        for mode in ('extend', 'virtual', 'MONITOR', None):
            with self.subTest(mode=mode):
                with self.assertRaises(ValueError):
                    result.mode_status(mode)

    def test_owner_change_loss_or_final_query_failure_discards_positive_sources(self):
        fields = {'version': uint(5), 'AvailableSourceTypes': uint(3)}
        for owner, expected in ((':1.10', 'owner_changed'), (dbus_error('NameHasNoOwner'), 'owner_changed'),
                                (dbus_error('NoReply'), 'probe_timeout'), (dbus_error('Failed'), 'probe_failed')):
            with self.subTest(expected=expected):
                result = read_desktop_screen_preflight(Bus(names=(':1.9', owner), screen=fields))
                self.assertEqual(result.mode_status(), expected)
                self.assertEqual(result.provider, DesktopScreenProvider())

    def test_pre_cancelled_probe_does_not_query_and_late_cancel_discards_sources(self):
        cancel = Gio.Cancellable()
        cancel.cancel()
        bus = Bus()
        self.assertEqual(read_desktop_screen_preflight(bus, cancel).status, 'cancelled')
        self.assertEqual(bus.calls, [])
        cancel = Gio.Cancellable()
        bus = Bus(screen={'version': uint(5), 'AvailableSourceTypes': uint(3)},
                  observed=lambda call: cancel.cancel() if call[4] == 'org.freedesktop.portal.RemoteDesktop' else None)
        result = read_desktop_screen_preflight(bus, cancel)
        self.assertEqual(result.mode_status(), 'cancelled')
        self.assertEqual(result.provider, DesktopScreenProvider())

    def test_unavailable_remote_desktop_does_not_deny_screencast(self):
        for remote in (None, dbus_error('NoReply'), dbus_error('AccessDenied')):
            with self.subTest(remote=remote):
                result = read_desktop_screen_preflight(Bus(screen={
                    'version': uint(5), 'AvailableSourceTypes': uint(1)}, remote=remote))
                self.assertEqual(result.mode_status(), 'available')
                self.assertEqual(result.provider.input_devices, 0)

    def test_each_call_reads_fresh_capabilities(self):
        bus = Bus(names=(':1.9',) * 4, screen={'version': uint(5), 'AvailableSourceTypes': uint(1)})
        self.assertEqual(read_desktop_screen_preflight(bus).mode_status(), 'available')
        bus.fields['ScreenCast'] = dbus_error('UnknownInterface')
        self.assertEqual(read_desktop_screen_preflight(bus).mode_status(), 'screencast_missing')


if __name__ == '__main__':
    unittest.main()
