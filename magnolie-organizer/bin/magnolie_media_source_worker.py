"""Bounded mapped/explicitly selected PC pass (#488), never arbitrary-PC scan."""
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import os
import threading
import time

from magnolie_file_transfer import TransferError
from magnolie_media_retention import NativeMediaRetention
from magnolie_telefon import canonical


@dataclass(frozen=True,eq=False)
class _MappedSelection:
    """One actual worker row, live through the last cache/retirement handoff."""
    worker: object
    source: object
    record: object
    snapshot: object
    session: tuple

    def __call__(self):
        w=self.worker
        if (type(w) is not NativeMappedMediaWorker or w._selection is not self
                or w._connection._media_source is not self.source or w._kind!='images'
                or w._private_images or w._mixed is not None):
            raise TransferError('media_source_native_operation_ended')
        return w._current()

    @contextmanager
    def book_io(self,retention):
        # Reuse only the open DB owner of this thread's actual I/O lease.
        # Every check still reads and authenticates the current book and file.
        local=self.worker._book_io
        if hasattr(local,'policy'):raise TransferError('media_source_busy')
        local.policy=retention
        try:yield
        finally:del local.policy


def _mapped_worker_error(error):
    return 'media_source_io_error' if isinstance(error,OSError) else str(error)


class NativeMappedMediaWorker:
    PAGE_SIZE=32
    def __init__(self,connection,kind,book_fence=None,*,automatic=False,native_current=None,mixed=None):
        from magnolie_file_desktop_connection import NativeDesktopFileConnection
        if (type(connection) is not NativeDesktopFileConnection or kind not in ('images','video')
                or type(automatic) is not bool
                or native_current is not None and not callable(native_current)
                or book_fence is not None and (type(book_fence) is not tuple or len(book_fence)!=3)):
            raise TransferError('media_source_native_worker_required')
        self._connection=connection;self._kind=kind
        self._stop=threading.Event();self._ended=threading.Event();self._lock=threading.Lock()
        self._thread=threading.Thread(target=self._run,name='magnolie-mapped-media',daemon=True)
        self._state='starting';self._error=None;self._saved=self._known=0
        self._token=None;self._preferences=None;self._book=None;self._deadline=None
        self._book_fence=book_fence
        self._automatic=automatic
        self._private_video=connection._media_support is not None and kind=='video'
        self._private_images=connection._media_support is not None and kind=='images'
        self._mixed=mixed
        self._native_current=native_current
        self._selection=None;self._book_io=threading.local()
        self._collection=None;self._collection_control=None;self._active_sender=None;self._filtered=0

    def start(self):self._thread.start()
    def stop(self):self._stop.set();self._connection._wake_album_worker()
    def join(self,timeout=None):self._thread.join(timeout);return not self._thread.is_alive()
    def progress(self):
        with self._lock:return dict(state=self._state,error=self._error,saved_files=self._saved,known_files=self._known,
            filtered_files=self._filtered,conflicts=[])

    def _current(self):
        c=self._connection;c._ready()
        if (self._stop.is_set() or self._ended.is_set() or c._mapped_worker is not self
                or self._deadline is None or time.monotonic()>=self._deadline
                or self._token is None or c._media_transport.intent_for(self._kind,to_phone=True) is not self._token):
            raise TransferError('media_source_native_operation_ended')
        if c._native_metadata_current() is not True:raise TransferError('media_source_current_metadata_required')
        if self._private_video or self._private_images:
            if self._mixed is not None:self._mixed.require_worker(c._desktop_session)
            intent=c._private_worker_intent(self._kind,automatic=self._automatic,mixed=self._mixed)
            if intent is not self._token:
                raise TransferError('media_source_current_intent_required')
        if self._collection_control is not None:
            controls,session,challenge=self._collection_control
            remote=controls._remote
            if c._controls is not controls or controls._session_epoch!=session or remote is None or remote.challenge!=challenge:
                raise TransferError('media_collection_original_send_binding_required')
        if self._native_current is not None and self._native_current() is not True:raise TransferError('media_source_native_operation_ended')
        if self._automatic:
            from magnolie_media_sync import effective
            if effective(self._token.body)['auto_mode']!='wifi' or c._native_wifi_current() is not True:
                raise TransferError('media_source_native_wifi_required')
        # Open on the calling lane: sender callbacks also run on the socket
        # dispatcher, never share a worker-thread SQLite handle with that lane.
        held=getattr(self._book_io,'policy',None)
        with (NativeMediaRetention(c._authority.binding.native_directory) if held is None else nullcontext(held)) as policy:
            if policy.saved_book_version()!=self._book:raise TransferError('media_source_original_book_required')
        # Actual source/sender operations independently revalidate preferences
        # under their serialized I/O owner. Do not poll that nonwaiting store
        # concurrently with the socket dispatcher and manufacture a busy failure.
        peer=c._authority.current_peer();policy=self._preferences.policy
        consent=policy.sending if policy is not None else None
        if (peer is None or consent is None or consent.pairing_epoch!=peer.pairing_epoch
                or not (consent.photos if self._kind=='images' else consent.videos)):
            raise TransferError('media_source_local_consent_required')
        return True

    def _idle_sender_current(self,sender):
        # Only the idle worker polls here, never a held source/cache callback.
        # Controls consult local mapping availability. Serialize that lookup
        # with actual socket handlers, but do not block or manufacture a busy
        # consent failure while such a handler still owns real I/O.
        c=self._connection
        if not c._gate.acquire(blocking=False):return
        try:
            self._current()
            if sender._closed.is_set() or c._media_sender is not sender:
                raise TransferError('media_source_sender_retired')
            if c._preferences.read()!=self._preferences:
                raise TransferError('media_source_local_consent_required')
            binding=sender._binding
            if binding is None or c._controls.binding(binding.destination_token,sender_is_local=True)!=binding:
                raise TransferError('media_source_sender_binding_changed')
            self._current()
        finally:c._gate.release()

    def _archive(self,sender,record):
        from magnolie_media_backups import NativeMediaBackups,NativeMediaBackupLocations
        from magnolie_media_source_backup import backup_prepared_source,backup_prepared_batch
        from magnolie_media_source_retirement import _NativeSourceRetirement,_NativeBatchSourceRetirement
        from magnolie_media_source_roots import NativeMediaCollectionRootRecord
        c=self._connection;destination=record.directory if type(record) is NativeMediaCollectionRootRecord else record.destination
        scope=sha256(canonical(dict(subject=c._preferences._subject,media_type=self._kind))).hexdigest()
        with NativeMediaBackupLocations(c._authority.binding.native_directory,scope,self._current) as locations:
            selected=locations.read()
            if not selected.parents:selected=locations.choose(locations.issue_action(),selected,destination,None)
            storage=selected.current(destination)
            def current():
                self._current()
                if locations.read()!=selected:raise TransferError('media_backup_locations_changed')
                return True
            with NativeMediaBackups(destination,c._authority.protection,current,
                    create=not os.path.lexists(Path(storage.path)/'Backup'),storage_parent=storage) as backups:
                # The readback projection can appear before its socket handler
                # exits. Own the actual connection lane before touching cache
                # I/O; never treat that projection as source-END/drain.
                with c._operation(incoming=True):
                    if sender._batch is None:
                        version=backup_prepared_source(backups,sender._source,sender._job)
                        retirement=_NativeSourceRetirement(sender,backups,version)
                    else:
                        versions=backup_prepared_batch(backups,sender._batch)
                        retirement=_NativeBatchSourceRetirement(sender,backups,versions)
                while True:
                    self._current()
                    try:retirement.run();break
                    except TransferError as error:
                        if str(error)!='file_desktop_connection_busy':raise
                        with c._update_condition:c._update_condition.wait(.25)

    def _send_file(self,cache,record):
        self._send_prepared(self._connection.open_prepared_media_sender(cache.manifest.source_id),record,1)

    def _send_prepared(self,sender,record,count):
        c=self._connection
        self._active_sender=sender
        sender.send_media_offer()
        while True:
            self._current();self._idle_sender_current(sender)
            observed=sender._record
            # Projection alone is never END; _archive joins actual independent
            # backup, exact protected exchange and native/socket drain.
            if observed is not None and observed.body['phase']=='peer_readback':break
            with c._update_condition:c._update_condition.wait(.25)
        self._archive(sender,record);self._active_sender=None
        with self._lock:self._saved+=count

    def _resume_initial_plan(self,error,selected,members,snapshot,binding,choice):
        c=self._connection
        source=c._media_pc_source
        session=c._desktop_session
        if (not self._automatic or not self._private_images or self._kind!='images' or self._mixed is not None
                or self._book_fence is None or self._native_current is None or self._collection_control is None
                or choice is None or session is None or source is None or snapshot is None):
            return False
        original=source._original_batch
        if (original is None or original._id!=error.job or original._selected is not selected
                or original._members is not members or original._mapping_snapshot!=snapshot
                or original._book_version!=self._book or original._token is not self._token
                or not source._closed.is_set() or source._gate.locked() or source._prepared
                or not original._closed.is_set() or original._active_thread is not None
                or original._active_book is not None or original._active_reader is not None
                or original._root is not None or original._catalog is not None or original._cache is not None):
            return False

        def eligible():
            return (not self._stop.is_set() and not self._ended.is_set() and c._mapped_worker is self
                and c._media_pc_source is source and source._original_batch is original
                and not self._saved and self._active_sender is None and c._media_sender is None
                and c._desktop_session is session and session._wifi_output_started is choice
                and c._wifi_output_choice is choice and choice.book_version==self._book
                and self._deadline==self._book_fence[2] and time.monotonic()<self._deadline)

        if not eligible():return False
        # prepare_worker_pc_image_batch has unwound, including the connection gate.
        # Discard earlier notifications. A later update only prompts revalidation.
        with c._update_condition:
            generation=c._update_generation
            remaining=self._deadline-time.monotonic()
            if remaining<=0 or self._stop.is_set():return False
            if not c._update_condition.wait(min(.25,remaining)) or c._update_generation==generation:
                return False
        if not eligible():return False
        # Local restriction for the second _operation only. The first factory's
        # callback still compares its exact source, controls and grant binding.
        def require_original(current_binding):
            if not eligible() or current_binding!=binding:
                raise TransferError('media_collection_original_send_binding_required')
            self._collection._catalog_current()
            if c._mappings.read()!=snapshot:raise TransferError('photo_mappings_candidate_snapshot_changed')
            if original._native_current() is not True or not eligible():
                raise TransferError('media_collection_original_send_binding_required')
            return session,choice,snapshot
        return require_original

    def _collection_batches(self,mapped_keys,snapshot,original_binding):
        from magnolie_media_source_jobs import _BatchPlanBeginBusy
        c=self._connection
        first=True
        for selected,members,filtered in self._collection.image_batches(mapped_keys):
            with self._lock:self._filtered+=filtered
            if not members:continue
            initial=first
            first=False
            choice=c._wifi_output_choice if initial and self._automatic else None
            try:
                try:
                    batch=c.prepare_worker_pc_image_batch(self,self._preferences,selected,members)
                except _BatchPlanBeginBusy as error:
                    if not initial:raise
                    resume=self._resume_initial_plan(error,selected,members,snapshot,original_binding,choice)
                    if not resume:raise
                    batch=c.prepare_worker_pc_image_batch(self,self._preferences,selected,members,_resume=resume)
            except TransferError as error:
                if str(error)!='media_collection_latest_payload_already_sent':raise
                with self._lock:self._known+=len(members)
                continue
            try:self._send_prepared(c.open_prepared_pc_batch_sender(batch),selected,len(members))
            finally:batch.close()
        self._collection.finish()

    def _collection_files(self):
        c=self._connection
        for selected,member in self._collection.members():
            if self._collection.already_checked_mapping(selected,member):continue
            try:
                try:cache=c.prepare_worker_collection_media_source(self,self._preferences,selected,member)
                except TransferError as error:
                    if str(error)!='media_collection_existing_source_held':raise
                    cache=c.prepare_worker_collection_media_source(self,self._preferences,selected,member,completed_successor=True)
            except TransferError as error:
                if str(error)=='media_collection_latest_payload_already_sent':
                    with self._lock:self._known+=1
                    continue
                if str(error) in ('media_source_photo_metadata_required','media_collection_known_other_type'):
                    with self._lock:self._filtered+=1
                    continue
                raise
            self._send_file(cache,selected)
        self._collection.finish()

    def _run(self):
        c=self._connection
        try:
            self._preferences=c._preferences.read()
            self._token=c._media_transport.intent_for(self._kind,to_phone=True)
            if self._token is None:raise TransferError('media_source_current_intent_required')
            from magnolie_media_sync import effective
            mode=effective(self._token.body)['collection_mode']
            if mode not in ('phone_inventory','entire_collection'):
                raise TransferError('media_source_current_intent_required')
            if mode=='entire_collection' and self._automatic and not (self._private_video or self._private_images):
                # A manual composition proof is not native acceptance of an
                # unattended whole-collection export. Keep that gate explicit.
                raise TransferError('media_source_entire_collection_automatic_acceptance_required')
            with NativeMediaRetention(c._authority.binding.native_directory) as policy:
                self._book=policy.saved_book_version();self._deadline=time.monotonic()+policy.MAX_ACTIVE_COPY_SECONDS
            if self._book_fence is not None:
                version,started,deadline=self._book_fence
                if (version!=self._book or type(started) not in (int,float) or type(deadline) not in (int,float)
                        or not started<=time.monotonic()<deadline<=self._deadline):
                    raise TransferError('media_source_original_book_required')
                self._deadline=deadline
            self._current()
            # Outside the mapping lease: resolving controls consults the local
            # mapping availability and must not recursively acquire that lease.
            controls=c._controls
            with controls._gate:
                original_binding=controls.binding('0'*64,sender_is_local=True)
                if original_binding is None or c._controls is not controls or controls._remote is None:
                    raise TransferError('media_source_current_send_control_required')
                session=(controls,controls._session_epoch,controls._remote.challenge,original_binding)
            if mode=='entire_collection':
                self._collection_control=session[:3]
                from magnolie_media_source_collection_pass import NativeCollectionPass
                self._collection=NativeCollectionPass(self)
            with self._lock:self._state='syncing'
            snapshot=None;cursor=None;mapped_keys=set()
            while True:
                self._current()
                snapshot,records,cursor=c._mappings.candidate_page(self._kind,after=cursor,expected=snapshot,limit=self.PAGE_SIZE)
                if (self._private_video or self._mixed is not None) and records:
                    raise TransferError('media_source_private_mapped_return_unavailable')
                if self._private_images:
                    mapped_keys.update(record.file_key for record in records)
                    if cursor is None:break
                    continue
                for record in records:
                    self._current()
                    if self._collection is not None and record.file_key in self._collection._mapped:
                        raise TransferError('media_collection_ambiguous_mapped_identity')
                    if self._kind=='images':
                        self._selection=_MappedSelection(self,c._media_source,record,snapshot,session)
                    try:
                        try:
                            selected=c.prepare_changed_media_source(c.issue_receive_action(),self._preferences,record.association,
                                record.protected_record_sha256,kind=self._kind,native_current=self._selection or self._current,
                                mapping_snapshot=snapshot)
                        except TransferError as error:
                            if self._collection is None or str(error)!='media_source_photo_metadata_required':raise
                            with self._lock:self._filtered+=1
                            continue
                        if selected.cache is not None:self._send_file(selected.cache,record)
                        if self._collection is not None:self._collection.note_checked_mapping(selected.plan.observation)
                        if selected.cache is None:
                            with self._lock:self._known+=1
                    finally:self._selection=None
                if cursor is None:break
            if self._private_images:self._collection_batches(mapped_keys,snapshot,original_binding)
            elif self._collection is not None:self._collection_files()
            self._current()
            if c._mappings.read()!=snapshot:raise TransferError('photo_mappings_candidate_snapshot_changed')
            if c._preferences.read()!=self._preferences:raise TransferError('media_source_local_consent_required')
            with self._lock:self._state='complete'
        except Exception as error:
            with self._lock:self._state='stopped' if self._stop.is_set() else 'held';self._error=_mapped_worker_error(error)
        finally:
            # Cancellation narrows authority immediately, but never closes a
            # descriptor beneath actual source/socket I/O. Drain the native
            # connection lane before releasing this worker's ownership.
            self._ended.set()
            sender=self._active_sender
            if sender is not None:sender.close()
            try:
                if self._collection is not None:self._collection.close()
            except Exception as error:
                with self._lock:self._state='held';self._error=_mapped_worker_error(error)
            try:
                from magnolie_file_control import MAX_TTL_MS
                if not c._gate.acquire(timeout=MAX_TTL_MS/1000):raise TransferError('file_desktop_connection_busy')
                try:
                    if sender is not None and c._media_sender is sender:c._media_sender=None
                    if c._mapped_worker is self:c._mapped_worker=None
                finally:c._gate.release()
            except Exception as error:
                with self._lock:self._state='held';self._error=_mapped_worker_error(error)
            c._wake_album_worker()
            if c._closed.is_set():c._close_resources()
