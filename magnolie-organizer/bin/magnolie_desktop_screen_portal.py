"""Passive Linux provider discovery for separate desktop-to-phone modes (#245).

Run on a worker with the caller's existing session bus, not on the GTK thread.
This never starts a portal, requests consent, creates an output or grants input.
"""

from dataclasses import dataclass, field
from typing import Optional

from gi.repository import Gio, GLib


_DESTINATION = 'org.freedesktop.portal.Desktop'
_PATH = '/org/freedesktop/portal/desktop'
_PROPERTIES = 'org.freedesktop.DBus.Properties'
_DBUS = 'org.freedesktop.DBus'
_SCREENCAST = 'org.freedesktop.portal.ScreenCast'
_QUERY_MS = 350
MONITOR, WINDOW, VIRTUAL = 1, 2, 4
KEYBOARD, POINTER, TOUCHSCREEN = 1, 2, 4


@dataclass(frozen=True)
class DesktopScreenProvider:
    owner: Optional[str] = None
    mirror_sources: int = 0
    extended_output: bool = False
    input_devices: int = 0
    screen_version: int = 0


@dataclass(frozen=True)
class DesktopScreenPreflight:
    """A passive observation, never capture permission or a readiness receipt."""

    provider: DesktopScreenProvider = field(default_factory=DesktopScreenProvider)
    status: str = 'probe_failed'

    def mode_status(self, mode='monitor'):
        sources = {'monitor': MONITOR, 'window': WINDOW}
        if mode not in sources:
            raise ValueError('desktop_screen_preflight_mirror_mode_required')
        if self.status != 'available':
            return self.status
        # The existing sender verifies source_type, available since v3. A
        # VIRTUAL announcement does not verify a usable additional output.
        if self.provider.screen_version < 3:
            return 'version_unsupported'
        if not self.provider.mirror_sources & sources[mode]:
            return 'source_unavailable'
        return 'available'


def _error_status(error, *, owner_query=False):
    """Classify protocol errors, not localized/free-form error messages."""
    def dbus(*codes):
        return any(error.matches(Gio.dbus_error_quark(), code) for code in codes)

    if error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.CANCELLED):
        return 'cancelled'
    if (error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.TIMED_OUT) or
            dbus(Gio.DBusError.NO_REPLY, Gio.DBusError.TIMEOUT, Gio.DBusError.TIMED_OUT)):
        return 'probe_timeout'
    if (error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.PERMISSION_DENIED) or
            dbus(Gio.DBusError.ACCESS_DENIED, Gio.DBusError.AUTH_FAILED)):
        return 'probe_denied'
    if dbus(Gio.DBusError.NAME_HAS_NO_OWNER, Gio.DBusError.SERVICE_UNKNOWN):
        return 'portal_not_running' if owner_query else 'owner_changed'
    if not owner_query and dbus(Gio.DBusError.UNKNOWN_INTERFACE):
        return 'screencast_missing'
    return 'probe_failed'


def read_desktop_screen_preflight(bus, cancellable=None):
    """Read candidates and a reason, pinned to one unique portal owner (#915).

    A subsequent native operation must recheck its own session/owner and obtain
    the real permission. Run off the GTK thread: at most five bounded read-only
    calls are made. No service is activated and no permission is requested.
    """
    def unavailable(status):
        return DesktopScreenPreflight(status=status)

    def cancelled():
        return cancellable is not None and cancellable.is_cancelled()

    if cancelled():
        return unavailable('cancelled')
    if bus is None:
        return unavailable('no_session_bus')

    def call(destination, path, interface, method, param, result):
        return bus.call_sync(destination, path, interface, method,
                             None if param is None else GLib.Variant('(s)', (param,)), GLib.VariantType.new(result),
                             Gio.DBusCallFlags.NO_AUTO_START, _QUERY_MS, cancellable)

    def current_owner():
        result = call(_DBUS, '/org/freedesktop/DBus', _DBUS, 'GetNameOwner', _DESTINATION, '(s)')
        if result.get_type_string() != '(s)':
            return None
        owner, = result.unpack()
        return owner if Gio.dbus_is_unique_name(owner) else None

    def missing_interface(owner, error):
        status = _error_status(error)
        # GDBus can report InvalidArgs for GetAll on an absent interface. An
        # exact Introspect result can distinguish that from an unreadable one;
        # do not guess from error text or from another portal such as Screenshot.
        if not any(error.matches(Gio.dbus_error_quark(), code) for code in
                   (Gio.DBusError.INVALID_ARGS, Gio.DBusError.UNKNOWN_METHOD)):
            return status
        try:
            result = call(owner, _PATH, 'org.freedesktop.DBus.Introspectable',
                          'Introspect', None, '(s)')
            if result.get_type_string() != '(s)':
                return 'probe_failed'
            xml, = result.unpack()
            if len(xml) > 65536:
                return 'probe_failed'
            info = Gio.DBusNodeInfo.new_for_xml(xml)
            return 'screencast_missing' if info.lookup_interface(_SCREENCAST) is None else status
        except GLib.Error as introspection_error:
            failure = _error_status(introspection_error)
            return 'probe_failed' if failure == 'screencast_missing' else failure

    def read_interface(owner, kind, capability):
        try:
            result = call(owner, _PATH, _PROPERTIES, 'GetAll', f'org.freedesktop.portal.{kind}', '(a{sv})')
            if result.get_type_string() != '(a{sv})':
                return 0, 0, 'invalid_properties'
            fields = result.get_child_value(0)
            values = [fields.lookup_value(key, None) for key in ('version', capability)]
            if all(value is not None and value.get_type_string() == 'u' for value in values):
                version, capabilities = (value.unpack() for value in values)
                return version, capabilities, 'available' if version > 0 else 'invalid_properties'
        except GLib.Error as error:
            return 0, 0, missing_interface(owner, error) if kind == 'ScreenCast' else _error_status(error)
        # GetAll may omit inaccessible properties. Missing values cannot prove
        # that a desktop has no ScreenCast implementation.
        return 0, 0, 'invalid_properties'

    try:
        owner = current_owner()
    except GLib.Error as error:
        return unavailable('cancelled' if cancelled() else _error_status(error, owner_query=True))
    if owner is None:
        return unavailable('probe_failed')

    screen_version, sources, status = read_interface(owner, 'ScreenCast', 'AvailableSourceTypes')
    if cancelled() or status in ('cancelled', 'owner_changed'):
        return unavailable('cancelled' if cancelled() else status)
    # Keep the existing provider API's independent input discovery. Its absence
    # cannot prevent a ScreenCast-only portal from passing this observation.
    input_version, devices, _input_status = read_interface(owner, 'RemoteDesktop', 'AvailableDeviceTypes')
    try:
        if current_owner() != owner:
            return unavailable('owner_changed')
    except GLib.Error as error:
        failure = _error_status(error, owner_query=True)
        if failure == 'portal_not_running':
            failure = 'owner_changed'
        return unavailable('cancelled' if cancelled() else failure)
    if cancelled():
        return unavailable('cancelled')

    provider = DesktopScreenProvider(owner,
                                    sources & (MONITOR | WINDOW) if screen_version >= 1 else 0,
                                    screen_version >= 3 and bool(sources & VIRTUAL),
                                    devices & (KEYBOARD | POINTER | TOUCHSCREEN) if input_version >= 1 else 0,
                                    screen_version)
    return DesktopScreenPreflight(provider, status)


def read_desktop_screen_provider(bus, cancellable=None):
    """Compatible candidate-only view; never a grant to Start or send input."""
    return read_desktop_screen_preflight(bus, cancellable).provider
