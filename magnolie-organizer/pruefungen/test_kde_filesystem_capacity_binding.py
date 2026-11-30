"""Capacity must stay optional, fresh, bounded and tied to the original mount."""
import io
import json
import os
import stat
from pathlib import Path
from types import SimpleNamespace
import sys
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'bin'))
import magnolie_kde_capacity as capacity
import magnolie_kde_filesystem as fs
import magnolie_hintergrund as background
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa


def description(path='/storage', paths=None):
    body = dict(port=2222, user='phone', path=path, password='test-password-only')
    if paths is not None:
        body['multiPaths'] = paths
    return fs.description(body)


def test_capacity_does_not_poll_remote_lstat_for_mount_identity(tmp_path):
    browser = fs.SshfsBrowser(str(tmp_path))
    entry = dict(process=Mock(poll=lambda: None), mount=str(tmp_path / 'mount'),
                 mount_id=('unique', 9), control=str(tmp_path / 'control'), control_identity=(10, 20))
    checks = []

    def probe(_ssh, _control, _address, _report, current):
        checks.append(current())
        return capacity.unknown_capacity(_report, 'extension_unsupported')

    with patch.object(fs.SshfsBrowser, '_owns_directory', return_value=True), \
            patch.object(fs, '_mount_id', return_value=('unique', 9)), \
            patch.object(browser, '_control_identity', return_value=(10, 20)), \
            patch.object(fs.os.path, 'ismount', side_effect=AssertionError('remote getattr in capacity poll')), \
            patch.object(fs, 'probe_multiplexed_capacity', side_effect=probe):
        result = browser._capacity(entry, '192.0.2.1', description(), lambda: True)
        assert result['reason'] == 'extension_unsupported'
        assert checks == [True]


def test_replaced_mount_control_or_revoked_source_never_passes_probe_binding(tmp_path):
    browser = fs.SshfsBrowser(str(tmp_path))
    entry = dict(process=Mock(poll=lambda: None), mount=str(tmp_path / 'mount'),
                 mount_id=('unique', 9), control=str(tmp_path / 'control'), control_identity=(10, 20))
    for mounted, owned, control, permitted, running in (
            (('unique', 10), True, (10, 20), True, None),
            (('unique', 9), False, (10, 20), True, None),
            (('unique', 9), True, (10, 21), True, None),
            (('unique', 9), True, (10, 20), False, None),
            (('unique', 9), True, (10, 20), True, 0)):
        entry['process'] = Mock(poll=lambda: running)
        observed = []

        def probe(_ssh, _control, _address, report, current):
            observed.append(current())
            return capacity.unknown_capacity(report, 'source_changed')

        with patch.object(fs.SshfsBrowser, '_owns_directory', return_value=owned), \
                patch.object(fs, '_mount_id', return_value=mounted), \
                patch.object(browser, '_control_identity', return_value=control), \
                patch.object(fs, 'probe_multiplexed_capacity', side_effect=probe):
            browser._capacity(entry, '192.0.2.1', description(), lambda: permitted)
            assert observed == [False]


def test_reopening_same_mount_refreshes_values_and_advertised_paths(tmp_path):
    browser = fs.SshfsBrowser(str(tmp_path))
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    certificate = SimpleNamespace(public_key=lambda: key.public_key())
    public = key.public_key().public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH)
    first = description(paths=['/first'])
    second = description(paths=['/changed'])
    entry = dict(endpoint=('192.0.2.1', first.port, first.user, '/', public),
                 process=Mock(poll=lambda: None), mount=str(tmp_path / 'mount'))
    browser.sessions['source'] = entry
    measured = capacity.unknown_capacity(first, 'fixture')
    measured['paths'][0].update(state='known', reason=None, total_bytes='1000')
    unavailable = capacity.unknown_capacity(second, 'extension_unsupported')
    with patch.object(browser, 'available', return_value=True), \
            patch.object(browser, '_owns_mount', return_value=True), \
            patch.object(browser, '_capacity_mount_current', return_value=True), \
            patch.object(browser, '_show'), \
            patch.object(browser, '_capacity', side_effect=[measured, unavailable]) as probe:
        result1 = browser.open('source', '192.0.2.1', first, certificate, lambda: True)
        result2 = browser.open('source', '192.0.2.1', second, certificate, lambda: True)
        assert result1['capacity']['paths'][0]['total_bytes'] == '1000'
        assert result2['capacity']['paths'][0]['total_bytes'] is None
        assert result2['capacity']['paths'][0]['path'] == '/changed'
        assert probe.call_count == 2
        assert probe.call_args.args[2] is second
        assert 'capacity' not in entry  # No stale or persistent measurement cache.


