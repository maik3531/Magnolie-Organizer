"""Protected desktop photo policy, separate from peer/default personal grants.

Construction/passive absent reads create nothing. Only an exact native UI action
can create this dedicated store or update consent. No worker/timer is started.
"""
from __future__ import annotations
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
import base64
import fcntl
import os
import secrets
import sqlite3
import stat
import threading
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from magnolie_media_source_roots import NativeMediaCollectionRootsWitness

from magnolie_file_acceptance import NativeAcceptedDestination
from magnolie_file_control import FileGrantState, NativeLocalFileGrant, MAX_REVISION, _hex
from magnolie_file_native_authority import NativeDesktopFileAuthority
from magnolie_photo_destination import (NativePhotoDestinationAction, NativePhotoDestinationChoice, NativePhotoDestinationController,
    NativeVideoDestinationChoice, NativeVideoDestinationController, require_media_directory)
from magnolie_file_transfer import TransferError
from magnolie_photo_mapping_witness import PhotoMappingStoreWitness,NativePhotoMappingStoreChoice
from magnolie_job_catalog_witness import JobCatalogWitness,NativeJobCatalogChoice
from magnolie_telefon import canonical, strict_json

@dataclass(frozen=True)
class VideoPreferences:
    enabled: bool = False
    destination: NativeAcceptedDestination | None = None
    destination_token: str | None = None

    def wire(self):
        return dict(enabled=self.enabled,destination=self.destination.wire() if self.destination is not None else None,
            destination_token=self.destination_token)

    @classmethod
    def parse(cls,value):
        if (type(value) is not dict or set(value)!={'enabled','destination','destination_token'}
                or type(value['enabled']) is not bool):raise TransferError('video_preferences_invalid_record')
        destination=NativeAcceptedDestination.parse(value['destination']) if value['destination'] is not None else None
        if destination is not None:require_media_directory(destination.path)
        if ((destination is None)!=(value['destination_token'] is None)
                or destination is not None and not _hex(value['destination_token'])
                or value['enabled'] and destination is None):raise TransferError('video_preferences_invalid_destination')
        return cls(value['enabled'],destination,value['destination_token'])

@dataclass(frozen=True)
class MediaSendingConsent:
    photos: bool
    videos: bool
    pairing_epoch: str

    def wire(self):return dict(photos=self.photos,videos=self.videos,pairing_epoch=self.pairing_epoch)

    @classmethod
    def parse(cls,value):
        if (type(value) is not dict or set(value)!={'photos','videos','pairing_epoch'}
                or type(value['photos']) is not bool or type(value['videos']) is not bool or not _hex(value['pairing_epoch'])):
            raise TransferError('media_sending_consent_invalid')
        return cls(value['photos'],value['videos'],value['pairing_epoch'])


@dataclass(frozen=True)
class PendingAutomaticReceive:
    book_version: str
    kinds: tuple[str, ...]

    def __post_init__(self):
        if not _hex(self.book_version) or self.kinds not in (('images',),('video',),('images','video')):
            raise TransferError('media_automatic_receive_invalid_setup')

    def wire(self):return dict(book_version=self.book_version,kinds=list(self.kinds))

    @classmethod
    def parse(cls,value):
        if type(value) is not dict or set(value)!={'book_version','kinds'} or type(value['kinds']) is not list:
            raise TransferError('media_automatic_receive_invalid_setup')
        return cls(value['book_version'],tuple(value['kinds']))


@dataclass(frozen=True)
class PhotoPreferences:
    revision: int
    permission_epoch: str
    pairing_epoch: str
    enabled: bool
    mode: str
    phone_to_pc_delete: bool
    pc_to_phone_delete: bool
    destination: NativeAcceptedDestination | None
    destination_token: str | None
    videos: VideoPreferences | None = None
    separate_animations: bool | None = None
    separate_own_recordings: bool | None = None
    direction: str | None = None
    mapping_store: PhotoMappingStoreWitness | None = None
    job_catalog: JobCatalogWitness | None = None
    permission_revision: int | None = None
    sending: MediaSendingConsent | None = None
    collection_roots: 'NativeMediaCollectionRootsWitness | None' = None
    staged_receive_targets: bool = False
    video_only_receive: bool = False
    pending_automatic_receive: PendingAutomaticReceive | None = None

    def wire(self):
        value=dict(format=1,revision=self.revision,permission_epoch=self.permission_epoch,pairing_epoch=self.pairing_epoch,
            enabled=self.enabled,mode=self.mode,phone_to_pc_delete=self.phone_to_pc_delete,pc_to_phone_delete=self.pc_to_phone_delete,
            destination=self.destination.wire() if self.destination is not None else None,destination_token=self.destination_token)
        if self.videos is not None:value['videos']=self.videos.wire()
        if self.separate_animations is not None:value['separate_animations']=self.separate_animations
        if self.separate_own_recordings is not None:value['separate_own_recordings']=self.separate_own_recordings
        if self.direction is not None:value['direction']=self.direction
        if self.mapping_store is not None:value['mapping_store']=self.mapping_store.wire()
        if self.job_catalog is not None:value['job_catalog']=self.job_catalog.wire()
        if self.permission_revision is not None:value['permission_revision']=self.permission_revision
        if self.sending is not None:value['sending']=self.sending.wire()
        if self.collection_roots is not None:value['collection_roots']=self.collection_roots.wire()
        if self.staged_receive_targets:value['staged_receive_targets']=True
        if self.video_only_receive:value['video_only_receive']=True
        if self.pending_automatic_receive is not None:value['pending_automatic_receive']=self.pending_automatic_receive.wire()
        return value # Unchanged legacy policies keep exactly their original shape.

    @classmethod
    def parse(cls,value):
        required={'format','revision','permission_epoch','pairing_epoch','enabled','mode',
                'phone_to_pc_delete','pc_to_phone_delete','destination','destination_token'}
        if (type(value) is not dict or not required<=set(value) or not set(value)<=required|{'videos','separate_animations','separate_own_recordings','direction','mapping_store','job_catalog','permission_revision','sending','collection_roots','staged_receive_targets','video_only_receive','pending_automatic_receive'}
                or 'separate_animations' in value and type(value['separate_animations']) is not bool
                or 'separate_own_recordings' in value and type(value['separate_own_recordings']) is not bool
                or 'direction' in value and (type(value['direction']) is not str or value['direction'] not in ('phone_to_desktop','bidirectional'))
                or type(value['format']) is not int or value['format']!=1
                or type(value['revision']) is not int or not 2<=value['revision']<=MAX_REVISION
                or 'permission_revision' in value and (type(value['permission_revision']) is not int
                    or not 2<=value['permission_revision']<=value['revision'])
                or not _hex(value['permission_epoch']) or not _hex(value['pairing_epoch'])
                or any(type(value[key]) is not bool for key in ('enabled','phone_to_pc_delete','pc_to_phone_delete'))
                or value['pc_to_phone_delete']
                or value['mode'] not in ('manual','automatic')):
            raise TransferError('photo_preferences_invalid_record')
        destination=NativeAcceptedDestination.parse(value['destination']) if value['destination'] is not None else None
        if destination is not None:require_media_directory(destination.path)
        if ((destination is None)!=(value['destination_token'] is None) or destination is not None and not _hex(value['destination_token'])
                or value['enabled'] and destination is None):
            raise TransferError('photo_preferences_invalid_destination')
        videos=VideoPreferences.parse(value['videos']) if 'videos' in value else None
        if videos is not None and videos.destination_token is not None and videos.destination_token==value['destination_token']:
            raise TransferError('video_preferences_distinct_destination_token_required')
        staged='staged_receive_targets' in value
        if staged and (value['staged_receive_targets'] is not True or value['enabled'] or value['phone_to_pc_delete']
                or value['mode']!='manual' or value.get('direction','phone_to_desktop')!='phone_to_desktop'
                or {'mapping_store','job_catalog'} & set(value) or videos is not None and videos.enabled
                or destination is None and (videos is None or videos.destination is None)):
            raise TransferError('photo_preferences_invalid_staged_receive_targets')
        independent_video='video_only_receive' in value
        if independent_video and (value['video_only_receive'] is not True or value['enabled'] or staged
                or value['phone_to_pc_delete'] or value.get('direction','phone_to_desktop')!='phone_to_desktop'
                or videos is None or videos.destination is None or not {'mapping_store','job_catalog'}<=set(value)):
            raise TransferError('video_preferences_invalid_independent_consent')
        roots=None
        if 'collection_roots' in value:
            from magnolie_media_source_roots import NativeMediaCollectionRootsWitness
            roots=NativeMediaCollectionRootsWitness.parse(value['collection_roots'])
        return cls(value['revision'],value['permission_epoch'],value['pairing_epoch'],value['enabled'],value['mode'],
            value['phone_to_pc_delete'],value['pc_to_phone_delete'],destination,value['destination_token'],videos,
            value.get('separate_animations'),value.get('separate_own_recordings'),value.get('direction'),
            PhotoMappingStoreWitness.parse(value['mapping_store']) if 'mapping_store' in value else None,
            JobCatalogWitness.parse(value['job_catalog']) if 'job_catalog' in value else None,value.get('permission_revision'),
            MediaSendingConsent.parse(value['sending']) if 'sending' in value else None,roots,staged,independent_video,
            PendingAutomaticReceive.parse(value['pending_automatic_receive']) if 'pending_automatic_receive' in value else None)

