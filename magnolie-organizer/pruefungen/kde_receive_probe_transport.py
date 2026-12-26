"""Private loopback TLS sender for the explicit KDE receive probe (#756/#916).

Both peers use the selected product's certificate checks.  Only the pre-approved
pairing fixture is synthetic.  Neither backend's discovery service is started.
"""

import errno
from pathlib import Path
import socket
import threading


class ProbeBlocked(RuntimeError):
    """The local test infrastructure is unavailable; this is not a pass."""


class LoopbackSender:
    """One temporary paired sender, real control TLS and sequential payload TLS."""

    TIMEOUT = 10

    def __init__(self, kde, receiver, root):
        if kde.SSL is None:
            raise ProbeBlocked("pyopenssl_unavailable")
        self.kde = kde
        self.receiver = receiver
        self.phone = kde.KDEConnectSMSBackend(str(Path(root) / "phone"), "Probe phone")
        self.device_id = self.phone.store.device_id
        self.worker = None
        self.control_authenticated = False
        self.payload_transfers = 0
        self._control = None
        self._receiver_stream = None
        self._resources = []
        self._threads = []
        self._resource_lock = threading.Lock()
        self._closed = False

        # A fresh, explicitly approved fixture, never an existing phone profile.
        # save_peer alone only pins TLS and deliberately does not grant pairing.
        for owner, peer in ((receiver, self.phone), (self.phone, receiver)):
            owner.store.save_peer(peer.store.device_id, peer.store.device_name,
                                  peer.store.certificate)
            owner.store.peers[peer.store.device_id].update(
                paired=True, pairingConfirmedMs=1)
            owner.store._write_peers()

    def _track(self, resource):
        with self._resource_lock:
            self._resources.append(resource)
        return resource

    def _listener(self):
        for port in range(self.kde.MIN_TCP_PORT, self.kde.MAX_TCP_PORT + 1):
            listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                listener.bind(("127.0.0.1", port))
                listener.listen(1)
                listener.settimeout(self.TIMEOUT)
                return self._track(listener), port
            except OSError as error:
                listener.close()
                if error.errno != errno.EADDRINUSE:
                    raise ProbeBlocked("loopback_listener_unavailable") from error
        raise ProbeBlocked("no_free_kde_loopback_port")

    def _start(self, target, name):
        result = {"error": None, "value": None}

        def run():
            try:
                result["value"] = target()
            except Exception as error:
                result["error"] = error

        thread = threading.Thread(target=run, daemon=True, name=name)
        self._threads.append(thread)
        thread.start()
        return thread, result

    def _finish(self, thread, result):
        thread.join(self.TIMEOUT)
        if thread.is_alive():
            raise TimeoutError("loopback_sender_did_not_finish")
        if result["error"] is not None:
            raise result["error"]
        return result["value"]

    def connect(self):
        if self._closed or self.worker is not None:
            raise RuntimeError("loopback_control_already_used")
        kde = self.kde
        listener, port = self._listener()

        def accept_control():
            raw, address = listener.accept()
            self._track(raw)
            raw.settimeout(self.TIMEOUT)
            if address[0] != "127.0.0.1":
                raise RuntimeError("non_loopback_control")
            plain = kde.validate_identity(kde.read_packet(raw))
            if (plain.get("deviceId") != self.receiver.store.device_id
                    or plain.get("targetDeviceId") != self.device_id
                    or plain.get("targetProtocolVersion") != kde.PROTOCOL_VERSION):
                raise RuntimeError("unexpected_control_identity")
            remote = kde.DiscoveredDevice("127.0.0.1", port, plain)
            stream, identity, certificate = self.phone._tls_connection(remote, accepted=raw)
            self._track(stream)
            if (identity["deviceId"] != self.receiver.store.device_id
                    or certificate.fingerprint(kde.hashes.SHA256()) !=
                    self.receiver.store.certificate.fingerprint(kde.hashes.SHA256())):
                raise RuntimeError("receiver_control_pin_mismatch")
            return stream

        thread, result = self._start(accept_control, "kde-probe-control")
        try:
            advertised = kde.validate_identity(self.phone.identity_packet(tcp_port=port),
                                                require_tcp=True)
            remote = kde.DiscoveredDevice("127.0.0.1", port, advertised)
            stream, identity, certificate = self.receiver._tls_connection(remote)
            self._receiver_stream = self._track(stream)
            self._control = self._finish(thread, result)
            if (identity["deviceId"] != self.device_id
                    or certificate.fingerprint(kde.hashes.SHA256()) !=
                    self.phone.store.certificate.fingerprint(kde.hashes.SHA256())):
                raise RuntimeError("sender_control_pin_mismatch")
            self.worker = self.receiver._remember_connection(
                stream, identity, certificate, "127.0.0.1", port, start=True)
            self.control_authenticated = True
            return self.worker
        finally:
            listener.close()

    def send_packet(self, packet):
        """Send a normal protocol packet through the authenticated control TLS."""
        if self._closed or self._control is None or self._control.closed:
            raise RuntimeError("loopback_control_not_connected")
        self._control.sendall(self.kde.encode_packet(packet))

    def send_file(self, name, data, number_of_files, total_payload_size, packet_id=1):
        """Send one announced payload; sequential calls model Android uploads."""
        if not isinstance(data, bytes):
            raise TypeError("probe_payload_must_be_bytes")
        listener, port = self._listener()

        def send_payload():
            raw, address = listener.accept()
            self._track(raw)
            raw.settimeout(self.TIMEOUT)
            if address[0] != "127.0.0.1":
                raise RuntimeError("non_loopback_payload")
            stream = self._track(self.phone._payload_tls_connection(
                self.receiver.store.device_id, "127.0.0.1", port, accepted=raw))
            try:
                stream.sendall(data)
            finally:
                stream.close()

        thread, result = self._start(send_payload, "kde-probe-payload")
        try:
            self.send_packet({"id": packet_id, "type": self.kde.SHARE_TYPE,
                "body": {"filename": name, "numberOfFiles": number_of_files,
                         "totalPayloadSize": total_payload_size},
                "payloadSize": len(data), "payloadTransferInfo": {"port": port}})
            self._finish(thread, result)
            self.payload_transfers += 1
        finally:
            listener.close()

    def close_control(self):
        """Close real TLS and wait for the real receiver reader's teardown."""
        if self._control is not None:
            self._control.close()
        if self.worker is not None:
            self.worker.thread.join(self.TIMEOUT)
            if self.worker.thread.is_alive():
                raise TimeoutError("receiver_control_reader_did_not_stop")

    def close(self):
        if self._closed:
            return
        self._closed = True
        with self._resource_lock:
            resources = tuple(reversed(self._resources))
        for resource in resources:
            try:
                resource.close()
            except OSError:
                pass
        if self.worker is not None:
            self.worker.close(join=True)
        self.phone.stop()
        for thread in self._threads:
            thread.join(self.TIMEOUT)
        if self.worker is not None:
            self.worker.thread.join(self.TIMEOUT)
        if (any(thread.is_alive() for thread in self._threads)
                or (self.worker is not None and self.worker.thread.is_alive())):
            raise TimeoutError("loopback_probe_cleanup_incomplete")

    def __enter__(self):
        return self

    def __exit__(self, _kind, _value, _traceback):
        self.close()
