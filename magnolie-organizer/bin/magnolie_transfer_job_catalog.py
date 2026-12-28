"""Native protected accepted-job discovery and conservative cache reservations.

No transfer worker, key/store creation, destination writes or implicit resume.
Reservations deliberately have no release/delete shortcut: real private-cache
retirement evidence must be integrated before quota may be returned (#330).
"""
from __future__ import annotations
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import stat
import threading
import weakref

from magnolie_file_acceptance import NativeAcceptedTransfer
from magnolie_file_transfer import EncryptedTransferStage, TransferError
from magnolie_job_catalog_witness import JobCatalogWitness,NativeJobCatalogChoice
from magnolie_catalog_membership import CatalogMembership


_ROOT_GATES = weakref.WeakValueDictionary()
_ROOT_GATES_LOCK = threading.Lock()
_LOCAL = threading.local()


@dataclass(frozen=True)
class NativeJobCatalogIdentity:
    receiver_id: str
    receiver_identity_sha256: str

    def __post_init__(self):
        if (type(self.receiver_id) is not str or re.fullmatch(r"[A-Za-z0-9_-]{16,160}", self.receiver_id) is None
                or type(self.receiver_identity_sha256) is not str
                or re.fullmatch(r"[0-9a-f]{64}", self.receiver_identity_sha256) is None):
            raise TransferError("file_job_catalog_invalid_identity")


@dataclass(frozen=True)
class NativeJobCatalogLimits:
    max_jobs: int = 32
    max_reserved_bytes: int = 1024 * 1024 * 1024

    def __post_init__(self):
        if (type(self.max_jobs) is not int or not 1 <= self.max_jobs <= 128 or type(self.max_reserved_bytes) is not int
                or not 0 <= self.max_reserved_bytes <= 2 * 1024 * 1024 * 1024):
            raise TransferError("file_job_catalog_invalid_limits")


@dataclass(frozen=True)
class NativeReservedTransferJob:
    owner: str
    accepted: NativeAcceptedTransfer
    reserved_bytes: int
    protected_record_sha256: str
    cache_retirement_sha256: str | None = None
    saved_mapping_sha256: str | None = None

    @property
    def grants_write_authority(self):
        return False

    @property
    def is_saved_receipt(self):
        return False