@dataclass(frozen=True)
class PhotoPreferencesSnapshot:
    version: str
    policy: PhotoPreferences | None
    associated: bool
    destination_available: bool
    independent_video_available: bool = False
    video_destination_available: bool = False

    def staged_receive_available(self,kinds):
        policy=self.policy
        return bool(self.associated and policy is not None and policy.staged_receive_targets
            and ('images' not in kinds or policy.destination is None or self.destination_available)
            and ('video' not in kinds or policy.videos is None or policy.videos.destination is None or self.video_destination_available))

    @property
    def mode(self):return self.policy.mode if self.policy is not None else 'manual'
    @property
    def include_videos(self):
        # Requested protected setting only, never native Video READ/readiness.
        return bool(self.associated and self.policy is not None and (self.policy.enabled or self.policy.video_only_receive)
            and self.policy.videos is not None and self.policy.videos.enabled)
    @property
    def separate_animations(self):
        return bool(self.associated and self.policy is not None and self.policy.enabled
            and self.policy.separate_animations is True)
    @property
    def separate_own_recordings(self):
        return bool(self.associated and self.policy is not None and self.policy.enabled
            and self.policy.separate_own_recordings is True)
    @property
    def direction(self):
        return self.policy.direction if self.associated and self.policy is not None and self.policy.direction is not None else 'phone_to_desktop'

# Linux POSIX locks belong to the process. Even closing a different
# instance's idle fsync fd can unlock SQLite. Reserve the inode across
# database use AND while draining retired descriptors. Never hold the
# bookkeeping lock across I/O, flock, SQLite or application callbacks.
_database_gate=threading.Lock()
_retired_by_inode={}

def _claim_database(key,busy='photo_preferences_busy'):
    with _database_gate:
        if key not in _retired_by_inode:
            _retired_by_inode[key]=[]
            return
    raise TransferError(busy)

def _release_database(key):
    failure=None
    while True:
        with _database_gate:
            pending=_retired_by_inode[key]
            if not pending:
                del _retired_by_inode[key]
                break
            fd=pending.pop()
        try:os.close(fd)
        except BaseException as error:
            # Never retry close on Linux: the number may be reused.
            if failure is None:failure=error
    if failure is not None:raise failure

def _retire_database_fd(key,fd):
    with _database_gate:
        if key in _retired_by_inode:
            _retired_by_inode[key].append(fd)
            return
        _retired_by_inode[key]=[fd]
    _release_database(key)

