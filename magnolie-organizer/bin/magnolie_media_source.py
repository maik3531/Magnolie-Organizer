"""Explicit native mapped-PC source inspection (#338), not an uploader.

Historical mappings identify candidates only. Actual shared two-way agreement,
independent positive local sending consent, explicit native action, saved book
and original owned descriptors must all remain current during bounded reading.
An observation is metadata, never a reusable source READ/cache/Saved grant.
"""
from __future__ import annotations
from contextlib import ExitStack,closing,contextmanager,nullcontext
from dataclasses import dataclass,field
from hashlib import sha256
import fcntl
import os
import stat
import threading

from magnolie_file_transfer import CHUNK_BYTES,MAX_FILE_BYTES,TransferError
from magnolie_media_retention import NativeMediaRetention
from magnolie_media_transport import NativeMediaSettingsTransport
from magnolie_photo_destination import NativePhotoDestinationAction,require_media_directory
from magnolie_photo_mappings import ProtectedPhotoMappings,PhotoMappingsSnapshot
from magnolie_photo_preferences import ProtectedPhotoPreferences,PhotoPreferencesSnapshot


@dataclass(frozen=True)
class NativeMediaSourceObservation:
    size: int
    sha256: str
    file_key: tuple
    signature: tuple
    _original_reference: tuple
    _location_pin: str | None = None
    # The unrelated operation does not change observation equality. Freeze
    # still checks this independent witness explicitly before any cache write.
    _independent_pin: str | None = field(default=None,repr=False,compare=False)

    @property
    def original_reference(self):return dict(self._original_reference)
    @property
    def grants_read_authority(self):return False
    @property
    def proves_deletion(self):return False
    @property
    def is_saved_receipt(self):return False


@dataclass(frozen=True)
class _PreparedSource:
    cache: object
    permission: object
    book_version: str
    failed: object
    original_mapping: object
    restored_source: object = None
    repreparation: object = None
    relocation: tuple | None = None
    worker_selection: object = None


