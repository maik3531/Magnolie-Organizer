"""Native descriptor-bound no-replace publication groundwork (#329).

Only a native accepted operation may supply the destination, immutable mapping,
reserved private owner and live binding/publication gate. No directory chooser,
store/key/default creation, network handler, saved ACK or photo baseline exists
here. Closing preserves owned cache for explicit recovery; crash-time publication
proof still needs the durable native receipt/index integration.
"""
from __future__ import annotations
from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
import re
import stat
import sys
import threading
from types import MappingProxyType
import unicodedata

from magnolie_file_transfer import (CHUNK_BYTES, FileManifest, ManifestFile, NativeTransferBinding,
    ResumeLedger, TransferError)
from magnolie_publication_journal import ProtectedPublicationJournal, PublicationWitness
from magnolie_file_acceptance import NativeAcceptedTransfer


def _animated_gif():
    """Notes NativeImageAnimation.gif: request one bounded field at a time."""
    from struct import unpack

    def colors(flags):
        return (2 << (flags & 7)) if flags & 128 else 0

    blocks = 0

    def sub_blocks():
        nonlocal blocks
        data = False
        while blocks < 100_000:
            blocks += 1
            size = (yield 1)[0]
            if not size:
                return data
            yield size
            data = True
        return None

    if (yield 6) not in (b"GIF87a", b"GIF89a"):
        return False
    width, height, flags = unpack("<HHBxx", (yield 7))
    if not width or not height:
        return False
    global_colors = colors(flags)
    if global_colors:
        yield 3 * global_colors
    control = False
    transparent = -1
    frames = 0
    while blocks < 100_000:
        blocks += 1
        marker = (yield 1)[0]
        if marker == 0x3B:
            return frames > 1 and not control
        if marker == 0x21:
            label = (yield 1)[0]
            if label == 0xF9:
                size, flags, _, _, index, end = yield 6
                if control or size != 4 or flags & 0xE0 or ((flags >> 2) & 7) > 3 or end:
                    return False
                transparent = index if flags & 1 else -1
                control = True
            elif label in (0xFE, 0xFF):
                if label == 0xFF:
                    blocks += 1
                    if blocks > 100_000 or (yield 1)[0] != 11:
                        return False
                    yield 11
                if (yield from sub_blocks()) is None:
                    return False
            else:
                return False
        elif marker == 0x2C:
            left, top, w, h, flags = unpack("<HHHHB", (yield 9))
            if not w or not h or left + w > width or top + h > height or flags & 0x18:
                return False
            local = colors(flags)
            palette = local or global_colors
            if not palette or transparent >= palette:
                return False
            if local:
                yield 3 * local
            if not 2 <= (yield 1)[0] <= 8 or not (yield from sub_blocks()):
                return False
            control = False
            transparent = -1
            frames += 1
        else:
            return False
    return False


def verify_staged_animation(ledger, file_id, read_chunk) -> bool:
    """Return the format verdict only after full ledger verification and EOF."""
    parser = _animated_gif()
    need = next(parser)
    pending = b""
    animated = False

    def observe(member, offset, size):
        nonlocal need, pending, animated
        part = read_chunk(member, offset, size)
        if not part or type(part) is not bytes:
            return part
        if not need:
            animated = False  # Later bytes after a trailer, or already invalid.
            return part
        data = pending + part
        pos = 0
        while pos + need <= len(data):
            pos += need
            try:
                need = parser.send(data[pos - need:pos])
            except StopIteration as result:
                animated = result.value and pos == len(data)
                need = 0
                break
        pending = data[pos:] if need else b""  # At most 767 bytes across reads.
        return part

    ledger.verified_file(file_id, observe)
    return animated


