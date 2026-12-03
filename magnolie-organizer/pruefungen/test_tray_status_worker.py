"""Regression for #896: real GLib dispatch, isolated transport doubles."""
import threading
import time
from types import MethodType, SimpleNamespace

import pytest

from test_tray_media_activity import background, phone, product


def make_window(source, indicator=object(), locked=False):
    updates, menus = [], []
    window = SimpleNamespace(
        _telefon=source, _gesperrt=locked, _wirklich_beenden=False,
        _tray_indikator=indicator, _tray_status_laeuft=False,
        _tray_status_ausstehend=False, _tray_status_cache=(None, True, {}),
        _telefon_stand_sperre=threading.Lock(), _telefon_stand_laeuft=False,
        _telefon_stand_ausstehend=False,
    )
    for name in ('_tray_status_planen', '_tray_telefon_cache', '_tray_medien_aktualisieren',
                 '_telefon_stand_melden', '_telefon_stand_arbeiter', '_telefon_stand_lesen',
                 '_kde_ereignis'):
        setattr(window, name, MethodType(getattr(product.Fenster, name), window))
    owner = threading.get_ident()

    def icons():
        assert threading.get_ident() == owner
        updates.append(window._tray_verbindungen)

    def menu():
        assert threading.get_ident() == owner
        menus.append([peer['device_id'] for peer in window._tray_telefon_cache().get('peers', [])])

    window._tray_zaehler_anzeigen = icons
    window._tray_telefone_aktualisieren = menu
    return window, updates, menus


def spin_until(glib, predicate, timeout=1.5):
    context = glib.MainContext.default()
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        while context.pending():
            context.iteration(False)
        if predicate():
            return
        time.sleep(0.002)
    assert predicate(), 'GLib did not deliver the expected result'


def phone_fixture():
    service = phone.PhoneService.__new__(phone.PhoneService)
    service.lock = threading.RLock()
    service.enabled = True
    service.connection_transports = {}
    service.store = SimpleNamespace(
        peers=[dict(device_id='old', display_name='Testgerät', last_contact_ms=10)],
        status=lambda _key: {'battery_percent': 50, 'identifiers': ['not-for-tray']})
    service._native_photo_activity = {}
    return service


def test_native_tray_report_does_not_probe_bluetooth_or_include_identifiers():
    source = phone_fixture()
    source.bluetooth_backend = SimpleNamespace(
        availability=lambda: pytest.fail('A passive tray read must not probe Bluetooth'))
    assert source.tray_report()['peers'][0]['state'] == 'offline'
    source.connection_transports['old'] = 'wifi'
    report = source.tray_report()
    assert report['enabled'] is True
    assert report['peers'] == [
        dict(device_id='old', display_name='Testgerät', last_contact_ms=10,
             state='online_wifi', status={'battery_percent': 50})]


def test_daemon_tray_route_is_passive_and_proxy_is_bounded(monkeypatch):
    host = SimpleNamespace(phone_backend=phone_fixture())
    host.phone_backend.report = lambda: pytest.fail('full daemon report must not run')
    calls = []

    def request(operation, arguments, path, *, timeout):
        calls.append((operation, arguments, path, timeout))
        return background.IPCServer._phone_operation(host, operation, arguments)

    monkeypatch.setattr(background, 'ipc_request', request)
    result = background.PhoneServiceProxy(path='/fixture.sock').tray_report()
    assert result['peers'][0]['device_id'] == 'old'
    assert calls == [('phone_tray_report', {}, '/fixture.sock', 1)]