def test_socket_denial_and_long_path_leave_original_mount_route_available(tmp_path):
    with patch.object(fs.shutil, 'which', return_value='/usr/bin/ssh'), \
            patch.object(fs.socket, 'socket', side_effect=PermissionError('fixture socket denial')) as socket:
        assert fs.SshfsBrowser._control_path(str(tmp_path)) is None
        assert not list(tmp_path.iterdir())
        calls = socket.call_count
        assert fs.SshfsBrowser._control_path('/' + 'a' * 100) is None
        assert socket.call_count == calls


def test_missing_control_socket_cannot_fall_back_to_new_authentication(tmp_path):
    with patch.object(capacity.subprocess, 'Popen', side_effect=AssertionError('unexpected SSH process')):
        result = capacity.probe_multiplexed_capacity('/usr/bin/ssh', str(tmp_path / 'missing'),
            '192.0.2.1', description(), lambda: True)
    assert result['reason'] == 'authenticated_transport_unavailable'
    assert result['total_bytes'] is None


def test_subsystem_exit_race_does_not_turn_optional_probe_into_open_failure(tmp_path):
    process = Mock()
    process.stdin, process.stdout = io.BytesIO(), io.BytesIO()
    process.poll.return_value = None
    process.terminate.side_effect = ProcessLookupError('owned process already exited')
    metadata = SimpleNamespace(st_mode=stat.S_IFSOCK | 0o600, st_uid=os.geteuid(), st_dev=1, st_ino=2)
    parent = SimpleNamespace(st_mode=stat.S_IFDIR | 0o700, st_uid=os.geteuid())
    report = description()
    unknown = capacity.unknown_capacity(report, 'extension_unsupported')
    with patch.object(capacity.os, 'stat', side_effect=[metadata, parent, metadata]), \
            patch.object(capacity.subprocess, 'Popen', return_value=process), \
            patch.object(capacity, '_ProcessStream'), \
            patch.object(capacity, 'probe_stream_capacity', return_value=unknown):
        result = capacity.probe_multiplexed_capacity('/usr/bin/ssh', str(tmp_path / 'socket'),
            '192.0.2.1', report, lambda: True)
    assert result['reason'] == 'extension_unsupported'
    assert process.stdin.closed and process.stdout.closed


def test_oversize_path_evidence_cannot_break_the_existing_open_reply():
    report = description(paths=['/storage/' + str(index) + '/' + 'x' * 1000 for index in range(64)])
    result = capacity.unknown_capacity(report, 'authenticated_transport_unavailable')
    assert result['reason'] == 'result_too_large'
    assert result['path'] is None and result['paths'] == [] and result['omitted_paths'] == 64
    sender = Mock()
    background._write_message(sender, {'ok': True, 'state': 'opened', 'device_id': 'a' * 32, 'capacity': result})
    wire = sender.sendall.call_args.args[0]
    assert len(wire) < background.MAX_IPC_MESSAGE
    assert json.loads(wire)['ok'] is True


def test_long_unicode_mount_path_also_has_bounded_unknown_output():
    report = description(path='/' + '\U0001f332' * 4095)
    result = capacity.unknown_capacity(report, 'authenticated_transport_unavailable')
    assert result['reason'] == 'result_too_large'
    assert len(json.dumps(result, ensure_ascii=True)) < capacity.MAX_RESULT


def test_python_matches_shared_wire_vectors():
    import base64
    vectors = Path(__file__).resolve().parents[2] / 'contracts' / 'kde-sftp-capacity-v1-vectors.json'
    data = json.loads(vectors.read_text(encoding='utf-8'))
    # The committed corpus is shared with the C# product checker.
    for vector in data['cases']:
        report = fs.description(vector['description'])
        output = io.BytesIO()
        result = capacity.probe_stream_capacity(io.BytesIO(base64.b64decode(vector['sftp_input_base64'])),
            output, report, lambda: True)
        assert result == vector['expected'], vector['name']
        assert output.getvalue() == base64.b64decode(vector['expected_requests_base64']), vector['name']
