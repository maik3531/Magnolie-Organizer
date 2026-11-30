#!/usr/bin/env python3
"""Owned loopback SSH/SFTP capacity fixture for issue #873.

Only tests need Paramiko. All keys, the known-hosts file and the OpenSSH
ControlPath belong to a temporary directory and are removed on exit. No user
SSH configuration, agents, phones, mounts or files are used. The server only
implements SFTP INIT and the two read-only capacity requests; it is not a
general file server. Values are synthetic, explicitly chosen test vectors.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
from typing import Callable


SSH_FXP_INIT = 1
SSH_FXP_VERSION = 2
SSH_FXP_STATUS = 101
SSH_FXP_EXTENDED = 200
SSH_FXP_EXTENDED_REPLY = 201
STATVFS = "statvfs@openssh.com"
SPACE_AVAILABLE = "space-available"


def wire_string(value: str | bytes) -> bytes:
    raw = value.encode("utf-8") if isinstance(value, str) else value
    return struct.pack(">I", len(raw)) + raw


def frame(payload: bytes) -> bytes:
    return struct.pack(">I", len(payload)) + payload


def init_packet(version: int = 3) -> bytes:
    return frame(struct.pack(">BI", SSH_FXP_INIT, version))


def capacity_request(request_id: int, extension: str, path: str) -> bytes:
    return frame(struct.pack(">BI", SSH_FXP_EXTENDED, request_id)
                 + wire_string(extension) + wire_string(path))


def supported_payload(*extensions: str) -> bytes:
    """MINA's legacy 'supported': five uint32, then SSH strings to EOF."""
    return bytes(20) + b"".join(wire_string(name) for name in extensions)


def supported2_payload(*extensions: str) -> bytes:
    """MINA's 'supported2': masks, two uint16, attributes, extensions."""
    return (bytes(24) + struct.pack(">II", 0, len(extensions))
            + b"".join(wire_string(name) for name in extensions))


def version_packet(mode: str) -> bytes:
    extensions = []
    if mode == "statvfs":
        extensions = [(STATVFS, b"2")]
    elif mode == "statvfs-v1":
        extensions = [(STATVFS, b"1")]
    elif mode == "space-available":
        extensions = [("supported", supported_payload(SPACE_AVAILABLE)),
                      ("supported2", supported2_payload(SPACE_AVAILABLE))]
    elif mode == "supported":
        extensions = [("supported", supported_payload(SPACE_AVAILABLE))]
    elif mode == "supported2":
        extensions = [("supported2", supported2_payload(SPACE_AVAILABLE))]
    elif mode == "both":
        extensions = [(STATVFS, b"2"),
                      ("supported2", supported2_payload(SPACE_AVAILABLE))]
    elif mode != "none":
        raise ValueError("Unknown fixture extension mode")
    return frame(struct.pack(">BI", SSH_FXP_VERSION, 3)
                 + b"".join(wire_string(name) + wire_string(value)
                            for name, value in extensions))


@dataclass(frozen=True)
class StatvfsReply:
    bsize: int = 4096
    frsize: int = 1024
    blocks: int = 100000
    bfree: int = 50000
    bavail: int = 40000
    files: int = 1000
    ffree: int = 900
    favail: int = 800
    fsid: int = 17
    flag: int = 0
    namemax: int = 255

    def packet(self, request_id: int) -> bytes:
        return frame(struct.pack(">BI11Q", SSH_FXP_EXTENDED_REPLY, request_id,
                                 self.bsize, self.frsize, self.blocks,
                                 self.bfree, self.bavail, self.files,
                                 self.ffree, self.favail, self.fsid,
                                 self.flag, self.namemax))


@dataclass(frozen=True)
class SpaceReply:
    total: int = 102400000
    unused: int = 51200000
    user_total: int = 0
    user_unused: int = 0
    allocation_unit: int = 0

    def packet(self, request_id: int) -> bytes:
        return frame(struct.pack(">BI4QI", SSH_FXP_EXTENDED_REPLY, request_id,
                                 self.total, self.unused, self.user_total,
                                 self.user_unused, self.allocation_unit))


@dataclass(frozen=True)
class SftpStatus:
    code: int = 8  # SSH_FX_OP_UNSUPPORTED
    message: str = "Unavailable fixture capacity"

    def packet(self, request_id: int) -> bytes:
        return frame(struct.pack(">BII", SSH_FXP_STATUS, request_id, self.code)
                     + wire_string(self.message) + wire_string("en"))


Reply = StatvfsReply | SpaceReply | SftpStatus


class MultiplexUnavailable(RuntimeError):
    """The execution host disallows the Unix socket required by OpenSSH."""