def _read_original_data(check_directories, parent, name, key, file, *, links):
    check_directories()
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK, dir_fd=parent)
    with os.fdopen(fd, "rb") as source:
        before = os.fstat(source.fileno())
        if (not stat.S_ISREG(before.st_mode) or (before.st_dev, before.st_ino) != key or before.st_uid != os.geteuid()
                or before.st_mode & 0o077 or before.st_nlink not in links or before.st_size != file.size):
            raise TransferError("native_publication_original_changed")
        digest = sha256(); remaining = file.size
        while remaining:
            part = source.read(min(CHUNK_BYTES, remaining))
            if not part:
                raise TransferError("native_publication_readback_truncated")
            digest.update(part); remaining -= len(part)
        if source.read(1) or digest.hexdigest() != file.sha256:
            raise TransferError("native_publication_readback_mismatch")
        after = os.fstat(source.fileno())
        current = os.stat(name, dir_fd=parent, follow_symlinks=False)
        signature = NativeFilePublisher._signature
        if signature(before) != signature(after) or signature(current) != signature(after):
            raise TransferError("native_publication_original_changed")
    check_directories()
    return signature(after)


@dataclass(frozen=True)
class NativePublishedFile:
    file_id: str
    manifest_sha256: str
    relative_path: str
    sha256: str
    size: int
    device: int
    inode: int
    cleanup_pending: bool

    @property
    def is_saved_receipt(self):
        return False  # Physical readback evidence is not a durable/shared ACK.

    @property
    def grants_write_authority(self):
        return False


