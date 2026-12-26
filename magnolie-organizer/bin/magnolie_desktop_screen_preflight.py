"""Explicit, passive ScreenCast diagnosis for the current desktop (#915).

Only the process's existing local session-bus address is used. This command
does not launch a bus/portal, initialize a profile, or request a capture session.
Gio is imported only after argument parsing so help and dependency errors work
without the graphical runtime.
"""

import argparse
import json
import os
import stat
import sys
from urllib.parse import unquote


_CONNECT_MS = 2000
_UNAVAILABLE = {
    'no_session_bus', 'portal_not_running', 'screencast_missing',
    'version_unsupported', 'source_unavailable',
}
_TEXT = {
    'available': (
        'Die angefragte Bildschirmquelle wird vom ScreenCast-Portal angeboten.',
        'Quellenauswahl, Übertragung und sichtbares Bild in Notes sind separat zu prüfen.'),
    'no_session_bus': (
        'Für diesen Prozess ist kein Sitzungsbus angegeben.',
        'Starte die Vorprüfung aus einem Terminal deiner grafischen Desktopsitzung.'),
    'portal_not_running': (
        'Das Desktop-Portal läuft auf dem Sitzungsbus derzeit nicht.',
        'Prüfe den Portal-Dienst dieser Desktopsitzung und starte die Vorprüfung erneut.'),
    'screencast_missing': (
        'Das laufende Desktop-Portal bietet keine ScreenCast-Schnittstelle an.',
        'Die Bildschirmübertragung benötigt ein ScreenCast-fähiges Portal-Backend in dieser Sitzung.'),
    'probe_timeout': (
        'Die Desktop-Vorprüfung hat ihr Zeitlimit erreicht.',
        'Prüfe die Erreichbarkeit des Sitzungsbusses und des Desktop-Portals; danach erneut prüfen.'),
    'probe_denied': (
        'Der Zugriff auf den Sitzungsbus oder das Portal wurde nicht zugelassen.',
        'Führe die Vorprüfung in deinem eigenen angemeldeten Desktop aus.'),
    'probe_failed': (
        'Die Portal-Fähigkeiten konnten nicht zuverlässig ermittelt werden.',
        'Führe die Vorprüfung in der laufenden grafischen Sitzung erneut aus.'),
    'invalid_properties': (
        'Das ScreenCast-Portal meldet unvollständige oder ungültige Fähigkeiten.',
        'Prüfe den Portal-Dienst und das zu dieser Desktopsitzung gehörende Backend.'),
    'owner_changed': (
        'Das Desktop-Portal wurde während der Prüfung gewechselt oder beendet.',
        'Starte die Vorprüfung erneut, sobald der Portal-Dienst wieder verfügbar ist.'),
    'cancelled': (
        'Die Desktop-Vorprüfung wurde abgebrochen.',
        'Starte die Vorprüfung bei Bedarf erneut.'),
    'version_unsupported': (
        'Die ScreenCast-Version reicht für den aktuellen Magnolie-Pfad nicht aus.',
        'Dieser Pfad benötigt ScreenCast-Version 3 oder neuer.'),
    'source_unavailable': (
        'Das ScreenCast-Portal bietet die angefragte Quelle nicht an.',
        'Prüfe Monitor und Fenster getrennt; die verfügbaren Quellen hängen vom Portal-Backend ab.'),
    'runtime_unavailable': (
        'Die verwendete Python-Laufzeit bietet Gio/GLib für die Portalprüfung nicht an.',
        'Prüfe die Python-GObject-Abhängigkeit der verwendeten Magnolie-Laufzeit.'),
    'invalid_arguments': (
        'Ungültige Argumente für die Desktop-Vorprüfung.',
        'Aufruf: magnolie-organizer --desktop-screen-preflight [--json] [--mode monitor|window]'),
}


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def _report(status, mode, provider=None, *, hint=None):
    status = status if status in _TEXT else 'probe_failed'
    message, default_hint = _TEXT[status]
    return {
        'schema': 'magnolie-desktop-screen-preflight-v1',
        'read_only': True,
        'scope': 'portal-only',
        'requested_mode': mode,
        'status': status,
        'message': message,
        'hint': hint or default_hint,
        'provider': {
            'mirror_sources': provider.mirror_sources if provider is not None else 0,
            'screen_version': provider.screen_version if provider is not None else 0,
            'virtual_source_advertised': provider.extended_output if provider is not None else False,
        },
        'capture_tested': False,
    }


def _local_address(address):
    """Reject activation/transports outside this user's existing Unix bus."""
    if not isinstance(address, str) or not address or len(address) > 4096:
        return False
    for candidate in address.split(';'):
        kind, separator, options = candidate.partition(':')
        if kind != 'unix' or not separator or not options:
            return False
        fields = {}
        for option in options.split(','):
            name, separator, value = option.partition('=')
            if not separator or name in fields:
                return False
            try:
                fields[name] = unquote(value, errors='strict')
            except UnicodeError:
                return False
        path = fields.get('path')
        if path is not None:
            if not os.path.isabs(path) or '\x00' in path:
                return False
            if os.path.realpath(path) in ('/run/dbus/system_bus_socket', '/var/run/dbus/system_bus_socket'):
                return False
            try:
                info = os.stat(path)
            except FileNotFoundError:
                continue  # Report a failed connection, without guessing another bus.
            except OSError:
                return False
            if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid():
                return False
    return True