def test_plasma_connection_projection_and_glib_heartbeats_continue_during_real_timeout(monkeypatch, tmp_path):
    glib = product.GLib
    assert glib is not None
    source = phone_fixture()
    backend = phone.BlueZBluetoothBackend()
    monkeypatch.setattr(phone.socket, 'AF_BLUETOOTH', 31, raising=False)
    owner = threading.get_ident()
    started = threading.Event()
    invocation = []
    # The unmodified production subprocess wrapper still enforces its three
    # seconds. Only the bluetoothctl executable is a sleeping fixture.
    tool = tmp_path / 'bluetoothctl'
    tool.write_text('#!/bin/sh\nexec sleep 20\n')
    tool.chmod(0o755)
    monkeypatch.setenv('PATH', str(tmp_path) + ':/usr/bin:/bin')
    real_probe = backend._bluetoothctl

    def observed_probe(command):
        invocation.append((threading.get_ident(), command))
        started.set()
        return real_probe(command)

    backend._bluetoothctl = observed_probe
    kde = {'connected': False, 'count': 0}
    monkeypatch.setattr(product, 'tray_kde_verbindungsstand', lambda: dict(kde))
    monkeypatch.setattr(product, '_kdeconnect_backend', lambda *_: None)
    window, icons, menus = make_window(source)
    responses = []
    window._kde_legacy_einstellungen_migrieren = lambda: None
    source.replay_personal_sync = lambda: None
    window._telefon_bericht = lambda: {'bluetooth': backend.availability()[1]}
    window.antwort = lambda *_args: responses.append(_args)
    heartbeats = []
    timer = glib.timeout_add(10, lambda: heartbeats.append(time.monotonic()) or True)
    begin = time.monotonic()
    try:
        # The same public callback can arrive repeatedly before a probe returns.
        window._telefon_stand_melden()
        spin_until(glib, lambda: started.is_set() and icons and icons[-1] == (False, False))
        connected_at = time.monotonic()
        kde.update(connected=True, count=1)
        window._kde_ereignis('connection_changed', {})
        spin_until(glib, lambda: icons[-1] == (False, True) and len(heartbeats) >= 5)
        connected_ms = 1000 * (time.monotonic() - connected_at)
        disconnected_at = time.monotonic()
        kde.update(connected=False, count=0)
        window._kde_ereignis('connection_changed', {})
        spin_until(glib, lambda: icons[-1] == (False, False))
        disconnected_ms = 1000 * (time.monotonic() - disconnected_at)
        assert not responses and menus[-1] == ['old']
        assert len(invocation) == 1 and invocation[0][0] != owner and invocation[0][1] == 'show'
        assert time.monotonic() - begin < 2.5
        spin_until(glib, lambda: len(responses) == 1 and not window._tray_status_laeuft, timeout=5)
        assert responses == [('App.telefonStand', {'bluetooth': 'os_restricted'})]
        elapsed = time.monotonic() - begin
        assert elapsed >= 2.8
        max_gap_ms = 1000 * max(b - a for a, b in zip(heartbeats, heartbeats[1:]))
        assert max_gap_ms < 500
        print(f'Bluetooth timeout: {elapsed:.3f}s; connect: {connected_ms:.1f}ms; '
              f'disconnect: {disconnected_ms:.1f}ms; max GLib heartbeat gap: {max_gap_ms:.1f}ms')
    finally:
        window._wirklich_beenden = True
        glib.source_remove(timer)


def test_burst_and_owner_change_cannot_publish_the_old_menu(monkeypatch):
    glib = product.GLib
    started, release = threading.Event(), threading.Event()
    reports = []

    def old_read():
        reports.append('old')
        started.set()
        assert release.wait(5)
        return {'enabled': True, 'peers': [{'device_id': 'old', 'state': 'online_wifi'}]}

    def fresh_read():
        reports.append('new')
        return {'enabled': True, 'peers': [{'device_id': 'new', 'state': 'offline'}]}

    monkeypatch.setattr(product, 'tray_kde_verbindungsstand', lambda: {})
    window, icons, menus = make_window(SimpleNamespace(tray_report=old_read))
    try:
        window._tray_status_planen()
        spin_until(glib, started.is_set)
        for _ in range(50):
            window._tray_status_planen()
        window._telefon = SimpleNamespace(tray_report=fresh_read)
        release.set()
        spin_until(glib, lambda: bool(menus))
        assert reports == ['old', 'new']
        assert menus == [['new']] and icons == [(False, False)]
        window._gesperrt = True
        assert window._tray_telefon_cache() == {}
        window._tray_status_planen()
        spin_until(glib, lambda: len(menus) == 2)
        assert menus[-1] == []
    finally:
        window._wirklich_beenden = True
        release.set()


def test_full_report_coalesces_burst_and_does_not_publish_after_close(monkeypatch):
    glib = product.GLib
    window, _, _ = make_window(None)
    calls, responses = [], []
    entered, release = threading.Event(), threading.Event()

    def report():
        calls.append(threading.get_ident())
        if len(calls) == 1:
            entered.set()
            assert release.wait(5)
        return {'possible': True}

    monkeypatch.setattr(product, '_kdeconnect_backend', lambda *_: None)
    monkeypatch.setattr(product, 'tray_kde_verbindungsstand', lambda: {})
    window._kde_legacy_einstellungen_migrieren = lambda: None
    window._telefon_bericht = report
    window.antwort = lambda *_args: responses.append(_args)
    try:
        window._telefon_stand_melden()
        spin_until(glib, entered.is_set)
        for _ in range(50):
            window._telefon_stand_melden()
        release.set()
        spin_until(glib, lambda: not window._telefon_stand_laeuft)
        assert len(calls) == 2 and calls[0] == calls[1] != threading.get_ident()
        assert len(responses) == 2
        release.clear()
        entered.clear()
        calls.clear()
        window._telefon_stand_melden()
        spin_until(glib, entered.is_set)
        window._wirklich_beenden = True
        release.set()
        spin_until(glib, lambda: not window._telefon_stand_laeuft)
        assert len(responses) == 2
    finally:
        window._wirklich_beenden = True
        release.set()
