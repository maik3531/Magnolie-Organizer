"""Exercise the explicit #915 CLI without a user's portal or profile.

The native cases use an isolated D-Bus daemon and a real Gio-exported portal
fixture. They check capabilities only: no display, ScreenCast session, device,
PipeWire connection or screenshot is created. Environments which prohibit even
Unix sockets report these cases as skipped, not as native passes.
"""

import json
import os
from pathlib import Path
import selectors
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest
from xml.sax.saxutils import escape

try:
    from gi.repository import Gio, GLib
except ImportError:
    Gio = GLib = None


ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / 'bin' / 'magnolie-organizer'
PORTAL = 'org.freedesktop.portal.Desktop'
OBJECT = '/org/freedesktop/portal/desktop'
SCREENCAST = 'org.freedesktop.portal.ScreenCast'
PROPERTIES = 'org.freedesktop.DBus.Properties'
SCHEMA = 'magnolie-desktop-screen-preflight-v1'


class CommandCase(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix='magnolie-screen-preflight-')
        self.addCleanup(temporary.cleanup)
        self.temporary = Path(temporary.name)
        self.profile = self.temporary / 'profile'
        self.profile.mkdir()
        self.environment = dict(os.environ)
        for key in ('DBUS_SESSION_BUS_ADDRESS', 'DBUS_STARTER_ADDRESS',
                    'DISPLAY', 'WAYLAND_DISPLAY', 'PYTHONPATH', 'PYTHONHOME'):
            self.environment.pop(key, None)
        # A subprocess receives an empty, synthetic profile. Nothing reads or
        # changes the account running this test.
        self.environment.update({
            'HOME': str(self.profile),
            'XDG_CONFIG_HOME': str(self.profile / 'config'),
            'XDG_DATA_HOME': str(self.profile / 'data'),
            'XDG_CACHE_HOME': str(self.profile / 'cache'),
            'XDG_STATE_HOME': str(self.profile / 'state'),
            'XDG_RUNTIME_DIR': str(self.profile / 'runtime'),
            'PYTHONDONTWRITEBYTECODE': '1',
            'LC_ALL': 'C.UTF-8',
        })

    def run_command(self, *arguments, no_site=False):
        command = [sys.executable, '-B']
        if no_site:
            command.append('-S')
        command.extend((str(LAUNCHER), '--desktop-screen-preflight', *arguments))
        result = subprocess.run(command, env=self.environment, cwd=self.temporary,
                                text=True, capture_output=True, timeout=6)
        self.assertEqual(list(self.profile.rglob('*')), [],
                         'The preflight must not initialize a user profile')
        return result

    def report(self, result, status, code, mode='monitor'):
        self.assertEqual(result.returncode, code, result.stderr or result.stdout)
        try:
            report = json.loads(result.stdout)
        except ValueError:
            self.fail('Expected one JSON report, got: ' + repr(result.stdout) +
                      '\nstderr: ' + result.stderr)
        self.assertEqual(report['schema'], SCHEMA)
        self.assertEqual(report['status'], status)
        self.assertEqual(report['requested_mode'], mode)
        self.assertIs(report['read_only'], True)
        self.assertEqual(report['scope'], 'portal-only')
        self.assertIs(report['capture_tested'], False)
        self.assertTrue(report['message'])
        self.assertTrue(report['hint'])
        self.assertNotIn('Traceback', result.stderr)
        self.assertNotIn('DBUS_SESSION_BUS_ADDRESS', report['provider'])
        return report