def _connect_session_bus(Gio, GLib, address):
    """Open our own connection with a bounded private context; never bus_get."""
    context = GLib.MainContext.new()
    loop = GLib.MainLoop.new(context, False)
    cancel = Gio.Cancellable.new()
    state = {'connection': None, 'status': 'probe_failed', 'expired': False}

    def own_socket_peer(connection):
        # A message-bus client has no DBusConnection peer credentials and its
        # AuthObserver's authorize signal is not emitted. Check the actual
        # Unix socket before issuing any portal query instead.
        try:
            stream = connection.get_stream()
            if not isinstance(stream, Gio.SocketConnection):
                return False
            credentials = stream.get_socket().get_credentials()
            return credentials is not None and credentials.get_unix_user() == os.getuid()
        except GLib.Error:
            return False

    def expired(*_args):
        state['expired'] = True
        state['status'] = 'probe_timeout'
        cancel.cancel()
        loop.quit()
        return GLib.SOURCE_REMOVE

    def connected(_source, result, _data):
        try:
            connection = Gio.DBusConnection.new_for_address_finish(result)
        except GLib.Error as error:
            if not state['expired']:
                if error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.PERMISSION_DENIED):
                    state['status'] = 'probe_denied'
                elif error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.TIMED_OUT):
                    state['status'] = 'probe_timeout'
        else:
            connection.set_exit_on_close(False)
            if state['expired']:
                connection.close(None, None, None)
            elif not own_socket_peer(connection):
                state['status'] = 'probe_denied'
                connection.close(None, None, None)
            else:
                state['connection'] = connection
                state['status'] = 'available'
        loop.quit()

    timeout = GLib.timeout_source_new(_CONNECT_MS)
    timeout.set_callback(expired)
    context.push_thread_default()
    try:
        timeout.attach(context)
        flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
        Gio.DBusConnection.new_for_address(address, flags, None, cancel, connected, None)
        loop.run()
    except GLib.Error:
        cancel.cancel()
    finally:
        if state['connection'] is None:
            cancel.cancel()
        timeout.destroy()
        # A cancelled async completion can already be queued on this context.
        # Drain only ready callbacks; the command never waits beyond its limit.
        for _ in range(8):
            if not context.pending():
                break
            context.iteration(False)
        context.pop_thread_default()
    return state['connection'], state['status']


def probe(mode='monitor'):
    try:
        import gi
        gi.require_version('Gio', '2.0')
        gi.require_version('GLib', '2.0')
        from gi.repository import Gio, GLib
        from magnolie_desktop_screen_portal import read_desktop_screen_preflight
    except (ImportError, ValueError):
        return _report('runtime_unavailable', mode)

    address = os.environ.get('DBUS_SESSION_BUS_ADDRESS')
    if not address:
        return _report('no_session_bus', mode)
    try:
        if not _local_address(address) or not Gio.dbus_is_supported_address(address):
            return _report('probe_failed', mode, hint=(
                'Die Vorprüfung benötigt die vorhandene lokale Unix-Adresse deines Sitzungsbusses. '
                'Sie startet keinen D-Bus-Dienst.'))
    except GLib.Error:
        return _report('probe_failed', mode)

    connection, status = _connect_session_bus(Gio, GLib, address)
    if connection is None:
        return _report(status, mode)
    try:
        result = read_desktop_screen_preflight(connection)
        return _report(result.mode_status(mode), mode, result.provider)
    finally:
        # This connection is owned exclusively by the short-lived command.
        # Async close avoids an unbounded final wait on a failed peer.
        connection.close(None, None, None)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = _Parser(prog='magnolie-organizer --desktop-screen-preflight', allow_abbrev=False,
        description='Prüft die angebotenen ScreenCast-Quellen des laufenden Desktops ohne Bildschirmaufnahme.',
        epilog='Rückgabewerte: 0 = Portalmodus verfügbar, 1 = nicht verfügbar, 2 = Prüfung unklar/fehlgeschlagen.')
    parser.add_argument('--desktop-screen-preflight', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--json', action='store_true', help='Ergebnis als JSON ausgeben')
    parser.add_argument('--mode', choices=('monitor', 'window'), default='monitor',
        help='Zu prüfende Quelle (Vorgabe: monitor)')
    try:
        args = parser.parse_args(argv)
    except ValueError:
        report = _report('invalid_arguments', None)
        as_json = '--json' in argv
    else:
        as_json = args.json
        try:
            report = probe(args.mode)
        except KeyboardInterrupt:
            report = _report('cancelled', args.mode)

    if as_json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print('Desktop-Vorprüfung: ' + report['message'])
        if report['requested_mode'] is not None:
            print('Quelle: ' + {'monitor': 'Monitor', 'window': 'Fenster'}[report['requested_mode']])
        provider = report['provider']
        sources = [label for bit, label in ((1, 'Monitor'), (2, 'Fenster')) if provider['mirror_sources'] & bit]
        print('ScreenCast-Version: ' + str(provider['screen_version']))
        print('Angebotene Spiegelquellen: ' + (', '.join(sources) or 'keine belegt'))
        print(report['hint'])
        print('Prüfumfang: Portal-Fähigkeiten; keine Aufnahme oder Übertragung getestet.')
    return 0 if report['status'] == 'available' else 1 if report['status'] in _UNAVAILABLE else 2


if __name__ == '__main__':
    sys.exit(main())