class NativeMappedMediaSource:
    def __init__(self,preferences,mappings,transport,*,boundary=lambda _:None):
        if (type(preferences) is not ProtectedPhotoPreferences or type(mappings) is not ProtectedPhotoMappings
                or type(transport) is not NativeMediaSettingsTransport or not callable(boundary)
                or preferences._authority is not mappings._authority or transport._authority is not preferences._authority):
            raise TransferError('media_source_native_owner_required')
        self._preferences=preferences;self._mappings=mappings;self._transport=transport
        self._authority=preferences._authority;self._boundary=boundary;self._closed=threading.Event();self._gate=threading.Lock()
        self._prepared={};self._cache_scope=threading.local();self._connection=None

    def close(self):
        # A UI cancellation does not close descriptors or release the actual IO
        # lane while a provider/filesystem read is still outstanding.
        self._closed.set()

    @staticmethod
    def _key(value):return value.st_dev,value.st_ino

    @staticmethod
    def _signature(value):
        return (value.st_dev,value.st_ino,value.st_mode,value.st_uid,value.st_nlink,value.st_size,value.st_mtime_ns,value.st_ctime_ns)

    @classmethod
    @contextmanager
    def _file(cls,mapping,current,*,held_names=None):
        require_media_directory(mapping.destination.path+'/'+mapping.relative_path)
        parts=mapping.relative_path.split('/');fds=[]
        try:
            current();mapping.destination.verify()
            fds.append(os.open(mapping.destination.path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC))
            for index,name in enumerate(parts):
                current();parent=os.fstat(fds[-1])
                if cls._key(parent)!=mapping.parent_keys[index] or not stat.S_ISDIR(parent.st_mode) or parent.st_uid!=os.geteuid():
                    raise TransferError('media_source_original_parent_required')
                if index<len(parts)-1:fds.append(os.open(name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW|os.O_CLOEXEC,dir_fd=fds[-1]))
            parent=fds[-1]
            fd=os.open(parts[-1],os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC|os.O_NONBLOCK,dir_fd=parent);fds.append(fd)
            value=os.fstat(fd)
            if (not stat.S_ISREG(value.st_mode) or value.st_uid!=os.geteuid() or value.st_nlink!=1
                    or cls._key(value)!=mapping.file_key or not 1<=value.st_size<=MAX_FILE_BYTES):
                raise TransferError('media_source_original_file_required')
            fcntl.flock(fd,fcntl.LOCK_SH|fcntl.LOCK_NB)
            signature=cls._signature(value)
            def unchanged(*,full=False):
                # A moved source already holds both verified endpoint chains.
                # Recheck those here and the live permission after fstat below.
                if full:current(full=True)
                elif held_names is not None:held_names()
                else:current()
                mapping.destination.verify()
                for index,parent_fd in enumerate(fds[:-1]):
                    actual=os.fstat(parent_fd)
                    if cls._key(actual)!=mapping.parent_keys[index] or actual.st_uid!=os.geteuid():
                        raise TransferError('media_source_original_parent_required')
                    if index:
                        named=os.stat(parts[index-1],dir_fd=fds[index-1],follow_symlinks=False)
                        if not stat.S_ISDIR(named.st_mode) or cls._key(named)!=mapping.parent_keys[index]:
                            raise TransferError('media_source_original_parent_required')
                named=os.stat(parts[-1],dir_fd=parent,follow_symlinks=False)
                if cls._signature(os.fstat(fd))!=signature or cls._signature(named)!=signature:
                    raise TransferError('media_source_content_changed')
                current()
            unchanged();yield fd,value.st_size,signature,unchanged
            unchanged()
        finally:
            for fd in reversed(fds):os.close(fd)

    def inspect(self,action,expected,association,record_sha256,*,kind='images'):
        return self._read(action,expected,association,record_sha256,kind=kind,freeze=False)

    def plan(self,action,expected,association,record_sha256,*,kind='images',native_current=None,mapping_snapshot=None):
        return self._read(action,expected,association,record_sha256,kind=kind,freeze=False,planning=True,
            native_current=native_current,mapping_snapshot=mapping_snapshot)

    def freeze(self,action,expected,association,record_sha256,*,kind='images'):
        return self._read(action,expected,association,record_sha256,kind=kind,freeze=True)

    def freeze_observed(self,action,expected,association,record_sha256,observation,*,kind='images',catalog_version=None,native_current=None,mapping_snapshot=None):
        from magnolie_file_control import _hex
        if type(observation) is not NativeMediaSourceObservation or catalog_version is not None and not _hex(catalog_version):
            raise TransferError('media_source_original_observation_required')
        return self._read(action,expected,association,record_sha256,kind=kind,freeze=True,
            expected_observation=observation,expected_catalog=catalog_version,native_current=native_current,mapping_snapshot=mapping_snapshot)

    def reprepare(self,action,expected,association,record_sha256,job_id,job_version,*,kind='images'):
        from magnolie_media_source_reprepare import _NativeSourceRepreparation
        preparation=_NativeSourceRepreparation(self,job_id,job_version,kind)
        return self._read(action,expected,association,record_sha256,kind=kind,freeze=False,reprepare=preparation)

    def inspect_restored(self,action,expected,restorations,operation,record_sha256,*,kind='images'):
        return self._restored(action,expected,restorations,operation,record_sha256,kind=kind,freeze=False)

    def freeze_restored(self,action,expected,restorations,operation,record_sha256,*,kind='images'):
        return self._restored(action,expected,restorations,operation,record_sha256,kind=kind,freeze=True)

    def _restored(self,action,expected,restorations,operation,record_sha256,*,kind,freeze):
        from magnolie_media_backups import NativeMediaBackupRestoreOwner
        from magnolie_telefon import canonical
        scope=sha256(canonical(dict(subject=self._preferences._subject,media_type=kind))).hexdigest()
        if (type(restorations) is not NativeMediaBackupRestoreOwner
                or restorations._journal._subject!=dict(local_backup_scope=scope)
                or restorations._journal.local_protection.native_directory_identity!=self._authority.protection.native_directory_identity):
            raise TransferError('media_source_restore_original_peer_scope_required')
        return self._read(action,expected,None,record_sha256,kind=kind,freeze=freeze,restoration=(restorations,operation))

    def _send_session(self,request):
        from magnolie_file_desktop_connection import NativeDesktopFileConnection
        c=self._connection
        if (type(c) is not NativeDesktopFileConnection or c._media_source is not self
                or c._authority is not self._authority or c._mappings is not self._mappings
                or c._mapped_worker is not (None if request is None else request.worker)):
            raise TransferError('media_source_manual_connection_required')
        if request is not None and (request.source is not self or request.worker._selection is not request
                or request.worker._connection is not c or request.worker._stop.is_set() or request.worker._ended.is_set()):
            raise TransferError('media_source_native_operation_ended')
        c._ready();controls=c._controls
        with controls._gate:
            binding=controls.binding('0'*64,sender_is_local=True)
            if binding is None or controls is not c._controls or controls._remote is None:
                raise TransferError('media_source_current_send_control_required')
            session=(controls,controls._session_epoch,controls._remote.challenge,binding)
            if request is not None and session!=request.session:raise TransferError('media_source_sender_binding_changed')
            return session

    @classmethod
    @contextmanager
    def _independent_names(cls,mapping,records,current):
        """One exact root. Shared parents are allowed only at the identical spelling and key."""
        from magnolie_media_relocation_record import _require_unique_target_name
        destination=mapping.destination;root=destination.ancestor_keys[0]
        entries=[(mapping.relative_path,mapping.parent_keys,mapping.file_key,None)]
        for item in records:
            entries.extend(((item.source,item.source_parents,item.file.file_key,item.file.size),
                            (item.target,item.target_parents,None,None)))
        leaves={path.casefold() for path,_,_,_ in entries}
        if len(leaves)!=len(entries) or any(item.file.file_key==mapping.file_key for item in records):
            raise TransferError('photo_relocation_aliased_target_held')
        flags=os.O_PATH|os.O_NOFOLLOW|os.O_CLOEXEC
        with ExitStack() as stack:
            def hold(path,parent=None,*,directory=False):
                fd=os.open(path,flags|(os.O_DIRECTORY if directory else 0),dir_fd=parent)
                stack.callback(os.close,fd);return fd
            def directory(value,key):
                if (cls._key(value)!=key or key[0]!=root[0] or not stat.S_ISDIR(value.st_mode)
                        or value.st_uid!=os.geteuid() or value.st_mode&0o022):
                    raise TransferError('photo_relocation_parent_changed')
            destination.verify();base=hold(destination.path,directory=True)
            folders={root:('',base)};parents=[];ends=[]
            for path,keys,file_key,size in entries:
                current();require_media_directory(destination.path+'/'+path)
                parts=path.split('/')
                if len(keys)!=len(parts) or keys[0]!=root:raise TransferError('photo_relocation_parent_changed')
                parent=base
                for i,key in enumerate(keys[1:],1):
                    prefix='/'.join(parts[:i]);name=parts[i-1]
                    if prefix.casefold() in leaves:raise TransferError('photo_relocation_aliased_target_held')
                    if key not in folders:
                        fd=hold(name,parent,directory=True);directory(os.fstat(fd),key)
                        folders[key]=(prefix,fd);parents.append((parent,name,fd,key))
                    if folders[key][0]!=prefix:raise TransferError('photo_relocation_aliased_target_held')
                    parent=folders[key][1]
                fd=signature=None
                if file_key is not None:
                    # No content READ of any selected GIF, even during preflight.
                    fd=hold(parts[-1],parent);value=os.fstat(fd)
                    if (not stat.S_ISREG(value.st_mode) or value.st_uid!=os.geteuid() or value.st_nlink!=1
                            or file_key[0]!=root[0] or cls._key(value)!=file_key or size is not None and value.st_size!=size):
                        raise TransferError('photo_relocation_original_file_changed')
                    signature=cls._signature(value)
                ends.append((parent,parts[-1],fd,signature))
            def names(*,full=False):
                destination.verify();directory(os.fstat(base),root)
                for parent,name,fd,key in parents:
                    if full:_require_unique_target_name(parent,name)
                    directory(os.fstat(fd),key);directory(os.stat(name,dir_fd=parent,follow_symlinks=False),key)
                for parent,name,fd,signature in ends:
                    if full:_require_unique_target_name(parent,name)
                    try:value=os.stat(name,dir_fd=parent,follow_symlinks=False)
                    except FileNotFoundError:
                        if fd is None:continue
                        raise TransferError('photo_relocation_original_file_changed')
                    if fd is None or cls._signature(value)!=signature or cls._signature(os.fstat(fd))!=signature:
                        raise TransferError('photo_relocation_original_file_changed')
            names(full=True);yield names;names(full=True)

    @contextmanager
    def _independent_record(self,owner,journal,state,book,association,digest,selection,request,prepared):
        from magnolie_media_relocation_owner import RelocationOwnerIntent
        from magnolie_media_relocation_journal import RelocationOwnerCheckpoint
        from magnolie_telefon import canonical
        # No continuation of a prepared move, folder attempt or later book.
        book.require_current();intent=owner.read_intent()
        if (intent is None or not state.associated or not state.records or state.attempts or state.outcomes
                or digest in intent.mappings or intent.book_sha256!=book.book_version):
            raise TransferError('photo_relocation_selection_held')
        witness=owner.require_checkpoint(intent);session=self._send_session(request)
        snapshot,originals=self._mappings._lookup_relocation_originals(intent.mappings)
        if selection and selection['expected']!=snapshot:raise TransferError('photo_mappings_lease_snapshot_changed')
        if any(m.association==association for m in originals):raise TransferError('photo_relocation_selection_held')
        with self._mappings.saved_record_lease(association,digest,expected=snapshot,latest=True) as (mapping,fresh):
            destination=mapping.destination
            if (request is not None and (request.record!=mapping or request.snapshot!=snapshot or request.worker._book!=book.book_version)
                    or RelocationOwnerIntent.for_selection(state.records,destination)!=intent
                    or RelocationOwnerCheckpoint.from_snapshot(state,destination)!=witness
                    or self._preferences.read().version!=state.records[0].preferences_sha256):
                raise TransferError('photo_relocation_original_checkpoint_changed')
            by_digest={item.original_mapping_sha256:item for item in state.records}
            for original in originals:
                item=by_digest[original.protected_record_sha256]
                versions=self._mappings._mapping_records(original.association)
                if (not versions or versions[0][1]!=original or original.destination!=destination
                        or (original.relative_path,original.parent_keys,original.file_key)!=(item.source,item.source_parents,item.file.file_key)):
                    raise TransferError('photo_relocation_original_mapping_changed')
            scoped=self._mappings.issue_action();scoped.consume(self._mappings)
            with self._mappings._validated_metadata_io(scoped):
                def allowed():
                    fresh();book.require_current()
                    if not prepared and self._send_session(request)!=session:
                        raise TransferError('media_source_sender_binding_changed')
                def checkpoint():
                    allowed()
                    if (owner.require_checkpoint(intent)!=witness or journal.read()!=state
                            or self._mappings._snapshot()!=snapshot or owner.require_checkpoint(intent)!=witness):
                        raise TransferError('photo_relocation_original_checkpoint_changed')
                    allowed()
                checkpoint()
                pin=sha256(canonical(['independent',digest,witness.wire(),snapshot.version,book.book_version,
                    session[1],session[2],session[3].permission_epoch])).hexdigest()
                with self._independent_names(mapping,state.records,allowed) as names:
                    def current(*,full=False):
                        if full:checkpoint()
                        else:allowed()
                        names(full=full);return True
                    current(full=True)
                    yield mapping,current,mapping,pin,names
                    current(full=True)
        book.require_current()
        if (self._mappings.read()!=snapshot or journal.read()!=state or owner.require_checkpoint(intent)!=witness
                or self._send_session(request)!=session):raise TransferError('photo_relocation_original_checkpoint_changed')

    @contextmanager
    def _located_record(self,book,association,digest,selection,*,allow_move,request,prepared=False):
        from magnolie_media_relocation_owner import ProtectedRelocationOwner,RelocationComparison,RelocationOwnerIntent
        from magnolie_media_relocation_journal import ProtectedMediaRelocationJournal
        from magnolie_telefon import canonical
        with closing(ProtectedRelocationOwner(self._authority)) as owner, \
                closing(ProtectedMediaRelocationJournal(self._authority)) as journal:
            state=journal.read()
            if allow_move and state.records and not state.attempts and not state.outcomes:
                with self._independent_record(owner,journal,state,book,association,digest,selection,request,prepared) as independent:
                    yield independent
                return
            view=RelocationComparison(owner,journal,book.require_current,self._mappings)
            if view._snapshot!=state:raise TransferError('photo_relocation_original_journal_changed')
            moved=view._intent is not None and digest in view._intent.mappings
            if moved:
                if not allow_move or view._book_version!=book.book_version:
                    raise TransferError('media_source_original_location_required')
                if request is not None and (request.worker._book!=book.book_version
                        or request.record.association!=association or request.record.protected_record_sha256!=digest):
                    raise TransferError('media_source_native_mapping_selection_required')
                session=self._send_session(request)
                originals=view._original_mappings();snapshot=view._roots[0]
                if selection and selection['expected']!=snapshot:
                    raise TransferError('photo_mappings_lease_snapshot_changed')
                selection=dict(expected=snapshot,latest=True)
                pin=sha256(canonical([view._witness.wire(),snapshot.version,book.book_version,
                    session[1],session[2],session[3].permission_epoch])).hexdigest()
            else:pin=None
            # Both of these full checks may take the mapping lock. Within
            # the lease use the held record and independent owner instead.
            view.require_current()
            with self._mappings.saved_record_lease(association,digest,**selection) as (mapping,fresh):
                if not moved:
                    if any(item.file.file_key==mapping.file_key or
                            (item.root_key==mapping.destination.ancestor_keys[0] and mapping.relative_path.casefold()
                             in (item.source.casefold(),item.target.casefold())) for item in view._snapshot.records):
                        raise TransferError('photo_relocation_aliased_target_held')
                    def original():
                        fresh();view._current()
                        if journal.read()!=view._snapshot:raise TransferError('photo_relocation_original_journal_changed')
                        return True
                    yield mapping,original,mapping,None
                else:
                    if (mapping not in originals or request is not None and mapping!=request.record
                            or RelocationOwnerIntent.for_selection(
                            view._snapshot.records,mapping.destination)!=view._intent):
                        raise TransferError('photo_relocation_original_mapping_changed')
                    # binding() checks validate_availability on this very store.
                    # Permit only same-thread validation of the locked witness.
                    action=self._mappings.issue_action();action.consume(self._mappings)
                    with self._mappings._validated_metadata_io(action):
                        def authorized():
                            fresh();view._current()
                            if self._send_session(request)!=session:raise TransferError('media_source_sender_binding_changed')
                        def running():
                            if self._closed.is_set() or request is not None and (
                                    request.worker._stop.is_set() or request.worker._ended.is_set()
                                    or request.worker._selection is not request):
                                raise TransferError('media_source_native_operation_ended')
                            return True
                        def live():
                            fresh();return running()
                        def resolve():
                            # Bracket the metadata-only walk. Never re-enter
                            # controls or open another DB for each component.
                            authorized()
                            value=journal.resolve_moved_read_location(view._snapshot,mapping,require_original=live)
                            if self._mappings._snapshot()!=snapshot:
                                raise TransferError('photo_mappings_lease_snapshot_changed')
                            authorized()
                            return value
                        location=resolve()
                        moved_record=next(item for _,item in view._snapshot.outcomes if item.original_mapping_sha256==digest)
                        with moved_record._hold_moved_names(mapping.destination,running) as names:
                            def current(*,full=False):
                                if full:
                                    if resolve()!=location:raise TransferError('photo_relocation_original_location_unproven')
                                else:
                                    fresh();book.require_current()
                                    # Prepared book activity already includes the exact SEND session.
                                    if not prepared and self._send_session(request)!=session:
                                        raise TransferError('media_source_sender_binding_changed')
                                names();return True
                            yield mapping,current,location,pin,names
                            current(full=True)
            view.require_current()
            if moved and self._send_session(request)!=session:raise TransferError('media_source_sender_binding_changed')

    @contextmanager
    def _prepared_location(self,book,prepared):
        if prepared.relocation is None:
            yield book.require_current
            return
        original=prepared.original_mapping
        pin,path,signature=prepared.relocation
        request=prepared.worker_selection
        selection={} if request is None else dict(expected=request.snapshot,latest=True)
        with self._located_record(book,original.association,original.protected_record_sha256,selection,
                allow_move=True,request=request,prepared=True) as record:
            mapping,current,location,actual=record[:4]
            if (mapping,actual,location.relative_path)!=(original,pin,path):
                raise TransferError('media_source_original_location_required')
            with self._file(location,current,held_names=record[4]) as (_,__,observed,unchanged):
                if observed!=signature:raise TransferError('media_source_content_changed')
                yield unchanged

    @contextmanager
    def prepared_cache(self,job_id):
        if type(job_id) is not str or job_id not in self._prepared:
            raise TransferError('media_source_prepared_owner_required')
        if not self._gate.acquire(blocking=False):raise TransferError('media_source_busy')
        prepared=self._prepared[job_id];reader=None
        try:
            if prepared.failed.is_set():raise TransferError('media_source_prepared_retired')
            request=prepared.worker_selection
            if request is not None:
                # Backup and retirement run on the worker. Socket callbacks
                # must instead enter through this row's live serialized sender.
                w=request.worker;sender=w._active_sender
                if (sender is None or sender is not self._connection._media_sender or sender._prepared is not prepared
                        or sender._closed.is_set() or threading.current_thread() is not w._thread and (
                            not sender._gate.locked() or getattr(sender._active,'reading',None) is not prepared)):
                    raise TransferError('media_source_sender_original_connection_required')
            prepared.permission()
            with NativeMediaRetention(self._authority.binding.native_directory) as retention, \
                    (request.book_io(retention) if request is not None else nullcontext()):
                with retention.activity(prepared.permission,exclusive=True) as activity:
                    if activity is None:raise TransferError('media_source_media_io_busy')
                    with retention._active_copy_permit(activity) as book:
                        if book is None or book.book_version!=prepared.book_version:
                            raise TransferError('media_source_original_book_required')
                        with self._prepared_location(book,prepared) as check:
                            def current(*,full=False):
                                if prepared.failed.is_set():raise TransferError('media_source_prepared_retired')
                                if full and prepared.relocation is not None:check(full=True)
                                else:check()
                                return True
                            self._cache_scope.permit=(job_id,prepared,current,threading.get_ident())
                            try:
                                from magnolie_media_source_reader import _NativeSourceCacheReader
                                with _NativeSourceCacheReader(self,job_id) as reader:
                                    if prepared.relocation is not None:current(full=True)
                                    yield reader
                                if getattr(reader,'_retirement_handoff',None) is None:current()
                                else:book.require_current()
                            finally:self._cache_scope.permit=None
        except BaseException:
            prepared.failed.set();raise
        finally:
            if reader is not None and getattr(reader,'_retirement_handoff',None) is not None:
                prepared.failed.set();self._prepared.pop(job_id,None)
            self._gate.release()

    def _source_permission(self,action,expected,kind):
        if type(action) is not NativePhotoDestinationAction or type(expected) is not PhotoPreferencesSnapshot or kind not in ('images','video'):
            raise TransferError('media_source_native_selection_required')
        token=self._transport.intent_for(kind,to_phone=True)
        def permission():
            action.validate(self._preferences)
            if self._closed.is_set() or token is None or self._transport.intent_for(kind,to_phone=True) is not token:
                raise TransferError('media_source_current_intent_required')
            peer=self._authority.current_peer();saved=self._preferences.read()
            consent=saved.policy.sending if saved.policy is not None else None
            if (saved!=expected or peer is None or consent is None or consent.pairing_epoch!=peer.pairing_epoch
                    or not (consent.photos if kind=='images' else consent.videos)
                    or kind=='video' and not self._authority.video_available()):
                raise TransferError('media_source_local_consent_required')
            return True
        return permission,token

    def _read(self,action,expected,association,record_sha256,*,kind,freeze,restoration=None,reprepare=None,planning=False,expected_observation=None,expected_catalog=None,native_current=None,mapping_snapshot=None):
        if type(action) is not NativePhotoDestinationAction or type(expected) is not PhotoPreferencesSnapshot or kind not in ('images','video'):
            raise TransferError('media_source_native_selection_required')
        if type(planning) is not bool or planning and (freeze or restoration is not None or reprepare is not None):
            raise TransferError('media_source_planning_selection_invalid')
        if expected_observation is not None and (type(expected_observation) is not NativeMediaSourceObservation
                or not freeze or planning or restoration is not None or reprepare is not None):
            raise TransferError('media_source_original_observation_required')
        if native_current is not None and not callable(native_current):
            raise TransferError('media_source_native_operation_required')
        if mapping_snapshot is not None and (type(mapping_snapshot) is not PhotoMappingsSnapshot or restoration is not None or reprepare is not None):
            raise TransferError('media_source_native_mapping_selection_required')
        action.consume(self._preferences)
        if not self._gate.acquire(blocking=False):raise TransferError('media_source_busy')
        try:
            if reprepare is not None:
                from magnolie_media_source_reprepare import _NativeSourceRepreparation
                if (type(reprepare) is not _NativeSourceRepreparation or reprepare._source is not self
                        or freeze or restoration is not None or self._prepared):
                    raise TransferError('media_source_reprepare_fresh_owner_required')
            permission,token=self._source_permission(action,expected,kind)
            request=None
            if native_current is not None:
                from magnolie_media_source_worker import _MappedSelection
                if type(native_current) is _MappedSelection:
                    request=native_current;w=request.worker
                    if (threading.current_thread() is not w._thread or request.source is not self
                            or request.snapshot is not mapping_snapshot or w._preferences is not expected or w._token is not token
                            or kind!='images' or not (planning or expected_observation is not None)):
                        raise TransferError('media_source_native_mapping_selection_required')
                original_permission=permission;ended=threading.Event()
                def permission():
                    if ended.is_set():raise TransferError('media_source_native_operation_ended')
                    try:current=native_current()
                    except BaseException:
                        ended.set();raise
                    if current is not True:
                        ended.set();raise TransferError('media_source_native_operation_ended')
                    return original_permission()
            permission()
            with NativeMediaRetention(self._authority.binding.native_directory) as retention, \
                    (request.book_io(retention) if request is not None else nullcontext()):
                with retention.activity(permission,exclusive=True) as activity:
                    if activity is None:raise TransferError('media_source_media_io_busy')
                    with retention._active_copy_permit(activity) as book:
                        if book is None:raise TransferError('media_source_saved_book_required')
                        selection={} if mapping_snapshot is None else dict(expected=mapping_snapshot,latest=True)
                        located=kind=='images' and restoration is None
                        if located:
                            records=self._located_record(book,association,record_sha256,selection,allow_move=reprepare is None,request=request)
                        elif restoration is None:
                            records=self._mappings.saved_record_lease(association,record_sha256,**selection)
                        else:records=restoration[0].restored_source_lease(restoration[1],record_sha256)
                        with records as record:
                            mapping,mapping_current=record[:2]
                            location,pin=record[2:4] if located else (mapping,None)
                            moved_pin,independent_pin=(None,pin) if location is mapping else (pin,None)
                            if pin is not None:
                                session=self._send_session(request);allowed=permission
                                def permission():
                                    allowed()
                                    if self._send_session(request)!=session:raise TransferError('media_source_sender_binding_changed')
                                    return True
                            if mapping.association.media_type!=kind:raise TransferError('media_source_media_kind_changed')
                            def current(*,full=False):
                                if pin is not None:return mapping_current(full=full)
                                if not located:book.require_current()
                                mapping_current();return True
                            with self._file(location,current,held_names=record[4] if pin is not None else None) as (fd,size,signature,unchanged):
                                if expected_observation is not None and (
                                        expected_observation._location_pin!=moved_pin or expected_observation._independent_pin!=independent_pin
                                        or expected_observation.size!=size or expected_observation.signature!=signature
                                        or expected_observation.file_key!=mapping.file_key
                                        or expected_observation.original_reference!=mapping.phone_original_reference()):
                                    raise TransferError('media_source_observed_content_changed')
                                if expected_observation is not None:
                                    from magnolie_media_source_jobs import _NativeSourceJobs
                                    catalog=_NativeSourceJobs(self._authority)._catalog.lookup()
                                    if (None if catalog is None else catalog.version)!=expected_catalog:
                                        raise TransferError('media_source_observed_history_changed')
                                from magnolie_media_sync import effective
                                if kind == 'images' and effective(token.body)['photos_only']:
                                    from magnolie_photo_metadata import MAX_METADATA_BYTES,camera_photo_matches
                                    if pin is not None:unchanged(full=True)
                                    prefix=bytearray(os.pread(fd,min(size,MAX_METADATA_BYTES),0))
                                    try:
                                        unchanged(full=pin is not None)
                                        selected=camera_photo_matches(prefix)
                                        unchanged()
                                    finally:prefix[:]=b'\0'*len(prefix)
                                    if not selected:raise TransferError('media_source_photo_metadata_required')
                                if freeze:
                                    from magnolie_media_source_cache import _NativeSourceCacheWriter
                                    if pin is not None:unchanged(full=True)
                                    target=_NativeSourceCacheWriter(self,mapping,size,signature,token,expected,kind,book.book_version,unchanged,
                                        moved_path=location.relative_path if pin is not None else None)
                                else:target=nullcontext(None)
                                with target as cache:
                                    digest=sha256();offset=0;index=0
                                    while offset<size:
                                        unchanged(full=pin is not None);wanted=min(CHUNK_BYTES,size-offset)
                                        chunk=bytearray(os.pread(fd,wanted,offset))
                                        try:
                                            self._boundary('source_chunk_read');unchanged(full=pin is not None)
                                            if len(chunk)!=wanted:raise TransferError('media_source_short_read')
                                            digest.update(chunk)
                                            if cache is not None:cache.chunk(index,chunk)
                                            offset+=len(chunk);index+=1
                                        finally:chunk[:]=b'\0'*len(chunk)
                                    unchanged()
                                    if os.pread(fd,1,size):raise TransferError('media_source_content_changed')
                                    unchanged()
                                    if expected_observation is not None and digest.hexdigest()!=expected_observation.sha256:
                                        raise TransferError('media_source_observed_content_changed')
                                    result=cache.finish(digest.hexdigest()) if cache is not None else NativeMediaSourceObservation(
                                        size,digest.hexdigest(),mapping.file_key,signature,tuple(sorted(mapping.phone_original_reference().items())),moved_pin,independent_pin)
                                    if planning:
                                        from magnolie_media_source_planning import compare_current_source
                                        result=compare_current_source(self,mapping,result,unchanged)
                                    if reprepare is not None:
                                        self._cache_scope.repreparing=(reprepare,result,threading.get_ident())
                                        try:result=reprepare.complete(mapping,result,book.book_version,unchanged)
                                        finally:self._cache_scope.repreparing=None
                            current()
                        book.require_current()
            permission()
            if freeze or reprepare is not None:
                if self._prepared:raise TransferError('media_source_prepared_capacity')
                original=mapping if restoration is None else mapping.original_mapping
                self._prepared[result.manifest.source_id]=_PreparedSource(result,permission,book.book_version,threading.Event(),original,
                    None if restoration is None else mapping,reprepare,
                    None if pin is None else (pin,location.relative_path,signature),
                    None if pin is None else request)
            return result
        finally:self._gate.release()