class NativeFilePublisher:
    PREFIX = ".magnolie-publication-"
    MAX_DIRECTORY_ENTRIES = 10_000

    def __init__(self, destination, manifest, binding, current_binding, publication_gate, *, owner, targets=None,
            boundary=lambda _: None, journal=None, accepted=None, _renewal=None):
        if sys.platform != "linux" or not hasattr(os, "O_NOFOLLOW") or not os.path.isdir("/proc/self/fd"):
            raise TransferError("native_descriptor_publication_platform_required")
        if type(manifest) is not FileManifest or type(binding) is not NativeTransferBinding:
            raise TransferError("native_publication_context_required")
        if (binding.sender_id != manifest.sender_id or binding.receiver_id != manifest.receiver_id
                or type(owner) is not str or re.fullmatch(r"[0-9a-f]{32}", owner) is None):
            raise TransferError("native_publication_identity_mismatch")
        if not callable(current_binding) or not callable(publication_gate) or current_binding() != binding:
            raise TransferError("native_publication_binding_revoked")
        values = {file.id: file.path for file in manifest.files} if targets is None else dict(targets)
        if set(values) != {file.id for file in manifest.files}:
            raise TransferError("native_publication_mapping_incomplete")
        # Reuse the complete native manifest's portable/collision/path checks.
        FileManifest(manifest.transfer_id, manifest.source_id, manifest.sender_id, manifest.receiver_id,
            tuple(ManifestFile(file.id, values[file.id], file.size, file.sha256) for file in manifest.files), manifest.total_bytes)
        if any(part.startswith(self.PREFIX) for path in values.values() for part in path.split("/")):
            raise TransferError("native_publication_reserved_mapping")
        if accepted is not None:
            if (type(accepted) is not NativeAcceptedTransfer or accepted.manifest != manifest or accepted.binding != binding
                    or dict(accepted.targets) != values or str(Path(destination)) != accepted.destination.path):
                raise TransferError("native_publication_acceptance_mismatch")
            accepted.verify(current_binding)
        self._accepted = accepted
        if journal is not None:
            if type(journal) is not ProtectedPublicationJournal:
                raise TransferError("native_publication_journal_required")
            journal.require_new_operation(manifest, binding, values, owner)
        self._journal = journal
        self._manifest, self._binding = manifest, binding
        self._targets = MappingProxyType(values)
        self._current, self._publication_gate, self._boundary = current_binding, publication_gate, boundary
        self._gate = threading.RLock()
        self._root = Path(destination)
        if not self._root.is_absolute() or self._root.resolve(strict=True) != self._root:
            raise TransferError("native_publication_canonical_destination_required")
        self._ancestors = [(path, self._key(os.lstat(path))) for path in (self._root, *self._root.parents)]
        if any(not stat.S_ISDIR(os.lstat(path).st_mode) for path, _ in self._ancestors):
            raise TransferError("native_publication_linked_destination")
        self._root_fd = os.open(self._root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        self._cache_fd = None
        self._cache_name = self.PREFIX + owner  # Native reserved owner, NOT the peer's transfer ID.
        self._closed = False
        self._owned = {}
        self._published = {}
        self._uncertain = set()
        self._attempted = False
        try:
            self._directory(self._root_fd, private=False)
            if _renewal is None:
                self._mutate(lambda: os.mkdir(self._cache_name, mode=0o700, dir_fd=self._root_fd))
            else:
                from magnolie_file_receive import NativeFileReceiveOperation
                from magnolie_transfer_job_catalog import ProtectedTransferJobCatalog
                receiver,catalog,permit,expected_key=_renewal
                if type(receiver) is not NativeFileReceiveOperation or type(catalog) is not ProtectedTransferJobCatalog:
                    raise TransferError('native_publication_unpublished_end_changed')
                catalog._validate_publication_renewal(receiver,permit)
                if receiver._accepted!=accepted or receiver._journal is not journal:
                    raise TransferError('native_publication_unpublished_end_changed')
            self._cache_fd = os.open(self._cache_name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=self._root_fd)
            self._cache_key = self._key(os.fstat(self._cache_fd))
            if _renewal is not None:
                if self._cache_key!=tuple(expected_key) or self._cache_entries():
                    raise TransferError('native_publication_unpublished_end_changed')
                catalog._validate_publication_renewal(receiver,permit)
            os.fsync(self._root_fd)
            self._fresh()
        except BaseException:
            self.close()
            raise

    @staticmethod
    def _key(metadata):
        return metadata.st_dev, metadata.st_ino

    @staticmethod
    def _signature(value):
        return (value.st_dev, value.st_ino, value.st_size, value.st_mode, value.st_uid, value.st_gid,
                value.st_nlink, value.st_mtime_ns, value.st_ctime_ns)

    @property
    def manifest(self):
        return self._manifest

    @property
    def binding(self):
        return self._binding

    @property
    def targets(self):
        return self._targets

    @staticmethod
    def _directory(fd, *, private):
        value = os.fstat(fd)
        if (not stat.S_ISDIR(value.st_mode) or value.st_uid != os.geteuid()
                or value.st_mode & (0o077 if private else 0o022)):
            raise TransferError("native_publication_unsafe_directory")

    def _directories(self):
        if self._closed:
            raise TransferError("native_publication_closed")
        for path, key in self._ancestors:
            value = os.lstat(path)
            if not stat.S_ISDIR(value.st_mode) or self._key(value) != key:
                raise TransferError("native_publication_destination_changed")
        if self._key(os.fstat(self._root_fd)) != self._ancestors[0][1]:
            raise TransferError("native_publication_destination_changed")
        self._directory(self._root_fd, private=False)
        if self._cache_fd is not None:
            value = os.stat(self._cache_name, dir_fd=self._root_fd, follow_symlinks=False)
            if not stat.S_ISDIR(value.st_mode) or self._key(value) != self._cache_key:
                raise TransferError("native_publication_cache_changed")
            self._directory(self._cache_fd, private=True)

    def _fresh(self):
        self._directories()
        if self._accepted is not None:
            # The constructor pins the same binding. Acceptance verifies it
            # freshly on both sides of the destination check.
            self._accepted.verify(self._current)
        elif self._current() != self.binding:
            raise TransferError("native_publication_binding_revoked")

    def _cache_entries(self):
        names = set()
        with os.scandir(self._cache_fd) as entries:
            for entry in entries:
                if entry.name not in self._owned or len(names) >= len(self._owned) or not entry.is_file(follow_symlinks=False):
                    raise TransferError("native_publication_unknown_cache_preserved")
                names.add(entry.name)
        if names != set(self._owned):
            raise TransferError("native_publication_unknown_cache_preserved")
        return names

    def _mutate(self, action):
        executed = False
        value = None
        def guarded():
            nonlocal executed, value
            if executed:
                raise TransferError("native_publication_gate_repeated")
            executed = True
            self._fresh()
            value = action()
            self._fresh()
        self._fresh()
        self._publication_gate(self.binding, guarded)
        if not executed:
            raise TransferError("native_publication_gate_did_not_execute")
        return value

    @staticmethod
    def _alias(name):
        return unicodedata.normalize("NFC", name).casefold()

    def _check_alias(self, parent, name):
        count = 0
        with os.scandir(parent) as entries:
            for entry in entries:
                count += 1
                if count > self.MAX_DIRECTORY_ENTRIES:
                    raise TransferError("native_publication_directory_limit")
                if self._alias(entry.name) == self._alias(name) and entry.name != name:
                    raise TransferError("native_publication_path_alias")

    def _parents(self, relative):
        fds = [os.dup(self._root_fd)]
        try:
            for name in relative.split("/")[:-1]:
                self._fresh(); self._check_alias(fds[-1], name)
                try:
                    value = os.stat(name, dir_fd=fds[-1], follow_symlinks=False)
                except FileNotFoundError:
                    def create():
                        try:
                            os.mkdir(name, mode=0o700, dir_fd=fds[-1])
                        except FileExistsError:
                            pass
                        os.fsync(fds[-1])
                    self._mutate(create)
                    value = os.stat(name, dir_fd=fds[-1], follow_symlinks=False)
                if not stat.S_ISDIR(value.st_mode):
                    raise TransferError("native_publication_linked_parent")
                fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fds[-1])
                fds.append(fd)
                if self._key(os.fstat(fd)) != self._key(value):
                    raise TransferError("native_publication_parent_changed")
                self._directory(fd, private=False)
            return fds
        except BaseException:
            for fd in reversed(fds):
                os.close(fd)
            raise

    def _chain(self, relative, fds):
        self._fresh()
        for index, name in enumerate(relative.split("/")[:-1]):
            value = os.stat(name, dir_fd=fds[index], follow_symlinks=False)
            if not stat.S_ISDIR(value.st_mode) or self._key(value) != self._key(os.fstat(fds[index + 1])):
                raise TransferError("native_publication_parent_changed")
            self._directory(fds[index + 1], private=False)

    def _data(self, parent, name, key, file, *, links):
        return _read_original_data(self._directories, parent, name, key, file, links=links)

    def require_output_capacity(self):
        """Check the actual output filesystem before starting publication."""
        with self._gate:
            self._fresh()
            available = os.fstatvfs(self._cache_fd)
            self._fresh()
            block_size = available.f_frsize or available.f_bsize
            files = self.manifest.files
            # Each original occupies a separate temporary inode, then the
            # final name links that same inode. A zero total is unreported.
            if available.f_blocks and block_size:
                blocks = sum((file.size + block_size - 1) // block_size for file in files)
                if blocks > available.f_bavail:
                    raise TransferError("native_publication_insufficient_space")
            if available.f_files and len(files) > available.f_favail:
                raise TransferError("native_publication_insufficient_space")

    def publish(self, file_id, ledger, read_chunk):
        with self._gate:
            self._attempted=True # Set BEFORE any preflight, staging or target mutation.
            self._fresh()
            self._cache_entries()
            if (type(ledger) is not ResumeLedger or ledger.manifest != self.manifest or ledger.binding != self.binding):
                raise TransferError("native_publication_ledger_mismatch")
            if file_id in self._uncertain:
                raise TransferError("native_publication_repair_pending")
            file = next((value for value in self.manifest.files if value.id == file_id), None)
            if file is None:
                raise TransferError("native_publication_unknown_member")
            relative = self.targets[file_id]
            fds = self._parents(relative)
            source_fd = None
            try:
                self._chain(relative, fds)
                name = relative.split("/")[-1]
                self._check_alias(fds[-1], name)
                previous = self._published.get(file_id)
                if previous is not None:
                    self._data(fds[-1], name, (previous.device, previous.inode), file, links={1, 2})
                    self._chain(relative, fds)
                    return previous  # Same native operation: no duplicate save.
                try:
                    os.stat(name, dir_fd=fds[-1], follow_symlinks=False)
                except FileNotFoundError:
                    pass
                else:
                    raise TransferError("native_publication_existing_target_preserved")
                ledger.verified_file(file_id, read_chunk)  # Actual staged full SHA/EOF, not totals/timestamps.
                self._fresh()
                temporary = "member-" + file_id + ".part"
                fd = os.open(temporary, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                    0o600, dir_fd=self._cache_fd)
                key = self._key(os.fstat(fd))
                self._owned[temporary] = (key, None)
                digest = sha256(); offset = 0
                try:
                    while offset < file.size:
                        self._fresh()
                        amount = min(CHUNK_BYTES, file.size - offset)
                        part = read_chunk(file_id, offset, amount)
                        if type(part) is not bytes or len(part) != amount:
                            raise TransferError("native_publication_source_size_changed")
                        view = memoryview(part)
                        while view:
                            self._fresh()
                            written = os.write(fd, view)
                            if written <= 0:
                                raise TransferError("native_publication_stalled_write")
                            digest.update(view[:written]); offset += written; view = view[written:]
                    if read_chunk(file_id, file.size, 1) != b"" or digest.hexdigest() != file.sha256:
                        raise TransferError("native_publication_source_digest_changed")
                    os.fsync(fd)
                finally:
                    try:
                        actual = os.fstat(fd)
                        named = os.stat(temporary, dir_fd=self._cache_fd, follow_symlinks=False)
                        if self._key(actual) == key == self._key(named) and actual.st_size == offset:
                            # Exact bytes successfully written by this native
                            # instance, also after cancellation/partial failure.
                            self._owned[temporary] = (key, ManifestFile(file.id, file.path, offset, digest.hexdigest()))
                    finally:
                        os.close(fd)
                os.fsync(self._cache_fd)
                signature = self._data(self._cache_fd, temporary, key, file, links={1})
                source_fd = os.open(temporary, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK, dir_fd=self._cache_fd)
                if self._signature(os.fstat(source_fd)) != signature:
                    raise TransferError("native_publication_original_changed")
                self._boundary("before-publication")
                self._chain(relative, fds)
                witness = PublicationWitness(file_id, key[0], key[1], tuple(self._key(os.fstat(fd)) for fd in fds))
                if self._journal is not None:
                    self._journal.append("prepared", witness)
                def link():
                    self._chain(relative, fds); self._check_alias(fds[-1], name)
                    if (self._signature(os.fstat(source_fd)) != signature or
                            self._key(os.stat(temporary, dir_fd=self._cache_fd, follow_symlinks=False)) != key):
                        raise TransferError("native_publication_original_changed")
                    # Linux linkat via this process's held file descriptor:
                    # a swapped source filename cannot publish a symlink or
                    # a different inode. No full-file IO under the grant gate,
                    # and no unsafe source-path fallback.
                    os.link("/proc/self/fd/" + str(source_fd), name, dst_dir_fd=fds[-1], follow_symlinks=True)
                    # From this exact point onward, a failed ACK/cleanup may not
                    # silently retry another filename or overwrite the target.
                    self._uncertain.add(file_id)
                    os.fsync(fds[-1])
                self._mutate(link)
                if self._journal is not None:
                    self._journal.append("linked", witness)
                self._boundary("published")
                self._data(fds[-1], name, key, file, links={2})
                self._chain(relative, fds)
                if self._journal is not None:
                    self._journal.append("verified", witness)
                    self._chain(relative, fds)
                evidence = NativePublishedFile(file_id, self.manifest.fingerprint, relative, file.sha256, file.size, key[0], key[1], False)
                self._published[file_id] = evidence
                self._uncertain.remove(file_id)
                try:
                    self._data(self._cache_fd, temporary, key, file, links={2})
                    os.unlink(temporary, dir_fd=self._cache_fd)
                    self._owned.pop(temporary)
                    os.fsync(self._cache_fd)
                except (OSError, TransferError):
                    evidence = NativePublishedFile(file_id, self.manifest.fingerprint, relative, file.sha256, file.size, key[0], key[1], True)
                    self._published[file_id] = evidence
                return evidence
            finally:
                if source_fd is not None:
                    os.close(source_fd)
                for fd in reversed(fds):
                    os.close(fd)

    def discard_owned_cache(self):
        """Exact local cache only, also after grant revocation. Never unlinks
        user destination files or removes unknown/private concurrent entries.
        This does not make a publication durable or acknowledge its sender.
        """
        with self._gate:
            self._directories()
            self._cache_entries()
            for name, (key, file) in self._owned.items():
                if file is None:
                    raise TransferError("native_publication_partial_witness_missing")
                self._data(self._cache_fd, name, key, file, links={1, 2})
            for name, (key, file) in list(self._owned.items()):
                self._data(self._cache_fd, name, key, file, links={1, 2})
                os.unlink(name, dir_fd=self._cache_fd); self._owned.pop(name)
            os.fsync(self._cache_fd)
            os.rmdir(self._cache_name, dir_fd=self._root_fd)
            os.fsync(self._root_fd)
            self.close()

    def close(self):
        with self._gate:
            if self._closed:
                return
            self._closed = True
            if self._cache_fd is not None:
                os.close(self._cache_fd)
            os.close(self._root_fd)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


@dataclass(frozen=True)
class NativePublicationObservation:
    file_id: str
    relative_path: str
    journal_phase: str | None
    state: str
    reason: str = ""

    @property
    def is_saved_receipt(self):
        return False

    @property
    def grants_write_authority(self):
        return False


def inspect_publication_destination(destination, manifest, binding, targets, journal, file_id, current_binding):
    """Read-only native restart observation. No cache opens, mkdir, link,
    rename, delete, record appends or implicit resumption. Absence stays HOLD.
    Even matching original bytes require separate durable receipt integration.
    """
    if (type(manifest) is not FileManifest or type(binding) is not NativeTransferBinding
            or type(journal) is not ProtectedPublicationJournal or not callable(current_binding)):
        raise TransferError("native_publication_context_required")
    targets = dict(targets)
    journal.require_context(manifest, binding, targets)
    if file_id not in targets:
        raise TransferError("native_publication_unknown_member")
    evidence = journal.inspect(file_id)
    def result(state, reason=""):
        return NativePublicationObservation(file_id, targets[file_id], evidence.phase if evidence else None, state, reason)
    def fresh():
        if current_binding() != binding:
            raise TransferError("native_publication_binding_revoked")
    fresh()
    if evidence is None:
        return result("no_record")  # Not evidence of never having published.
    root = Path(destination)
    if not root.is_absolute():
        raise TransferError("native_publication_canonical_destination_required")
    try:
        resolved = root.resolve(strict=True)
    except FileNotFoundError:
        fresh()
        return result("unconfirmed_absence")
    if resolved != root:
        raise TransferError("native_publication_canonical_destination_required")
    ancestors = [(path, NativeFilePublisher._key(os.lstat(path))) for path in (root, *root.parents)]
    fds = []
    names = targets[file_id].split("/")
    def directories():
        fresh()
        for path, key in ancestors:
            value = os.lstat(path)
            if not stat.S_ISDIR(value.st_mode) or NativeFilePublisher._key(value) != key:
                raise TransferError("native_publication_destination_changed")
        for index, fd in enumerate(fds):
            NativeFilePublisher._directory(fd, private=False)
            if NativeFilePublisher._key(os.fstat(fd)) != evidence.witness.parent_keys[index]:
                raise TransferError("native_publication_parent_changed")
            if index:
                value = os.stat(names[index - 1], dir_fd=fds[index - 1], follow_symlinks=False)
                if not stat.S_ISDIR(value.st_mode) or NativeFilePublisher._key(value) != evidence.witness.parent_keys[index]:
                    raise TransferError("native_publication_parent_changed")
    try:
        fds.append(os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC))
        directories()
        for name in names[:-1]:
            fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fds[-1])
            fds.append(fd)
            directories()
        file = next(value for value in manifest.files if value.id == file_id)
        _read_original_data(directories, fds[-1], names[-1],
            (evidence.witness.source_device, evidence.witness.source_inode), file, links={1, 2})
    except FileNotFoundError:
        fresh()
        return result("unconfirmed_absence")
    except TransferError as error:
        fresh()  # Revocation never becomes an apparently valid conflict report.
        if str(error) in {"native_publication_binding_revoked", "native_publication_journal_changed"}:
            raise
        return result("conflict_preserved", str(error))
    except OSError as error:
        fresh()
        return result("conflict_preserved", "native_publication_os_error_" + str(error.errno))
    finally:
        for fd in reversed(fds):
            os.close(fd)
    journal.require_context(manifest, binding, targets)
    if journal.inspect(file_id) != evidence:
        raise TransferError("native_publication_journal_changed")
    fresh()
    return result("original_present")
