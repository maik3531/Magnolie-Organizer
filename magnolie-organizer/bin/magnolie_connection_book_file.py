"""Bounded atomic replacement of the native primary book for connection sync."""

from contextlib import contextmanager
from array import array
import fcntl
import hashlib
import json
import os
import secrets
import socket
import stat
import struct


PRIMARY_BOOK_NAME = "daten.json"
PRIMARY_BOOK_TRANSACTION = ".kennwort-transaktion"
MAX_CONNECTION_BOOK_BYTES = 256 * 1024 * 1024
CONNECTION_WRITE_PREFIX = b"\x02"
_DOCUMENT_SIZES = struct.Struct("!QQQ")


class PrimaryBookReplacedError(OSError):
    """A post-replace durability error; callers may verify exact readback."""


@contextmanager
def primary_book_write_lock(root):
    """The GUI and daemon contend on one persistent, private lock inode."""
    from magnolie_hintergrund import FileLease

    lease = FileLease(os.path.join(root, ".primary-book.lock"))
    try:
        yield
    finally:
        lease.close()


def _file_identity(entry):
    if (not stat.S_ISREG(entry.st_mode) or entry.st_uid != os.getuid() or
            entry.st_nlink != 1 or stat.S_IMODE(entry.st_mode) & 0o077 or
            not 0 < entry.st_size <= MAX_CONNECTION_BOOK_BYTES):
        raise PermissionError("The primary book is not a bounded private file.")
    return entry.st_dev, entry.st_ino, entry.st_size, entry.st_mtime_ns, entry.st_ctime_ns


def _primary_identity(directory):
    return _file_identity(os.stat(PRIMARY_BOOK_NAME, dir_fd=directory, follow_symlinks=False))


@contextmanager
def _primary_directory(root):
    directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        details = os.fstat(directory)
        if details.st_uid != os.getuid() or stat.S_IMODE(details.st_mode) & 0o077:
            raise PermissionError("The primary book directory is not private.")
        if os.path.lexists(os.path.join(root, PRIMARY_BOOK_TRANSACTION)):
            raise PermissionError("A primary book transaction needs recovery.")
        yield directory, details
    finally:
        os.close(directory)


def observe_connection_primary(root, expected_sha256):
    """Verify only the fixed primary; retain no plaintext or ciphertext."""
    with primary_book_write_lock(root), _primary_directory(root) as (directory, details):
        identity = _primary_identity(directory)
        fd = os.open(PRIMARY_BOOK_NAME, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK,
                     dir_fd=directory)
        with os.fdopen(fd, "rb") as primary:
            if _file_identity(os.fstat(primary.fileno())) != identity:
                raise PermissionError("The primary book changed before verification.")
            digest = hashlib.sha256()
            remaining = identity[2]
            while remaining:
                piece = primary.read(min(256 * 1024, remaining))
                if not piece:
                    raise PermissionError("The primary book is incomplete.")
                digest.update(piece)
                remaining -= len(piece)
            if (primary.read(1) or digest.hexdigest() != expected_sha256 or
                    _file_identity(os.fstat(primary.fileno())) != identity or _primary_identity(directory) != identity):
                raise PermissionError("The primary book does not match the saved-book witness.")
        final = os.stat(root, follow_symlinks=False)
        if (final.st_dev, final.st_ino) != (details.st_dev, details.st_ino):
            raise PermissionError("The primary book directory changed.")
        return identity


def connection_primary_identity(root):
    """Recheck an already verified file without reopening its book contents."""
    with _primary_directory(root) as (directory, details):
        identity = _primary_identity(directory)
        final = os.stat(root, follow_symlinks=False)
        if (final.st_dev, final.st_ino) != (details.st_dev, details.st_ino):
            raise PermissionError("The primary book directory changed.")
        return identity


def require_connection_key_envelope(root, expected_identity, candidate):
    """The remote writer may replace the body, never the primary key envelope."""
    fields = ("magnolie", "fassung", "verfahren", "dekKennung", "runden", "salz", "dekNonce", "dekDaten")
    with _primary_directory(root) as (directory, _details):
        fd = os.open(PRIMARY_BOOK_NAME, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK,
                     dir_fd=directory)
        with os.fdopen(fd, "rb") as primary:
            if _file_identity(os.fstat(primary.fileno())) != expected_identity:
                raise PermissionError("The connection encryption envelope changed.")
            raw = primary.read(expected_identity[2] + 1)
            if (len(raw) != expected_identity[2] or
                    _file_identity(os.fstat(primary.fileno())) != expected_identity):
                raise PermissionError("The connection encryption envelope changed.")
        original = json.loads(raw)
        if not isinstance(original, dict) or any(original.get(key) != candidate.get(key) for key in fields):
            raise PermissionError("The connection encryption envelope changed.")


def _document_seals():
    return fcntl.F_SEAL_SEAL | fcntl.F_SEAL_WRITE | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_GROW