class TestDesktopScreenPreflightCommand(CommandCase):
    def test_missing_session_bus_reports_before_profile_and_gui_start(self):
        self.report(self.run_command('--json'), 'no_session_bus', 1)

    def test_missing_bus_text_is_actionable(self):
        result = self.run_command()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('ScreenCast', result.stdout)
        self.assertNotIn('Traceback', result.stderr)
        self.assertGreater(len(result.stdout.strip()), 50)

    def test_explicit_window_request_is_preserved_in_error_report(self):
        self.report(self.run_command('--mode', 'window', '--json'),
                    'no_session_bus', 1, 'window')

    def test_help_needs_neither_gio_nor_desktop(self):
        result = self.run_command('--help', no_site=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('--json', result.stdout)
        self.assertIn('--mode', result.stdout)
        self.assertNotIn('Traceback', result.stderr)

    def test_invalid_options_cannot_start_another_product_mode(self):
        for arguments in (('--mode', 'extend'), ('--mode',), ('--background-service',),
                          ('--call-action', 'answer'), ('--unknown-option',)):
            with self.subTest(arguments=arguments):
                result = self.run_command('--json', *arguments)
                self.assertEqual(result.returncode, 2, result.stderr or result.stdout)
                report = json.loads(result.stdout)
                self.assertEqual(report['schema'], SCHEMA)
                self.assertEqual(report['status'], 'invalid_arguments')
                self.assertIs(report['read_only'], True)
                self.assertIs(report['capture_tested'], False)

    def test_unavailable_runtime_is_structured(self):
        self.environment['DBUS_SESSION_BUS_ADDRESS'] = 'unix:path=/missing/magnolie-test-bus'
        self.report(self.run_command('--json', no_site=True), 'runtime_unavailable', 2)

    def test_addresses_that_might_start_or_contact_other_services_are_rejected(self):
        # These addresses must be rejected before attempting any connection.
        # The marker is never a command to execute; it must also not be printed.
        private_marker = 'magnolie-preflight-address-marker'
        for address in ('autolaunch:', 'unixexec:path=/missing/' + private_marker,
                        'tcp:host=127.0.0.1,port=1,' + private_marker,
                        'invalid-address-' + private_marker):
            with self.subTest(address=address):
                self.environment['DBUS_SESSION_BUS_ADDRESS'] = address
                result = self.run_command('--json')
                self.report(result, 'probe_failed', 2)
                self.assertNotIn(private_marker, result.stdout + result.stderr)


class TestDesktopScreenPreflightNativeBus(CommandCase):
    def setUp(self):
        super().setUp()
        if Gio is None or shutil.which('dbus-daemon') is None:
            self.skipTest('Native preflight fixture needs Gio and dbus-daemon')
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM):
                pass
        except OSError as error:
            self.skipTest('Native D-Bus fixture unavailable: ' + str(error))

        services = self.temporary / 'services'
        services.mkdir()
        self.activation = self.temporary / 'unexpected-activation'
        activate = self.temporary / 'activation.py'
        activate.write_text('from pathlib import Path\nimport sys\n'
                            'Path(sys.argv[1]).write_text("unexpected activation")\n',
                            encoding='utf-8')
        (services / (PORTAL + '.service')).write_text(
            '[D-BUS Service]\nName=' + PORTAL + '\nExec=' + sys.executable +
            ' ' + str(activate) + ' ' + str(self.activation) + '\n', encoding='utf-8')
        config = self.temporary / 'bus.conf'
        config.write_text(
            '<busconfig><type>session</type><auth>EXTERNAL</auth>'
            '<listen>unix:path=' + escape(str(self.temporary / 'bus')) + '</listen>'
            '<servicedir>' + escape(str(services)) + '</servicedir>'
            '<policy context="default"><allow send_destination="*"/>'
            '<allow receive_sender="*"/><allow own="*"/></policy></busconfig>',
            encoding='utf-8')
        self.daemon = subprocess.Popen(
            ['dbus-daemon', '--nofork', '--print-address=1', '--config-file=' + str(config)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(self.stop_daemon)
        with selectors.DefaultSelector() as selector:
            selector.register(self.daemon.stdout, selectors.EVENT_READ)
            self.assertTrue(selector.select(2), 'Own D-Bus daemon did not report an address')
            address = self.daemon.stdout.readline().strip()
        if not address:
            self.fail('Own D-Bus daemon failed: ' + self.daemon.stderr.read())
        self.environment['DBUS_SESSION_BUS_ADDRESS'] = address
        flags = (Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT |
                 Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION)
        self.portal = Gio.DBusConnection.new_for_address_sync(address, flags, None, None)
        self.portal.set_exit_on_close(False)
        self.addCleanup(self.portal.close_sync, None)
        self.calls = []
        self.error_name = None
        self.ignore_screen_properties = False
        self.versions = {'Screenshot': 2, 'ScreenCast': 5}
        self.sources = 1
        self.filter_id = self.portal.add_filter(self.filter_message, None)
        self.addCleanup(self.portal.remove_filter, self.filter_id)
        self.registrations = []
        self.addCleanup(self.unregister)
        self.addCleanup(self.assert_not_activated)

    def assert_not_activated(self):
        self.assertFalse(self.activation.exists(), 'Preflight activated an absent portal')

    def stop_daemon(self):
        if self.daemon.poll() is None:
            self.daemon.terminate()
        try:
            self.daemon.communicate(timeout=2)
        except subprocess.TimeoutExpired:
            self.daemon.kill()
            self.daemon.communicate(timeout=2)

    def unregister(self):
        for registration in self.registrations:
            self.portal.unregister_object(registration)

    def filter_message(self, connection, message, incoming, _data):
        if (incoming and message.get_message_type() == Gio.DBusMessageType.METHOD_CALL
                and message.get_path() == OBJECT):
            body = message.get_body()
            params = body.unpack() if body is not None else ()
            self.calls.append((message.get_interface(), message.get_member(), params,
                               message.get_flags()))
            if (message.get_interface(), message.get_member(), params) == (
                    PROPERTIES, 'GetAll', (SCREENCAST,)):
                if self.ignore_screen_properties:
                    return None
                if self.error_name is not None:
                    reply = message.new_method_error_literal(self.error_name,
                                                             'Controlled fixture failure')
                    connection.send_message(reply, Gio.DBusSendMessageFlags.NONE)
                    return None
        return message

    def export(self, *, screen=True, version_signature='u', sources_signature='u'):
        self.portal.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus',
                              'org.freedesktop.DBus', 'RequestName',
                              GLib.Variant('(su)', (PORTAL, 4)), GLib.VariantType.new('(u)'),
                              Gio.DBusCallFlags.NO_AUTO_START, 1000, None)
        interfaces = [
            '<interface name="org.freedesktop.portal.Screenshot">'
            '<property name="version" type="u" access="read"/></interface>']
        if screen:
            interfaces.append(
                '<interface name="' + SCREENCAST + '">'
                '<property name="version" type="' + version_signature + '" access="read"/>'
                '<property name="AvailableSourceTypes" type="' + sources_signature +
                '" access="read"/></interface>')
        node = Gio.DBusNodeInfo.new_for_xml('<node>' + ''.join(interfaces) + '</node>')

        def property_value(_bus, _sender, _path, interface, name):
            if name == 'version':
                return GLib.Variant(version_signature if interface == SCREENCAST else 'u',
                                    self.versions[interface.rsplit('.', 1)[-1]])
            if name == 'AvailableSourceTypes':
                return GLib.Variant(sources_signature, self.sources)
            raise AssertionError('Unexpected fixture property: ' + name)

        for interface in node.interfaces:
            self.registrations.append(self.portal.register_object(
                OBJECT, interface, None, property_value, None))

    def run_command(self, *arguments, no_site=False):
        self.assertFalse(no_site)
        command = [sys.executable, '-B', str(LAUNCHER),
                   '--desktop-screen-preflight', *arguments]
        process = subprocess.Popen(command, env=self.environment, cwd=self.temporary,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        deadline = monotonic() + 6
        context = GLib.MainContext.default()
        try:
            while process.poll() is None and monotonic() < deadline:
                while context.pending():
                    context.iteration(False)
                sleep(0.005)
            self.assertIsNotNone(process.poll(), 'Preflight exceeded its bounded query time')
            stdout, stderr = process.communicate(timeout=1)
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate(timeout=1)
        self.assertEqual(list(self.profile.rglob('*')), [])
        for interface, method, _params, flags in self.calls:
            self.assertIn((interface, method), (
                (PROPERTIES, 'GetAll'), ('org.freedesktop.DBus.Introspectable', 'Introspect')))
            self.assertTrue(flags & Gio.DBusMessageFlags.NO_AUTO_START)
        return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)

    def test_screenshot_alone_is_not_screen_cast(self):
        # Gio handles the missing interface itself, including its real error
        # code; the fixture does not fake GetAll for this important boundary.
        self.export(screen=False)
        report = self.report(self.run_command('--json'), 'screencast_missing', 1)
        self.assertEqual(report['provider']['mirror_sources'], 0)
        self.assertIn('ScreenCast', report['message'])

    def test_absent_owner_does_not_activate_registered_service(self):
        self.report(self.run_command('--json'), 'portal_not_running', 1)
        self.assertEqual(self.calls, [])

    def test_monitor_only_remains_monitor_only_even_on_cinnamon(self):
        self.export()
        self.environment['XDG_CURRENT_DESKTOP'] = 'X-Cinnamon'
        self.environment['XDG_SESSION_TYPE'] = 'x11'
        report = self.report(self.run_command('--json'), 'available', 0)
        self.assertEqual(report['provider']['mirror_sources'], 1)
        self.report(self.run_command('--mode', 'window', '--json'),
                    'source_unavailable', 1, 'window')

    def test_window_only_does_not_imply_monitor_support(self):
        self.sources = 2
        self.export()
        self.report(self.run_command('--json'), 'source_unavailable', 1)
        report = self.report(self.run_command('--mode', 'window', '--json'),
                             'available', 0, 'window')
        self.assertEqual(report['provider']['mirror_sources'], 2)

    def test_virtual_source_is_not_ordinary_mirroring_or_native_acceptance(self):
        self.sources = 4
        self.export()
        report = self.report(self.run_command('--json'), 'source_unavailable', 1)
        self.assertIs(report['provider']['virtual_source_advertised'], True)
        self.assertEqual(report['provider']['mirror_sources'], 0)

    def test_portal_version_two_does_not_pass_current_sender_requirements(self):
        self.versions['ScreenCast'] = 2
        self.export()
        report = self.report(self.run_command('--json'), 'version_unsupported', 1)
        self.assertEqual(report['provider']['screen_version'], 2)

    def test_wrong_property_signature_is_not_an_unsigned_mask(self):
        self.export(sources_signature='i')
        self.report(self.run_command('--json'), 'invalid_properties', 2)

    def test_a_timeout_is_not_reported_as_missing_support(self):
        self.export()
        self.ignore_screen_properties = True
        self.report(self.run_command('--json'), 'probe_timeout', 2)

    def test_access_denial_is_not_reported_as_missing_support(self):
        self.export()
        self.error_name = 'org.freedesktop.DBus.Error.AccessDenied'
        self.report(self.run_command('--json'), 'probe_denied', 2)

    def test_each_explicit_probe_reads_current_capabilities(self):
        self.export()
        self.report(self.run_command('--json'), 'available', 0)
        self.sources = 0
        self.environment['XDG_CURRENT_DESKTOP'] = 'KDE'
        self.report(self.run_command('--json'), 'source_unavailable', 1)


if __name__ == '__main__':
    unittest.main()