class ProtectedTransferJobCatalog:
    NAME = "file-job-catalog"
    MAX_RECORD_BYTES = 2 * 1024 * 1024
    MAX_METADATA_BYTES = 128 * (MAX_RECORD_BYTES + 128) + 8192
    MAX_HISTORICAL_JOBS = 128  # Metadata only; active allocation limits stay unchanged.

    def __init__(self, parent, identity, seal, unseal, *, create=False, limits=None,owner_only=False):
        if (type(identity) is not NativeJobCatalogIdentity or type(create) is not bool
                or not callable(seal) or not callable(unseal) or limits is not None and type(limits) is not NativeJobCatalogLimits
                or type(owner_only) is not bool or owner_only and create):
            raise TransferError("file_job_catalog_native_context_required")
        self._identity, self._seal, self._unseal = identity, seal, unseal
        self._owner_only=owner_only
        self._domain = "magnolie-file-job-catalog-v1/" + identity.receiver_id + "/" + identity.receiver_identity_sha256 + "/"
        self._parent = Path(parent)
        if not self._parent.is_absolute() or self._parent.resolve(strict=True) != self._parent:
            raise TransferError("file_job_catalog_canonical_parent_required")
        self._ancestors = [(path, self._key(os.lstat(path))) for path in (self._parent, *self._parent.parents)]
        self._parent_fd = os.open(self._parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        self._root_fd = self._lock_fd = None
        self._gate = threading.RLock()
        self._lifetime = threading.Lock()
        self._users = 0
        self._closed = False
        self._failed = False
        self._known = {}
        self._registry=None;self._registry_key=None
        self._publication_renewals={}
        try:
            self._private(os.fstat(self._parent_fd), directory=True)
            if create:
                os.mkdir(self.NAME, mode=0o700, dir_fd=self._parent_fd)
            self._root_fd = os.open(self.NAME, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=self._parent_fd)
            self._root_key = self._key(os.fstat(self._root_fd))
            flags = os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
            if create:
                flags |= os.O_CREAT | os.O_EXCL
            self._lock_fd = os.open("catalog.lock", flags, 0o600, dir_fd=self._root_fd)
            self._lock_key = self._key(os.fstat(self._lock_fd))
            with _ROOT_GATES_LOCK:
                self._root_gate = _ROOT_GATES.setdefault(self._root_key, threading.RLock())
            if owner_only:
                payload,_=self._read('owner.enc');self._parse_owner(payload,limits)
                return # No CREATE, job discovery, reservation or OS-lock adoption.
            with self._locked():
                if create:
                    self._limits = NativeJobCatalogLimits() if limits is None else limits
                    self._registry=CatalogMembership(self,create=True);self._registry_key=self._registry.key
                    self._write("owner.enc", {"format": 2, "identity": vars(identity), "limits": vars(self._limits),
                        "lock_key": self._lock_key,"registry_key":self._registry_key})
                    self._registry.commit((),None)
                    os.fsync(self._parent_fd)
                else:
                    payload, _ = self._read("owner.enc")
                    self._parse_owner(payload, limits)
                    if self._registry_key is not None:self._registry=CatalogMembership(self)
                self._jobs()
                if not create and self._registry is not None:
                    os.fsync(self._registry.fd);os.fsync(self._root_fd)
        except BaseException:
            self.close()
            raise

    @staticmethod
    def _key(value):
        return value.st_dev, value.st_ino

    @staticmethod
    def _private(value, *, directory=False):
        if (not (stat.S_ISDIR(value.st_mode) if directory else stat.S_ISREG(value.st_mode))
                or value.st_uid != os.geteuid() or value.st_mode & 0o077 or not directory and value.st_nlink != 1):
            raise TransferError("file_job_catalog_unsafe_entry")

    def _directories(self):
        if self._closed:
            raise TransferError("file_job_catalog_closed")
        for path, key in self._ancestors:
            value = os.lstat(path)
            if not stat.S_ISDIR(value.st_mode) or self._key(value) != key:
                raise TransferError("file_job_catalog_parent_changed")
        parent = os.fstat(self._parent_fd)
        self._private(parent, directory=True)
        root = os.stat(self.NAME, dir_fd=self._parent_fd, follow_symlinks=False)
        self._private(root, directory=True)
        if (self._key(parent) != self._ancestors[0][1] or self._key(root) != self._root_key
                or self._key(os.fstat(self._root_fd)) != self._root_key):
            raise TransferError("file_job_catalog_root_changed")
        lock = os.stat("catalog.lock", dir_fd=self._root_fd, follow_symlinks=False)
        self._private(lock)
        self._private(os.fstat(self._lock_fd))
        if self._key(lock) != self._lock_key or self._key(os.fstat(self._lock_fd)) != self._lock_key or lock.st_size != 0:
            raise TransferError("file_job_catalog_lock_changed")

    @contextmanager
    def _pinned(self):
        # close() can run from a callback, even on a different thread.
        # Invalidate immediately but retain all fds through LOCK_UN.
        with self._lifetime:
            if self._closed:
                raise TransferError('file_job_catalog_closed')
            self._users += 1
        try:
            yield
        finally:
            with self._lifetime:
                self._users -= 1
                finish = self._closed and not self._users
            if finish:
                self._finish_close()

    @contextmanager
    def _locked(self):
        with self._pinned(), self._gate, self._root_gate:
            self._directories()
            held = getattr(_LOCAL, "held", None)
            if held is None:
                held = _LOCAL.held = set()
            first = self._root_key not in held
            if first:
                fcntl.flock(self._lock_fd, fcntl.LOCK_EX)
                held.add(self._root_key)
            try:
                self._directories()
                yield
                self._directories()
            finally:
                if first:
                    held.remove(self._root_key)
                    fcntl.flock(self._lock_fd, fcntl.LOCK_UN)

    @staticmethod
    def _json(value):
        return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()

    def _read(self, name):
        self._directories()
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK, dir_fd=self._root_fd)
        with os.fdopen(fd, "rb") as source:
            before = os.fstat(source.fileno())
            self._private(before)
            if not 1 <= before.st_size <= self.MAX_RECORD_BYTES + 128:
                raise TransferError("file_job_catalog_record_size")
            blob = source.read(self.MAX_RECORD_BYTES + 129)
            after = os.fstat(source.fileno())
            named = os.stat(name, dir_fd=self._root_fd, follow_symlinks=False)
            def signature(value):
                return (value.st_dev, value.st_ino, value.st_size, value.st_mode, value.st_uid,
                    value.st_gid, value.st_nlink, value.st_mtime_ns, value.st_ctime_ns)
            if signature(before) != signature(after) or signature(after) != signature(named) or len(blob) != before.st_size:
                raise TransferError("file_job_catalog_record_changed")
        plain = self._unseal(blob, self._domain + name)
        if type(plain) is not bytes or len(plain) > self.MAX_RECORD_BYTES:
            raise TransferError("file_job_catalog_invalid_protection")
        value = json.loads(plain)
        if (type(value) is not dict or set(value) != {"format", "root_key", "file_key", "payload"}
                or type(value["format"]) is not int or value["format"] != 1 or value["root_key"] != list(self._root_key)
                or value["file_key"] != list(self._key(before)) or self._json(value) != plain):
            raise TransferError("file_job_catalog_record_identity_changed")
        proof = self._key(before), sha256(blob).hexdigest()
        if name in self._known and self._known[name] != proof:
            raise TransferError("file_job_catalog_original_changed")
        self._directories()
        self._known[name] = proof
        return value["payload"], proof[1]

    def _write(self, name, payload):
        self._directories()
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=self._root_fd)
        try:
            plain = self._json({"format": 1, "root_key": self._root_key, "file_key": self._key(os.fstat(fd)), "payload": payload})
            if len(plain) > self.MAX_RECORD_BYTES:
                raise TransferError("file_job_catalog_record_size")
            blob = self._seal(plain, self._domain + name)
            if type(blob) is not bytes or not len(plain) <= len(blob) <= len(plain) + 128:
                raise TransferError("file_job_catalog_invalid_protection")
            view = memoryview(blob)
            while view:
                amount = os.write(fd, view)
                if amount <= 0:
                    raise TransferError("file_job_catalog_stalled_write")
                view = view[amount:]
            os.fsync(fd)
        finally:
            os.close(fd)
        os.fsync(self._root_fd)
        actual, digest = self._read(name)
        if self._json(actual) != self._json(payload):
            raise TransferError("file_job_catalog_readback_failed")
        return digest

    def _parse_owner(self, payload, expected_limits=None):
        if (type(payload) is not dict or type(payload.get('format')) is not int or payload['format'] not in (1,2)
                or set(payload) != ({"format", "identity", "limits", "lock_key"}|({'registry_key'} if payload['format']==2 else set()))
                or payload["identity"] != vars(self._identity)
                or payload["lock_key"] != list(self._lock_key) or type(payload["limits"]) is not dict
                or set(payload["limits"]) != {"max_jobs", "max_reserved_bytes"}):
            raise TransferError("file_job_catalog_owner_changed")
        limits = NativeJobCatalogLimits(**payload["limits"])
        if expected_limits is not None and expected_limits != limits:
            raise TransferError("file_job_catalog_limits_changed")
        self._limits = limits
        key=payload.get('registry_key')
        if payload['format']==2 and (type(key) is not list or len(key)!=2 or any(type(number) is not int or not 0<=number<2**64 for number in key) or key[1]==0):
            raise TransferError('file_job_catalog_invalid_registry_identity')
        self._registry_key=tuple(key) if key is not None else None

    @staticmethod
    def reservation_bytes(accepted):
        if type(accepted) is not NativeAcceptedTransfer:
            raise TransferError("file_job_catalog_native_acceptance_required")
        manifest = accepted.manifest
        # Conservative upper bounds for owned encrypted stage+checkpoints,
        # private index/catalog/journal metadata and all potentially retained
        # publication temporaries. A failed member must not make the following
        # member's allocation exceed this reservation.
        # Actual target photos are not a disposable private-cache allocation.
        return (manifest.total_bytes + sum(file.chunks for file in manifest.files) * 128
            + EncryptedTransferStage.MAX_CHECKPOINTS * (EncryptedTransferStage.MAX_CHECKPOINT_BYTES + 128)
            + 8 * 1024 * 1024 + 3 * len(manifest.files) * (4096 + 128)
            + manifest.total_bytes)

    def _jobs(self,*,verify_membership=True):
        payload, _ = self._read("owner.enc")
        self._parse_owner(payload, self._limits)
        names = set()
        total = 0
        with os.scandir(self._root_fd) as entries:
            for entry in entries:
                allowed={"owner.enc", "catalog.lock"}|({CatalogMembership.NAME} if self._registry_key is not None else set())
                if self._registry is not None:
                    if self._registry.db is None:raise TransferError('file_job_catalog_membership_repair_pending')
                    if self._registry.db.in_transaction:allowed.add(CatalogMembership.NAME+'-journal')
                if (entry.name not in allowed
                        and re.fullmatch(r"(?:job|cache-retired)-[0-9a-f]{32}\.enc", entry.name) is None):
                    raise TransferError("file_job_catalog_unknown_entry_preserved")
                value = entry.stat(follow_symlinks=False)
                self._private(value)
                total += value.st_size
                if len(names) >= 2 * self.MAX_HISTORICAL_JOBS + len(allowed) or total > self.MAX_METADATA_BYTES+CatalogMembership.MAX_BYTES:
                    raise TransferError("file_job_catalog_metadata_limit")
                names.add(entry.name)
        if not {"owner.enc", "catalog.lock"} <= names or not set(self._known) <= names:
            raise TransferError("file_job_catalog_original_missing")
        jobs = []
        retirement_names = {name for name in names if name.startswith('cache-retired-')}
        for name in sorted(names - {"owner.enc", "catalog.lock",CatalogMembership.NAME,CatalogMembership.NAME+'-journal'} - retirement_names):
            payload, digest = self._read(name)
            owner = name[4:-4]
            if (type(payload) is not dict or set(payload) != {"format", "owner", "accepted", "reserved_bytes"}
                    or type(payload["format"]) is not int or payload["format"] != 1 or payload["owner"] != owner):
                raise TransferError("file_job_catalog_invalid_job")
            accepted = NativeAcceptedTransfer.parse(payload["accepted"])
            if (accepted.binding.receiver_id != self._identity.receiver_id
                    or accepted.binding.receiver_identity_sha256 != self._identity.receiver_identity_sha256
                    or type(payload["reserved_bytes"]) is not int or payload["reserved_bytes"] != self.reservation_bytes(accepted)):
                raise TransferError("file_job_catalog_invalid_reservation")
            retired_name = 'cache-retired-' + owner + '.enc'
            if retired_name in retirement_names:
                receipt, receipt_hash = self._read(retired_name)
                if (type(receipt) is not dict or set(receipt) != {'format', 'owner', 'job_record_sha256', 'accepted_sha256',
                        'saved_mapping_sha256', 'stage_key', 'publication_key'} or type(receipt['format']) is not int or receipt['format'] != 1
                        or receipt['owner'] != owner or receipt['job_record_sha256'] != digest
                        or receipt['accepted_sha256'] != accepted.fingerprint
                        or type(receipt['saved_mapping_sha256']) is not str or re.fullmatch('[0-9a-f]{64}', receipt['saved_mapping_sha256']) is None):
                    raise TransferError('file_job_catalog_invalid_cache_retirement')
                for key in ('stage_key', 'publication_key'):
                    value = receipt[key]
                    if type(value) is not list or len(value) != 2 or any(type(number) is not int or not 0 <= number < 2**64 for number in value) or value[1] == 0:
                        raise TransferError('file_job_catalog_invalid_cache_retirement')
                self._cache_absent(owner, accepted)
                jobs.append(NativeReservedTransferJob(owner, accepted, 0, digest, receipt_hash, receipt['saved_mapping_sha256']))
                retirement_names.remove(retired_name)
            else:
                jobs.append(NativeReservedTransferJob(owner, accepted, payload["reserved_bytes"], digest))
        if (retirement_names or len(jobs) > self.MAX_HISTORICAL_JOBS
                or sum(job.cache_retirement_sha256 is None for job in jobs) > self._limits.max_jobs
                or sum(job.reserved_bytes for job in jobs) > self._limits.max_reserved_bytes):
            raise TransferError("file_job_catalog_quota_exceeded")
        if self._registry_key is not None and verify_membership:
            if self._registry is None:raise TransferError('file_job_catalog_membership_required')
            self._registry.read(tuple(jobs))
        return tuple(jobs)

    def jobs(self):
        if self._owner_only:raise TransferError('file_job_catalog_owner_only')
        with self._locked():
            return self._jobs()  # Discovery is metadata-only, not resume consent.

    def _witness(self):
        payload,digest=self._read('owner.enc');self._parse_owner(payload,self._limits)
        if self._registry_key is not None:
            value=os.stat(CatalogMembership.NAME,dir_fd=self._root_fd,follow_symlinks=False);self._private(value)
            if self._key(value)!=self._registry_key or value.st_size>CatalogMembership.MAX_BYTES:
                raise TransferError('file_job_catalog_membership_original_changed')
        return JobCatalogWitness(self._identity.receiver_id,self._identity.receiver_identity_sha256,
            self._root_key,self._lock_key,self._known['owner.enc'][0],digest)

    def choice(self):
        if self._owner_only:raise TransferError('file_job_catalog_owner_only')
        if self._registry_key is None:raise TransferError('file_job_catalog_legacy_membership_upgrade_required')
        with self._locked():
            self._jobs();return NativeJobCatalogChoice(self._witness(),self)

    def verify_witness(self,witness):
        if type(witness) is not JobCatalogWitness:raise TransferError('file_job_catalog_native_witness_required')
        JobCatalogWitness.parse(witness.wire())
        with self._pinned():
            if not self._gate.acquire(blocking=False):raise TransferError('file_job_catalog_busy')
            try:
                if self._witness()!=witness:raise TransferError('file_job_catalog_original_witness_changed')
                return witness
            finally:self._gate.release()

    def verify_choice(self,choice):
        if self._owner_only or type(choice) is not NativeJobCatalogChoice or choice.owner is not self:
            raise TransferError('file_job_catalog_foreign_choice')
        return self.verify_witness(choice.witness)

    @contextmanager
    def inspect_jobs(self):
        """Bounded authenticated metadata snapshot; never create or reserve.
        The native parent is for historical index reads, not target authority.
        """
        if self._owner_only:raise TransferError('file_job_catalog_owner_only')
        with self._locked():
            inspecting=getattr(_LOCAL,'inspecting',None)
            if inspecting is None:inspecting=_LOCAL.inspecting=set()
            if self._root_key in inspecting:raise TransferError('file_job_catalog_history_busy')
            inspecting.add(self._root_key)
            try:
                jobs=self._jobs()
                yield self._parent,jobs
                if self._jobs()!=jobs:raise TransferError('file_job_catalog_history_changed')
            finally:inspecting.remove(self._root_key)

    def require_recorded(self, job):
        """Exact historical job only; never a cache/resume/write grant."""
        if self._owner_only:raise TransferError('file_job_catalog_owner_only')
        with self._locked():
            if type(job) is not NativeReservedTransferJob or job not in self._jobs():
                raise TransferError('file_job_catalog_unknown_native_reservation')
            return self._parent

    def require_reserved(self, job):
        """Authenticate exact native operation metadata and private parent.
        This does not start work, grant permission or release any reservation.
        """
        if self._owner_only:raise TransferError('file_job_catalog_owner_only')
        with self._locked():
            if type(job) is not NativeReservedTransferJob or job.cache_retirement_sha256 is not None or not any(value == job for value in self._jobs()):
                raise TransferError("file_job_catalog_unknown_native_reservation")
            return self._parent

    def record_unpublished_end(self,receiver,evidence):
        """Positive native END, not absence of a later journal phase.

        The actual original publisher and source stage have closed. Its index
        lease remains owned until this bounded, authenticated metadata commits.
        """
        from magnolie_file_receive import NativeFileReceiveOperation
        if type(receiver) is not NativeFileReceiveOperation:raise TransferError('file_job_catalog_native_publication_end_required')
        with receiver._gate,self._locked():
            if (self._failed or self._registry is None or receiver._catalog is not self
                    or not receiver._closed or receiver._unpublished_end is not evidence
                    or any(value is None or not value._closed for value in (receiver._publisher,receiver._journal,receiver._stage))
                    or receiver._publisher._attempted or self._root_key in getattr(_LOCAL,'inspecting',set())):
                raise TransferError('file_job_catalog_native_publication_end_required')
            jobs=self._jobs();job=receiver.job
            if job not in jobs or job.cache_retirement_sha256 is not None:
                raise TransferError('file_job_catalog_unknown_native_reservation')
            CatalogMembership.validate_end(evidence,job)
            def current():
                receiver._index._require_end_worker(receiver._lease)
                if (receiver._index.snapshot().protected_sha256!=evidence['checkpoint_sha256']
                        or list(receiver._index._root_key)!=evidence['index_key']
                        or list(receiver._index._database_key)!=evidence['database_key']):
                    raise TransferError('file_job_catalog_unpublished_end_changed')
            current();self._failed=True
            result=self._registry.append_attempt(jobs,job,'closed',evidence,validate=current)
            self._jobs();self._failed=False
            return result

    def _validate_publication_renewal(self,receiver,permit):
        import threading
        issued=self._publication_renewals.get(receiver.job.owner)
        if (issued is None or issued[0] is not receiver or issued[1] is not permit
                or issued[3]!=threading.get_ident() or self._failed):
            raise TransferError('file_job_catalog_native_publication_renewal_required')
        receiver._require();receiver._index._require_receipt_worker(receiver._lease)
        jobs=self._jobs()
        records=self._registry.attempts(jobs)
        last=next((item for item in reversed(records) if item[0]['owner']==receiver.job.owner),None)
        if last is None or last[0]['operation']!='consumed' or last[1]!=issued[2]:
            raise TransferError('file_job_catalog_publication_renewal_consumed')

    def renew_unpublished_publication(self,receiver,publication_gate):
        """Explicit exact-job resume only; never creates a missing END proof."""
        from magnolie_file_receive import NativeFileReceiveOperation
        from magnolie_file_publish import NativeFilePublisher
        import threading
        if type(receiver) is not NativeFileReceiveOperation:raise TransferError('file_job_catalog_native_publication_renewal_required')
        with receiver._gate,self._locked():
            if (self._failed or self._registry is None or receiver._catalog is not self or receiver._publisher is not None
                    or self._root_key in getattr(_LOCAL,'inspecting',set())):
                raise TransferError('file_job_catalog_native_publication_renewal_required')
            receiver._require();jobs=self._jobs();job=receiver.job
            if job not in jobs or job.cache_retirement_sha256 is not None:
                raise TransferError('file_job_catalog_unknown_native_reservation')
            records=self._registry.attempts(jobs)
            last=next((item for item in reversed(records) if item[0]['owner']==job.owner),None)
            if last is None or last[0]['operation']!='closed':return None
            evidence=last[0]['evidence']
            def current():
                receiver._require();receiver._index._require_receipt_worker(receiver._lease)
                head=receiver._index.snapshot()
                if (head is None or head.protected_sha256!=evidence['checkpoint_sha256']
                        or list(receiver._index._root_key)!=evidence['index_key']
                        or list(receiver._index._database_key)!=evidence['database_key']
                        or list(self._key(os.fstat(receiver._stage._root_fd)))!=evidence['stage_key']
                        or list(receiver._journal._root_key)!=evidence['journal_key']
                        or receiver._journal._failed or receiver._journal._entries()!={'owner.enc'}):
                    raise TransferError('file_job_catalog_unpublished_end_changed')
            current()
            # Check the original pinned empty cache, not target absence. Consume
            # the positive proof durably before any writable journal/publisher.
            job.accepted.destination.verify()
            root=os.open(job.accepted.destination.path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC)
            try:
                if self._key(os.fstat(root))!=job.accepted.destination.ancestor_keys[0]:
                    raise TransferError('file_job_catalog_unpublished_end_changed')
                cache=os.open(NativeFilePublisher.PREFIX+job.owner,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC,dir_fd=root)
                try:
                    self._private(os.fstat(cache),directory=True)
                    if list(self._key(os.fstat(cache)))!=evidence['publication_key']:
                        raise TransferError('file_job_catalog_unpublished_end_changed')
                    with os.scandir(cache) as entries:
                        if next(entries,None) is not None:raise TransferError('file_job_catalog_unknown_publication_cache_preserved')
                finally:os.close(cache)
            finally:os.close(root)
            current();self._failed=True
            digest=self._registry.append_attempt(jobs,job,'consumed',dict(accepted_sha256=job.accepted.fingerprint,
                closed_sha256=last[1]),validate=current)
            self._jobs();self._failed=False
            permit=object();self._publication_renewals[job.owner]=(receiver,permit,digest,threading.get_ident())
            try:
                receiver._journal._renew_unpublished(receiver,self,permit,evidence['journal_key'])
                return NativeFilePublisher(job.accepted.destination.path,job.accepted.manifest,job.accepted.binding,
                    receiver._current,publication_gate,owner=job.owner,targets=dict(job.accepted.targets),
                    journal=receiver._journal,accepted=job.accepted,_renewal=(receiver,self,permit,evidence['publication_key']))
            finally:self._publication_renewals.pop(job.owner,None)

    def reserve(self, accepted, current_binding, *, expected_jobs=None):
        if self._owner_only:raise TransferError('file_job_catalog_owner_only')
        with self._locked():
            reserving = getattr(_LOCAL, "reserving", None)
            if reserving is None:
                reserving = _LOCAL.reserving = set()
            if self._root_key in reserving:
                raise TransferError("file_job_catalog_nested_reservation")
            reserving.add(self._root_key)
            try:
                return self._reserve(accepted, current_binding, expected_jobs=expected_jobs)
            finally:
                reserving.remove(self._root_key)

    def _reserve(self, accepted, current_binding, *, expected_jobs=None):
        with self._locked():
            if self._owner_only:raise TransferError('file_job_catalog_owner_only')
            if self._registry_key is None or self._registry is None:
                raise TransferError('file_job_catalog_legacy_membership_upgrade_required')
            if self._root_key in getattr(_LOCAL,'inspecting',set()):raise TransferError('file_job_catalog_history_readonly')
            if self._failed:
                raise TransferError("file_job_catalog_repair_pending")
            if (type(accepted) is not NativeAcceptedTransfer or accepted.binding.receiver_id != self._identity.receiver_id
                    or accepted.binding.receiver_identity_sha256 != self._identity.receiver_identity_sha256):
                raise TransferError("file_job_catalog_wrong_receiver")
            accepted.verify(current_binding)
            jobs = self._jobs()
            membership_before=self._registry.last if self._registry is not None else None
            if expected_jobs is not None:
                if type(expected_jobs) is not tuple or any(type(job) is not NativeReservedTransferJob for job in expected_jobs):
                    raise TransferError('file_job_catalog_native_history_required')
                if jobs!=expected_jobs:raise TransferError('file_job_catalog_history_changed')
            if any(job.accepted.manifest.transfer_id == accepted.manifest.transfer_id
                    and job.accepted.binding.sender_id == accepted.binding.sender_id for job in jobs):
                raise TransferError("file_job_catalog_existing_operation")
            amount = self.reservation_bytes(accepted)
            if (len(jobs) >= self.MAX_HISTORICAL_JOBS or sum(job.cache_retirement_sha256 is None for job in jobs) >= self._limits.max_jobs
                    or amount + sum(job.reserved_bytes for job in jobs) > self._limits.max_reserved_bytes):
                raise TransferError("file_job_catalog_quota_exceeded")
            owner = secrets.token_hex(16)  # Native reservation, never a peer transfer ID.
            accepted.verify(current_binding)
            self._failed = True
            digest = self._write("job-" + owner + ".enc", {"format": 1, "owner": owner,
                "accepted": accepted.wire(), "reserved_bytes": amount})
            accepted.verify(current_binding)
            after=self._jobs(verify_membership=False)
            if self._registry is not None:self._registry.commit(after,membership_before,validate=lambda:accepted.verify(current_binding))
            job = next(value for value in self._jobs() if value.owner == owner)
            if job.protected_record_sha256 != digest:
                raise TransferError("file_job_catalog_readback_failed")
            self._failed = False
            return job

    def _cache_absent(self, owner, accepted):
        """Only actual ENOENT at both original roots proves owned cache absence."""
        self._directories()
        try:
            os.stat('file-transfer-' + owner, dir_fd=self._parent_fd, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise TransferError('file_job_catalog_stage_cache_still_present')
        accepted.destination.verify()
        fd = os.open(accepted.destination.path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            if self._key(os.fstat(fd)) != accepted.destination.ancestor_keys[0]:
                raise TransferError('file_job_catalog_cache_destination_changed')
            try:
                os.stat('.magnolie-publication-' + owner, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                raise TransferError('file_job_catalog_publication_cache_still_present')
        finally:
            os.close(fd)
        accepted.destination.verify(); self._directories()

    def retire_saved_cache(self, receiver):
        """Actual complete receiver only; preserve every original job/receipt.
        No JSON cleanup claim, unproved absence or metadata-only saved flag.
        """
        from magnolie_file_receive import NativeFileReceiveOperation
        if self._owner_only or type(receiver) is not NativeFileReceiveOperation:
            raise TransferError('file_job_catalog_native_saved_receiver_required')
        with receiver._gate, self._locked():
            receiver._require()
            job = receiver.job
            if job.cache_retirement_sha256 is not None:
                if job not in self._jobs(): raise TransferError('file_job_catalog_unknown_native_reservation')
                return job
            if (self._failed or self._registry is None or receiver._stage._parent != self._parent
                    or job not in self._jobs() or receiver._publisher is None):
                raise TransferError('file_job_catalog_native_saved_receiver_required')
            with receiver._index._locked():
                evidence = receiver._index.saved_mapping_receipt()
                receipts = receiver._index.saved_receipts()
                if evidence is None or len(receipts) != len(job.accepted.manifest.files):
                    raise TransferError('file_job_catalog_complete_mapping_required')
                before = self._registry.last
                stage_key = self._key(os.fstat(receiver._stage._root_fd))
                publication_key = self._key(os.fstat(receiver._publisher._cache_fd))
                def current():
                    receiver._require()
                    if receiver._index.saved_mapping_receipt() != evidence or receiver._index.saved_receipts() != receipts:
                        raise TransferError('file_job_catalog_saved_evidence_changed')
                current(); self._failed = True
                receiver._publisher.discard_owned_cache()
                current(); receiver._stage.cleanup(); current()
                self._cache_absent(job.owner, job.accepted)
                mapping_hash = sha256(self._json(evidence.wire())).hexdigest()
                self._write('cache-retired-' + job.owner + '.enc', dict(format=1, owner=job.owner,
                    job_record_sha256=job.protected_record_sha256, accepted_sha256=job.accepted.fingerprint,
                    saved_mapping_sha256=mapping_hash, stage_key=list(stage_key), publication_key=list(publication_key)))
                current()
                after = self._jobs(verify_membership=False)
                self._registry.commit(after, before, validate=current)
                retired = next(value for value in self._jobs() if value.owner == job.owner)
                if retired.reserved_bytes != 0 or retired.saved_mapping_sha256 != mapping_hash:
                    raise TransferError('file_job_catalog_cache_retirement_readback_failed')
                current(); self._failed = False
                receiver._job = retired
                return retired

    def close(self):
        with self._lifetime:
            if self._closed:
                return
            self._closed = True
            if self._users:
                return
        self._finish_close()

    def _finish_close(self):
        try:
            if self._registry is not None:
                self._registry.close()
        finally:
            failure = None
            for fd in (self._lock_fd, self._root_fd, self._parent_fd):
                if fd is not None:
                    try:os.close(fd)
                    except OSError as error:
                        if failure is None:failure = error
            if failure is not None:raise failure

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