@contextmanager
def seal_connection_documents(*texts):
    """Prepare the immutable descriptor before opening the daemon socket."""
    if len(texts) not in (2, 3):
        raise ValueError("Invalid native connection document count.")
    fd = os.memfd_create("magnolie-connection-book", os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
    with os.fdopen(fd, "w+b") as documents:
        documents.write(b"\0" * _DOCUMENT_SIZES.size)
        sizes = []
        for text in texts:
            size = 0
            for offset in range(0, len(text), 256 * 1024):
                piece = text[offset:offset + 256 * 1024].encode("utf-8")
                size += len(piece)
                if size > MAX_CONNECTION_BOOK_BYTES:
                    raise ValueError("The connection book exceeds the native size limit.")
                documents.write(piece)
            if not size:
                raise ValueError("An empty connection book cannot be delivered.")
            sizes.append(size)
        documents.seek(0)
        documents.write(_DOCUMENT_SIZES.pack(*(sizes + [0] * (3 - len(sizes)))))
        documents.flush()
        fcntl.fcntl(fd, fcntl.F_ADD_SEALS, _document_seals())
        yield fd


def send_connection_documents(connection, fd):
    if connection.sendmsg([CONNECTION_WRITE_PREFIX], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array("i", [fd]))]) != 1:
        raise OSError("The connection book descriptor was not sent.")


@contextmanager
def receive_connection_documents(connection):
    descriptors = array("i")
    prefix, ancillary, flags, _ = connection.recvmsg(
        1, socket.CMSG_SPACE(descriptors.itemsize), socket.MSG_CMSG_CLOEXEC)
    try:
        for level, kind, data in ancillary:
            if level == socket.SOL_SOCKET and kind == socket.SCM_RIGHTS:
                descriptors.frombytes(data[:len(data) - len(data) % descriptors.itemsize])
        if prefix != CONNECTION_WRITE_PREFIX or flags & socket.MSG_CTRUNC or len(ancillary) != 1 or len(descriptors) != 1:
            raise PermissionError("Expected exactly one connection book descriptor.")
        descriptor = descriptors[0]
        if fcntl.fcntl(descriptor, fcntl.F_GET_SEALS) & _document_seals() != _document_seals():
            raise PermissionError("The connection book descriptor is mutable.")
        yield descriptor
    finally:
        for descriptor in descriptors:
            os.close(descriptor)


def read_connection_documents(descriptor, *, count=3):
    """Use exact descriptor bounds and offsets, never the sender's file cursor."""
    size = os.fstat(descriptor).st_size
    header = os.pread(descriptor, _DOCUMENT_SIZES.size, 0)
    if len(header) != _DOCUMENT_SIZES.size:
        raise ValueError("The connection book descriptor is incomplete.")
    sizes = _DOCUMENT_SIZES.unpack(header)
    if (count not in (2, 3) or any(not 0 < length <= MAX_CONNECTION_BOOK_BYTES for length in sizes[:count]) or
            any(sizes[count:]) or size != _DOCUMENT_SIZES.size + sum(sizes)):
        raise ValueError("The connection book descriptor does not match its bounds.")
    offset = _DOCUMENT_SIZES.size
    result = []
    for length in sizes[:count]:
        data = os.pread(descriptor, length, offset)
        if len(data) != length:
            raise ValueError("The connection book descriptor ended early.")
        result.append(data.decode("utf-8"))
        offset += length
    return result


def write_connection_primary(root, payload, require_current, *, expected_identity=None):
    """Stage privately, then replace only the same primary under caller-owned locks."""
    with primary_book_write_lock(root):
        return _write_connection_primary(root, payload, require_current, expected_identity)


def _write_connection_primary(root, payload, require_current, expected_identity):
    with _primary_directory(root) as (directory, opened):
        before = _primary_identity(directory)
        if expected_identity is not None and before != expected_identity:
            raise PermissionError("The primary book no longer matches the native connection witness.")
        temporary = ".magnolie-" + secrets.token_hex(16)
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                     0o600, dir_fd=directory)
        try:
            with os.fdopen(fd, "wb") as stage:
                os.fchmod(stage.fileno(), 0o600)
                size = 0
                for offset in range(0, len(payload), 256 * 1024):
                    piece = payload[offset:offset + 256 * 1024].encode("utf-8")
                    size += len(piece)
                    if size > MAX_CONNECTION_BOOK_BYTES:
                        raise ValueError("The connection book exceeds the native size limit.")
                    stage.write(piece)
                if not size:
                    raise ValueError("The connection book is empty.")
                stage.flush()
                staged = os.fstat(stage.fileno())
                os.fsync(stage.fileno())
                require_current()
                named = os.stat(root, follow_symlinks=False)
                if ((named.st_dev, named.st_ino) != (opened.st_dev, opened.st_ino) or
                        _primary_identity(directory) != before):
                    raise PermissionError("The primary book changed before replacement.")
                source = os.stat(temporary, dir_fd=directory, follow_symlinks=False)
                if (source.st_dev, source.st_ino, source.st_size, source.st_ctime_ns) != (
                        staged.st_dev, staged.st_ino, staged.st_size, staged.st_ctime_ns):
                    raise PermissionError("The staged book changed before replacement.")
                os.replace(temporary, PRIMARY_BOOK_NAME, src_dir_fd=directory, dst_dir_fd=directory)
            try:
                os.fsync(directory)
                saved = _primary_identity(directory)
                if saved[:3] != (staged.st_dev, staged.st_ino, staged.st_size):
                    raise OSError("The connection book changed after replacement.")
            except OSError as error:
                raise PrimaryBookReplacedError(*error.args) from error
            return saved
        finally:
            try:
                os.unlink(temporary, dir_fd=directory)
            except FileNotFoundError:
                pass