class CapacitySftpFixture:
    """Loopback server with an optional owned, pinned OpenSSH master.

    ``replies`` maps exact SFTP paths to synthetic response objects. Missing
    paths return OP_UNSUPPORTED. ``reply_transform`` can corrupt a complete
    response packet for negative tests. ``fragment_size`` tests stream reads.
    ``stall`` waits for fixture shutdown instead of answering a request.
    """

    def __init__(self, mode: str = "statvfs", *,
                 replies: dict[str, Reply] | None = None,
                 reply_transform: Callable[[bytes], bytes] | None = None,
                 fragment_size: int = 0, stall: bool = False):
        self.mode = mode
        self.replies = replies if replies is not None else {
            "/storage/primary": StatvfsReply(),
            "/storage/sd": StatvfsReply(blocks=200000, bfree=70000,
                                        bavail=60000, fsid=29),
        }
        self.reply_transform = reply_transform
        self.fragment_size = fragment_size
        self.stall = stall
        self.requests: list[dict] = []
        self.authentication_successes = 0
        self.password_authentications = 0
        self.subsystem_count = 0
        self.connection_count = 0
        self.errors: list[str] = []
        self.username = "magnolie-capacity-fixture"
        self.password = "synthetic-fixture-password"
        self.host = "127.0.0.1"
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._threads: list[threading.Thread] = []
        self._transports = []
        self._master = None
        self._temp = None
        self._listener = None

    def __enter__(self):
        try:
            self.start()
        except Exception:
            self.close()
            raise
        return self

    def __exit__(self, *_):
        self.close()

    def start(self):
        import paramiko
        if self._temp is not None:
            raise RuntimeError("Fixture already started")
        version_packet(self.mode)  # reject misspelled modes before resources
        self._paramiko = paramiko
        self._temp = tempfile.TemporaryDirectory(prefix="magnolie-cap-")
        self.root = Path(self._temp.name)
        os.chmod(self.root, 0o700)
        self.control_path = self.root / "control"
        self.known_hosts_path = self.root / "known_hosts"
        self.identity_path = self.root / "client_key"
        self._host_key = paramiko.RSAKey.generate(2048)
        self._client_key = paramiko.RSAKey.generate(2048)
        self._client_key.write_private_key_file(str(self.identity_path))
        os.chmod(self.identity_path, 0o600)
        self._listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._listener.bind((self.host, 0))
        self._listener.listen(8)
        self._listener.settimeout(0.1)
        self.port = self._listener.getsockname()[1]
        self.known_hosts_path.write_text(
            "[{}]:{} {} {}\n".format(self.host, self.port,
                                     self._host_key.get_name(),
                                     self._host_key.get_base64()), encoding="ascii")
        os.chmod(self.known_hosts_path, 0o600)
        thread = threading.Thread(target=self._accept, daemon=True)
        self._threads.append(thread)
        thread.start()

    def ssh_options(self) -> list[str]:
        ssh = shutil.which("ssh")
        if not ssh:
            raise RuntimeError("OpenSSH client is required for the native fixture")
        return [ssh, "-F", "/dev/null", "-T", "-o", "BatchMode=yes",
                "-o", "IdentitiesOnly=yes", "-o", "IdentityAgent=none",
                "-o", "StrictHostKeyChecking=yes",
                "-o", "UserKnownHostsFile=" + str(self.known_hosts_path),
                "-o", "GlobalKnownHostsFile=/dev/null", "-o", "UpdateHostKeys=no",
                "-o", "ConnectTimeout=3", "-o", "ConnectionAttempts=1",
                "-o", "ClearAllForwardings=yes", "-o", "ForwardAgent=no",
                "-o", "ForwardX11=no", "-o", "LogLevel=ERROR",
                "-i", str(self.identity_path), "-p", str(self.port),
                "-l", self.username]

    def ssh_command(self, *, multiplex: bool = True) -> list[str]:
        options = self.ssh_options()
        if multiplex:
            options += ["-o", "ControlPath=" + str(self.control_path),
                        "-o", "ControlMaster=no"]
        else:
            options += ["-o", "ControlPath=none", "-o", "ControlMaster=no"]
        return options + ["-s", self.host, "sftp"]

    def start_master(self):
        if self._master is not None:
            raise RuntimeError("Fixture master already started")
        command = self.ssh_options() + ["-M", "-N", "-o", "ControlPersist=no",
            "-o", "ControlPath=" + str(self.control_path), self.host]
        self._master = subprocess.Popen(command, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if self._master.poll() is not None:
                error_output = self._master.stderr.read()
                if b"unix_listener: socket: Operation not permitted" in error_output:
                    raise MultiplexUnavailable(
                        "Execution host denies OpenSSH ControlMaster Unix sockets")
                raise RuntimeError("Owned pinned OpenSSH master failed to start")
            if self.control_path.exists() and self.authentication_successes:
                return
            self._stop.wait(0.01)
        raise TimeoutError("Owned OpenSSH master did not become ready")

    def close_master(self):
        if self._master is None:
            return
        self._master.terminate()
        try:
            self._master.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self._master.kill()
            self._master.wait(timeout=3)
        self._master.stderr.close()
        self._master = None

    def close(self):
        self.close_master()
        self._stop.set()
        if self._listener is not None:
            self._listener.close()
        for transport in list(self._transports):
            transport.close()
        for thread in list(self._threads):
            thread.join(timeout=1)
        if self._temp is not None:
            self._temp.cleanup()
            self._temp = None

    def _accept(self):
        while not self._stop.is_set():
            try:
                client, _ = self._listener.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            with self._lock:
                self.connection_count += 1
            thread = threading.Thread(target=self._serve_connection,
                                      args=(client,), daemon=True)
            self._threads.append(thread)
            thread.start()

    def _serve_connection(self, client):
        paramiko = self._paramiko
        fixture = self

        class Server(paramiko.ServerInterface):
            def __init__(self):
                self.ready = {}

            def get_allowed_auths(self, username):
                return "publickey,password"

            def check_auth_publickey(self, username, key):
                if username == fixture.username and key == fixture._client_key:
                    return paramiko.AUTH_SUCCESSFUL
                return paramiko.AUTH_FAILED

            def check_auth_password(self, username, password):
                if username == fixture.username and password == fixture.password:
                    with fixture._lock:
                        fixture.password_authentications += 1
                    return paramiko.AUTH_SUCCESSFUL
                return paramiko.AUTH_FAILED

            def check_channel_request(self, kind, channel_id):
                if kind != "session":
                    return paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED
                self.ready[channel_id] = threading.Event()
                return paramiko.OPEN_SUCCEEDED

            def check_channel_subsystem_request(self, channel, name):
                if name != "sftp":
                    return False
                with fixture._lock:
                    fixture.subsystem_count += 1
                self.ready[channel.get_id()].set()
                return True

        transport = paramiko.Transport(client)
        self._transports.append(transport)
        server = Server()
        try:
            transport.add_server_key(self._host_key)
            transport.start_server(server=server)
            counted_authentication = False
            while not self._stop.is_set() and transport.is_active():
                channel = transport.accept(0.1)
                if transport.is_authenticated() and not counted_authentication:
                    with self._lock:
                        self.authentication_successes += 1
                    counted_authentication = True
                if channel is None:
                    continue
                thread = threading.Thread(target=self._serve_channel,
                    args=(channel, server.ready[channel.get_id()]), daemon=True)
                self._threads.append(thread)
                thread.start()
        except (EOFError, OSError, paramiko.SSHException):
            # Wrong host keys and interrupted negative probes close the stream.
            pass
        except Exception as error:
            with self._lock:
                self.errors.append(type(error).__name__)
        finally:
            transport.close()

    def _read_exact(self, channel, size):
        data = bytearray()
        deadline = time.monotonic() + 5
        while len(data) < size and not self._stop.is_set():
            if time.monotonic() >= deadline:
                raise TimeoutError("Fixture input timed out")
            try:
                block = channel.recv(size - len(data))
            except socket.timeout:
                continue
            if not block:
                raise EOFError
            data.extend(block)
        if len(data) != size:
            raise EOFError
        return bytes(data)

    def _read_packet(self, channel):
        size, = struct.unpack(">I", self._read_exact(channel, 4))
        if size < 1 or size > 65536:
            raise ValueError("Invalid fixture request length")
        return self._read_exact(channel, size)

    @staticmethod
    def _take_string(payload, offset):
        if offset + 4 > len(payload):
            raise ValueError("Short fixture request")
        length, = struct.unpack_from(">I", payload, offset)
        start = offset + 4
        end = start + length
        if end > len(payload):
            raise ValueError("Short fixture string")
        return payload[start:end].decode("utf-8"), end

    def _send(self, channel, packet):
        if self.fragment_size:
            for offset in range(0, len(packet), self.fragment_size):
                channel.sendall(packet[offset:offset + self.fragment_size])
        else:
            channel.sendall(packet)

    def _serve_channel(self, channel, ready):
        exit_status = 0
        try:
            channel.settimeout(0.1)
            if not ready.wait(3):
                raise TimeoutError("Fixture subsystem was not requested")
            if self._read_packet(channel) != struct.pack(">BI", SSH_FXP_INIT, 3):
                raise ValueError("Expected SFTP v3 INIT")
            self._send(channel, version_packet(self.mode))
            while not self._stop.is_set():
                request = self._read_packet(channel)
                if len(request) < 5 or request[0] != SSH_FXP_EXTENDED:
                    raise ValueError("Fixture supports only capacity requests")
                request_id, = struct.unpack_from(">I", request, 1)
                extension, offset = self._take_string(request, 5)
                path, offset = self._take_string(request, offset)
                if offset != len(request):
                    raise ValueError("Trailing bytes in fixture request")
                with self._lock:
                    self.requests.append({"request_id": request_id,
                                          "extension": extension, "path": path})
                if self.stall:
                    self._stop.wait(10)
                    return
                response = self.replies.get(path, SftpStatus())
                supported = set()
                if self.mode in ("statvfs", "both"):
                    supported.add(STATVFS)
                if self.mode in ("space-available", "supported", "supported2", "both"):
                    supported.add(SPACE_AVAILABLE)
                if extension not in supported:
                    response = SftpStatus()
                packet = response.packet(request_id)
                if self.reply_transform is not None:
                    packet = self.reply_transform(packet)
                self._send(channel, packet)
        except (EOFError, OSError):
            pass
        except Exception as error:
            exit_status = 1
            with self._lock:
                self.errors.append(type(error).__name__)
        finally:
            try:
                channel.send_exit_status(exit_status)
            except (EOFError, OSError):
                pass
            channel.close()