class ProtectedPhotoPreferences:
    MAX_DATABASE_BYTES=512*1024
    MAX_RECORD_BYTES=65536
    _SCHEMA={
        'owner':'CREATE TABLE owner (id INTEGER PRIMARY KEY CHECK(id=1), payload BLOB NOT NULL)',
        'policy':'CREATE TABLE policy (id INTEGER PRIMARY KEY CHECK(id=1), payload BLOB NOT NULL)'}

    def __init__(self,authority,*,monotonic_ms=lambda:time.monotonic_ns()//1_000_000):
        if type(authority) is not NativeDesktopFileAuthority:raise TransferError('photo_preferences_native_authority_required')
        binding=authority.binding
        subject=dict(local_id=authority.identity.receiver_id,local_identity=authority.identity.receiver_identity_sha256,
                           peer_id=binding.peer_id,peer_identity=sha256(base64.b64decode(binding.static_public,validate=True)).hexdigest())
        self._initialize_store(authority,subject,monotonic_ms)

    def _initialize_store(self,authority,subject,monotonic_ms):
        # Shared descriptor/AEAD lifetime only. Public preference construction
        # above still accepts ONLY the actual authenticated transport authority.
        self._authority=authority;self._clock=monotonic_ms;self._subject=dict(subject)
        self._scope=sha256(canonical(self._subject)).hexdigest()
        self._name='photo-preferences-v1-'+self._scope
        self._domain='magnolie-photo-preferences-v1/'+self._scope+'/'
        self._absent=sha256((self._domain+'absent').encode()).hexdigest()
        self._gate=threading.Lock();self._closed=threading.Event();self._uncertain=False
        self._parent_fd=self._root_fd=self._lock_fd=self._db_fd=None;self._db=None
        self._claimed_key=None
        self._root_key=self._lock_key=self._db_key=None;self._last=None

    def issue_action(self,*,_native_current=None):
        if self._closed.is_set():raise TransferError('photo_preferences_closed')
        return NativePhotoDestinationAction(self,self._clock,native_current=_native_current)

    def _peer(self):
        if self._closed.is_set() or self._uncertain:raise TransferError('photo_preferences_closed_or_pending')
        peer=self._authority.current_peer()
        if peer is None or self._closed.is_set():raise TransferError('photo_preferences_authority_changed')
        return peer

    def _native_directory(self):
        return self._authority.binding.native_directory

    def _protection(self):
        return self._authority.protection

    @staticmethod
    def _key(value):return value.st_dev,value.st_ino

    @staticmethod
    def _private(value,*,directory=False):
        if (not (stat.S_ISDIR(value.st_mode) if directory else stat.S_ISREG(value.st_mode)) or value.st_uid!=os.geteuid()
                or value.st_mode&0o077 or not directory and value.st_nlink!=1):
            raise TransferError('photo_preferences_unsafe_native_entry')

    @contextmanager
    def _operation(self):
        if not self._gate.acquire(blocking=False):raise TransferError('photo_preferences_busy')
        try:
            self._peer()
            yield
        finally:
            self._gate.release()
            if self._closed.is_set():self._close_handles()

    def _open(self,*,create=False,validate=lambda:None):
        try:return self._open_impl(create=create,validate=validate)
        except BaseException:
            self._close_open_handles()
            raise

    def _initial_owner(self):
        return dict(revision=1,policy_sha256=None)

    def _open_impl(self,*,create=False,validate=lambda:None):
        self._peer()
        if self._db is not None:return True
        if self._parent_fd is None:
            self._parent_fd=os.open(self._native_directory(),os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC)
        if self._key(os.fstat(self._parent_fd))!=self._protection().native_directory_identity:
            raise TransferError('photo_preferences_native_root_changed')
        created=False
        try:self._root_fd=os.open(self._name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC,dir_fd=self._parent_fd)
        except FileNotFoundError:
            if not create:return False
            validate();self._peer()
            os.mkdir(self._name,mode=0o700,dir_fd=self._parent_fd);created=True
            self._root_fd=os.open(self._name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC,dir_fd=self._parent_fd)
        self._private(os.fstat(self._root_fd),directory=True);self._root_key=self._key(os.fstat(self._root_fd))
        flags=os.O_RDWR|os.O_NOFOLLOW|os.O_CLOEXEC|os.O_NONBLOCK
        if created:flags|=os.O_CREAT|os.O_EXCL
        self._lock_fd=os.open('prefs.lock',flags,0o600,dir_fd=self._root_fd);self._lock_key=self._key(os.fstat(self._lock_fd))
        with self._locked(open_flags=flags):
            path=Path(self._native_directory())/self._name/'prefs.sqlite'
            self._db=sqlite3.connect(path.as_uri()+'?mode=rw',uri=True,timeout=0,check_same_thread=False)
            self._db.execute('PRAGMA busy_timeout=0');self._db.execute('PRAGMA synchronous=FULL')
            if created:
                self._db.execute('PRAGMA journal_mode=DELETE')
                page_size=self._db.execute('PRAGMA page_size').fetchone()[0]
                self._db.execute('PRAGMA max_page_count='+str(self.MAX_DATABASE_BYTES//page_size))
                with self._db:
                    for sql in self._SCHEMA.values():self._db.execute(sql)
                    self._db.execute('PRAGMA user_version=1')
                    self._db.execute('INSERT INTO owner VALUES(1,?)',(self._protect(self._initial_owner(),'owner'),))
                    self._fresh();validate()
                self._sync()
            self._schema();self._snapshot()
        return True

    def _fresh(self):
        self._peer()
        self._private(os.fstat(self._parent_fd),directory=True)
        if self._key(os.fstat(self._parent_fd))!=self._protection().native_directory_identity:
            raise TransferError('photo_preferences_native_root_changed')
        root=os.stat(self._name,dir_fd=self._parent_fd,follow_symlinks=False);self._private(root,directory=True)
        if self._key(root)!=self._root_key or self._key(os.fstat(self._root_fd))!=self._root_key:
            raise TransferError('photo_preferences_root_changed')
        for name,fd,key in [('prefs.lock',self._lock_fd,self._lock_key),('prefs.sqlite',self._db_fd,self._db_key)]:
            value=os.stat(name,dir_fd=self._root_fd,follow_symlinks=False);self._private(value);self._private(os.fstat(fd))
            if self._key(value)!=key or self._key(os.fstat(fd))!=key:raise TransferError('photo_preferences_entry_changed')
        if os.fstat(self._lock_fd).st_size!=0 or os.fstat(self._db_fd).st_size>self.MAX_DATABASE_BYTES:
            raise TransferError('photo_preferences_native_size')
        with os.scandir(self._root_fd) as entries:
            for index,entry in enumerate(entries):
                allowed=entry.name in ('prefs.lock','prefs.sqlite') or entry.name=='prefs.sqlite-journal' and self._db is not None and self._db.in_transaction
                if index>=3 or not allowed:raise TransferError('photo_preferences_unknown_entry_preserved')
                self._private(entry.stat(follow_symlinks=False))

    @contextmanager
    def _locked(self,*,open_flags=None):
        # Another native owner may currently have a live SQLite journal. Take
        # the nonwaiting gate before inspecting transaction-only entries; a
        # concurrent writer is busy, not evidence of corrupt stored metadata.
        value=os.stat('prefs.lock',dir_fd=self._root_fd,follow_symlinks=False)
        self._private(value);self._private(os.fstat(self._lock_fd))
        if self._key(value)!=self._lock_key or self._key(os.fstat(self._lock_fd))!=self._lock_key:
            raise TransferError('photo_preferences_entry_changed')
        try:fcntl.flock(self._lock_fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as error:raise TransferError('photo_preferences_busy') from error
        try:
            # Busy contenders must not accumulate new ordinary fds. Keep
            # each successful open's own writeback cursor until retirement.
            if open_flags is not None:
                self._db_key=None
                if open_flags & os.O_EXCL:
                    self._db_fd=os.open('prefs.sqlite',open_flags,0o600,dir_fd=self._root_fd)
                    self._db_key=self._key(os.fstat(self._db_fd))
                else:
                    info=os.stat('prefs.sqlite',dir_fd=self._root_fd,follow_symlinks=False)
                    self._private(info);self._db_key=self._key(info)
            _claim_database(self._db_key)
            self._claimed_key=self._db_key
            try:
                if self._db_fd is None:
                    self._db_fd=os.open('prefs.sqlite',open_flags,0o600,dir_fd=self._root_fd)
                    self._db_key=self._key(os.fstat(self._db_fd))
                    if self._db_key!=self._claimed_key:
                        raise TransferError('photo_preferences_entry_changed')
                self._fresh();yield;self._fresh()
                if self._db is not None and self._db.in_transaction:
                    raise TransferError('photo_preferences_closed_or_pending')
            finally:
                # If rollback itself failed, end the transaction before
                # draining. A failed close leaves the claim for cleanup.
                if self._db is not None and self._db.in_transaction:
                    self._closed.set()
                    self._db.close();self._db=None
                self._release_claim()
        finally:fcntl.flock(self._lock_fd,fcntl.LOCK_UN)

    def _release_claim(self):
        if self._claimed_key is not None:
            key,self._claimed_key=self._claimed_key,None
            _release_database(key)

    def _schema(self):
        found=dict(self._db.execute("SELECT name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"))
        if found!=self._SCHEMA or self._db.execute('PRAGMA user_version').fetchone()!=(1,) or self._db.execute('PRAGMA quick_check').fetchall()!=[('ok',)]:
            raise TransferError('photo_preferences_invalid_schema')

    def _protect(self,payload,label):
        self._fresh()
        value=dict(format=1,subject=self._subject,root_key=list(self._root_key),database_key=list(self._db_key),lock_key=list(self._lock_key),payload=payload)
        raw=canonical(value)
        if len(raw)>self.MAX_RECORD_BYTES:raise TransferError('photo_preferences_record_size')
        blob=self._protection().seal(raw,self._domain+label);self._fresh()
        return blob

    def _unprotect(self,blob,label):
        if type(blob) is not bytes or not 28<=len(blob)<=self.MAX_RECORD_BYTES+28:raise TransferError('photo_preferences_record_size')
        plain=self._protection().unseal(blob,self._domain+label);value=strict_json(plain)
        if (type(value) is not dict or set(value)!={'format','subject','root_key','database_key','lock_key','payload'}
                or type(value['format']) is not int or value['format']!=1 or value['subject']!=self._subject
                or value['root_key']!=list(self._root_key) or value['database_key']!=list(self._db_key) or value['lock_key']!=list(self._lock_key)
                or canonical(value)!=plain):raise TransferError('photo_preferences_native_identity_changed')
        self._fresh();return value['payload']

    def _snapshot(self):
        owners=self._db.execute('SELECT id,payload FROM owner').fetchall();policies=self._db.execute('SELECT id,payload FROM policy').fetchall()
        if len(owners)!=1 or owners[0][0]!=1 or len(policies)>1 or policies and policies[0][0]!=1:raise TransferError('photo_preferences_invalid_rows')
        head=self._unprotect(owners[0][1],'owner')
        if (type(head) is not dict or set(head)!={'revision','policy_sha256'} or type(head['revision']) is not int
                or not 1<=head['revision']<=MAX_REVISION):raise TransferError('photo_preferences_invalid_head')
        policy=None;version=self._absent
        if not policies:
            if head!=dict(revision=1,policy_sha256=None):raise TransferError('photo_preferences_missing_policy_preserved')
        else:
            version=sha256(policies[0][1]).hexdigest();policy=PhotoPreferences.parse(self._unprotect(policies[0][1],'policy'))
            if head['policy_sha256']!=version or head['revision']!=policy.revision:raise TransferError('photo_preferences_head_changed')
        mark=head['revision'],version
        if self._last is not None and (mark[0]<self._last[0] or mark[0]==self._last[0] and mark[1]!=self._last[1]):
            self._uncertain=True;raise TransferError('photo_preferences_revision_rollback')
        self._last=mark
        peer=self._peer();available=False;video_available=False
        if policy is not None and policy.destination is not None:
            try:
                policy.destination.verify();available=os.access(policy.destination.path,os.W_OK|os.X_OK,effective_ids=True)
            except (OSError,TransferError):available=False
        if policy is not None and policy.videos is not None and policy.videos.destination is not None:
            try:
                policy.videos.destination.verify()
                video_available=os.access(policy.videos.destination.path,os.W_OK|os.X_OK,effective_ids=True)
            except (OSError,TransferError):pass
        independent=bool(video_available and policy.video_only_receive and policy.videos.enabled)
        return PhotoPreferencesSnapshot(version,policy,policy is not None and policy.pairing_epoch==peer.pairing_epoch,
            available,independent,video_available)

    def _sync(self):
        os.fsync(self._db_fd);os.fsync(self._root_fd);os.fsync(self._parent_fd);self._fresh()

    def read(self):
        try:
            with self._operation():
                if not self._open():return PhotoPreferencesSnapshot(self._absent,None,False,False)
                with self._locked():
                    self._schema();snapshot=self._snapshot();self._sync();return snapshot
        except Exception as error:
            transient=isinstance(error,TransferError) and str(error) in ('photo_preferences_busy','photo_preferences_closed_or_pending','photo_preferences_authority_changed')
            if not transient:self._uncertain=True
            raise

    def configure(self,action,expected,*,enabled,mode,phone_to_pc_delete=False,pc_to_phone_delete=False,destination_choice=None,
            include_videos=None,video_destination_choice=None,separate_animations=None,separate_own_recordings=None,direction=None,mapping_store_choice=None,
             job_catalog_choice=None,staged_receive_targets=False,video_only_receive=False,pending_automatic_receive=None):
        if type(action) is not NativePhotoDestinationAction:raise TransferError('photo_preferences_native_action_required')
        action.consume(self)
        if (type(expected) is not PhotoPreferencesSnapshot or any(type(value) is not bool for value in (enabled,phone_to_pc_delete,pc_to_phone_delete))
                or mode not in ('manual','automatic')):raise TransferError('photo_preferences_invalid_settings')
        if pc_to_phone_delete:raise TransferError('photo_preferences_reverse_delete_unavailable')
        if pending_automatic_receive is not None and (
                type(pending_automatic_receive) is not PendingAutomaticReceive or action._native_current is None
                or expected.policy is not None and not expected.policy.staged_receive_targets
                or enabled!=('images' in pending_automatic_receive.kinds)
                or video_only_receive!=('images' not in pending_automatic_receive.kinds)
                or (include_videos is True)!=('video' in pending_automatic_receive.kinds)
                or phone_to_pc_delete or direction not in (None,'phone_to_desktop')
                or mapping_store_choice is None or job_catalog_choice is None):
            raise TransferError('media_automatic_receive_invalid_setup')
        if type(video_only_receive) is not bool or video_only_receive and (enabled
                or expected.policy is not None and not expected.staged_receive_available(('video',))
                or action._native_current is None or include_videos is not True or destination_choice is not None
                or video_destination_choice is None and not expected.video_destination_available
                or mapping_store_choice is None or job_catalog_choice is None
                or phone_to_pc_delete or direction not in (None,'phone_to_desktop')):
            raise TransferError('video_preferences_invalid_independent_consent')
        if (type(staged_receive_targets) is not bool or staged_receive_targets and (
                expected.policy is not None or action._native_current is None or enabled or phone_to_pc_delete
                 or mode!='manual' or direction not in (None,'phone_to_desktop')
                 or destination_choice is None and video_destination_choice is None
                or include_videos is True or mapping_store_choice is not None or job_catalog_choice is not None)):
            raise TransferError('photo_preferences_invalid_staged_receive_targets')
        if include_videos is not None and type(include_videos) is not bool:raise TransferError('video_preferences_invalid_settings')
        if separate_animations is not None and type(separate_animations) is not bool:raise TransferError('animation_preferences_invalid_settings')
        if separate_own_recordings is not None and type(separate_own_recordings) is not bool:raise TransferError('capture_preferences_invalid_settings')
        if direction is not None and (type(direction) is not str or direction not in ('phone_to_desktop','bidirectional')):
            raise TransferError('photo_preferences_invalid_direction')
        if enabled and destination_choice is None and (expected.policy is None or expected.policy.destination is None):
            raise TransferError('photo_preferences_destination_required')
        with self._operation():
            self._open(create=True,validate=lambda:action.validate(self))
            with self._locked():
                self._schema()
                current=self._snapshot()
                if expected.version!=current.version:raise TransferError('photo_preferences_cas_conflict')
                destination=current.policy.destination if current.policy is not None else None
                token=current.policy.destination_token if current.policy is not None else None
                if destination_choice is not None:
                    if (type(destination_choice) is not NativePhotoDestinationChoice or type(destination_choice.owner) is not NativePhotoDestinationController
                            or destination_choice.owner._authority is not self._authority):raise TransferError('photo_preferences_foreign_destination_choice')
                    destination=destination_choice.owner.verify_choice(destination_choice);token=destination_choice.destination_token
                if enabled and destination is not None:destination.verify()
                if enabled and destination is None:raise TransferError('photo_preferences_destination_required')
                videos=current.policy.videos if current.policy is not None else None
                animations=current.policy.separate_animations if current.policy is not None else None
                recordings=current.policy.separate_own_recordings if current.policy is not None else None
                selected_direction=current.policy.direction if current.policy is not None else None
                if animations is not None and not current.associated:animations=False
                if recordings is not None and not current.associated:recordings=False
                if selected_direction is not None and not current.associated:selected_direction='phone_to_desktop'
                mapping_store=current.policy.mapping_store if current.policy is not None else None
                job_catalog=current.policy.job_catalog if current.policy is not None else None
                if job_catalog_choice is not None:
                    from magnolie_transfer_job_catalog import ProtectedTransferJobCatalog
                    if (type(job_catalog_choice) is not NativeJobCatalogChoice or type(job_catalog_choice.owner) is not ProtectedTransferJobCatalog
                            or job_catalog_choice.owner._identity!=self._authority.identity
                            or job_catalog_choice.owner._parent!=Path(self._authority.binding.native_directory)
                            or getattr(job_catalog_choice.owner._seal,'__self__',None) is not self._authority.protection
                            or getattr(job_catalog_choice.owner._unseal,'__self__',None) is not self._authority.protection):
                        raise TransferError('photo_preferences_foreign_job_catalog_choice')
                    selected=job_catalog_choice.owner.verify_choice(job_catalog_choice)
                    if job_catalog is not None and job_catalog!=selected:raise TransferError('photo_preferences_original_job_catalog_required')
                    job_catalog=selected
                if mapping_store_choice is not None:
                    from magnolie_photo_mappings import ProtectedPhotoMappings
                    if (type(mapping_store_choice) is not NativePhotoMappingStoreChoice or type(mapping_store_choice.owner) is not ProtectedPhotoMappings
                            or mapping_store_choice.owner._authority is not self._authority):
                        raise TransferError('photo_preferences_foreign_mapping_store_choice')
                    selected=mapping_store_choice.owner.verify_choice(mapping_store_choice)
                    if mapping_store is not None and mapping_store!=selected:
                        raise TransferError('photo_preferences_original_mapping_store_required')
                    mapping_store=selected
                if separate_animations is not None:animations=separate_animations
                if separate_own_recordings is not None:recordings=separate_own_recordings
                if direction is not None:selected_direction=direction
                if videos is not None and not current.associated:
                    # Re-pairing preserves destination metadata, never silently
                    # re-enables the separately selected video scope.
                    videos=VideoPreferences(False,videos.destination,videos.destination_token)
                if include_videos is not None or video_destination_choice is not None:
                    old=videos or VideoPreferences()
                    video_destination,video_token=old.destination,old.destination_token
                    if video_destination_choice is not None:
                        if (type(video_destination_choice) is not NativeVideoDestinationChoice
                                or type(video_destination_choice.owner) is not NativeVideoDestinationController
                                or video_destination_choice.owner._authority is not self._authority):
                            raise TransferError('video_preferences_foreign_destination_choice')
                        video_destination=video_destination_choice.owner.verify_choice(video_destination_choice)
                        video_token=video_destination_choice.destination_token
                    video_enabled=old.enabled if include_videos is None else include_videos
                    if video_enabled:
                        if video_destination is None:raise TransferError('video_preferences_destination_required')
                        video_destination.verify()
                    videos=VideoPreferences.parse(VideoPreferences(video_enabled,video_destination,video_token).wire())
                revision=(current.policy.revision if current.policy is not None else 1)+1
                if revision>MAX_REVISION:raise TransferError('photo_preferences_revision_limit')
                policy=PhotoPreferences(revision,secrets.token_hex(32),self._peer().pairing_epoch,enabled,mode,phone_to_pc_delete,False,
                    destination,token,videos,animations,recordings,selected_direction,mapping_store,job_catalog,
                     sending=current.policy.sending if current.policy is not None else None,
                     collection_roots=current.policy.collection_roots if current.policy is not None else None,
                     staged_receive_targets=staged_receive_targets,
                     video_only_receive=video_only_receive or bool(current.associated and current.policy.video_only_receive and not enabled),
                     pending_automatic_receive=(current.policy.pending_automatic_receive
                         if current.policy is not None and not current.policy.staged_receive_targets else pending_automatic_receive))
                blob=self._protect(policy.wire(),'policy');head=self._protect(dict(revision=revision,policy_sha256=sha256(blob).hexdigest()),'owner')
                action.validate(self);self._peer();mutated=False
                try:
                    self._db.execute('BEGIN IMMEDIATE')
                    self._db.execute('INSERT OR REPLACE INTO policy VALUES(1,?)',(blob,));mutated=True
                    self._db.execute('UPDATE owner SET payload=? WHERE id=1',(head,))
                    if mapping_store_choice is not None:mapping_store_choice.owner.verify_choice(mapping_store_choice)
                    if job_catalog_choice is not None:job_catalog_choice.owner.verify_choice(job_catalog_choice)
                    self._fresh();action.validate(self);self._db.commit();self._sync()
                    result=self._snapshot()
                    action.validate(self)
                    if result.policy!=policy or result.version!=sha256(blob).hexdigest():raise TransferError('photo_preferences_readback_failed')
                    if mapping_store_choice is not None:
                        mapping_store_choice.owner.verify_choice(mapping_store_choice);action.validate(self)
                    if job_catalog_choice is not None:
                        job_catalog_choice.owner.verify_choice(job_catalog_choice);action.validate(self)
                    return result
                except BaseException:
                    if self._db.in_transaction:self._db.rollback()
                    if mutated:self._uncertain=True
                    raise

    def configure_sending(self,action,expected,*,photos,videos):
        """Separate explicit native local choices, not source READ readiness.

        Receiving choices/destinations and their pairing binding stay exact.
        Shared two-way settings, stored histories or a receive action never set
        these bits. The default native_local_state projection stays SEND=false;
        only the actual connection's stable composed source-handler projection
        may expose these rights. Every source still needs its own book/intent IO.
        """
        if type(action) is not NativePhotoDestinationAction:raise TransferError('photo_preferences_native_action_required')
        action.consume(self)
        if type(expected) is not PhotoPreferencesSnapshot or type(photos) is not bool or type(videos) is not bool:
            raise TransferError('media_sending_consent_invalid')
        with self._operation():
            # An explicit OFF on an absent store is inert, not a new default.
            if not self._open(create=False):
                current=PhotoPreferencesSnapshot(self._absent,None,False,False)
                if current.version!=expected.version:raise TransferError('photo_preferences_cas_conflict')
                action.validate(self)
                if not photos and not videos:return current
                self._open(create=True,validate=lambda:action.validate(self))
            with self._locked():
                self._schema();current=self._snapshot()
                if current.version!=expected.version:raise TransferError('photo_preferences_cas_conflict')
                consent=MediaSendingConsent(photos,videos,self._peer().pairing_epoch)
                old=current.policy
                if old is None and not photos and not videos or old is not None and old.sending==consent:
                    action.validate(self);return current
                revision=(old.revision if old is not None else 1)+1
                if revision>MAX_REVISION:raise TransferError('photo_preferences_revision_limit')
                if old is None:
                    policy=PhotoPreferences(revision,secrets.token_hex(32),consent.pairing_epoch,False,'manual',False,False,None,None,
                        permission_revision=revision,sending=consent)
                else:
                    policy=replace(old,revision=revision,permission_revision=revision,permission_epoch=secrets.token_hex(32),sending=consent)
                blob=self._protect(policy.wire(),'policy')
                head=self._protect(dict(revision=revision,policy_sha256=sha256(blob).hexdigest()),'owner');mutated=False
                try:
                    action.validate(self);self._peer();self._db.execute('BEGIN IMMEDIATE')
                    self._db.execute('INSERT OR REPLACE INTO policy VALUES(1,?)',(blob,));mutated=True
                    self._db.execute('UPDATE owner SET payload=? WHERE id=1',(head,))
                    self._fresh();action.validate(self);self._db.commit();self._sync()
                    saved=self._snapshot();action.validate(self)
                    if saved.policy!=policy or saved.version!=sha256(blob).hexdigest():raise TransferError('photo_preferences_readback_failed')
                    return saved
                except BaseException:
                    if self._db.in_transaction:self._db.rollback()
                    if mutated:self._uncertain=True
                    raise

    def bind_collection_roots(self,action,expected,catalog):
        """Pin existing source storage only; preserve all consent/grant fields.

        No implicit policy bootstrap, replacement, root selection or SEND grant.
        Old policies without the optional field keep their exact wire shape.
        """
        from magnolie_media_source_roots import ProtectedMediaCollectionRoots
        if type(action) is not NativePhotoDestinationAction:raise TransferError('photo_preferences_native_action_required')
        action.consume(self)
        if (type(expected) is not PhotoPreferencesSnapshot or type(catalog) is not ProtectedMediaCollectionRoots
                or catalog._authority is not self._authority):
            raise TransferError('media_collection_roots_foreign_catalog')
        witness=catalog.witness()
        def validate():
            action.validate(self);self._peer()
            if catalog.witness()!=witness:raise TransferError('media_collection_roots_original_witness_required')
        with self._operation():
            if not self._open():raise TransferError('media_collection_roots_existing_preferences_required')
            with self._locked():
                self._schema();current=self._snapshot()
                if current.version!=expected.version:raise TransferError('photo_preferences_cas_conflict')
                old=current.policy
                if old is None:raise TransferError('media_collection_roots_existing_preferences_required')
                if old.collection_roots is not None:
                    if old.collection_roots!=witness:raise TransferError('media_collection_roots_original_witness_required')
                    validate();return current
                if old.revision>=MAX_REVISION:raise TransferError('photo_preferences_revision_limit')
                policy=replace(old,revision=old.revision+1,collection_roots=witness,
                    permission_revision=old.permission_revision if old.permission_revision is not None else old.revision)
                blob=self._protect(policy.wire(),'policy')
                head=self._protect(dict(revision=policy.revision,policy_sha256=sha256(blob).hexdigest()),'owner');mutated=False
                try:
                    validate();self._db.execute('BEGIN IMMEDIATE')
                    self._db.execute('UPDATE policy SET payload=? WHERE id=1',(blob,));mutated=True
                    self._db.execute('UPDATE owner SET payload=? WHERE id=1',(head,))
                    self._fresh();validate();self._db.commit();self._sync()
                    result=self._snapshot();validate()
                    if result.policy!=policy or result.version!=sha256(blob).hexdigest():raise TransferError('photo_preferences_readback_failed')
                    return result
                except BaseException:
                    if self._db.in_transaction:self._db.rollback()
                    if mutated:self._uncertain=True
                    raise

    def open_collection_roots(self):
        from magnolie_media_source_roots import ProtectedMediaCollectionRoots
        selected=self.read()
        if selected.policy is None or selected.policy.collection_roots is None:
            raise TransferError('media_collection_roots_original_witness_required')
        catalog=ProtectedMediaCollectionRoots(self._authority,original=selected.policy.collection_roots)
        try:catalog.read();return catalog
        except BaseException:catalog.close();raise

    def set_mode(self,action,expected,mode):
        """UI scheduling only: retain exact grants, destinations and baselines."""
        return self._set_behavior(action,expected,dict(mode=mode))

    def complete_automatic_receive(self,action,expected):
        return self._set_behavior(action,expected,{'pending_automatic_receive':None})

    def set_animation_layout(self,action,expected,*,separate,historical_choice,_layout_stop=None):
        """Explicit future-only layout; historical mappings always win.

        No move/copy/migration choice is implemented here. In particular, a
        boolean from a wire preference cannot silently choose for old files.
        """
        return self._set_behavior(action,expected,dict(separate_animations=separate),historical_choice=historical_choice,layout_stop=_layout_stop)

    def set_capture_layout(self,action,expected,*,separate,historical_choice,_layout_stop=None):
        return self._set_behavior(action,expected,dict(separate_own_recordings=separate),historical_choice=historical_choice,layout_stop=_layout_stop)

    def set_video_scope(self,action,expected,*,enabled,destination_choice=None,historical_choice=None):
        """Separate explicit native video consent; photo grants/history stay exact.

        Re-selecting the same original directory retains its video token. Moving
        an existing video destination requires the native caller's explicit
        keep-existing-files choice; this never moves or rewrites old mappings.
        """
        return self._set_behavior(action,expected,{},video_settings=(enabled,destination_choice),historical_choice=historical_choice)

    def set_photo_destination(self,action,expected,choice,*,historical_choice):
        return self._set_behavior(action,expected,{},photo_destination_choice=choice,historical_choice=historical_choice)

    def _set_behavior(self,action,expected,changes,*,historical_choice=None,video_settings=None,photo_destination_choice=None,layout_stop=None):
        if type(action) is not NativePhotoDestinationAction:raise TransferError('photo_preferences_native_action_required')
        action.consume(self)
        if layout_stop is not None and (type(layout_stop) is not threading.Event or action._native_current is None
                or video_settings is not None or photo_destination_choice is not None
                or set(changes) not in ({'separate_animations'},{'separate_own_recordings'})):
            raise TransferError('photo_preferences_invalid_settings')
        completing=changes=={'pending_automatic_receive':None}
        if completing:
            if action._native_current is None:raise TransferError('media_automatic_receive_invalid_setup')
        elif photo_destination_choice is not None:
            if changes or video_settings is not None or type(photo_destination_choice) is not NativePhotoDestinationChoice or historical_choice!='keep_existing':
                raise TransferError('photo_preferences_historical_destination_choice_required')
        elif video_settings is not None:
            if (changes or type(video_settings) is not tuple or len(video_settings)!=2 or type(video_settings[0]) is not bool
                    or video_settings[1] is not None and type(video_settings[1]) is not NativeVideoDestinationChoice
                    or historical_choice not in (None,'keep_existing')):
                raise TransferError('video_preferences_invalid_settings')
        elif set(changes) in ({'separate_animations'},{'separate_own_recordings'}):
            if type(next(iter(changes.values()))) is not bool or type(historical_choice) is not str or historical_choice!='keep_existing':
                raise TransferError('photo_preferences_historical_layout_choice_required')
        elif set(changes)!={'mode'} or changes['mode'] not in ('manual','automatic'):
            raise TransferError('photo_preferences_invalid_settings')
        if type(expected) is not PhotoPreferencesSnapshot:
            raise TransferError('photo_preferences_invalid_settings')
        layout_write=False
        @contextmanager
        def protect_layout_write():
            # Include failures of rollback itself and the final freshness
            # check on leaving _locked, still inside the operation gate.
            try:yield
            except BaseException:
                if layout_write:self._uncertain=True
                raise
        with self._operation():
            if not self._open(create=False):raise TransferError('photo_preferences_destination_required')
            with protect_layout_write(),self._locked():
                current=self._snapshot();policy=current.policy
                if current.version!=expected.version:raise TransferError('photo_preferences_cas_conflict')
                if (policy is None or not current.associated
                        or photo_destination_choice is not None and policy.enabled
                        or not policy.enabled and not (video_settings is not None and video_settings[0] is False
                            or photo_destination_choice is not None or completing and current.independent_video_available)):
                    raise TransferError('photo_preferences_authority_changed')
                if completing:
                    pending=policy.pending_automatic_receive
                    if (pending is None or current.direction!='phone_to_desktop' or policy.phone_to_pc_delete
                            or policy.pc_to_phone_delete or policy.mapping_store is None or policy.job_catalog is None
                            or ('images' in pending.kinds)!=(policy.enabled and current.destination_available)
                            or ('video' in pending.kinds)!=current.include_videos):
                        raise TransferError('media_automatic_receive_setup_changed')
                if photo_destination_choice is not None:
                    choice=photo_destination_choice
                    if (type(choice.owner) is not NativePhotoDestinationController or choice.owner._authority is not self._authority):
                        raise TransferError('photo_preferences_foreign_destination_choice')
                    selected=choice.owner.verify_choice(choice)
                    # A failed default lookup can leave an associated, disabled
                    # policy without an initial destination. Update only its target.
                    if selected!=policy.destination:
                        if policy.videos is not None and policy.videos.destination_token==choice.destination_token:
                            raise TransferError('photo_preferences_distinct_destination_token_required')
                        changes={'destination':selected,'destination_token':choice.destination_token}
                video_choice=None
                if video_settings is not None:
                    enabled,video_choice=video_settings
                    old=policy.videos or VideoPreferences()
                    destination,token=old.destination,old.destination_token
                    if video_choice is not None:
                        if (type(video_choice.owner) is not NativeVideoDestinationController
                                or video_choice.owner._authority is not self._authority):
                            raise TransferError('video_preferences_foreign_destination_choice')
                        selected=video_choice.owner.verify_choice(video_choice)
                        if destination is not None and selected!=destination:
                            if historical_choice!='keep_existing':raise TransferError('video_preferences_destination_reassociation_required')
                            # Old files, mappings and catalogs retain their
                            # original destination witness; only future storage
                            # gets the newly chosen native directory/token.
                            destination,token=selected,video_choice.destination_token
                        if destination is None:destination,token=selected,video_choice.destination_token
                    if enabled:
                        if destination is None:raise TransferError('video_preferences_destination_required')
                        destination.verify()
                    selected=VideoPreferences.parse(VideoPreferences(enabled,destination,token).wire())
                    if token is not None and token==policy.destination_token:
                        raise TransferError('video_preferences_distinct_destination_token_required')
                    # Explicit OFF with no previous scope is inert: do not create
                    # defaults, a video root or a fresh grant on mere inspection.
                    changes={'videos':selected} if policy.videos is not None or enabled or destination is not None else {}
                if all(getattr(policy,key)==value for key,value in changes.items()):
                    action.validate(self);self._peer();return current
                revision=policy.revision+1
                if revision>MAX_REVISION:raise TransferError('photo_preferences_revision_limit')
                changes_video_grant=policy.video_only_receive and 'videos' in changes and changes['videos'].enabled!=policy.videos.enabled
                permission_revision=policy.permission_revision if policy.permission_revision is not None else policy.revision
                changed=replace(policy,revision=revision,
                     permission_revision=revision if changes_video_grant else permission_revision,**changes)
                blob=self._protect(changed.wire(),'policy')
                head=self._protect(dict(revision=revision,policy_sha256=sha256(blob).hexdigest()),'owner')
                mutated=False
                try:
                    action.validate(self);self._peer()
                    if layout_stop is not None and layout_stop.is_set():return current
                    self._db.execute('BEGIN IMMEDIATE')
                    # Even a failed first execute can leave a mutation in doubt.
                    layout_write=layout_stop is not None
                    self._db.execute('UPDATE policy SET payload=? WHERE id=1',(blob,));mutated=True
                    self._db.execute('UPDATE owner SET payload=? WHERE id=1',(head,))
                    self._fresh();action.validate(self)
                    # STOP is a veto only here, never a post-commit guard.
                    # No exception can enter this branch as a cancellation.
                    if layout_stop is not None and layout_stop.is_set():
                        if not self._db.in_transaction:raise TransferError('photo_preferences_closed_or_pending')
                        self._db.rollback()
                        if self._db.in_transaction:raise TransferError('photo_preferences_closed_or_pending')
                        self._sync()
                        restored=self._snapshot()
                        if restored!=current:raise TransferError('photo_preferences_readback_failed')
                        self._peer()
                        return restored
                    self._db.commit();self._sync()
                    saved=self._snapshot();action.validate(self)
                    if saved.policy!=changed or saved.version!=sha256(blob).hexdigest():
                        raise TransferError('photo_preferences_readback_failed')
                    if video_choice is not None:video_choice.owner.verify_choice(video_choice);action.validate(self)
                    if video_settings is not None and video_settings[0]:saved.policy.videos.destination.verify()
                    if video_settings is not None:self._peer();action.validate(self)
                    return saved
                except BaseException:
                    if self._db.in_transaction:self._db.rollback()
                    if mutated:self._uncertain=True
                    raise

    def local_grant(self,handlers_ready):
        return self.native_local_state(handlers_ready)[0]

    def native_local_state(self,handlers_ready,*,source_handlers_ready=False,video_handlers_ready=False,
                           video_send_only=False,image_send_only=False):
        """One protected read for the grant and its exact native policy input."""
        if any(type(flag) is not bool for flag in (handlers_ready,source_handlers_ready,video_handlers_ready,video_send_only,image_send_only)):
            raise TransferError('photo_preferences_native_handlers_required')
        snapshot=self.read();peer=self._peer();policy=snapshot.policy
        # A requested bidirectional mode is not a half-ready one-way grant.
        # Without a composed source factory, bidirectional is not half-ready.
        enabled=(handlers_ready and snapshot.associated and
            (policy.enabled and snapshot.destination_available and (snapshot.direction=='phone_to_desktop' or source_handlers_ready)
             or video_handlers_ready and snapshot.independent_video_available))
        sending=(policy is not None and snapshot.associated and policy.sending is not None
            and policy.sending.pairing_epoch==peer.pairing_epoch and
            (source_handlers_ready and (policy.sending.photos or policy.sending.videos)
             or video_send_only and policy.sending.videos or image_send_only and policy.sending.photos))
        revision=(policy.permission_revision if policy.permission_revision is not None else policy.revision) if policy is not None else 1
        epoch=policy.permission_epoch if snapshot.associated and policy is not None else sha256(canonical(dict(scope=self._scope,pairing=peer.pairing_epoch,closed=snapshot.version))).hexdigest()
        return NativeLocalFileGrant(FileGrantState(revision,epoch,sending,enabled),self,handlers_ready),snapshot

    def _close_handles(self):
        if not self._gate.acquire(blocking=False):return False
        try:
            self._close_open_handles()
            return True
        finally:self._gate.release()

    def _close_open_handles(self):
        if self._db is not None:self._db.close();self._db=None
        with ExitStack() as cleanup:
            for name in ('_parent_fd','_root_fd','_lock_fd'):
                fd=getattr(self,name)
                if fd is not None:
                    cleanup.callback(os.close,fd);setattr(self,name,None)
            if self._db_fd is not None:
                cleanup.callback(_retire_database_fd,self._db_key,self._db_fd);self._db_fd=None
            self._release_claim()

    def close(self):
        self._closed.set();return self._close_handles() # Active I/O retains handles until its finally.
