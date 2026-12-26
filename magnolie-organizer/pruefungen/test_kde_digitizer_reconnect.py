"""Digitizer-only paired peers must survive the authenticated reconnect filter."""
import os
import sys
import threading
from types import SimpleNamespace
from unittest import mock

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bin"))
import magnolie_kdeconnect as kde

D = 'a' * 32
S, E = kde.DIGITIZER_SESSION, kde.DIGITIZER_EVENT
SMS, MR, MP = kde.SMS_REQUEST_TYPE, kde.MEDIA_REQUEST, kde.MEDIA_PACKET
CLIP = kde.CLIPBOARD_TYPE


@pytest.mark.parametrize('direction', ['outgoing', 'incoming'])
@pytest.mark.parametrize('inc,out,paired,clip,bad_tls,expect', [
    pytest.param([], [S, E], True, False, False, True, id='digitizer-only'),
    pytest.param([], [S], True, False, False, False, id='session-only'),
    pytest.param([], [E], True, False, False, False, id='event-only'),
    pytest.param([S, E], [], True, False, False, False, id='wrong-direction'),
    pytest.param([], [S, E], False, False, False, False, id='legacy-unconfirmed'),
    pytest.param([], [], True, False, False, False, id='no-capabilities'),
    pytest.param([SMS], [], True, False, False, True, id='sms'),
    pytest.param([MR], [MP], True, False, False, True, id='media'),
    pytest.param([], [CLIP], True, True, False, True, id='clipboard-enabled'),
    pytest.param([], [CLIP], True, False, False, False, id='clipboard-disabled'),
    pytest.param([], [S, E], True, False, True, False, id='tls-rejected'),
])
def test_authenticated_digitizer_reconnect(direction, inc, out, paired, clip, bad_tls, expect):
    # Only the actual post-TLS selection and its lifecycle are under test.
    # No constructor, socket, real device, certificate, or worker is needed.
    backend = object.__new__(kde.KDEConnectSMSBackend)
    backend._state_lock = threading.RLock()
    backend._connection_lock = threading.RLock()
    backend._connections = {}
    backend._connecting = set()
    backend._pairing_failures = {D: 2}
    backend._live_pairing = lambda: False
    backend._local_media = backend._system_volume = backend._input_sink = None
    backend._receive_settings = {'device_id': D, 'clipboard_enabled': clip, 'file_enabled': False}
    backend.store = SimpleNamespace(peers={D: {'paired': paired}}, update_endpoint=mock.Mock())
    backend._remember_connection = mock.Mock()
    backend._reschedule_discovery = mock.Mock()
    backend._start_handler = lambda fn: fn()
    connection, raw, cert = mock.Mock(), object(), object()
    backend._accepted = {raw}
    secure = {'deviceId': D, 'incomingCapabilities': inc, 'outgoingCapabilities': out}
    # Public discovery advertises SMS, but the decision uses the authenticated identity.
    device = SimpleNamespace(identity={'deviceId': D, 'incomingCapabilities': [SMS],
                                       'outgoingCapabilities': []}, address='192.0.2.1', port=1716)
    backend._tls_connection = mock.Mock(side_effect=ValueError('bad pin') if bad_tls else None,
                                        return_value=(connection, secure, cert))
    if direction == 'outgoing':
        backend._connect_device(device)
    else:
        backend._handle_incoming(raw, device)
        assert raw not in backend._accepted
    assert backend._remember_connection.call_count == int(expect)
    assert backend.store.update_endpoint.call_count == int(expect)
    assert not backend._connecting
    assert connection.close.call_count == int(not expect and not bad_tls)
    assert (D in backend._pairing_failures) == (not expect)
    if expect:
        backend._remember_connection.assert_called_once_with(connection, secure, cert,
                                                            device.address, device.port,
                                                            direction=direction)
