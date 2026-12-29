"""Native desktop file controls and explicitly enabled photo workflows.

The receive data/UI/recovery union is not ready: every outgoing data grant stays
OFF by default, including when a protected enabled preference exists. Construction
does not send packets, create preferences or start a worker. Accepted controllers
may drive automatic runs only from protected explicit desktop mode consent.
"""
from __future__ import annotations
from contextlib import closing, contextmanager, ExitStack
from dataclasses import dataclass, field, replace
from pathlib import Path
import os
import re
import sqlite3
import threading
import time
import uuid
from cryptography.exceptions import InvalidTag

from magnolie_file_control import KIND, MAX_TTL_MS, FileControlPacket, NativeFileControlSession, _hex
from magnolie_file_native_authority import NativeDesktopFileAuthority
from magnolie_file_sources import _body
import magnolie_file_sources as source_messages
from magnolie_file_media import parse_media_page, correlate_media_pages
from magnolie_file_media_history import NativeMediaHistory
from magnolie_file_transfer import TransferError
from magnolie_photo_schedule import PhotoSyncSchedule, NativePhotoSyncScope
from magnolie_file_acceptance import NativeAcceptedTransfer
from magnolie_file_offer import KIND as OFFER, validate_offer
from magnolie_file_chunk_message import RESULT as CHUNK
from magnolie_file_chunk_message import REQUEST as CHUNK_REQUEST
from magnolie_file_accept_message import KIND as ACCEPT
from magnolie_file_saved_message import KIND as SAVED
from magnolie_file_published_readback import KIND as PUBLISHED_READBACK
from magnolie_media_mixed_preflight import MixedPcPassAdmission, PendingMixedPreflight, RESULT as MIXED_PREFLIGHT_RESULT
from magnolie_file_chunk_message import parse_chunk
from magnolie_file_receive import NativeFileReceiveOperation, NativeReceiveStartError
from magnolie_transfer_job_catalog import ProtectedTransferJobCatalog
from magnolie_transfer_job_index import ProtectedTransferJobIndex
from magnolie_photo_preferences import ProtectedPhotoPreferences
from magnolie_photo_mappings import ProtectedPhotoMappings, PhotoMappingAssociation
from magnolie_photo_destination import NativePhotoDestinationController, NativePhotoDestinationAction, grouped_media_path
from magnolie_telefon import now_ms, canonical, strict_json, SecureChannel


def is_reserved_file_message(message):
    return isinstance(message, dict) and isinstance(message.get('kind'), str) and message['kind'].startswith('file_transfer.')


@dataclass(frozen=True, eq=False)
class _NativeWifiOutputChoice:
    kind: str
    settings: dict
    sending_version: str
    roots_version: str
    book_version: str


@dataclass(frozen=True)
class _NativeMixedPreflightScope:
    intent: object
    preferences: object
    roots: object
    book: str
    deadline: float
    current: object
    boundary_current: object


class NativeDesktopFileConnection:
    # Compiled native receivers, not consent or a file/OS grant. Optional package
    # composition still excludes them where unsupported. Explicit protected
    # choices/current ACKs remain mandatory; candidate native acceptance precedes
    # delivery and is not replaced by these implementation-availability flags.
    _data_handlers_ready = True
    _video_data_handlers_ready = True

    def __init__(self, authority, channel, *, released=lambda owner:None, activity_changed=None, status_changed=None,
                 native_wifi_current=lambda:False,native_metadata_current=lambda:False,media_support=None,
                 private_pc_video_runtime=False,pc_batch_peer_ready=None,private_pc_mixed_runtime=False):
        if (not callable(native_wifi_current) or not callable(native_metadata_current)
                or pc_batch_peer_ready is not None and not callable(pc_batch_peer_ready)):
            raise TransferError('media_source_native_wifi_required')
        self._native_wifi_current=native_wifi_current
        self._native_metadata_current=native_metadata_current
        self._private_pc_image_runtime=media_support is not None and pc_batch_peer_ready is not None
        self._pc_batch_peer_ready=pc_batch_peer_ready if self._private_pc_image_runtime else lambda:False
        if (type(authority) is not NativeDesktopFileAuthority or channel is not authority.native_channel
                or not callable(getattr(channel, 'send', None)) or not callable(released)):
            raise TransferError('file_desktop_native_owner_required')
        if activity_changed is not None and not callable(activity_changed):
            raise TransferError('file_desktop_native_activity_callback_required')
        self._activity_changed = activity_changed
        if status_changed is not None and not callable(status_changed):
            raise TransferError('file_desktop_native_activity_callback_required')
        self._status_changed = status_changed
        self._desktop_session = None
        self._desktop_session_gate = threading.Condition()
        self._desktop_session_building = False
        self._authority = authority
        self._channel = channel
        self._closed = threading.Event()
        self._released = released
        self._release_reported = False
        self._cleanup_error = None
        self._gate = threading.Lock()
        self._controls = None
        self._catalog = self._run = self._offer = self._mutation_action = None
        self._offer_binding = self._offer_policy_version = None
        self._source_pending = self._source_status = self._source_catalog = self._source_run = self._source_result = None
        self._source_native_constraint = None
        self._source_albums = {}
        self._source_album_kind = None
        self._source_control_required = None
        self._retired_receive_preparation = None
        self._source_offer = None
        self._source_media_pages = ()
        self._source_media_entries = None
        self._resume_lookup_selection = self._resume_history = None
        self._resume_source_id = None
        self._resume_ended_manifest = None
        self._receive_stop_gate = threading.Lock()
        self._receive_stop = None
        self._stopped_receive_run = None
        self._checkpoint_binding_owner = None
        self._resume_end_confirmation = self._resume_abandonment = None
        self._selected_preview = self._selected_source_id = None
        self._ended_batch = self._ended_batch_policy = None
        self._album_media_scope = None
        self._update_condition = threading.Condition()
        self._update_generation = 0
        self._album_worker = None
        self._mapped_worker = None
        self._catalog_expectation_uncertain = False
        self._preferences = ProtectedPhotoPreferences(authority)
        self._mappings = ProtectedPhotoMappings(authority)
        self._media_trash = None
        self._media_transport = self._media_source = self._media_sender = None
        self._media_support = media_support
        self._private_pc_video_runtime = private_pc_video_runtime is True and media_support is not None
        self._private_pc_mixed_runtime = (private_pc_mixed_runtime is True
            and self._private_pc_video_runtime and self._private_pc_image_runtime)
        self._mixed_preflight = None
        self._mixed_preflight_scope = None
        self._saved_pc_readback = None
        self._mixed_pass = None
        self._private_outgoing_bound = None
        self._wifi_output_choice = None
        self._media_pc_source = None
        self._media_sending_state = None
        self._media_sending_choice = None
        self._media_collection_choice = None
        self._media_collection_gate = threading.Lock()
        self._native_destination_choice = None
        self._media_collection_roots_state = None
        self._destination = NativePhotoDestinationController(authority)
        try:
            # Stable composition for this authenticated connection, never a bit
            # toggled by transient worker activity. Discovery23 stays closed.
            peers=strict_json(authority.protection.read_native_peers_blob())['items']
            peer=peers[0] if len(peers)==1 else {}
            status=peer.get('capabilities',{}).get('items',{}).get('device_status',{})
            if media_support is not None:
                # No PC sender or collection scope before the separate batch
                # handshake is joined. Explicit incoming work can use the
                # normal receiver under the exact current WLAN agreement.
                from magnolie_media_transport import NativeMediaSettingsTransport
                self._media_transport=NativeMediaSettingsTransport(authority,
                    lambda:not self._closed.is_set() and self._data_handlers_ready,support=media_support)
                if self._private_pc_video_runtime or self._private_pc_image_runtime:
                    from magnolie_media_source_pc import NativeCollectionMediaSource
                    self._media_pc_source=NativeCollectionMediaSource(self._preferences,self._mappings,self._media_transport)
            elif type(channel) is SecureChannel and status.get('available') is True and 23 in status.get('versions',[]):
                from magnolie_media_transport import NativeMediaSettingsTransport
                from magnolie_media_source import NativeMappedMediaSource
                from magnolie_media_source_pc import NativeCollectionMediaSource
                self._media_transport=NativeMediaSettingsTransport(authority,
                    lambda:not self._closed.is_set() and self._media_source is not None and self._data_handlers_ready)
                self._media_source=NativeMappedMediaSource(self._preferences,self._mappings,self._media_transport)
                self._media_source._connection=self
                self._media_pc_source=NativeCollectionMediaSource(self._preferences,self._mappings,self._media_transport)
            self._controls = NativeFileControlSession(authority.identity, self._peer, self._local)
        except BaseException:
            self.close()
            raise

    def _ready(self):
        if self._closed.is_set():
            raise TransferError('file_desktop_connection_closed')

    def _peer(self):
        self._ready()
        peer = self._authority.current_peer()
        self._ready()
        return peer.control_peer(self, ready=True, handlers_ready=True) if peer is not None else None

    def _local(self):
        self._ready()
        # Do not claim receiver readiness from preferences or control codecs.
        grant,snapshot=self._preferences.native_local_state(self._data_handlers_ready,source_handlers_ready=self._media_source is not None,
            video_handlers_ready=self._media_support is not None and self._video_data_handlers_ready and self._authority.video_available(),
            video_send_only=self._private_pc_video_runtime,image_send_only=self._private_pc_image_runtime)
        consent=snapshot.policy.sending if snapshot.associated and snapshot.policy is not None else None
        if consent is not None and consent.pairing_epoch!=snapshot.policy.pairing_epoch:consent=None
        self._media_sending_state=dict(version=snapshot.version,photos=bool(consent is not None and consent.photos),
            videos=bool(consent is not None and consent.videos))
        self._media_receiving_state=dict(version=snapshot.version,photos=bool(grant.grants.receive_files and snapshot.policy.enabled),
            videos=bool(grant.grants.receive_files and snapshot.include_videos),
             manual_receive=NativePhotoDesktopSession._manual_receive_kinds(snapshot),
             automatic_setup=NativePhotoDesktopSession._automatic_setup_kinds(snapshot),
             automatic_pending=snapshot.policy is not None and snapshot.policy.pending_automatic_receive is not None)
        if grant.grants.send_files or grant.grants.receive_files:
            witness=snapshot.policy.mapping_store
            if witness is not None:
                try:self._mappings.validate_availability(witness)
                except (TransferError,OSError,InvalidTag):return replace(grant,policy_ready=False)
            if snapshot.policy.job_catalog is not None:
                try:self._verify_catalog_witness(snapshot.policy.job_catalog)
                except (TransferError,OSError,InvalidTag):return replace(grant,policy_ready=False)
        self._ready()
        if self._authority.current_peer() is None:raise TransferError('file_desktop_native_authority_changed')
        return grant

    def _verify_catalog_witness(self,witness):
        if self._catalog_expectation_uncertain:raise TransferError('file_desktop_catalog_repair_pending')
        try:
            if self._catalog is not None:return self._catalog.verify_witness(witness)
            protection=self._authority.protection
            with ProtectedTransferJobCatalog(Path(self._authority.binding.native_directory),self._authority.identity,
                    protection.seal,protection.unseal,owner_only=True) as observer:
                return observer.verify_witness(witness)
        except Exception as error:
            if not isinstance(error,TransferError) or str(error)!='file_job_catalog_busy':self._catalog_expectation_uncertain=True
            raise

    @contextmanager
    def _operation(self, *, incoming=False):
        # The authenticated socket dispatcher is an I/O lane, not the UI. It
        # waits boundedly behind an actual outbound write so an immediate reply
        # is not discarded just because send() has not returned to its caller.
        acquired = self._gate.acquire(timeout=MAX_TTL_MS/1000) if incoming else self._gate.acquire(blocking=False)
        if not acquired:
            raise TransferError('file_desktop_connection_busy')
        try:
            self._ready()
            yield
        finally:
            self._gate.release()
            if self._closed.is_set():
                self._close_resources()
            else:
                run = self._run
                if run is not None and run.stop_requested.is_set():
                    self._finish_receive_stop()
            if incoming:
                self._wake_album_worker()

    def _wake_album_worker(self):
        with self._update_condition:
            self._update_generation += 1
            self._update_condition.notify_all()

    def start_album_worker(self, action, album_id, desktop_choice, *, activity_changed=None, media_type='images',book_fence=None,native_current=None):
        """Explicit native worker start; construction/import/pairing starts nothing."""
        self._take_action(action)
        with self._operation():
            snapshot = self._receiving_policy(media_type=media_type); action.validate(self)
            source_messages._media_type(media_type)
            if (snapshot.direction != 'phone_to_desktop'
                    or snapshot.policy.phone_to_pc_delete or snapshot.policy.pc_to_phone_delete):
                raise TransferError('file_desktop_album_options_unavailable')
            if media_type == 'video':
                if not self._video_data_handlers_ready:
                    raise TransferError('file_desktop_video_data_join_unavailable')
                self._require_video_metadata_scope()
            if self._album_worker is not None or self._mapped_worker is not None or self._source_pending is not None or self._source_run is not None or self._run is not None:
                raise TransferError('file_desktop_album_worker_busy')
            if self._ended_batch is not None and self._ended_batch.batch_end is not True:
                raise TransferError('file_desktop_album_worker_busy')
            if (type(album_id) is not str or type(desktop_choice) is not bool or album_id not in self._source_albums
                    or self._source_catalog is None or self._source_catalog.media_type != media_type):
                raise TransferError('file_desktop_source_album_not_current')
            if activity_changed is not None and not callable(activity_changed):
                raise TransferError('file_desktop_native_activity_callback_required')
            worker = NativePhotoAlbumWorker(self, album_id, desktop_choice, activity_changed, media_type=media_type,
                book_fence=book_fence,native_current=native_current)
            self._album_worker = worker
        try:
            worker._thread.start() # Never race a first command against our held operation lock.
        except BaseException:
            with self._gate:
                if self._album_worker is worker: self._album_worker = None
            raise
        return worker

    def request_normal_receive_stop(self, action, *, finish=True):
        """Ordinary receiver stop with the same drain/checkpoint/actual-close
        requirements as resume. UI callers request only; the I/O worker finishes.
        """
        if type(finish) is not bool:
            raise TransferError('file_desktop_native_stop_choice_required')
        self._take_action(action)
        with self._receive_stop_gate:
            self._ready()
            run = self._run
            if (run is None or run.job is None or self._source_run is None or self._resume_source_id is not None):
                raise TransferError('file_desktop_normal_receiver_required')
            if not run.stop_requested.is_set():
                self._receive_stop = NativeReceiveStop(run.job.owner, self._source_run.run_id, 'pending')
                run.stop_requested.set()
        if finish: self._finish_receive_stop()
        self._wake_album_worker()
        return self.receive_stop_state()

    def receive_stop_state(self):
        """Nonblocking-I/O historical status, never a saved/repair/quota grant."""
        with self._receive_stop_gate:
            return self._receive_stop

    def request_receive_stop(self, action, *, finish=True):
        if type(finish) is not bool:raise TransferError('file_desktop_native_stop_choice_required')
        self._take_action(action)
        with self._receive_stop_gate:
            self._ready()
            run = self._run
            if (run is None or run.job is None or self._resume_source_id is None or self._source_run is None
                    or self._source_run.run_id != self._resume_source_id or self._resume_lookup_selection is None
                    or self._resume_lookup_selection.job.owner != run.job.owner):
                raise TransferError('file_desktop_resumed_receiver_required')
            if not run.stop_requested.is_set():
                self._receive_stop = NativeReceiveStop(run.job.owner, self._resume_source_id, 'pending')
                run.stop_requested.set()  # Never waits behind actual stage/socket I/O.
        if finish:self._finish_receive_stop()
        self._wake_album_worker()
        return self.receive_stop_state()

    def _finish_receive_stop(self):
        if not self._gate.acquire(blocking=False):
            return False
        try:
            with self._receive_stop_gate:
                run = self._run
                state = self._receive_stop
                if (self._closed.is_set() or run is None or state is None or not run.stop_requested.is_set()
                        or state.owner != run.job.owner or state.state != 'pending'):
                    return False
                if run.request is not None and run.request_output_started and not run.stop_barrier_confirmed:
                    return False  # Drain this known request or its ordered source-cancel barrier first.
            progress = None; failure = None; closed = False
            receiver = run.receiver
            if receiver is None:
                failure = TransferError('file_desktop_receive_repair_pending')
            else:
                already_closed = receiver._closed
                self._checkpoint_binding_owner=(run,threading.get_ident())
                try:
                    try:
                        self._receive_binding()
                        progress = receiver.checkpoint()  # Includes protected commit/readback.
                        if progress.checkpoint_verified_bytes != progress.verified_bytes:
                            raise TransferError('file_desktop_stop_checkpoint_not_proven')
                    except Exception as error:
                        failure = error
                    try:
                        receiver.close()  # Actual descriptors close after native I/O, index last.
                        closed = not already_closed  # A prior close no-op is not new cleanup proof.
                    except Exception as error:
                        self._cleanup_error = type(error).__name__
                        if failure is None: failure = error
                    try:
                        self._receive_binding()
                    except Exception as error:
                        if failure is None: failure = error
                finally:
                    self._checkpoint_binding_owner=None
                if not closed and failure is None:
                    failure = TransferError('file_desktop_stop_cleanup_not_proven')
            with self._receive_stop_gate:
                self._receive_stop = NativeReceiveStop(state.owner, state.source_run_id, 'stopped' if failure is None else 'failed',
                    io_ended=True, checkpoint_committed=progress is not None and progress.checkpoint_verified_bytes == progress.verified_bytes,
                    resources_closed=closed, verified_bytes=progress.verified_bytes if progress else None,
                    checkpoint_verified_bytes=progress.checkpoint_verified_bytes if progress else None,
                    checkpoint_cleanup_pending=progress.checkpoint_cleanup_pending if progress else None)
                if failure is None:
                    self._stopped_receive_run = run
                    self._run = None
                    self._offer = self._offer_binding = self._offer_policy_version = self._source_offer = None
            return failure is None
        finally:
            self._gate.release()

    def _send_controls(self, clock):
        if not self._controls.needs_packet:
            return False
        packet = self._controls.packet()
        at = clock()
        message = dict(type='message', v=1, message_id=str(uuid.uuid4()), kind=KIND,
                       created_ms=at, expires_ms=at+MAX_TTL_MS, body=packet.wire())
        _body(message, KIND, clock())
        self._ready()
        if self._peer() is None:
            raise TransferError('file_desktop_native_authority_changed')
        _body(message, KIND, clock())
        self._channel.send(message)  # Actual secure output, not queue acceptance.
        self._ready()
        _body(message, KIND, clock())
        self._controls.mark_sent(packet)
        return True

    def send_controls(self, *, clock=now_ms):
        with self._operation():
            return self._send_controls(clock)

    def receive(self, message, *, clock=now_ms):
        if message.get('kind') == PUBLISHED_READBACK and self._saved_pc_readback is not None:
            with self._operation(incoming=True):
                owner = self._saved_pc_readback
                if owner is None:
                    raise TransferError('media_saved_readback_current_owner_required')
                owner(message, clock())
                return
        if message.get('kind') in (ACCEPT,CHUNK_REQUEST,SAVED,PUBLISHED_READBACK):
            sender=self._media_sender
            if sender is None:raise TransferError('media_source_sender_actual_preparation_required')
            return sender.observe(self._channel,message)
        with self._operation(incoming=True):
            if message.get('kind')==MIXED_PREFLIGHT_RESULT:
                pending=self._mixed_preflight
                if pending is None:
                    raise TransferError('media_mixed_preflight_current_owner_required')
                pending.observe(message)
                return
            if self._media_transport is not None and message.get('kind')=='file_transfer.shared_settings':
                result=self._media_transport.observe(self._channel,message)
                self._shared_schedule_changed()
                return result
            if self._data_handlers_ready and message.get('kind') in (source_messages.RESULT, source_messages.CATALOG,
                    source_messages.PERMISSION_RESULT, source_messages.RUN_RESULT, source_messages.MEDIA, source_messages.RESUME, source_messages.ABANDONED):
                self._receive_source_result(message, clock)
                return
            if self._data_handlers_ready and message.get('kind') == OFFER:
                self._observe_offer(message, clock)
                return
            if self._data_handlers_ready and message.get('kind') == CHUNK:
                self._receive_chunk(message, clock)
                return
            # Unsupported/reserved data never falls through to personal staging.
            body = _body(message, KIND, clock())
            packet = FileControlPacket.parse(body)
            self._controls.observe_remote(packet, self._peer())
            self._send_controls(clock)
            self._shared_schedule_changed()

    def _private_mixed_collection_intent(self):
        if (not self._private_pc_mixed_runtime or not self._private_pc_video_runtime
                or not self._video_data_handlers_ready or not self._data_handlers_ready
                or not self._native_wifi_current() or not self._pc_batch_peer_ready()
                or not self._authority.video_available()):
            return None
        transport=self._media_transport
        token=transport.intent_for('images',to_phone=True)
        if token is None or transport.intent_for('video',to_phone=True) is not token:return None
        from magnolie_media_sync import effective
        values=effective(token.body)
        return token if (values['collection_mode'],values['direction'],values['auto_mode'])==('entire_collection','pc_to_phone','manual') else None

    def begin_mixed_pc_preflight(self,native_current):
        """Bind both prepared roots and SEND choices before a single metadata challenge."""
        from magnolie_media_retention import NativeMediaRetention
        with self._operation():
            token=self._private_mixed_collection_intent()
            controls=self._controls
            if (token is None or self._mixed_preflight is not None or self._mixed_pass is not None
                    or self._mapped_worker is not None or self._media_sender is not None or self._album_worker is not None
                    or self._run is not None or self._source_pending is not None or self._source_run is not None
                    or self._collection_preparation_active()
                    or not callable(native_current) or native_current() is not True):
                raise TransferError('media_mixed_preflight_current_owner_required')
            def positive_control():
                if self._controls is not controls:return None
                with controls._gate:
                    binding=controls.binding('0'*64,sender_is_local=True)
                    if binding is None or controls._remote is None:return None
                    return binding,controls._session_epoch,controls._remote
            original_control=positive_control()
            if original_control is None:
                raise TransferError('media_mixed_preflight_current_owner_required')
            saved=self._preferences.read()
            consent=saved.policy and saved.policy.sending
            if not saved.associated or consent is None or not consent.photos or not consent.videos:
                raise TransferError('media_mixed_preflight_both_send_choices_required')
            def roots_now():
                with closing(self._preferences.open_collection_roots()) as catalog:return catalog.read()
            try:roots=roots_now()
            except TransferError as error:
                if str(error)!='media_collection_roots_original_witness_required':raise
                raise TransferError('media_mixed_preflight_both_roots_required') from error
            if {root.media_type for root in roots.roots}!={'images','videos'}:
                raise TransferError('media_mixed_preflight_both_roots_required')
            with closing(self._preferences.open_collection_roots()) as catalog:
                if catalog.read()!=roots:raise TransferError('media_mixed_preflight_both_roots_required')
                for selected in roots.roots:
                    with closing(catalog.open_root(selected,native_current)):pass
            def book_now():
                with NativeMediaRetention(self._authority.binding.native_directory) as retention:
                    return retention.saved_book_version()
            book=book_now()
            def current():
                projected=self._media_collection_roots_state
                sending=self._media_sending_state
                return (not self._closed.is_set() and native_current() is True
                    and self._private_mixed_collection_intent() is token and self._controls is controls
                    and controls._session_epoch==original_control[1] and controls._remote==original_control[2]
                    and (projected is None or projected['version']==roots.version)
                    and (sending is None or sending['version']==saved.version)
                    and self._media_collection_choice is None and self._native_destination_choice is None
                    and self._media_sending_choice is None)
            def boundary_current():
                return (current() and self._authority.video_available() and positive_control()==original_control
                    and self._preferences.read()==saved and roots_now()==roots and book_now()==book)
            scope=_NativeMixedPreflightScope(token,saved,roots,book,
                time.monotonic()+NativeMediaRetention.MAX_ACTIVE_COPY_SECONDS,current,boundary_current)
            pending=PendingMixedPreflight(token.body,original_control[0],wall=now_ms,
                monotonic_ms=lambda:time.monotonic_ns()//1_000_000,current=boundary_current)
            self._mixed_preflight=pending
            self._mixed_preflight_scope=scope
            try:
                request=pending.request()
                deadline=time.monotonic()+min(2,(request['expires_ms']-now_ms())/1000)
                def writer_current():
                    if (self._closed.is_set() or self._media_transport._intent is not token
                            or time.monotonic()>=deadline or now_ms()>=request['expires_ms']):
                        raise TransferError('media_mixed_preflight_current_owner_required')
                self._channel.send_ephemeral(request,writer_current)
                pending.mark_written()
            except BaseException:
                self._mixed_preflight=self._mixed_preflight_scope=None
                pending.close()
                raise
            return pending

    def finish_mixed_pc_preflight(self,pending,*,accept=False):
        with self._operation(incoming=True):
            if self._mixed_preflight is not pending or pending is None:
                raise TransferError('media_mixed_preflight_current_owner_required')
            scope=self._mixed_preflight_scope
            try:
                if not accept:return None
                pending.consume()
                admission=MixedPcPassAdmission(scope.intent,scope.preferences,scope.roots,scope.book,
                    deadline=scope.deadline,clock=time.monotonic,
                    current=lambda:self._mixed_pass is admission and scope.current(),
                    boundary_current=scope.boundary_current)
                self._mixed_pass=admission
                return admission
            finally:
                pending.close()
                self._mixed_preflight=self._mixed_preflight_scope=None

    def finish_mixed_pc_pass(self,admission):
        with self._operation(incoming=True):
            if admission is None or self._mixed_pass is not admission:
                raise TransferError('media_mixed_pass_original_owner_required')
            admission.close()
            self._mixed_pass=None

    def _shared_schedule_changed(self):
        transport=self._media_transport
        if transport is None:return
        # Refresh native consent on this serialized observer lane, not inside
        # a source/mapping callback and not from a passive UI status request.
        try:self._local()
        except (TransferError,OSError,InvalidTag):return
        if self._media_support is not None:
            self._refresh_private_output()
            if self._desktop_session is None:
                if self._private_automatic_output() is None:
                    kinds=self._private_receive_kinds()
                    if not kinds:return
                    from magnolie_media_sync import effective
                    token=transport.intent_for(kinds[0])
                    if token is None or effective(token.body)['auto_mode']!='wifi':return
                    try:
                        for kind in kinds:self._receive_binding(media_type=kind)
                    except (TransferError,OSError,InvalidTag):return
            self.desktop_session().shared_settings_changed()
            return
        if self._desktop_session is None and any(transport.intent_for(kind,to_phone=True) is not None for kind in ('images','video')):
            self.desktop_session()
        if self._desktop_session is not None:self._desktop_session.shared_settings_changed()

    def _private_outgoing_video(self):
        if (not self._private_pc_video_runtime or not self._video_data_handlers_ready or not self._native_wifi_current()
                or not self._media_support.supports(self._channel) or not self._authority.video_available()):
            return None
        transport=self._media_transport
        token=transport.intent_for('video',to_phone=True)
        if token is None or transport.intent_for('images',to_phone=True) is not None:return None
        from magnolie_media_sync import effective
        values=effective(token.body)
        return token if (values['collection_mode'],values['direction'])==('entire_collection','pc_to_phone') else None

    def _private_automatic_output(self,kind=None):
        choice=self._wifi_output_choice
        if choice is None or kind is not None and choice.kind!=kind:
            return None
        token=self._private_outgoing_intent(choice.kind)
        sending=self._media_sending_state or {}
        roots=self._media_collection_roots_state or {}
        if (token is None or token.body!=choice.settings or self._private_outgoing_bound is not token
                or sending.get('version')!=choice.sending_version or roots.get('version')!=choice.roots_version
                or self._media_collection_choice is not None or self._native_destination_choice is not None):
            return None
        return token

    def _private_manual_output(self,kind):
        from magnolie_media_sync import effective
        token=self._private_outgoing_intent(kind)
        return token if token is not None and effective(token.body)['auto_mode']=='manual' else None

    def _private_outgoing_image_batch(self):
        if not self._data_handlers_ready or not self._native_wifi_current() or not self._pc_batch_peer_ready():
            return None
        transport=self._media_transport
        token=transport.intent_for('images',to_phone=True)
        if token is None or transport.intent_for('video',to_phone=True) is not None:return None
        from magnolie_media_sync import effective
        values=effective(token.body)
        return token if (values['collection_mode'],values['direction'])==('entire_collection','pc_to_phone') else None

    def _private_outgoing_intent(self,kind):
        return self._private_outgoing_video() if kind=='video' else self._private_outgoing_image_batch()

    def _private_setup_collection_intent(self,kind):
        return self._private_outgoing_intent(kind) or self._private_mixed_collection_intent()

    def _private_worker_intent(self,kind,*,automatic=False,mixed=None):
        if mixed is not None:
            if automatic or self._mixed_pass is not mixed or self._private_mixed_collection_intent() is not mixed.token:
                return None
            return mixed.token
        return self._private_automatic_output(kind) if automatic else self._private_manual_output(kind)

    def observe_private_batch_ready(self):
        with self._operation(incoming=True):
            self._shared_schedule_changed()

    def _refresh_private_output(self):
        sending=self._media_sending_state or {}
        selected=None
        for kind,field in (('images','photos'),('video','videos')):
            if sending.get(field) is not True:continue
            selected=self._private_outgoing_intent(kind)
            if selected is not None:break
        if selected is None and sending.get('photos') is True and sending.get('videos') is True:
            selected=self._private_mixed_collection_intent()
        self._private_outgoing_bound=None
        if selected is None:return
        self._send_controls(now_ms)
        if self._controls.binding('0'*64,sender_is_local=True) is not None:self._private_outgoing_bound=selected
        if self._media_collection_roots_state is None:
            from magnolie_media_source_choice import roots_projection
            try:
                with closing(self._preferences.open_collection_roots()) as catalog:
                    self._media_collection_roots_state=roots_projection(catalog.read())
            except (TransferError,OSError,InvalidTag):pass

    def _private_receive_kinds(self):
        transport=self._media_transport
        if not self._native_wifi_current() or any(transport.intent_for(kind,to_phone=True) is not None for kind in ('images','video')):
            return ()
        return tuple(kind for kind in ('images','video') if transport.intent_for(kind) is not None)

    def _manual_receive_kinds_supported(self,kinds):
        return kinds==('images',) or (kinds in (('video',),('images','video')) and self._video_data_handlers_ready
            and self._authority.video_available())

    def receive_media_ack(self,message):
        transport=self._media_transport
        # Ownership hint only, never an ACK/grant decision: unrelated personal
        # ACKs must not wait behind a blocked file output. Recheck under locks.
        if transport is None or message.get('message_id') not in transport._attempts:return False
        with self._operation(incoming=True):
            with transport._gate:
                if message.get('message_id') not in transport._attempts:return False
                result=transport.observe(self._channel,message)
                self._shared_schedule_changed()
                return result

    def _mapped_source_action(self,action,kind,*,intent=None):
        if kind!='images' or self._mapped_worker is not None:return self._preferences.issue_action()
        def current():
            action.validate(self)
            if intent is not None and self._media_transport.intent_for(kind,to_phone=True) is not intent:
                raise TransferError('media_source_current_intent_required')
        return self._preferences.issue_action(_native_current=current)

    def prepare_media_source(self,action,expected,association,record_sha256,*,kind='images'):
        self._take_action(action)
        with self._operation():
            if self._media_source is None:raise TransferError('media_source_native_composition_required')
            if self._album_worker is not None or self._run is not None or self._source_pending is not None or self._collection_preparation_active():
                raise TransferError('file_desktop_album_worker_busy')
            return self._media_source.freeze(self._mapped_source_action(action,kind),expected,association,record_sha256,kind=kind)

    def _collection_preparation_active(self):
        source=self._media_pc_source
        return source is not None and (
            bool(source._prepared) or source._original_batch is not None and not source._closed.is_set())

    def prepare_collection_media_source(self,action,expected,selected,member,*,kind='images',native_current=lambda:True):
        return self._prepare_collection_media_source(action,expected,selected,member,kind,native_current,False)

    def prepare_changed_collection_media_source(self,action,expected,selected,member,*,kind='images',native_current=lambda:True):
        return self._prepare_collection_media_source(action,expected,selected,member,kind,native_current,True)

    def prepare_worker_collection_media_source(self,worker,expected,selected,member,*,completed_successor=False):
        from magnolie_media_source_worker import NativeMappedMediaWorker
        from magnolie_media_source_collection_pass import NativeCollectionPass
        if (type(worker) is not NativeMappedMediaWorker or self._mapped_worker is not worker
                or type(worker._collection) is not NativeCollectionPass or type(completed_successor) is not bool):
            raise TransferError('media_collection_original_worker_required')
        def current():return worker._collection.require_member(selected,member)
        current()
        return self._prepare_collection_media_source(self.issue_receive_action(),expected,selected,member,worker._kind,current,
            completed_successor,_worker=worker)

    def _prepare_collection_media_source(self,action,expected,selected,member,kind,native_current,completed_successor,*,_worker=None):
        """Explicit native PC selection; never a browser path or auto scan.

        Pin the existing positive send binding and original action before the
        first source IO. SEND/RECEIVE bits and control owner stay unchanged.
        """
        if not callable(native_current):raise TransferError('media_source_native_operation_required')
        self._take_action(action)
        with self._operation():
            source=self._media_pc_source
            if source is None:raise TransferError('media_source_native_composition_required')
            private_video=self._media_support is not None
            if private_video and (_worker is None or kind!='video'
                    or self._private_worker_intent(kind,automatic=_worker._automatic,mixed=_worker._mixed) is not _worker._token):
                raise TransferError('media_source_typed_video_counterpart_required')
            if (self._mapped_worker is not _worker or self._album_worker is not None or self._run is not None
                    or self._source_pending is not None or self._source_run is not None or self._media_sender is not None
                    or self._media_source is not None and self._media_source._prepared or source._prepared):
                raise TransferError('file_desktop_album_worker_busy')
            controls=self._controls
            with controls._gate:
                binding=controls.binding('0'*64,sender_is_local=True)
                if binding is None:raise TransferError('media_source_current_send_control_required')
                control_session=(controls._session_epoch,controls._remote.challenge)
            # A successful prior terminal PC owner is never revived. A fresh
            # exact owner may prepare another file under the same connection;
            # protected history still forbids successor/reassociation guesses.
            if source._closed.is_set():
                from magnolie_media_source_pc import NativeCollectionMediaSource
                source=NativeCollectionMediaSource(self._preferences,self._mappings,self._media_transport)
                self._media_pc_source=source
            def current():
                self._ready();action.validate(self)
                if self._media_pc_source is not source or self._controls is not controls or native_current() is not True:
                    raise TransferError('media_collection_original_send_binding_required')
                with controls._gate:
                    if (controls._remote is None or (controls._session_epoch,controls._remote.challenge)!=control_session
                            or controls.binding('0'*64,sender_is_local=True)!=binding):
                        raise TransferError('media_collection_original_send_binding_required')
                return True
            current()
            if private_video:
                return source.freeze_private_video(self._preferences.issue_action(),expected,selected,member,
                    native_current=current,compare_completed=completed_successor)
            freeze=source.freeze_completed_successor if completed_successor else source.freeze
            return freeze(self._preferences.issue_action(),expected,selected,member,kind=kind,native_current=current)

    def plan_media_source(self,action,expected,association,record_sha256,*,kind='images'):
        self._take_action(action)
        with self._operation():
            if self._media_source is None:raise TransferError('media_source_native_composition_required')
            if self._album_worker is not None or self._run is not None or self._source_pending is not None or self._collection_preparation_active():
                raise TransferError('file_desktop_album_worker_busy')
            return self._media_source.plan(self._mapped_source_action(action,kind),expected,association,record_sha256,kind=kind)

    def prepare_changed_media_source(self,action,expected,association,record_sha256,*,kind='images',native_current=None,mapping_snapshot=None):
        if native_current is not None and not callable(native_current):
            raise TransferError('media_source_native_operation_required')
        self._take_action(action)
        with self._operation():
            if self._media_source is None:raise TransferError('media_source_native_composition_required')
            if (self._album_worker is not None or self._run is not None or self._source_pending is not None
                    or self._media_sender is not None or self._collection_preparation_active()):
                raise TransferError('file_desktop_album_worker_busy')
            def agreed():
                if native_current is not None and native_current() is not True:
                    raise TransferError('media_source_native_operation_ended')
                if self._controls.binding('0'*64,sender_is_local=True) is None:
                    raise TransferError('media_source_current_send_control_required')
            agreed()
            intent=self._media_transport.intent_for(kind,to_phone=True) if kind=='images' else None
            plan=self._media_source.plan(self._mapped_source_action(action,kind,intent=intent),expected,association,record_sha256,kind=kind,
                native_current=native_current,mapping_snapshot=mapping_snapshot)
            agreed()
            cache=None
            if plan.changed:
                pinned=plan.observation._location_pin is not None or plan.observation._independent_pin is not None
                guard=self._mapped_source_action(action,kind,intent=intent if pinned else None)
                cache=self._media_source.freeze_observed(guard,expected,association,
                    record_sha256,plan.observation,kind=kind,catalog_version=plan.catalog_version,
                    native_current=native_current,mapping_snapshot=mapping_snapshot)
            from magnolie_media_source_planning import NativeMediaSourcePreparation
            return NativeMediaSourcePreparation(plan,cache)

    def start_mapped_media_worker(self,action,*,kind='images',book_fence=None,automatic=False,native_current=None,mixed=None):
        self._take_action(action)
        with self._operation():
            if self._media_support is not None:
                if self._mixed_pass is not mixed:
                    raise TransferError('media_mixed_pass_original_owner_required')
                if mixed is not None:
                    mixed.require_boundary(self._desktop_session)
                    mixed.require_mapping_snapshot(self._desktop_session,self._mappings)
                intent=self._private_worker_intent(kind,automatic=automatic,mixed=mixed)
                if intent is None:
                    raise TransferError('media_source_current_intent_required')
            elif self._media_source is None:raise TransferError('media_source_native_composition_required')
            if (self._mapped_worker is not None or self._album_worker is not None or self._run is not None
                    or self._source_pending is not None or self._source_run is not None or self._media_sender is not None
                    or self._collection_preparation_active()):
                raise TransferError('file_desktop_album_worker_busy')
            from magnolie_media_source_worker import NativeMappedMediaWorker
            worker=NativeMappedMediaWorker(self,kind,book_fence,automatic=automatic,native_current=native_current,mixed=mixed)
            self._mapped_worker=worker
            try:worker.start()
            except BaseException:self._mapped_worker=None;raise
            return worker

    def open_prepared_media_sender(self,job_id):
        if type(job_id) is not str:raise TransferError('media_source_sender_actual_preparation_required')
        with self._operation():
            if self._media_source is None and self._media_pc_source is None or self._media_sender is not None:
                raise TransferError('media_source_sender_original_connection_required')
            owners=[owner for owner in (self._media_source,self._media_pc_source) if owner is not None and job_id in owner._prepared]
            if len(owners)!=1:raise TransferError('media_source_sender_actual_preparation_required')
            from magnolie_media_source_sender import _NativeMediaSourceSender
            sender=_NativeMediaSourceSender(owners[0],job_id,_connection=self)
            self._media_sender=sender
            return sender

    def _require_pc_batch_counterpart(self):
        self._ready()
        worker=self._mapped_worker
        mixed=worker._mixed if worker is not None else None
        if (self._private_outgoing_image_batch() is None and self._private_worker_intent('images',mixed=mixed) is None
                or self._authority.current_peer() is None):
            raise TransferError('media_source_batch_counterpart_required')

    def recover_pending_pc_source_end(self, native_current, kinds, mixed=None):
        """A fresh manual run may finish the prior local archival intent."""
        from magnolie_media_source_pc import NativeCollectionMediaSource
        from magnolie_media_source_recovery import recover_pending_pc_source_end

        with self._operation(incoming=True):
            token = self._private_worker_intent(kinds[0], mixed=mixed)
            if (token is None or self._mixed_pass is not mixed or self._media_pc_source is None
                    or self._mapped_worker is not None or self._album_worker is not None or self._run is not None
                    or self._media_sender is not None or self._source_pending is not None or self._source_run is not None
                    or self._collection_preparation_active()):
                raise TransferError('media_source_recovery_native_owner_required')

            def current():
                native_current()
                if self._private_worker_intent(kinds[0], mixed=mixed) is not token:
                    raise TransferError('media_source_recovery_native_owner_required')
                if mixed is not None:
                    mixed.require_worker(self._desktop_session)
                return True

            current()
            # A drained source keeps its historical object identity. A fresh
            # recovery owner cannot inherit the earlier sender or descriptors.
            source = NativeCollectionMediaSource(self._preferences, self._mappings, self._media_transport)
            try:
                return recover_pending_pc_source_end(source, current, kinds)
            finally:
                source.close()

    def recover_pending_pc_source(self, native_current, kinds, stopped, mixed=None):
        """Read back and archive the pending PC original without creating a sender."""
        from magnolie_media_saved_readback import create_request, pending_original, require_reply
        from magnolie_media_saved_recovery_proof import record_recovered_pc_exchange
        from magnolie_media_saved_source_end import _NativePcSavedSourceEnd
        from magnolie_media_source_jobs import _NativeSourceJobs
        from magnolie_media_retention import NativeMediaRetention

        source = self._media_pc_source
        if source is None:
            return None
        jobs = _NativeSourceJobs(source._authority)
        original = pending_original(jobs, kinds)
        if original is None:
            return None
        ready, exchange, manifest = original
        kind = ready.body['media_type']
        preferences = self._preferences
        with self._operation(incoming=True):
            expected = preferences.read()
            action = preferences.issue_action()
            action.consume(preferences)
            permission, _ = source._source_permission(action, expected, kind)
            controls = self._controls
            token = self._private_worker_intent(kind,mixed=mixed)
            peer = self._authority.current_peer()
            if (token is None or peer is None or peer.pairing_epoch != ready.body['pairing_epoch']
                    or manifest.receiver_id != peer.peer_id or ready.body['source_policy_sha256'] != expected.version
                    or expected.policy is None or expected.policy.collection_roots is None
                    or expected.policy.collection_roots.wire() != ready.body['root_catalog']):
                raise TransferError('media_saved_readback_original_context_required')
            with NativeMediaRetention(self._authority.binding.native_directory) as retention:
                if retention.saved_book_version() != ready.body['book_version']:
                    raise TransferError('media_source_original_book_required')
            origin = (next(iter(ready.body['members'].values()))['local_origin']
                      if kind == 'images' else ready.body['local_origin'])
            with closing(preferences.open_collection_roots()) as roots:
                if roots.witness().wire() != ready.body['root_catalog']:
                    raise TransferError('media_source_recovery_original_root_required')
                selected = next((root for root in roots.read().roots
                    if root.id == origin['root_id'] and root.version == origin['root_version']), None)
                if selected is None:
                    raise TransferError('media_source_recovery_original_root_required')
                with closing(roots.open_root(selected, native_current)):
                    native_current()
            with controls._gate:
                binding = controls.binding(manifest.fingerprint,sender_is_local=True)
                control_session = (controls._session_epoch, controls._remote.challenge) if binding is not None else None
        if control_session is None:
            raise TransferError('media_saved_readback_binding_required')
        def owner_current():
            native_current()
            permission()
            if (stopped() or self._media_pc_source is not source or self._controls is not controls
                    or self._authority.current_peer() != peer
                    or self._private_worker_intent(kind,mixed=mixed) is not token):
                raise TransferError('media_saved_readback_current_owner_required')
            if mixed is not None:
                mixed.require_worker(self._desktop_session)
            with controls._gate:
                if (controls.binding(manifest.fingerprint,sender_is_local=True) != binding
                        or (controls._session_epoch, controls._remote.challenge) != control_session):
                    raise TransferError('media_saved_readback_binding_required')
            return True

        def require_idle():
            owner_current()
            if (self._saved_pc_readback is not None or self._media_sender is not None
                    or self._mapped_worker is not None or self._album_worker is not None or self._run is not None
                    or self._source_pending is not None or self._source_run is not None or self._collection_preparation_active()):
                raise TransferError('media_saved_readback_current_owner_required')

        if 'recovery' in exchange.body:
            with self._operation(incoming=True):
                require_idle()
                return _NativePcSavedSourceEnd(source, ready, exchange, owner_current).run()

        request = create_request(exchange.body['offer'], exchange.body['peer_saved'], binding, now_ms())
        deadline = time.monotonic() + MAX_TTL_MS/1000
        event = threading.Event()
        reply = None

        def current():
            writer_current()
            owner_current()

        def observe(message, clock):
            nonlocal reply
            current()
            raw = message.get('body')
            if reply is not None or type(raw) is not dict or not _hex(raw.get('destination_token')):
                raise TransferError('media_saved_readback_invalid_reply')
            reply_binding = controls.binding(raw['destination_token'],sender_is_local=True)
            require_reply(message, request, binding, reply_binding, clock)
            current()
            reply = message
            event.set()

        def writer_current():
            if (self._closed.is_set() or stopped() or time.monotonic() >= deadline
                    or now_ms() >= request['expires_ms'] or self._media_transport._intent is not token):
                raise TransferError('media_saved_readback_current_owner_required')

        try:
            with self._operation(incoming=True):
                require_idle()
                writer_current()
                self._saved_pc_readback = observe
                self._channel.send_ephemeral(request, writer_current)
                current()
            while not event.wait(.1):
                writer_current()
            with self._operation(incoming=True):
                current()
                if pending_original(jobs, kinds) != original:
                    raise TransferError('media_saved_readback_original_exchange_required')
                recovered = record_recovered_pc_exchange(jobs, ready, exchange, binding, request, reply, current)
                self._saved_pc_readback = None
                return _NativePcSavedSourceEnd(source, ready, recovered, owner_current).run()
        finally:
            with self._gate:
                if self._saved_pc_readback is observe:
                    self._saved_pc_readback = None

    def prepare_worker_pc_image_batch(self,worker,expected,selected,members,*,_resume=None):
        from magnolie_media_source_collection_pass import NativeCollectionPass
        from magnolie_media_source_pc import NativeCollectionMediaSource
        from magnolie_media_source_worker import NativeMappedMediaWorker
        with self._operation():
            self._require_pc_batch_counterpart()
            source=self._media_pc_source
            if (type(worker) is not NativeMappedMediaWorker or self._mapped_worker is not worker or worker._kind!='images'
                    or type(worker._collection) is not NativeCollectionPass or source is None
                    or self._collection_preparation_active() or self._media_sender is not None or self._run is not None
                    or self._source_pending is not None or self._source_run is not None or self._album_worker is not None):
                raise TransferError('media_collection_original_worker_required')
            controls=self._controls
            with controls._gate:
                binding=controls.binding('0'*64,sender_is_local=True)
                if binding is None:
                    raise TransferError('media_source_current_send_control_required')
                control_session=(controls._session_epoch,controls._remote.challenge)
            # Check the failed batch under this operation before replacing its
            # owner. Keep only the live restrictions in the new batch callback.
            resumed=_resume(binding) if _resume is not None else None
            if source._closed.is_set():
                source=NativeCollectionMediaSource(self._preferences,self._mappings,self._media_transport)
                self._media_pc_source=source
            def current():
                self._require_pc_batch_counterpart()
                if self._media_pc_source is not source or self._controls is not controls:
                    raise TransferError('media_collection_original_send_binding_required')
                with controls._gate:
                    if (controls._remote is None or (controls._session_epoch,controls._remote.challenge)!=control_session
                            or controls.binding('0'*64,sender_is_local=True)!=binding):
                        raise TransferError('media_collection_original_send_binding_required')
                if resumed is not None:
                    session,choice,snapshot=resumed
                    if (self._desktop_session is not session or session._wifi_output_started is not choice
                            or self._wifi_output_choice is not choice):
                        raise TransferError('media_collection_original_send_binding_required')
                    # Before issue_action read the live snapshot. During admission
                    # _permission checks the batch's own snapshot against live data.
                    active=source._original_batch
                    if (self._mappings.read() if active is None else active._mapping_snapshot)!=snapshot:
                        raise TransferError('photo_mappings_candidate_snapshot_changed')
                return worker._collection.require_member(selected,members)
            current()
            batch=source.select_original_batch(self._preferences.issue_action(),expected,selected,members,
                native_current=current,all_new_only=True)
            try:
                batch.freeze_cache()
                return batch
            except BaseException:
                batch.close()
                raise

    def open_prepared_pc_batch_sender(self,batch):
        from magnolie_media_source_batch import NativeCollectionMediaBatch
        from magnolie_media_source_sender import _NativeMediaSourceSender
        with self._operation():
            self._require_pc_batch_counterpart()
            source=self._media_pc_source
            if (type(batch) is not NativeCollectionMediaBatch or source is None or source._original_batch is not batch
                    or batch._kind!='images' or self._media_sender is not None or self._run is not None
                    or self._source_pending is not None or self._source_run is not None or self._album_worker is not None):
                raise TransferError('media_source_sender_original_batch_required')
            sender=_NativeMediaSourceSender(source,batch._id,_connection=self,_batch=batch)
            self._media_sender=sender
            return sender

    def issue_receive_action(self):
        self._ready()
        return NativePhotoDestinationAction(self, lambda: time.monotonic_ns()//1_000_000)

    def source_state(self):
        """Native UI metadata only; no serialized status/album grants OS READ."""
        with self._operation():
            return dict(status=self._source_status, catalog=self._source_catalog, albums=tuple(self._source_albums.values()),
                         run=self._source_run, result=self._source_result, pending=self._source_pending is not None,
                         media_pages=self._source_media_pages, media_manifest_correlated=self._source_media_entries is not None,
                          resume_history=self._resume_history)

    def desktop_session(self):
        # STOP can be the first action while the reader owns _gate. Serialize
        # publication only; never take an IO, service or session lock here.
        with self._desktop_session_gate:
            while self._desktop_session_building and not self._closed.is_set():
                self._desktop_session_gate.wait()
            # The published owner remains reachable for snapshot/join during drain.
            if self._desktop_session is not None:return self._desktop_session
            self._ready()
            self._desktop_session_building=True
        try:
            # Inert local state only. Close can revoke and wake waiters even
            # during construction. No timer or worker starts before publication.
            session=NativePhotoDesktopSession(self)
            with self._desktop_session_gate:
                if not self._closed.is_set():
                    self._desktop_session=session
                    return session
            session._schedule.close()
            raise TransferError('file_desktop_connection_closed')
        finally:
            with self._desktop_session_gate:
                self._desktop_session_building=False
                self._desktop_session_gate.notify_all()

    def desktop_snapshot(self):
        session=self._desktop_session
        value=session.snapshot() if session is not None else dict(available=True,state='off',enabled=False,mode='manual',albums=[])
        if self._media_source is not None and self._media_sending_state is not None:
            value['sending_consent']=dict(self._media_sending_state) # Memory only: report may own the service monitor.
            transport=self._media_transport
            token=next((intent for kind,field in (('images','photos'),('video','videos'))
                if self._media_sending_state.get(field) is True
                and (kind!='video' or self._video_data_handlers_ready)
                and (intent:=transport.intent_for(kind,to_phone=True)) is not None),None) if transport is not None else None
            value['mapped_outgoing']=token is not None
            if token is not None:
                from magnolie_media_sync import effective
                value['mapped_direction']=effective(token.body)['direction']
        if self._media_transport is not None and (self._media_source is not None or self._media_support is not None):
            shared=self._media_transport.display_snapshot()
            if shared is not None:
                value['shared_media']=shared
                if self._media_support is not None:
                    from magnolie_media_sync import effective
                    kinds=self._private_receive_kinds()
                    intent=self._media_transport.intent_for(kinds[0]) if kinds else None
                    mode=effective(intent.body)['auto_mode'] if intent is not None else None
                    supported=self._manual_receive_kinds_supported(kinds)
                    receiving=getattr(self,'_media_receiving_state',{})
                    value['manual_receive']=mode=='manual' and supported and kinds in receiving.get('manual_receive',())
                    value['automatic_receive_setup']=mode=='wifi' and supported and kinds in receiving.get('automatic_setup',())
                    value['video_destination_setup']='video' in kinds and supported and not value.get('enabled') and not value.get('video_enabled')
                    sending=self._media_sending_state or {}
                    choices=[]
                    root_state=self._media_collection_roots_state or {}
                    roots=root_state.get('roots',())
                    wifi_choice=self._wifi_output_choice
                    if wifi_choice is not None:
                        from hashlib import sha256
                        value['collection_automatic_outgoing_waiting']=(
                            sending.get('version')==wifi_choice.sending_version
                            and root_state.get('version')==wifi_choice.roots_version
                            and shared['version']==sha256(canonical(wifi_choice.settings)).hexdigest()
                            and (self._desktop_session is None or self._desktop_session._wifi_output_started is not wifi_choice))
                    value['collection_manual_outgoing_ready']=False
                    for kind,field,compiled in (
                            ('images','photos',self._private_pc_image_runtime),
                            ('video','videos',self._private_pc_video_runtime)):
                        intent=self._private_setup_collection_intent(kind)
                        if (intent is not None and sending.get('version') is not None
                                or compiled and sending.get(field) is True):
                            choices.append(field)
                        if (intent is not None and self._private_manual_output(kind) is intent and self._private_outgoing_bound is intent
                                and sending.get(field) is True and any(root['media_type']==kind for root in roots)):
                            value['collection_manual_outgoing_ready']=True
                    if choices:
                        value['sending_consent']=dict(sending)
                        value['sending_choice_kinds']=choices
                    mixed=self._private_mixed_collection_intent()
                    if (mixed is not None and self._private_outgoing_bound is mixed
                            and sending.get('photos') is True and sending.get('videos') is True
                            and {root['media_type'] for root in roots}=={'images','video'}):
                        value['collection_manual_outgoing_ready']=True
        if self._media_collection_roots_state is not None:
            value['collection_sources']=dict(version=self._media_collection_roots_state['version'],
                roots=[dict(root) for root in self._media_collection_roots_state['roots']])
        value['collection_sources_supported']=(self._media_pc_source is not None and self._data_handlers_ready
            and (self._media_support is None or any(self._private_setup_collection_intent(kind) is not None for kind in ('images','video'))))
        return value

    def native_shared_media_setting(self,field,value,version):
        from hashlib import sha256
        from magnolie_file_control import _hex
        from magnolie_media_retention import NativeMediaRetention
        import magnolie_media_sync as media
        if type(field) is not str or type(value) not in (bool,str) or not _hex(version):
            raise TransferError('media_settings_native_choice_invalid')
        with self._operation():
            transport=self._media_transport
            if transport is None or (self._media_source is None and self._media_support is None):
                raise TransferError('media_source_native_composition_required')
            def current():
                self._ready()
                if self._media_support is not None:
                    if not self._media_support.supports(self._channel):raise TransferError('media_settings_peer_unsupported')
                elif self._native_metadata_current() is not True:raise TransferError('media_source_current_metadata_required')
                return True
            with NativeMediaRetention(self._authority.binding.native_directory) as retention:
                # Shared registers live in phone.db too. A maintenance writer
                # lease here would block our separate metadata transaction.
                # Only a revalidated saved-book observation is needed; no
                # destructive maintenance or file publication is performed.
                with retention.active_copy_permit(current) as permit:
                    if permit is None:raise TransferError('media_settings_saved_book_required')
                    body=transport._store.read()
                    if sha256(canonical(body)).hexdigest()!=version:raise TransferError('media_settings_native_choice_changed')
                    # Validate on a pure projection before touching the actual
                    # registers or invalidating any current agreement.
                    local=self._authority.identity.receiver_id;peer=self._authority.binding.peer_id
                    media.change(body if body is not None else media.create(local),local,peer,field,value)
                    permit.require_current();current()
                    changed=transport.change(field,value)
                    self._wifi_output_choice=None
                    if (field=='auto_mode' and value=='wifi'
                            and media.configured(body if body is not None else media.create(local))['auto_mode']!='wifi'):
                        self._capture_wifi_output_choice(changed,retention)
                    transport.send_settings()
                    self._shared_schedule_changed()
                    permit.require_current();current()
            return self.desktop_snapshot()

    def _capture_wifi_output_choice(self,settings,retention):
        from magnolie_media_sync import effective,requested_for
        values=effective(settings)
        if (values['direction'],values['collection_mode'])!=('pc_to_phone','entire_collection'):
            return
        kinds=tuple(kind for kind in ('images','video') if requested_for(settings,kind,to_phone=True))
        if kinds==('images',) and self._pc_batch_peer_ready():
            kind,field='images','photos'
        elif kinds==('video',) and self._private_pc_video_runtime:
            kind,field='video','videos'
        else:
            return
        self._local()
        sending=self._media_sending_state or {}
        roots=self._media_collection_roots_state or {}
        if sending.get(field) is True and any(root['media_type']==kind for root in roots.get('roots',())):
            self._wifi_output_choice=_NativeWifiOutputChoice(
                kind,settings,sending['version'],roots['version'],retention.saved_book_version())

    def native_sending_consent(self,operation,*,photos=None,videos=None,selection=None,version=None):
        """Two-phase private native dialog choice; never a wire/browser approval.

        The one-use ticket belongs to this exact connection, saved book, policy,
        desired type choices and a bounded monotonic lifetime. No file is opened
        and no worker is started by preparing or confirming local rights.
        """
        from magnolie_file_control import _hex
        from hashlib import sha256
        from magnolie_media_retention import NativeMediaRetention
        if (operation not in ('prepare','commit','cancel') or
                (type(photos) is not bool or type(videos) is not bool or selection is not None or not _hex(version) if operation=='prepare'
                 else not _hex(selection) or photos is not None or videos is not None or version is not None)):
            raise TransferError('media_sending_native_choice_invalid')
        with self._operation():
            if self._media_source is None and not (self._private_pc_video_runtime or self._private_pc_image_runtime):
                raise TransferError('media_source_native_composition_required')
            if operation=='cancel':
                choice=self._media_sending_choice
                if choice is None or choice[0]!=selection:raise TransferError('media_sending_native_choice_changed')
                self._media_sending_choice=None
                return dict(canceled=True)
            expected=self._preferences.read()
            if operation=='prepare' and expected.version!=version:raise TransferError('media_sending_native_choice_changed')
            previous=expected.policy.sending if expected.associated and expected.policy is not None else None
            intents=()
            if self._media_support is not None:
                if operation=='prepare':
                    requested=(('images',photos,bool(previous and previous.photos),self._private_pc_image_runtime),
                               ('video',videos,bool(previous and previous.videos),self._private_pc_video_runtime))
                    selected=[]
                    for kind,value,old,compiled in requested:
                        if value==old:continue
                        if not compiled:raise TransferError('media_sending_native_choice_changed')
                        if value:
                            intent=self._private_setup_collection_intent(kind)
                            if intent is None:raise TransferError('media_sending_native_choice_changed')
                            selected.append((kind,intent))
                    intents=tuple(selected)
                elif self._media_sending_choice is not None:
                    intents=self._media_sending_choice[6]
            def current():
                self._ready()
                if any(self._private_setup_collection_intent(kind) is not intent for kind,intent in intents):
                    raise TransferError('media_sending_native_choice_changed')
                return True
            with NativeMediaRetention(self._authority.binding.native_directory) as retention:
                with retention.permit(current) as permit:
                    if permit is None:raise TransferError('media_sending_saved_book_required')
                    book_version=sha256(canonical(retention._read())).hexdigest()
                    if operation=='prepare':
                        ticket=uuid.uuid4().hex+uuid.uuid4().hex
                        self._media_sending_choice=(ticket,time.monotonic()+60,expected,book_version,photos,videos,intents)
                        consent=expected.policy.sending if expected.associated and expected.policy is not None else None
                        if consent is not None and consent.pairing_epoch!=expected.policy.pairing_epoch:consent=None
                        return dict(selection=ticket,version=expected.version,photos=photos,videos=videos,
                            current_photos=bool(consent is not None and consent.photos),current_videos=bool(consent is not None and consent.videos),
                            display_name=self._authority.current_peer().display_name)
                    choice=self._media_sending_choice
                    if choice is None or choice[0]!=selection:raise TransferError('media_sending_native_choice_changed')
                    self._media_sending_choice=None
                    if (time.monotonic()>=choice[1] or expected!=choice[2] or book_version!=choice[3]):
                        raise TransferError('media_sending_native_choice_changed')
                    permit.require_current();self._ready()
                    result=self._preferences.configure_sending(self._preferences.issue_action(),expected,photos=choice[4],videos=choice[5])
                    permit.require_current();self._ready()
                    if self._preferences.read()!=result:raise TransferError('media_sending_native_choice_changed')
                    self._send_controls(now_ms)
                    if self._media_support is not None:self._refresh_private_output()
                    return dict(version=result.version,photos=choice[4],videos=choice[5])

    def native_destination_choice(self,operation,*,kind,selection=None,path=None,witness=None,book_version=None,book_witness=None):
        from magnolie_file_control import _hex
        from magnolie_photo_destination_choice import NativeDestinationFolderChoice
        if (kind not in ('images','video') or operation not in ('prepare','commit','cancel') or
                operation=='prepare' and (selection is not None or path is not None or witness is not None) or
                operation!='prepare' and (not _hex(selection) or book_version is not None or book_witness is not None) or
                operation=='cancel' and (path is not None or witness is not None)):
            raise TransferError('media_destination_native_choice_invalid')
        if operation=='prepare':
            with self._operation():
                with self._media_collection_gate:
                    collection=self._media_collection_choice
                    if collection is not None and not collection._used and (collection._closed or time.monotonic()-collection._issued>=60):
                        collection.close();self._media_collection_choice=None
                    previous=self._native_destination_choice
                    if previous is not None and not getattr(previous,'_committing',False) and (
                            previous.closed.is_set() or previous.clock()-previous.issued>=60):
                        previous.close();self._native_destination_choice=None
                    if self._native_destination_choice is not None or self._media_collection_choice is not None:
                        raise TransferError('media_destination_native_choice_pending')
                if self.desktop_session()._running:raise TransferError('file_desktop_album_worker_busy')
                choice=NativeDestinationFolderChoice(self,kind,book_version=book_version,book_witness=book_witness)
                with self._media_collection_gate:
                    if self._closed.is_set():choice.close();raise TransferError('file_desktop_connection_closed')
                    self._native_destination_choice=choice
                return dict(selection=choice.selection,media_type=kind)
        with self._media_collection_gate:
            choice=self._native_destination_choice
            if choice is None or choice.selection!=selection or choice.kind!=kind:
                raise TransferError('media_destination_native_choice_changed')
            if operation=='cancel':
                choice.close()
                if not getattr(choice,'_committing',False):self._native_destination_choice=None
                return dict(canceled=True)
            if getattr(choice,'_committing',False):raise TransferError('media_destination_native_choice_changed')
            choice._committing=True
        try:
            with self._operation():return choice.commit(path,witness)
        finally:
            choice.close()
            with self._media_collection_gate:
                if self._native_destination_choice is choice:self._native_destination_choice=None

    def native_collection_choice(self,operation,*,kind='images',selection=None,path=None,witness=None,version=None):
        """One original private native dialog, never a public path/approval."""
        from magnolie_file_control import _hex
        from magnolie_media_source_choice import NativeCollectionFolderChoice,roots_projection
        if (kind not in ('images','video') or operation not in ('read','prepare','commit','cancel') or
                (selection is not None or path is not None or witness is not None or not _hex(version) if operation in ('read','prepare')
                 else not _hex(selection) or version is not None) or
                operation=='cancel' and (path is not None or witness is not None)):
            raise TransferError('media_collection_native_choice_invalid')
        if operation=='cancel':
            # Retire even while another native/socket operation owns _gate.
            # A committing choice retains its slot until its actual IO drains.
            with self._media_collection_gate:
                choice=self._media_collection_choice
                if choice is None or choice.selection!=selection or choice._kind!=kind:
                    raise TransferError('media_collection_native_choice_changed')
                choice.close()
                if not choice._used:self._media_collection_choice=None
            return dict(canceled=True)
        with self._operation():
            if self._media_pc_source is None:raise TransferError('media_source_native_composition_required')
            if self._media_support is not None and self._private_setup_collection_intent(kind) is None:
                raise TransferError('media_collection_native_choice_changed')
            if operation in ('read','prepare'):
                if operation=='prepare':
                    with self._media_collection_gate:
                        previous=self._media_collection_choice
                        if previous is not None and not previous._used and (previous._closed or time.monotonic()-previous._issued>=60):
                            previous.close();self._media_collection_choice=None
                        destination=self._native_destination_choice
                        if destination is not None and not getattr(destination,'_committing',False) and (
                                destination.closed.is_set() or destination.clock()-destination.issued>=60):
                            destination.close();self._native_destination_choice=None
                        if self._media_collection_choice is not None or self._native_destination_choice is not None:raise TransferError('media_collection_native_choice_pending')
                choice=NativeCollectionFolderChoice(self,kind,version)
                if operation=='prepare':
                    consent=choice._expected.policy.sending
                    if (consent is None or consent.pairing_epoch!=choice._expected.policy.pairing_epoch
                            or not (consent.photos if kind=='images' else consent.videos)):
                        choice.close();raise TransferError('media_source_local_consent_required')
                try:page=choice.page()
                except BaseException:choice.close();raise
                self._media_collection_roots_state=roots_projection(choice._snapshot)
                if operation=='read':choice.close();return dict(self._media_collection_roots_state)
                with self._media_collection_gate:
                    if self._closed.is_set():choice.close();raise TransferError('file_desktop_connection_closed')
                    self._media_collection_choice=choice
                return page
            with self._media_collection_gate:
                choice=self._media_collection_choice
                if choice is None or choice.selection!=selection or choice._kind!=kind:
                    raise TransferError('media_collection_native_choice_changed')
            try:
                if (self._mapped_worker is not None or self._album_worker is not None or self._run is not None
                        or self._source_pending is not None or self._source_run is not None or self._media_sender is not None
                        or self._media_source is not None and self._media_source._prepared or self._collection_preparation_active()):
                    raise TransferError('file_desktop_album_worker_busy')
                result=choice.commit(path,witness)
                self._media_collection_roots_state=result
                return result
            finally:
                choice.close()
                with self._media_collection_gate:
                    if self._media_collection_choice is choice:self._media_collection_choice=None

    def native_backup_locations(self,media_type,*,operation='read',version=None,book_version=None,native_path=None):
        """Private native picker/preflight API; never a source-wire command.

        The preflight returns an opaque saved-book witness as well as selection
        CAS. A delayed folder dialog cannot apply a choice to another saved book.
        No peer file permission or synchronization action is produced here.
        """
        from hashlib import sha256
        from magnolie_media_backups import NativeMediaBackupLocations
        from magnolie_media_retention import NativeMediaRetention
        from magnolie_file_acceptance import NativeAcceptedDestination
        from magnolie_file_control import _hex
        if (media_type not in ('images','video') or operation not in ('read','choose','default')
                or (operation=='choose')!=(native_path is not None)
                or native_path is not None and (type(native_path) is not str or not native_path or len(native_path)>4096)
                or operation=='read' and (version is not None or book_version is not None)
                or operation!='read' and (not _hex(version) or not _hex(book_version))):
            raise TransferError('media_backup_native_request_invalid')
        with self._operation():
            expected=self._preferences.read();policy=expected.policy
            destination=(policy.destination if media_type=='images' else policy.videos.destination if policy.videos is not None else None) if policy else None
            if destination is None:raise TransferError('media_backup_default_required')
            directory=self._authority.binding.native_directory
            scope=sha256(canonical(dict(subject=self._preferences._subject,media_type=media_type))).hexdigest()
            def current():
                self._ready()
                if self._authority.current_peer() is None or self._preferences.read()!=expected:
                    raise TransferError('media_backup_native_owner_changed')
                return True
            with NativeMediaRetention(directory) as retention:
                with retention.permit(current) as permit:
                    if permit is None:raise TransferError('media_backup_current_saved_book_required')
                    saved=sha256(canonical(retention._read())).hexdigest()
                    if operation!='read' and book_version!=saved:raise TransferError('media_backup_saved_book_changed')
                    def owned():
                        current();permit.require_current();return True
                    with NativeMediaBackupLocations(directory,scope,owned) as locations:
                        snapshot=locations.read()
                        if operation!='read':
                            if self._album_worker is not None or self.desktop_snapshot().get('busy'):
                                raise TransferError('media_backup_native_worker_busy')
                            if snapshot.version!=version:raise TransferError('media_backup_locations_cas_conflict')
                            parent=NativeAcceptedDestination.capture(native_path) if operation=='choose' else None
                            snapshot=locations.choose(locations.issue_action(),snapshot,destination,parent)
                        owned()
                        return dict(version=snapshot.version,book_version=saved,is_default=snapshot.selected is None,
                            current_path=str(Path(snapshot.current(destination).path)/'Backup'),
                            sources=[dict(id=source_id,path=str(Path(parent.path)/'Backup')) for source_id,parent in locations.sources(destination)])

    def _source_command_authority(self, pending, clock):
        closing=pending.command.operation in ('run_status','cancel_run','end_run','end_album','resume_status','cancel_resume','end_resume')
        if not closing:
            if pending.native_constraint is not None:pending.native_constraint.require_current()
            if self._source_native_constraint is not None and (self._source_run is not None or pending.command.operation=='next_batch'):
                self._source_native_constraint.require_current()
        self._receiving_policy(closing=closing,
            media_type=self._command_receive_kind(pending.command.operation,pending.command.media_type))
        if pending.command.media_type=='video' and closing:
            owner=self._ended_batch if pending.command.operation=='end_album' else self._source_run
            if owner is None or owner.run_id!=pending.command.run_id or owner.media_type!='video':
                raise TransferError('file_desktop_video_source_owner_changed')
        elif (pending.command.media_type=='video' or pending.command.operation=='configure_videos' and pending.command.enabled):
            if (pending.command.media_type=='video' and pending.command.operation not in ('discover','catalog_page','request_read')
                    and not self._video_data_handlers_ready):
                raise TransferError('file_desktop_video_data_join_unavailable')
            scope=self._require_video_metadata_scope()
            if scope.version!=pending.video_policy_version:raise TransferError('file_desktop_video_policy_changed')
        if not self._controls.receiver_command_current(pending.ticket):
            raise TransferError('file_desktop_source_command_authority_changed')
        _body(pending.message, source_messages.REQUEST, clock())
        if pending.command.operation == 'resume_lookup':
            self._require_resume_lookup_selection()
        elif pending.command.operation == 'abandon_resume':
            self._require_resume_abandonment_intent()
        elif pending.command.operation == 'select_run':
            selected = self._selected_preview
            if (selected is None or self._source_run is None or self._source_run.run_id != selected.source_run_id
                    or self._selected_source_id is not None or self._offer is None
                    or pending.command.selection_manifest_sha256 != selected.manifest.fingerprint
                    or pending.command.selected_file_ids != selected.file_ids
                    or self._mappings.read() != selected.mapping_snapshot):
                raise TransferError('file_desktop_photo_selection_not_current')
        elif pending.command.operation in ('next_batch', 'end_album'):
            ended = self._require_ended_batch(require_more=pending.command.operation == 'next_batch')
            if pending.command.run_id != ended.run_id or pending.command.expected_version != ended.version:
                raise TransferError('file_desktop_batch_continuation_not_current')
        elif pending.command.operation in ('resume_run', 'resume_status', 'cancel_resume', 'offer_resume', 'resume_media_page', 'end_resume'):
            ending=pending.command.operation in ('cancel_resume','resume_status','end_resume')
            self._require_resume_lookup_selection(allow_source_run=True,
                allow_stopping_receiver=pending.command.operation in ('cancel_resume','resume_status'),allow_saved_receiver=ending,closing=ending)

    def _require_video_metadata_scope(self):
        if not self._authority.video_available():raise TransferError('file_desktop_video_metadata_unavailable')
        scope=self._preferences.read()
        if not scope.include_videos:raise TransferError('file_desktop_video_consent_unavailable')
        scope.policy.videos.destination.verify()
        if not self._authority.video_available():raise TransferError('file_desktop_video_metadata_unavailable')
        return scope

    def _command_receive_kind(self,operation,media_type):
        if operation=='configure':return 'images'
        if (operation in ('status','configure_videos') and self._media_support is not None
                and self._private_receive_kinds()==('video',)):
            return 'video'
        return media_type

    def _video_resume_closing_scope(self,selected):
        # Configuration-only comparison. Never install this as a data callback
        # or widen the separately owned checkpoint/close stack authority.
        snapshot=self._receiving_policy(closing=True);policy=snapshot.policy
        if (policy.videos is None or policy.videos.destination!=selected.job.accepted.destination
                or self._source_run is None or self._source_run.media_type!='video'
                or self._source_run.run_id!=self._resume_source_id):
            raise TransferError('file_desktop_video_resume_closing_scope_changed')
        binding=self._controls.binding(policy.videos.destination_token)
        if binding is None or binding!=selected.job.accepted.binding:
            raise TransferError('file_desktop_video_resume_closing_scope_changed')
        policy.videos.destination.verify()
        if self._preferences.read()!=snapshot or self._controls.binding(policy.videos.destination_token)!=binding:
            raise TransferError('file_desktop_video_resume_closing_scope_changed')
        return snapshot,policy.videos.destination,binding

    def _require_resume_lookup_selection(self, *, allow_source_run=False, allow_stopping_receiver=False, allow_saved_receiver=False,closing=False):
        selected = self._resume_lookup_selection
        video_closing=closing and selected is not None and selected.media_type=='video'
        if video_closing:snapshot,destination,binding=self._video_resume_closing_scope(selected)
        else:
            snapshot = self._receiving_policy()
            destination=self._receive_destination(snapshot,media_type=selected.media_type) if selected is not None else None
            binding=self._receive_binding() if selected is not None else None
        receiver = self._run
        stopping = (allow_stopping_receiver and receiver is not None and receiver.stop_requested.is_set()
                     and selected is not None and receiver.job == selected.job)
        saved=False
        if (allow_saved_receiver and receiver is not None and selected is not None and receiver.job==selected.job
                and receiver.saved_mapping_ready and receiver.request is None and receiver.receiver is not None):
            native=receiver.receiver
            if video_closing:
                if native._closed or native._failed:raise TransferError('file_desktop_video_resume_saved_owner_changed')
                native._index._require_end_worker(native._lease)
            else:native._require();native._index._require_receipt_worker(native._lease)
            saved=native._phase=='saved_locally' and native._index.saved_mapping_receipt() is not None
        if (selected is None or not video_closing and snapshot.version != selected.policy_version or receiver is not None and not (stopping or saved)
                or self._source_run is not None and (not allow_source_run or self._source_run.run_id != self._resume_source_id)
                or (self._source_run is None) != (self._resume_source_id is None)
                or self._source_status is None or self._source_status.version != selected.source_version
                or binding != selected.job.accepted.binding or destination != selected.job.accepted.destination
                or (self._catalog is None if video_closing else not self._open_catalog(allow_create=False))):
            raise TransferError('file_desktop_resume_lookup_not_current')
        current = next((job for job in self._catalog.jobs() if job.owner == selected.job.owner), None)
        if current != selected.job:
            raise TransferError('file_desktop_resume_original_job_changed')
        if not video_closing:selected.job.accepted.verify(self._receive_binding)
        return selected

    def request_resume_lookup(self, action, native_job_owner, *, media_type='images', clock=now_ms):
        """Explicit protected original-job selection; history is not a run grant."""
        self._take_action(action)
        source_messages._media_type(media_type)
        with self._operation():
            snapshot = self._receiving_policy()
            if self._source_pending is not None or self._run is not None or self._source_run is not None or self._offer is not None:
                raise TransferError('file_desktop_receive_run_held')
            if (self._source_status is None or self._source_status.repair_pending or not self._source_status.send_enabled_for(media_type)
                    or not self._source_status.associated):
                raise TransferError('file_desktop_source_status_required')
            if self._source_control_required is not None:
                witness = self._controls.remote_control_witness(); required = self._source_control_required
                if witness is None or witness[0] != required[0] or witness[1] <= required[1]:
                    raise TransferError('file_desktop_source_controls_pending')
            if not self._open_catalog(allow_create=False):
                raise TransferError('file_desktop_resume_unavailable')
            job = next((job for job in self._catalog.jobs() if job.owner == native_job_owner), None)
            if job is None:
                raise TransferError('file_desktop_resume_original_job_changed')
            if media_type=='video':
                if self._source_status.videos is None or not self._source_status.videos.enabled:
                    raise TransferError('file_desktop_video_source_not_configured')
                destination=self._receive_destination(snapshot,media_type='video')
                binding=self._receive_binding(media_type='video')
                if job.accepted.binding!=binding or job.accepted.destination!=destination:
                    raise TransferError('file_desktop_video_resume_original_scope_changed')
                # Inert protected metadata identifies the explicit original
                # selection; it cannot supply an old READ/source epoch grant.
                protection=self._authority.protection
                with self._catalog.inspect_jobs() as (parent,jobs):
                    if job not in jobs:raise TransferError('file_desktop_resume_original_job_changed')
                    with ProtectedTransferJobIndex(parent,job.accepted.manifest,job.accepted.binding,lambda:None,
                            protection.seal,protection.unseal,owner=job.owner,accepted=job.accepted) as index:
                        history=index.media_history
                        if history is None or history.media_type!='video':
                            raise TransferError('file_desktop_video_resume_original_media_required')
                if self._preferences.read()!=snapshot:raise TransferError('file_desktop_video_policy_changed')
            self._resume_lookup_selection = _NativeDesktopResumeLookup(job, snapshot.version, self._source_status.version,media_type)
            self._resume_history = None
            self._resume_abandonment = None
            self._require_resume_lookup_selection(); action.validate(self)
            manifest = job.accepted.manifest
            message = source_messages.create_command('resume_lookup', expected_version=self._source_status.version,
                source_id=manifest.source_id, transfer_id=manifest.transfer_id, manifest_sha256=manifest.fingerprint,
                media_type='video' if media_type=='video' else None,now=clock())
            command = source_messages.parse_command(message, now=clock())
            ticket = self._controls.receiver_command_ticket()
            self._source_pending = _NativeDesktopSourceCommand(ticket, message, command, self._controls.receiver_command_witness(ticket),
                video_policy_version=snapshot.version if media_type=='video' else None)
            self._source_control_required = None
            self._send_source_pending(clock, action)
            return message['message_id']

    def _require_resume_abandonment_intent(self):
        selected = self._require_resume_lookup_selection()
        state = self.receive_stop_state()
        stopped = self._stopped_receive_run
        ended = self._resume_end_confirmation
        history = self._resume_history
        if (state is None or state.state != 'stopped' or not state.io_ended or not state.checkpoint_committed
                or not state.resources_closed or stopped is None or stopped.job != selected.job
                or state.owner != selected.job.owner or stopped.receiver is None or not stopped.receiver._closed
                or ended is None or ended[0] != selected.job or not ended[1].run_ended
                or ended[1].run_id != state.source_run_id or history is None or history.phase != 'sealed'
                or history.remote_saved_history or history.attempt_phase is None
                or history.attempt_id is None or history.attempt_sha256 is None):
            raise TransferError('file_desktop_resume_abandonment_proof_required')
        protection = self._authority.protection
        original = NativeFileReceiveOperation.read_media_history(self._catalog, selected.job,
            self._receive_binding, protection.seal, protection.unseal)
        if original is None: raise TransferError('file_desktop_resume_media_history_required')
        self._verify_job_mapping_store(original)
        return selected, history, state

    def request_resume_abandonment(self, action, *, clock=now_ms):
        """Explicit current native intent; wire/history tokens alone cannot call it."""
        self._take_action(action)
        with self._operation():
            if self._source_pending is not None or self._offer is not None:
                raise TransferError('file_desktop_receive_run_held')
            selected, history, state = self._require_resume_abandonment_intent()
            action.validate(self)
            message = source_messages.create_command('abandon_resume', expected_version=self._source_status.version,
                run_id=state.source_run_id, original_job_id=history.job_id, original_job_version=history.job_version,
                attempt_id=history.attempt_id, attempt_sha256=history.attempt_sha256,
                media_type='video' if selected.media_type=='video' else None,now=clock())
            command = source_messages.parse_command(message, now=clock())
            ticket = self._controls.receiver_command_ticket()
            self._source_pending = _NativeDesktopSourceCommand(ticket, message, command, self._controls.receiver_command_witness(ticket),
                video_policy_version=selected.policy_version if selected.media_type=='video' else None)
            self._send_source_pending(clock, action)
            return message['message_id']

    def _send_source_pending(self, clock, action=None):
        pending = self._source_pending
        if pending is None:
            raise TransferError('file_desktop_source_command_not_current')
        self._source_command_authority(pending, clock)
        if action is not None:
            action.validate(self)
        self._channel.send(pending.message)
        self._source_command_authority(pending, clock)
        if action is not None:
            action.validate(self)
        pending.sent = True

    def _require_ended_batch(self, *, require_more=True):
        ended = self._ended_batch
        policy = self._receiving_policy(media_type=ended.media_type if ended is not None else None)
        if (ended is None or not ended.batched or (ended.batch_end is not False if require_more else ended.batch_end is True)
                or ended.state != 'canceled_held'
                or not ended.source_io_ended or self._run is not None or self._source_run is not None
                or self._selected_preview is not None or self._source_status is None
                or not self._source_status.send_enabled_for(ended.media_type) or not self._source_status.associated
                or self._source_status.version != ended.version or policy.version != self._ended_batch_policy):
            raise TransferError('file_desktop_batch_continuation_not_current')
        return ended

    def request_source(self, action, operation, *, enabled=None, kinds=(), album_id=None, desktop_choice=None,
            media_type=None, native_current=None, clock=now_ms, _preparation=None, _preparation_deadline=None, _first_policy=None):
        """One explicit native source command, not a personal queue or scheduler.
        Native receive consent/actual control echo may bootstrap source send-OFF.
        Exact remote catalog selections remain metadata, never an Android read grant.
        """
        self._take_action(action)
        if type(operation) is not str:raise TransferError('file_desktop_source_invalid_options')
        if native_current is not None and not callable(native_current):raise TransferError('media_incoming_native_operation_required')
        with self._operation():
            constraint=_NativeMediaOperationConstraint(native_current) if native_current is not None else None
            if constraint is not None:constraint.require_current()
            self._receiving_policy(closing=operation in ('run_status','cancel_run','end_run','end_album','resume_status','cancel_resume','end_resume'),
                media_type=self._command_receive_kind(operation,media_type))
            if self._source_pending is not None:
                raise TransferError('file_desktop_source_command_busy')
            if self._source_control_required is not None:
                witness = self._controls.remote_control_witness()
                required = self._source_control_required
                if witness is None or witness[0] != required[0] or witness[1] <= required[1]:
                    raise TransferError('file_desktop_source_controls_pending')
            options = {}
            follow=('run_status','cancel_run','offer_run','media_page','end_run','resume_status','cancel_resume','offer_resume','resume_media_page','end_resume')
            owner=self._source_run if operation in follow else self._ended_batch if operation in ('next_batch','end_album') else None
            if owner is not None:
                if media_type is not None and media_type!=owner.media_type:
                    raise TransferError('file_desktop_source_media_scope_changed')
                if owner.media_type=='video':media_type='video'
            if operation=='resume_run' and self._resume_lookup_selection is not None:
                selected_media=self._resume_lookup_selection.media_type
                if media_type is not None and media_type!=selected_media:raise TransferError('file_desktop_source_media_scope_changed')
                if selected_media=='video':media_type='video'
            if media_type is not None:
                source_messages._media_type(media_type)
                if operation not in source_messages.SCOPED_OPERATIONS:
                    raise TransferError('file_desktop_source_invalid_options')
                if media_type=='video' and operation not in ('discover','catalog_page','request_read'):
                    closing=operation in ('run_status','cancel_run','end_run','end_album','resume_status','cancel_resume','end_resume') and owner is not None
                    if (operation not in ('run','batch_run','next_batch','run_status','cancel_run','offer_run','media_page','end_run','end_album',
                            'resume_run','resume_status','cancel_resume','offer_resume','resume_media_page','end_resume')
                            or not closing and not self._video_data_handlers_ready):
                        raise TransferError('file_desktop_video_data_join_unavailable')
                options['media_type']=media_type
            if operation != 'status':
                if self._source_status is None or self._source_status.repair_pending:
                    raise TransferError('file_desktop_source_status_required')
                options['expected_version'] = self._source_status.version
            if _first_policy is not None:
                video_only=self._media_support is not None and self._private_receive_kinds()==('video',)
                starting_images=operation=='configure' and _first_policy.revision==0 and not video_only
                verifying_video=(operation=='configure_videos' and _first_policy.videos is not None
                    and (video_only and _first_policy.revision==0 and _first_policy.videos.revision==0
                         or _first_policy.associated and (_first_policy.enabled or video_only)
                         and (_first_policy.videos.revision==0 or _first_policy.videos.enabled)))
                if (_preparation is None or enabled is not True or self._source_status is not _first_policy
                        or not (starting_images or verifying_video)):
                    raise TransferError('media_first_receive_source_policy_changed')
            if operation not in ('configure','configure_videos') and (enabled is not None or kinds != ()):
                raise TransferError('file_desktop_source_invalid_options')
            if operation not in ('run', 'batch_run', 'resume_run') and (album_id is not None or desktop_choice is not None):
                raise TransferError('file_desktop_source_invalid_options')
            if operation == 'configure_videos':
                if (self._album_worker is not None or self._run is not None or self._source_run is not None or self._ended_batch is not None
                        and self._ended_batch.batch_end is not True):
                    raise TransferError('file_desktop_receive_run_held')
                if kinds!=():raise TransferError('file_desktop_source_invalid_options')
                options['enabled']=enabled
            elif operation == 'configure':
                if self._run is not None or self._source_run is not None:
                    raise TransferError('file_desktop_receive_run_held')
                options.update(enabled=enabled, kinds=kinds)
            elif operation in ('next_batch', 'end_album'):
                options['run_id'] = self._require_ended_batch(require_more=operation == 'next_batch').run_id
            elif operation in ('discover', 'request_read', 'run', 'batch_run', 'resume_run', 'catalog_page'):
                requested=media_type or 'images'
                if not self._source_status.associated or requested=='images' and not self._source_status.enabled:
                    raise TransferError('file_desktop_source_not_configured')
                if requested=='video' and (self._source_status.videos is None or not self._source_status.videos.enabled):
                    raise TransferError('file_desktop_video_source_not_configured')
                if operation == 'catalog_page':
                    if (self._source_catalog is None or self._source_catalog.next_cursor is None
                            or self._source_catalog.media_type!=requested):
                        raise TransferError('file_desktop_source_catalog_not_current')
                    options.update(catalog_id=self._source_catalog.catalog_id, after=self._source_catalog.next_cursor)
                elif operation in ('run', 'batch_run', 'resume_run'):
                    if self._run is not None or self._source_run is not None:
                        raise TransferError('file_desktop_receive_run_held')
                    album = self._source_albums.get(album_id)
                    if (album is None or self._source_catalog is None or self._source_catalog.media_type!=requested or type(desktop_choice) is not bool
                            or album.needs_choice and not desktop_choice):
                        raise TransferError('file_desktop_source_album_not_current')
                    options.update(catalog_id=self._source_catalog.catalog_id, album_id=album.album_id, desktop_choice=desktop_choice)
                    if operation == 'resume_run':
                        selected = self._require_resume_lookup_selection()
                        history = self._resume_history
                        repaired = (self._resume_abandonment is not None and history is not None
                            and self._resume_abandonment.job_id == history.job_id and self._resume_abandonment.job_version == history.job_version
                            and self._resume_abandonment.attempt_id == history.attempt_id and self._resume_abandonment.attempt_sha256 == history.attempt_sha256)
                        if history is None or history.phase != 'sealed' or history.remote_saved_history or history.attempt_phase is not None and not repaired:
                            raise TransferError('file_desktop_resume_history_requires_reconcile')
                        protection = self._authority.protection
                        original = NativeFileReceiveOperation.read_media_history(self._catalog, selected.job,
                            self._receive_binding, protection.seal, protection.unseal)
                        if original is None:
                            raise TransferError('file_desktop_resume_media_history_required')
                        self._verify_job_mapping_store(original)
                        options.update(original_job_id=history.job_id, original_job_version=history.job_version)
                        self._source_media_pages = (); self._source_media_entries = None; self._source_offer = None
            elif operation in ('run_status', 'cancel_run', 'offer_run', 'media_page', 'end_run', 'resume_status', 'cancel_resume', 'offer_resume', 'resume_media_page', 'end_resume'):
                if self._source_run is None:
                    raise TransferError('file_desktop_source_run_not_current')
                resumed = operation in ('resume_status', 'cancel_resume', 'offer_resume', 'resume_media_page', 'end_resume')
                if resumed != (self._resume_source_id is not None and self._source_run.run_id == self._resume_source_id):
                    raise TransferError('file_desktop_resume_source_owner_changed')
                if resumed:
                    ending=operation in ('cancel_resume','resume_status','end_resume')
                    self._require_resume_lookup_selection(allow_source_run=True,
                        allow_stopping_receiver=operation in ('cancel_resume','resume_status'),allow_saved_receiver=ending,closing=ending)
                stopped = self._receive_stop
                if (resumed and stopped is not None and stopped.source_run_id == self._resume_source_id
                        and operation in ('offer_resume', 'resume_media_page')):
                    raise TransferError('file_desktop_receive_stop_requested')
                if operation == 'end_resume' and (self._source_run.state != 'canceled_held' or not self._source_run.source_io_ended):
                    raise TransferError('file_desktop_resume_source_io_pending')
                if operation == 'end_run' and (self._run is not None or self._source_run.state != 'canceled_held'
                        or not self._source_run.source_io_ended):
                    raise TransferError('file_desktop_source_io_pending')
                if operation in ('offer_run', 'media_page', 'offer_resume', 'resume_media_page') and (self._run is not None or self._offer is not None
                        or self._source_run.state != 'snapshot_ready' or not self._source_run.source_io_ended
                        or self._source_run.version != self._source_status.version
                         or not self._source_status.send_enabled_for(self._source_run.media_type) or not self._source_status.associated):
                    raise TransferError('file_desktop_source_offer_not_ready')
                if operation in ('media_page', 'resume_media_page'):
                    after = self._source_media_pages[-1].next_cursor if self._source_media_pages else 0
                    if after is None:
                        raise TransferError('file_desktop_source_media_pages_complete')
                    options['after'] = after
                elif operation in ('offer_run', 'offer_resume') and self._source_media_pages and self._source_media_pages[-1].next_cursor is not None:
                    raise TransferError('file_desktop_source_media_pages_incomplete')
                if operation == 'offer_resume' and not self._source_media_pages:
                    raise TransferError('file_desktop_resume_media_history_required')
                options['run_id'] = self._source_run.run_id
            message = source_messages.create_command(operation, now=clock(), **options)
            if _preparation_deadline is not None:
                remaining=int((_preparation_deadline-time.monotonic())*1000)
                if remaining<1:raise TransferError('photo_sync_native_reply_timeout')
                message['expires_ms']=min(message['expires_ms'],message['created_ms']+remaining)
            command = source_messages.parse_command(message, now=clock())
            video_policy_version=None
            if (command.media_type=='video' and operation not in ('run_status','cancel_run','end_run','end_album','resume_status','cancel_resume','end_resume')
                    or operation=='configure_videos' and command.enabled):
                video_policy_version=self._require_video_metadata_scope().version
            ticket = self._controls.receiver_command_ticket()
            self._source_pending = _NativeDesktopSourceCommand(ticket, message, command, self._controls.receiver_command_witness(ticket),
                album_kind=album.kind if operation in ('run','batch_run','resume_run') else None,
                video_negotiated=self._authority.video_available(),video_policy_version=video_policy_version,native_constraint=constraint,
                preparation=_preparation)
            self._source_control_required = None
            self._send_source_pending(clock, action)
            return message['message_id']

    def retry_source_command(self, *, clock=now_ms):
        with self._operation():
            self._send_source_pending(clock)

    def _retire_receive_preparation(self, preparation):
        if self._closed.is_set():return
        with self._operation(incoming=True):
            pending=self._source_pending
            if pending is not None and pending.preparation is preparation:
                self._forget_receive_preparation(pending)

    def _forget_receive_preparation(self,pending):
        self._controls.finish_receiver_command(pending.ticket)
        self._source_pending=None
        self._retired_receive_preparation=(pending.command.request_id,pending.command.operation)

    def _receive_source_result(self, message, clock):
        pending = self._source_pending
        if message.get('kind') in (source_messages.RESULT,source_messages.CATALOG,source_messages.PERMISSION_RESULT):
            body=message.get('body')
            if type(body) is dict:
                reply=(body.get('request_id'),body.get('operation'))
                if reply==self._retired_receive_preparation:return
                if (pending is not None and pending.preparation is not None
                        and reply==(pending.command.request_id,pending.command.operation)):
                    try:pending.preparation()
                    except (TransferError,OSError,InvalidTag):
                        self._forget_receive_preparation(pending)
                        return
        if pending is None or not pending.sent:
            raise TransferError('file_desktop_source_result_not_requested')
        self._source_command_authority(pending, clock)
        command = pending.command
        at = clock()
        if command.operation in ('status', 'configure', 'configure_videos'):
            result = source_messages.parse_result(message, expected_request_id=command.request_id,
                expected_operation=command.operation,
                expect_videos=pending.video_negotiated and self._authority.video_available(),now=at)
            old = self._source_status
            if old is not None and (result.revision < old.revision or result.revision == old.revision
                    and (result.version, result.enabled, result.associated, result.kinds) != (old.version, old.enabled, old.associated, old.kinds)
                    or old.videos is not None and result.videos is not None and (result.videos.revision<old.videos.revision
                        or result.revision==old.revision and result.videos!=old.videos
                        or result.videos.revision==old.videos.revision and result.videos!=old.videos)):
                raise TransferError('file_desktop_source_status_rollback')
        elif command.operation in ('discover', 'catalog_page'):
            result = source_messages.parse_catalog(message, expected_request_id=command.request_id, expected_operation=command.operation,
                expected_version=command.expected_version, expected_catalog_id=command.catalog_id, expected_after=command.after,
                expected_media_type=command.media_type,now=at)
            if command.operation == 'catalog_page' and any(album.album_id in self._source_albums for album in result.albums):
                raise TransferError('file_desktop_source_duplicate_album')
        elif command.operation == 'request_read':
            result = source_messages.parse_permission_result(message, expected_request_id=command.request_id,
                expected_version=command.expected_version, expected_media_type=command.media_type,now=at)
        elif command.operation == 'abandon_resume':
            self._require_resume_abandonment_intent()
            result = source_messages.parse_resume_abandonment(message, command, now=at)
            if message['expires_ms'] > pending.message['expires_ms']:
                raise TransferError('file_desktop_resume_lookup_deadline_changed')
        elif command.operation == 'resume_lookup':
            selected = self._require_resume_lookup_selection()
            manifest = selected.job.accepted.manifest
            result = source_messages.parse_resume_history(message, expected_request_id=command.request_id,
                expected_version=command.expected_version, expected_source_id=manifest.source_id,
                expected_transfer_id=manifest.transfer_id, expected_manifest_sha256=manifest.fingerprint,
                expected_media_type=command.media_type,now=at)
            if message['expires_ms'] > pending.message['expires_ms']:
                raise TransferError('file_desktop_resume_lookup_deadline_changed')
        elif command.operation in ('media_page', 'resume_media_page'):
            first = self._source_media_pages[0] if self._source_media_pages else None
            resumed = command.operation == 'resume_media_page'
            original_manifest = self._require_resume_lookup_selection(allow_source_run=True).job.accepted.manifest if resumed else None
            result = parse_media_page(message, expected_request_id=command.request_id, expected_version=command.expected_version,
                expected_run_id=command.run_id, expected_after=command.after,
                expected_manifest_sha256=first.manifest_sha256 if first else original_manifest.fingerprint if resumed else None,
                expected_source_epoch=first.source_epoch if first else None, expected_operation=command.operation,
                expected_media_type=command.media_type,now=at)
            if message['expires_ms'] > pending.message['expires_ms']:
                raise TransferError('file_desktop_source_media_deadline_changed')
            if first is not None and (result.media_type, result.insertion_witness, result.total_files) != (
                    first.media_type, first.insertion_witness, first.total_files):
                raise TransferError('file_desktop_source_media_scope_changed')
            if self._source_run.batched and self._album_media_scope is not None and (
                    result.source_epoch, result.media_type, result.insertion_witness) != self._album_media_scope:
                raise TransferError('file_desktop_source_batch_scope_changed')
            known_files = {entry.file_id for page in self._source_media_pages for entry in page.entries}
            known_photos = {entry.photo_id for page in self._source_media_pages for entry in page.entries}
            if any(entry.file_id in known_files or entry.photo_id in known_photos for entry in result.entries):
                raise TransferError('file_desktop_source_duplicate_media')
            selected = self._selected_preview
            if selected is not None and self._selected_source_id == command.run_id:
                expected = {entry.file_id: entry for entry in selected.entries}
                if ((result.source_epoch, result.media_type, result.insertion_witness, result.total_files) !=
                        (selected.source_epoch, selected.media_type, selected.insertion_witness, len(selected.file_ids))
                        or any(expected.get(entry.file_id) != entry for entry in result.entries)):
                    raise TransferError('file_desktop_photo_selection_changed')
        else:
            result = source_messages.parse_run_result(message, expected_request_id=command.request_id, expected_operation=command.operation,
                expected_version=command.expected_version, expected_run_id=None if command.operation in ('select_run', 'next_batch') else command.run_id,
                expected_media_type=command.media_type,now=at)
            if command.operation in ('select_run', 'next_batch') and result.run_id == command.run_id:
                raise TransferError('file_desktop_photo_selection_owner_reused')
            old = self._source_run
            if old is not None and command.operation != 'end_run' and (
                    old.batched != result.batched or old.batched and old.batch_end is not None and old.batch_end != result.batch_end):
                raise TransferError('file_desktop_source_batch_scope_changed')
            if old is not None and old.run_id == result.run_id and (
                    old.source_io_ended and not result.source_io_ended
                    or old.state in ('cancel_pending', 'canceled_held') and result.state not in ('cancel_pending', 'canceled_held')
                    or old.state in ('failed_held', 'empty_ready') and result.state not in (old.state, 'canceled_held')):
                raise TransferError('file_desktop_source_run_state_rollback')
            if command.operation in ('offer_run', 'offer_resume'):
                self._correlate_source_offer(result, clock)
                if message['expires_ms'] > min(pending.message['expires_ms'], self._offer['expires_ms']):
                    raise TransferError('file_desktop_source_offer_correlation')
        self._source_command_authority(pending, clock)
        if (command.operation == 'resume_run' and self._receive_stop is not None
                and result.run_id == self._receive_stop.source_run_id):
            raise TransferError('file_desktop_resume_source_owner_ended')
        if command.operation in ('run','batch_run','resume_run') and pending.album_kind not in source_messages.KINDS:
            raise TransferError('file_desktop_source_album_kind_required')
        self._controls.finish_receiver_command(pending.ticket)
        self._source_pending = None
        if command.operation in ('status', 'configure', 'configure_videos'):
            if self._source_status is None or self._source_status.version != result.version:
                self._source_catalog = None
                self._source_albums = {}
                self._source_media_pages = ()
                self._source_media_entries = None
                self._resume_lookup_selection = self._resume_history = None
                self._ended_batch = self._ended_batch_policy = None
                self._album_media_scope = None
                self._source_album_kind = None
            self._source_status = result
            if (command.operation == 'configure' or command.operation=='configure_videos' and old is not None
                    and old.revision==0 and result.associated and not result.enabled and result.send_enabled_for('video')):
                # The phone changes native send state in this transaction and
                # writes its updated controls after the metadata reply. That
                # reply alone cannot authorize a following source command.
                self._source_control_required = pending.remote_witness
        elif command.operation in ('discover', 'catalog_page'):
            if command.operation == 'discover':
                self._source_albums = {}
            self._source_catalog = result
            self._source_albums.update((album.album_id, album) for album in result.albums)
        elif command.operation == 'end_run':
            self._ended_batch = self._source_run if self._source_run.batched else None
            self._ended_batch_policy = self._receiving_policy().version if self._ended_batch is not None else None
            self._source_run = self._source_offer = None
            self._offer = self._offer_binding = self._offer_policy_version = None
            self._source_media_pages = (); self._source_media_entries = None
            self._selected_preview = self._selected_source_id = None
            if self._ended_batch is None or self._ended_batch.batch_end is True:self._source_album_kind=None
        elif command.operation == 'end_album':
            self._ended_batch = self._ended_batch_policy = self._album_media_scope = None
            self._source_album_kind=None
        elif command.operation == 'end_resume':
            self._resume_end_confirmation = (self._resume_lookup_selection.job, result)
            self._resume_ended_manifest = self._resume_lookup_selection.job.accepted.manifest.fingerprint
            self._source_run = self._source_offer = self._resume_source_id = None
            self._resume_lookup_selection = self._resume_history = None
            self._offer = self._offer_binding = self._offer_policy_version = None
            self._source_media_pages = (); self._source_media_entries = None
            self._source_album_kind=None
        elif command.operation == 'select_run':
            self._source_run = result
            self._selected_source_id = result.run_id
            self._offer = self._offer_binding = self._offer_policy_version = self._source_offer = None
            self._source_media_pages = (); self._source_media_entries = None
        elif command.operation in ('run', 'batch_run', 'next_batch', 'run_status', 'cancel_run', 'offer_run', 'resume_run', 'resume_status', 'cancel_resume', 'offer_resume'):
            self._source_run = result  # Canceled/snapshot-ready still do not release a native whole run.
            if command.operation in ('run','batch_run','resume_run') or command.operation=='next_batch' and pending.native_constraint is not None:
                self._source_native_constraint=pending.native_constraint
            if command.operation in ('run', 'batch_run', 'next_batch', 'resume_run'):
                self._ended_batch = self._ended_batch_policy = None
                if command.operation != 'next_batch':
                    self._album_media_scope = None
                if command.operation!='next_batch':self._source_album_kind=pending.album_kind
            if command.operation == 'resume_run': self._resume_source_id = result.run_id
            if (command.operation in ('cancel_run', 'cancel_resume') and result.state == 'canceled_held' and result.source_io_ended
                    and self._run is not None and self._run.stop_requested.is_set()
                    and self._receive_stop is not None and self._receive_stop.source_run_id == result.run_id):
                self._run.stop_barrier_confirmed = True
            if command.operation in ('offer_run', 'offer_resume'):
                self._source_offer = result
            elif result.state != 'snapshot_ready':
                self._source_offer = None
                self._source_media_pages = ()
                self._source_media_entries = None
        elif command.operation in ('media_page', 'resume_media_page'):
            self._source_media_pages += (result,)
            if self._source_run.batched:
                self._album_media_scope = (result.source_epoch, result.media_type, result.insertion_witness)
        elif command.operation == 'resume_lookup':
            self._resume_history = result  # Historical hint only; no receive/run/READ authority.
        elif command.operation == 'abandon_resume':
            self._resume_abandonment = result  # Exact explicitly confirmed history, never a READ/run grant.
        self._source_result = result

    def _take_action(self, action):
        if type(action) is not NativePhotoDestinationAction:
            raise TransferError('file_desktop_native_action_required')
        action.consume(self)

    def _receiving_policy(self,*,closing=False,media_type=None):
        self._ready()
        if not self._data_handlers_ready:
            raise TransferError('file_desktop_data_handlers_unavailable')
        snapshot = self._preferences.read()
        kind=media_type or (self._run.media_type if self._run is not None else
            self._source_run.media_type if self._source_run is not None else None)
        if (snapshot.policy is None or not snapshot.associated
                or not (snapshot.policy.enabled and snapshot.destination_available
                        or kind=='video' and snapshot.independent_video_available and self._media_support is not None
                        and self._video_data_handlers_ready and (closing or self._media_support.supports(self._channel)))):
            raise TransferError('file_desktop_receive_consent_unavailable')
        if not closing and self._run is not None and snapshot.version != self._run.policy_version:
            raise TransferError('file_desktop_receive_policy_changed')
        return snapshot

    def _receive_destination(self,snapshot,*,media_type='images'):
        source_messages._media_type(media_type)
        if media_type=='images':
            if not snapshot.policy.enabled or not snapshot.destination_available:
                raise TransferError('file_desktop_receive_consent_unavailable')
            return snapshot.policy.destination
        if not self._video_data_handlers_ready:raise TransferError('file_desktop_video_data_join_unavailable')
        scope=self._require_video_metadata_scope()
        if scope.version!=snapshot.version:raise TransferError('file_desktop_video_policy_changed')
        return scope.policy.videos.destination

    def _receive_binding(self,*,media_type=None):
        if media_type is not None:source_messages._media_type(media_type)
        active=self._run.media_type if self._run is not None else self._source_run.media_type if self._source_run is not None else None
        owned=active or (self._resume_lookup_selection.media_type if self._resume_lookup_selection is not None else None)
        if self._run is not None and self._source_run is not None and self._source_run.media_type!=owned:
            raise TransferError('file_desktop_source_media_scope_changed')
        if media_type is not None and active is not None and media_type!=active:
            raise TransferError('file_desktop_source_media_scope_changed')
        media_type=media_type or owned or 'images'
        checkpoint=self._checkpoint_binding_owner
        if checkpoint is not None and checkpoint[1]==threading.get_ident() and media_type=='video':
            return self._owned_video_checkpoint_binding(checkpoint[0])
        checkpoint_owned=(checkpoint is not None and checkpoint[1]==threading.get_ident()
            and checkpoint[0] is self._run and self._run.stop_requested.is_set())
        if not checkpoint_owned:
            constraint=self._run.native_constraint if self._run is not None else self._source_native_constraint if self._source_run is not None else None
            if constraint is not None:constraint.require_current()
        snapshot = self._receiving_policy(media_type=media_type)
        destination=self._receive_destination(snapshot,media_type=media_type)
        token=snapshot.policy.destination_token if media_type=='images' else snapshot.policy.videos.destination_token
        if media_type=='video' and token==snapshot.policy.destination_token:
            raise TransferError('file_desktop_video_destination_token_aliased')
        binding = self._controls.binding(token)
        if binding is None:
            raise TransferError('file_desktop_receive_controls_not_agreed')
        if media_type=='video':
            destination.verify()
            if self._require_video_metadata_scope()!=snapshot:raise TransferError('file_desktop_video_policy_changed')
        self._ready()
        if self._mutation_action is not None:
            self._mutation_action.validate(self)
        return binding

    def _owned_video_checkpoint_binding(self,run):
        """Exact drained owner on the checkpoint/close stack only, never READ.

        Derive current base transport authority and current protected destination;
        the accepted historical binding is compared, never returned as a grant.
        """
        state=self._receive_stop
        if (self._checkpoint_binding_owner is None or self._checkpoint_binding_owner[0] is not run
                or self._checkpoint_binding_owner[1]!=threading.get_ident() or self._run is not run
                or not run.stop_requested.is_set() or run.media_type!='video' or run.job is None
                or state is None or state.state!='pending' or state.owner!=run.job.owner
                or self._source_run is None or self._source_run.media_type!='video'
                or self._source_run.run_id!=state.source_run_id
                or run.request is not None and run.request_output_started and not run.stop_barrier_confirmed):
            raise TransferError('file_desktop_video_checkpoint_owner_changed')
        self._ready();snapshot=self._preferences.read()
        policy=snapshot.policy
        if (policy is None or not snapshot.associated
                or not (policy.enabled and snapshot.destination_available
                        or policy.video_only_receive and snapshot.independent_video_available and self._media_support is not None)
                or policy.videos is None or policy.videos.destination!=run.accepted.destination):
            raise TransferError('file_desktop_video_checkpoint_scope_changed')
        binding=self._controls.binding(policy.videos.destination_token)
        if binding is None or binding!=run.accepted.binding:
            raise TransferError('file_desktop_video_checkpoint_scope_changed')
        policy.videos.destination.verify();self._ready()
        if self._preferences.read()!=snapshot or self._controls.binding(policy.videos.destination_token)!=binding:
            raise TransferError('file_desktop_video_checkpoint_scope_changed')
        return binding

    def _observe_offer(self, message, clock):
        snapshot = self._receiving_policy()
        binding = self._receive_binding()
        manifest = validate_offer(message, binding.sender_id, binding.receiver_id, now=clock())
        selected = self._selected_preview
        if selected is not None and self._source_run is not None and self._source_run.run_id == self._selected_source_id:
            expected_files = tuple(file for file in selected.manifest.files if file.id in selected.file_ids)
            if (manifest.files != expected_files or manifest.source_id == selected.manifest.source_id
                    or manifest.transfer_id == selected.manifest.transfer_id):
                raise TransferError('file_desktop_photo_selection_changed')
        if self._source_run is None and manifest.fingerprint == self._resume_ended_manifest:
            raise TransferError('file_desktop_resume_source_owner_ended')
        if clock() >= message['expires_ms']:
            raise TransferError('file_desktop_offer_expired')
        if self._run is not None:
            raise TransferError('file_desktop_receive_run_held')
        if self._source_run is not None:
            pending = self._source_pending
            expected_operation = 'offer_resume' if self._resume_source_id is not None else 'offer_run'
            if expected_operation == 'offer_resume':
                selected = self._require_resume_lookup_selection(allow_source_run=True)
                if manifest != selected.job.accepted.manifest:
                    raise TransferError('file_desktop_resume_original_manifest_changed')
            if (pending is None or not pending.sent or pending.command.operation != expected_operation
                    or pending.command.run_id != self._source_run.run_id):
                raise TransferError('file_desktop_source_offer_not_requested')
            self._source_command_authority(pending, clock)
            if message['expires_ms'] > pending.message['expires_ms']:
                raise TransferError('file_desktop_source_offer_correlation')
        frozen = canonical(message)
        if self._offer is not None and canonical(self._offer) != frozen:
            raise TransferError('file_desktop_offer_already_pending')
        if self._offer is not None and (self._offer_binding != binding or self._offer_policy_version != snapshot.version):
            raise TransferError('file_desktop_offer_authority_changed')
        if self._receiving_policy().version != snapshot.version:
            raise TransferError('file_desktop_offer_authority_changed')
        media_entries = correlate_media_pages(self._source_media_pages, manifest) if self._source_media_pages else None
        self._offer = strict_json(frozen)  # Detach mutable dispatcher/wire input.
        self._offer_binding = binding
        self._offer_policy_version = snapshot.version
        self._source_media_entries = media_entries

    def _correlate_source_offer(self, result, clock):
        binding = self._receive_binding()
        if (self._offer is None or self._offer['message_id'] != result.offer_id
                or binding != self._offer_binding or self._receiving_policy().version != self._offer_policy_version):
            raise TransferError('file_desktop_source_offer_correlation')
        manifest = validate_offer(self._offer, binding.sender_id, binding.receiver_id, now=clock())
        if manifest.fingerprint != result.manifest_sha256 or clock() >= self._offer['expires_ms']:
            raise TransferError('file_desktop_source_offer_correlation')

    def _require_source_offer(self, clock):
        snapshot = self._receiving_policy()
        if snapshot.direction != 'phone_to_desktop':
            raise TransferError('file_desktop_reverse_handlers_unavailable')
        media_type=self._source_run.media_type if self._source_run is not None else 'images'
        if media_type=='video':
            if not self._video_data_handlers_ready:raise TransferError('file_desktop_video_data_join_unavailable')
            self._require_video_metadata_scope()
        if (media_type=='video' or snapshot.include_videos) and (
                self._source_run is None or not self._source_media_pages or self._source_media_entries is None):
            raise TransferError('file_desktop_source_media_not_correlated')
        if snapshot.separate_own_recordings and (self._source_album_kind not in source_messages.KINDS
                or self._source_media_entries is None or self._source_run is None):
            raise TransferError('file_desktop_source_album_kind_required')
        if snapshot.separate_animations and self._source_media_entries is None:
            raise TransferError('file_desktop_source_media_not_correlated')
        if self._source_media_pages:
            if self._offer is None or self._source_media_pages[0].media_type != media_type:
                raise TransferError('file_desktop_media_target_routing_unavailable')
            binding = self._receive_binding()
            manifest = validate_offer(self._offer, binding.sender_id, binding.receiver_id, now=clock())
            if self._source_media_entries != correlate_media_pages(self._source_media_pages, manifest):
                raise TransferError('file_desktop_source_media_not_correlated')
        if self._source_run is not None:
            if (self._source_pending is not None or self._source_offer is None
                    or self._source_run.state != 'snapshot_ready'
                    or self._source_run.run_id != self._source_offer.run_id
                    or self._source_run.version != self._source_offer.version
                    or self._source_status is None or self._source_status.version != self._source_offer.version):
                raise TransferError('file_desktop_source_offer_not_confirmed')
            self._correlate_source_offer(self._source_offer, clock)

    def _require_unmapped_media(self, *, resume_owner=None):
        """Historical association wins over current target settings.

        This only fences new admission. It neither proves first use after lost
        restart metadata nor implements reconciliation or mapping recovery.
        """
        if self._source_run is not None and not self._source_media_pages:
            raise TransferError('file_desktop_source_media_history_required')
        if self._source_media_pages:
            policy=self._receiving_policy().policy
            if policy.mapping_store is None or policy.job_catalog is None:
                raise TransferError('file_desktop_media_storage_bootstrap_required')
        self._verify_expected_mapping_store()
        before, _ = self._mappings.lookup(())
        if before.revision and not before.associated:
            raise TransferError('file_desktop_photo_mapping_reassociation_required')
        if not self._source_media_pages:
            if before.count:
                raise TransferError('file_desktop_photo_mapping_media_required')
            return self._require_unreserved_media_history(resume_owner)
        page = self._source_media_pages[0]
        entries = self._source_media_entries
        if entries is None:
            raise TransferError('file_desktop_source_media_not_correlated')
        parents=self._version_admission_parents(resume_owner)
        for offset in range(0, len(entries), 128):
            associations = tuple(PhotoMappingAssociation(page.source_epoch, entry.photo_id, page.media_type)
                                 for entry in entries[offset:offset+128])
            current, records = self._mappings.lookup(associations)
            if current != before:
                raise TransferError('file_desktop_photo_mapping_changed')
            if parents and resume_owner is None and (self._selected_source_id!=self._source_run.run_id
                    or self._selected_preview.mapping_snapshot!=before):
                raise TransferError('file_desktop_photo_version_not_current')
            for association,record in zip(associations,records):
                parent=parents.get(association.photo_id)
                if record is not None and (parent is None or parent!=record.protected_record_sha256):
                    raise TransferError('file_desktop_photo_mapping_requires_reconcile')
                if parent is not None and record is None:raise TransferError('file_desktop_photo_version_not_current')
        return self._require_unreserved_media_history(resume_owner,version_parents=parents)

    def _version_admission_parents(self,resume_owner):
        if resume_owner is None:
            return dict(self._selected_preview.version_parents) if self._selected_preview is not None else {}
        if not self._open_catalog(allow_create=False):return {}
        job=next((job for job in self._catalog.jobs() if job.owner==resume_owner),None)
        if job is None or job.accepted.binding!=self._receive_binding():
            raise TransferError('file_desktop_resume_original_job_changed')
        protection=self._authority.protection
        history=NativeFileReceiveOperation.read_media_history(self._catalog,job,self._receive_binding,
            protection.seal,protection.unseal)
        self._verify_job_mapping_store(history)
        return dict(history.version_parents) if history is not None else {}

    def review_pending_photos(self, action, *, clock=now_ms):
        """Compare the fresh phone manifest with original saves and current PC
        bytes BEFORE requesting downloads. Never adopt a same-hash unknown file,
        reopen a stage, overwrite an edit or turn absence into deletion evidence.
        """
        self._take_action(action)
        with self._operation(), ExitStack() as media:
            if self._run is not None or self._offer is None:
                raise TransferError('file_desktop_offer_not_current')
            self._require_source_offer(clock)
            if not self._source_media_pages or self._source_media_entries is None:
                raise TransferError('file_desktop_source_media_history_required')
            require_activity=media.enter_context(self._saved_media_activity(action=action))
            comparison=media.enter_context(self._relocation_comparison(require_activity))
            return self._review_pending_photos_locked(clock,require_activity,comparison)

    def _review_pending_photos_locked(self,clock,require_activity,comparison):
        from magnolie_photo_plan import (NativePhotoAssociation, NativePhotoBaseline, NativePhotoObservation,
            PhotoContentWitness, compare_photo)
        from magnolie_photo_review import NativePhotoReview, NativePhotoReviewItem
        if not self._source_media_pages or self._source_media_entries is None:
            raise TransferError('file_desktop_source_media_history_required')
        def observe_binding():
            require_activity()
            return self._receive_binding()
        self._verify_expected_mapping_store()
        binding = self._receive_binding()
        manifest = validate_offer(self._offer, binding.sender_id, binding.receiver_id, now=clock())
        first = self._source_media_pages[0]
        associations = tuple(PhotoMappingAssociation(first.source_epoch, entry.photo_id, first.media_type)
            for entry in self._source_media_entries)
        contents=tuple((file.sha256,file.size) for file in manifest.files)
        snapshot, records = self._mappings.lookup(associations,contents=contents,_review=True)
        if not snapshot.associated:
            raise TransferError('file_desktop_photo_mapping_reassociation_required')
        items = []
        if not self._open_catalog(allow_create=False):
            raise TransferError('file_desktop_media_storage_bootstrap_required')
        protection = self._authority.protection
        with self._catalog.inspect_jobs() as (parent, jobs):
            owners = {job.owner: job for job in jobs}
            def review_version(file,entry,mapping):
                require_activity()
                job = owners.get(mapping.job_owner)
                if job is None or job.accepted.binding != binding or mapping.destination != job.accepted.destination:
                    raise TransferError('file_desktop_photo_review_original_job_required')
                job.accepted.verify(self._receive_binding)
                with ProtectedTransferJobIndex(parent, job.accepted.manifest, binding, self._receive_binding,
                        protection.seal, protection.unseal, owner=job.owner, accepted=job.accepted) as index:
                    with index._locked():
                        evidence = index.saved_mapping_receipt(); history = index.media_history
                        if evidence is None or history is None:
                            raise TransferError('file_desktop_saved_recovery_complete_evidence_required')
                        if job.saved_mapping_sha256 is not None:
                            from hashlib import sha256
                            if sha256(canonical(evidence.wire())).hexdigest() != job.saved_mapping_sha256:
                                raise TransferError('file_desktop_saved_mapping_receipt_changed')
                        self._verify_job_mapping_store(history); self._mappings.verify_checkpoint(evidence.store)
                        linked = next((item for item in evidence.entries if item.file_id == mapping.source_file_id), None)
                        receipt = next((item for item in index.saved_receipts() if item.file_id == mapping.source_file_id), None)
                        if (linked is None or receipt is None or linked.photo_id != entry.photo_id
                                or history.source_epoch != first.source_epoch or history.media_type != first.media_type
                                or linked.mapping_record_sha256 != mapping.protected_record_sha256
                                or linked.saved_receipt_sha256 != mapping.receipt_sha256
                                or receipt.protected_record_sha256 != mapping.receipt_sha256
                                or receipt.relative_path != mapping.relative_path or receipt.file_key != mapping.file_key
                                or receipt.parent_keys != mapping.parent_keys or receipt.sha256 != mapping.saved_sha256
                                or receipt.size != mapping.saved_size):
                            raise TransferError('file_desktop_saved_mapping_receipt_changed')
                        desktop = comparison.observe(mapping, job.accepted, receipt, observe_binding)
                        association = NativePhotoAssociation(binding, first.source_epoch, entry.photo_id, mapping.protected_record_sha256)
                        baseline = NativePhotoBaseline(association, PhotoContentWitness(receipt.sha256, receipt.size), receipt.protected_record_sha256)
                        phone = NativePhotoObservation('present', PhotoContentWitness(file.sha256, file.size),
                            insertion_proven=first.insertion_witness)
                        decision = compare_photo(association, baseline, phone, desktop.observation)
                        if index.saved_mapping_receipt() != evidence or receipt not in index.saved_receipts():
                            raise TransferError('file_desktop_saved_recovery_evidence_changed')
                        return decision.kind

            for file,entry,(head,previous) in zip(manifest.files,self._source_media_entries,records):
                if head is None:
                    require_activity()
                    comparison.require_unmapped(PhotoMappingAssociation(first.source_epoch,entry.photo_id,first.media_type))
                    items.append(NativePhotoReviewItem(file.id,entry.photo_id,'new_photo'))
                    continue
                # Close each job index before opening the next. A previous
                # match can avoid a duplicate, never replace the latest baseline.
                prior=review_version(file,entry,previous) if previous is not None else None
                kind=review_version(file,entry,head)
                owner=head.job_owner
                if kind=='unsupported_desktop_replace':
                    if previous is None:
                        kind='copy_phone_version'
                    else:
                        owner=previous.job_owner
                        # An edited old copy does not prove that the returning
                        # bytes are still present. Neither recreate nor credit it.
                        kind='pause_unknown' if prior=='keep_local_edit' else prior
                items.append(NativePhotoReviewItem(file.id,entry.photo_id,kind,owner,
                    head.protected_record_sha256 if kind=='copy_phone_version' else None))
            if self._catalog.jobs() != jobs or self._mappings.lookup(associations,contents=contents,_review=True) != (snapshot, records):
                raise TransferError('file_desktop_photo_mapping_changed')
        require_activity()
        if clock() >= self._offer['expires_ms']:
            raise TransferError('file_desktop_offer_expired')
        return NativePhotoReview(manifest.fingerprint, tuple(items))

    def pending_photo_resume_candidate(self,action,*,clock=now_ms):
        """One exact pending original whose entire membership is in this scan.

        Fresh album metadata is a filter, NOT a READ or stage-reopen grant. The
        source must still perform its real original-job lookup and renewal.
        """
        self._take_action(action)
        with self._operation():
            self._require_source_offer(clock)
            if self._run is not None or not self._source_media_pages or self._source_media_entries is None:
                raise TransferError('file_desktop_photo_resume_not_current')
            if not self._open_catalog(allow_create=False):return None
            binding=self._receive_binding();first=self._source_media_pages[0]
            manifest=validate_offer(self._offer,binding.sender_id,binding.receiver_id,now=clock())
            current={entry.photo_id:(entry,file) for entry,file in zip(self._source_media_entries,manifest.files)}
            protection=self._authority.protection
            candidates=[]
            with self._catalog.inspect_jobs() as (parent,jobs):
                events=self._catalog._registry.attempts(jobs) if self._catalog._registry is not None else ()
                for job in jobs:
                    if job.cache_retirement_sha256 is not None or job.accepted.binding!=binding:continue
                    with ProtectedTransferJobIndex(parent,job.accepted.manifest,binding,self._receive_binding,
                            protection.seal,protection.unseal,owner=job.owner,accepted=job.accepted) as index:
                        history=index.media_history
                        if history is None:raise TransferError('file_desktop_photo_job_history_required')
                        if (history.source_epoch,history.media_type)!=(first.source_epoch,first.media_type):continue
                        overlap=set(current)&{entry.photo_id for entry in history.entries}
                        if not overlap:continue
                        if index.saved_mapping_receipt() is not None:continue
                        if len(overlap)!=len(history.entries):
                            raise TransferError('file_desktop_photo_resume_album_membership_unproven')
                        for entry,file in zip(history.entries,job.accepted.manifest.files):
                            live,now=current[entry.photo_id]
                            if (live.media_kind,now.sha256,now.size)!=(entry.media_kind,file.sha256,file.size):
                                raise TransferError('file_desktop_photo_resume_source_changed')
                        last=next((value for value,_ in reversed(events) if value['owner']==job.owner),None)
                        if last is None or last['operation']!='closed':
                            raise TransferError('file_receive_publication_repair_required')
                        if job.accepted.destination!=self._receive_destination(self._receiving_policy(),media_type=first.media_type):
                            raise TransferError('file_desktop_photo_resume_destination_changed')
                        candidates.append(job)
            if len(candidates)>1:raise TransferError('file_desktop_photo_resume_ambiguous')
            action.validate(self);self._receive_binding()
            return candidates[0] if candidates else None

    def select_pending_new_photos(self, action, *, clock=now_ms, include_versions=False):
        """Select fresh native downloads, optionally preserving changed versions.
        Known photos retain their individual historical targets and local edits;
        a version intent retains the exact previous mapping, never a replace flag.
        """
        if type(include_versions) is not bool:raise TransferError('file_desktop_native_version_choice_required')
        reviewed = self.review_pending_photos(action, clock=clock)
        with self._operation():
            action.validate(self)
            if (self._run is not None or self._resume_source_id is not None or self._source_pending is not None
                    or self._source_run is None or self._source_run.state != 'snapshot_ready' or not self._source_run.source_io_ended
                    or self._selected_preview is not None):
                raise TransferError('file_desktop_photo_selection_not_current')
            self._require_source_offer(clock)
            binding = self._receive_binding()
            manifest = validate_offer(self._offer, binding.sender_id, binding.receiver_id, now=clock())
            if manifest.fingerprint != reviewed.manifest_sha256:
                raise TransferError('file_desktop_photo_selection_not_current')
            ids = tuple(sorted(item.file_id for item in reviewed.items
                if item.decision == 'new_photo' or include_versions and item.decision=='copy_phone_version'))
            if not ids:
                return None  # Explicit no-download review, not a Saved receipt.
            first = self._source_media_pages[0]
            entries = tuple(entry for entry in self._source_media_entries if entry.file_id in ids)
            self._selected_preview = _NativeDesktopPhotoSelection(manifest, self._source_run.run_id, ids, entries,
                first.source_epoch, first.media_type, first.insertion_witness, self._mappings.read(),
                tuple(sorted((item.photo_id,item.prior_mapping_sha256) for item in reviewed.items
                    if include_versions and item.decision=='copy_phone_version')))
            message = source_messages.create_command('select_run', expected_version=self._source_status.version,
                run_id=self._source_run.run_id, manifest_sha256=manifest.fingerprint, file_ids=list(ids), now=clock(),
                **({'media_type': 'video'} if first.media_type == 'video' else {}))
            command = source_messages.parse_command(message, now=clock())
            ticket = self._controls.receiver_command_ticket()
            self._source_pending = _NativeDesktopSourceCommand(ticket, message, command, self._controls.receiver_command_witness(ticket),
                video_negotiated=self._authority.video_available(),
                video_policy_version=self._require_video_metadata_scope().version if first.media_type == 'video' else None)
            self._send_source_pending(clock, action)
            return message['message_id']

    def _require_unreserved_media_history(self,resume_owner,*,version_parents=None):
        # Job anchors precede publication/mapping. Their absence/corruption is
        # not evidence of first use or permission to reserve another copy.
        if not self._open_catalog(allow_create=False):return ()
        peer=self._authority.current_peer()
        if peer is None:raise TransferError('file_desktop_native_authority_changed')
        wanted=set()
        if self._source_media_pages:
            first=self._source_media_pages[0]
            wanted={(first.source_epoch,entry.photo_id,first.media_type) for entry in self._source_media_entries}
        video_epochs={photo:epoch for epoch,photo,media in wanted if media=='video'}
        protection=self._authority.protection
        with self._catalog.inspect_jobs() as (parent,jobs):
            for job in jobs:
                self._ready()
                binding=job.accepted.binding
                if (binding.sender_id!=peer.peer_id or binding.sender_identity_sha256!=peer.identity_sha256
                        or job.owner==resume_owner):continue
                try:
                    # Historical metadata only: no target verification, source
                    # READ renewal, stage worker or publication is authorized.
                    with ProtectedTransferJobIndex(parent,job.accepted.manifest,binding,lambda:None,
                            protection.seal,protection.unseal,owner=job.owner,accepted=job.accepted) as index:
                        history=index.media_history
                        changed_video_epoch=bool(history is not None and history.media_type=='video' and any(
                            entry.photo_id in video_epochs and video_epochs[entry.photo_id]!=history.source_epoch
                            for entry in history.entries))
                        matching={(history.source_epoch,entry.photo_id,history.media_type) for entry in history.entries}&wanted if history else set()
                        versions=version_parents or {}
                        if not changed_video_epoch and matching and all(photo in versions for _,photo,_ in matching):
                            self._verify_completed_mapping_job(index,job,history)
                            continue
                except Exception as error:
                    raise TransferError('file_desktop_photo_job_repair_pending') from error
                self._ready()
                if changed_video_epoch:
                    # Video off/on renews source epoch but not native media IDs.
                    # An old accepted anchor is not first use in the new scope,
                    # even when a caller offers version-parent hints. Metadata
                    # inspection above supplies no historical READ authority.
                    raise TransferError('file_desktop_video_source_reassociation_required')
                if history is None:
                    if wanted:raise TransferError('file_desktop_photo_job_history_required')
                    continue # Limited generic legacy file path, not media readiness.
                if not wanted:raise TransferError('file_desktop_photo_job_media_required')
                if any((history.source_epoch,entry.photo_id,history.media_type) in wanted for entry in history.entries):
                    raise TransferError('file_desktop_photo_job_requires_reconcile')
            return jobs

    def _verify_completed_mapping_job(self,index,job,history):
        """An older fully saved version is history, never a receive reservation."""
        from hashlib import sha256
        from magnolie_photo_mapping_receipt import SavedPhotoMappingReceipt
        evidence=index.saved_mapping_receipt()
        if (job.saved_mapping_sha256 is None or evidence is None
                or sha256(canonical(evidence.wire())).hexdigest()!=job.saved_mapping_sha256):
            raise TransferError('file_desktop_photo_version_original_job_held')
        associations=tuple(PhotoMappingAssociation(history.source_epoch,entry.photo_id,history.media_type) for entry in history.entries)
        _,records=self._mappings.lookup_saved(associations,tuple(entry.saved_receipt_sha256 for entry in evidence.entries))
        receipts=index.saved_receipts()
        if any(record is None for record in records) or SavedPhotoMappingReceipt.capture(
                job.accepted,history,job.owner,receipts,records,evidence.store)!=evidence:
            raise TransferError('file_desktop_saved_mapping_receipt_changed')
        self._verify_job_mapping_store(history);self._mappings.verify_checkpoint(evidence.store)

    def _verify_expected_mapping_store(self):
        snapshot=self._receiving_policy()
        witness=snapshot.policy.mapping_store
        if witness is not None:
            return self._mappings.checkpoint(witness)

    def _verify_job_mapping_store(self,history):
        witness=self._receiving_policy().policy.mapping_store
        checkpoint=history.mapping_store if history is not None else None
        if (checkpoint is None)!=(witness is None):
            raise TransferError('file_desktop_job_mapping_checkpoint_required')
        if checkpoint is not None:
            if checkpoint.witness!=witness:raise TransferError('file_desktop_job_mapping_store_changed')
            self._mappings.verify_checkpoint(checkpoint)

    def _open_catalog(self, *, allow_create=True):
        snapshot=self._receiving_policy()
        if snapshot.policy.job_catalog is not None:self._verify_catalog_witness(snapshot.policy.job_catalog)
        if self._catalog is None:
            parent = Path(self._authority.binding.native_directory)
            try:
                (parent/ProtectedTransferJobCatalog.NAME).lstat()
                create = False
            except FileNotFoundError:
                if not allow_create:
                    return False
                create = True
            protection = self._authority.protection
            self._receive_binding()
            self._catalog = ProtectedTransferJobCatalog(parent, self._authority.identity,
                protection.seal, protection.unseal, create=create)
        return True

    def native_receive_jobs(self):
        """Existing jobs only, under freshly agreed current native consent.
        No source reauthorization, worker start, reservation or implicit resume.
        """
        with self._operation():
            snapshot = self._receiving_policy()
            binding = self._receive_binding()
            if not self._open_catalog(allow_create=False):
                return ()
            jobs = tuple(job for job in self._catalog.jobs()
                         if job.accepted.binding == binding and job.accepted.destination == snapshot.policy.destination)
            self._receive_binding()
            return jobs

    def _publication_gate(self, binding, mutation):
        if self._run is not None and self._run.stop_requested.is_set():
            raise TransferError('file_desktop_receive_stop_requested')
        action = self._mutation_action
        if action is None:
            raise TransferError('file_desktop_native_publication_action_required')
        if self._receive_binding() != binding:
            raise TransferError('file_desktop_native_authority_changed')
        self._verify_expected_mapping_store()
        if self._run is not None and self._run.receiver is not None:
            self._verify_job_mapping_store(self._run.receiver._index.media_history)
        action.validate(self)
        if self._run is not None and self._run.stop_requested.is_set():
            raise TransferError('file_desktop_receive_stop_requested')
        result = mutation()
        if self._run is not None and self._run.stop_requested.is_set():
            raise TransferError('file_desktop_receive_stop_requested')
        if self._receive_binding() != binding:
            raise TransferError('file_desktop_native_authority_changed')
        action.validate(self)
        return result

    def _send_data(self, message, clock, *, action=None, on_output=None):
        run = self._run
        if run is not None and run.stop_requested.is_set():
            raise TransferError('file_desktop_receive_stop_requested')
        self._receive_binding()
        self._ready()
        if action is not None:
            action.validate(self)
        if clock() >= message['expires_ms']:
            raise TransferError('file_desktop_output_expired')
        with self._receive_stop_gate:
            if run is not None and run.stop_requested.is_set():
                raise TransferError('file_desktop_receive_stop_requested')
            if on_output is not None: on_output()
        self._channel.send(message)
        if run is not None and run.stop_requested.is_set():
            raise TransferError('file_desktop_receive_stop_requested')
        self._receive_binding()
        if action is not None:
            action.validate(self)
        if clock() >= message['expires_ms']:
            raise TransferError('file_desktop_output_expired')

    def accept_pending_offer(self, action, offer_id, *, clock=now_ms):
        """Native I/O-lane admission only; no UI-thread work or implicit run."""
        self._take_action(action)
        with self._operation(), ExitStack() as media:
            if self._run is not None or self._offer is None or self._offer['message_id'] != offer_id:
                raise TransferError('file_desktop_offer_not_current')
            self._require_source_offer(clock)
            selection=self._selected_preview
            comparison=None
            if self._source_media_pages:
                activity=media.enter_context(self._saved_media_activity(action=action))
                comparison=media.enter_context(self._relocation_comparison(activity))
                if selection is not None and selection.version_parents:
                    reviewed=self._review_pending_photos_locked(clock,activity,comparison)
                    if (tuple(sorted((item.photo_id,item.prior_mapping_sha256) for item in reviewed.items
                            if item.decision=='copy_phone_version'))!=selection.version_parents
                            or any(item.decision not in ('new_photo','copy_phone_version') for item in reviewed.items)):
                        raise TransferError('file_desktop_photo_version_review_changed')
            observed_jobs=self._require_unmapped_media()
            snapshot = self._receiving_policy()
            binding = self._receive_binding()
            if binding != self._offer_binding or snapshot.version != self._offer_policy_version:
                raise TransferError('file_desktop_offer_authority_changed')
            manifest = validate_offer(self._offer, binding.sender_id, binding.receiver_id, now=clock())
            if clock() >= self._offer['expires_ms']:
                raise TransferError('file_desktop_offer_expired')
            media_type=self._source_run.media_type if self._source_run is not None else 'images'
            destination=self._receive_destination(snapshot,media_type=media_type)
            # This is only routing for fresh correlated entries, not authority
            # to rearrange already received originals or to classify provenance.
            entries={entry.file_id:entry for entry in self._source_media_entries} if snapshot.separate_animations else {}
            capture=snapshot.separate_own_recordings and self._source_album_kind=='camera'
            targets={file.id:grouped_media_path(file.path,
                animation=snapshot.separate_animations and entries[file.id].media_kind=='animation',capture=capture)
                for file in manifest.files}
            parents=selection.version_parents if selection is not None else ()
            if parents:
                from magnolie_photo_mappings import photo_version_path
                first=self._source_media_pages[0];by_file={entry.file_id:entry for entry in self._source_media_entries}
                for file in manifest.files:
                    photo_id=by_file[file.id].photo_id
                    if photo_id in dict(parents):
                        association=PhotoMappingAssociation(first.source_epoch,photo_id,first.media_type)
                        _,(original,)=self._mappings.lookup((association,))
                        if original is None or original.destination!=destination:
                            raise TransferError('file_desktop_photo_version_destination_changed')
                        targets[file.id]=photo_version_path(association,file)
            accepted = NativeAcceptedTransfer.capture(manifest, binding, targets,
                destination.path, self._receive_binding)
            if accepted.destination != destination:
                raise TransferError('file_desktop_original_destination_changed')
            history = NativeMediaHistory.capture(accepted,self._source_media_pages,
                mapping_store=self._verify_expected_mapping_store(),version_parents=parents) if self._source_media_pages else None
            self._verify_job_mapping_store(history)
            if comparison is not None:
                self._verify_relocation_outputs(accepted,history,comparison)
                comparison.require_current()
            action.validate(self)
            self._run = _NativeDesktopReceiveRun(snapshot.version, accepted,native_constraint=self._source_native_constraint,
                media_type=self._source_run.media_type if self._source_run is not None else 'images')
            self._mutation_action = action
            try:
                self._open_catalog()
                self._receive_binding(); action.validate(self)
                if clock() >= self._offer['expires_ms']:
                    raise TransferError('file_desktop_offer_expired')
                protection = self._authority.protection
                self._run.receiver = NativeFileReceiveOperation.accept(self._catalog, accepted,
                    self._receive_binding, protection.seal, protection.unseal, self._publication_gate,media_history=history,
                    expected_jobs=observed_jobs)
                self._run.job = self._run.receiver.job
                self._selected_preview = self._selected_source_id = None
                self._run.acceptance = self._run.receiver.acceptance_message(self._offer, now=clock())
                if comparison is not None:comparison.require_current()
                else:action.validate(self)
                self._send_data(self._run.acceptance, clock, action=action)
                self._run.acceptance_sent = True
                return self._run.receiver.progress()
            except NativeReceiveStartError as error:
                self._run.job = error.job  # Reservation/cache stay held for recovery.
                raise
            finally:
                self._mutation_action = None

    def retry_acceptance(self, *, clock=now_ms):
        with self._operation():
            run = self._require_receiver()
            if run.acceptance is None:
                raise TransferError('file_desktop_acceptance_repair_pending')
            self._send_data(run.acceptance, clock)
            if run.stop_requested.is_set(): raise TransferError('file_desktop_receive_stop_requested')
            run.acceptance_sent = True

    def resume_pending_offer(self, action, offer_id, native_job_owner, *, clock=now_ms):
        """Exact current offer + existing native reservation, never bytes/totals.
        Restores verified checkpoint/staged bytes without recreating publication
        authority. Phone restart READ renewal must be proved separately there.
        """
        self._take_action(action)
        with self._operation(), ExitStack() as media:
            if self._run is not None or self._offer is None or self._offer['message_id'] != offer_id:
                raise TransferError('file_desktop_offer_not_current')
            if self._source_run is not None and self._source_run.media_type=='video' and (
                    self._resume_source_id!=self._source_run.run_id or self._resume_lookup_selection is None
                    or self._resume_lookup_selection.media_type!='video'):
                raise TransferError('file_desktop_video_original_resume_join_unavailable')
            if self._resume_source_id is not None:
                selected = self._require_resume_lookup_selection(allow_source_run=True)
                if native_job_owner != selected.job.owner:
                    raise TransferError('file_desktop_resume_original_job_changed')
            self._require_source_offer(clock)
            activity=media.enter_context(self._saved_media_activity(action=action)) if self._source_media_pages else None
            comparison=media.enter_context(self._relocation_comparison(activity)) if activity is not None else None
            observed_jobs=self._require_unmapped_media(resume_owner=native_job_owner)
            snapshot = self._receiving_policy()
            binding = self._receive_binding()
            if binding != self._offer_binding or snapshot.version != self._offer_policy_version:
                raise TransferError('file_desktop_offer_authority_changed')
            manifest = validate_offer(self._offer, binding.sender_id, binding.receiver_id, now=clock())
            if clock() >= self._offer['expires_ms'] or not self._open_catalog(allow_create=False):
                raise TransferError('file_desktop_resume_unavailable')
            current_jobs=self._catalog.jobs()
            if current_jobs!=observed_jobs:raise TransferError('file_desktop_photo_job_history_changed')
            job = next((job for job in current_jobs if job.owner == native_job_owner), None)
            destination=self._receive_destination(snapshot,media_type=self._source_run.media_type if self._source_run is not None else 'images')
            if (job is None or job.accepted.manifest != manifest or job.accepted.binding != binding
                    or job.accepted.destination != destination):
                raise TransferError('file_desktop_resume_not_current')
            job.accepted.verify(self._receive_binding)
            action.validate(self)
            protection = self._authority.protection
            original = NativeFileReceiveOperation.read_media_history(self._catalog,job,self._receive_binding,
                protection.seal,protection.unseal)
            self._verify_job_mapping_store(original)
            if original is not None or self._source_media_pages:
                if original is None or not self._source_media_pages:
                    raise TransferError('file_desktop_resume_media_history_required')
                current = NativeMediaHistory.capture(job.accepted,self._source_media_pages)
                if (original.source_epoch,original.media_type,original.entries) != (current.source_epoch,current.media_type,current.entries):
                    raise TransferError('file_desktop_resume_media_association_changed')
                self._verify_relocation_outputs(job.accepted,original,comparison)
                if original.version_parents:
                    self._compare_version_parents(job.accepted.binding,original,comparison)
            if comparison is not None:comparison.require_current()
            else:action.validate(self)
            self._run = _NativeDesktopReceiveRun(snapshot.version, job.accepted, job=job,native_constraint=self._source_native_constraint,
                media_type=self._source_run.media_type if self._source_run is not None else 'images',
                resume_source_run_id=self._resume_source_id)
            self._run.receiver = NativeFileReceiveOperation.resume(self._catalog, job, self._receive_binding,
                protection.seal, protection.unseal, self._publication_gate)
            if self._run.stop_requested.is_set(): raise TransferError('file_desktop_receive_stop_requested')
            self._run.acceptance = self._run.receiver.acceptance_message(self._offer, now=clock())
            if comparison is not None:comparison.require_current()
            else:action.validate(self)
            self._send_data(self._run.acceptance, clock, action=action)
            if self._run.stop_requested.is_set(): raise TransferError('file_desktop_receive_stop_requested')
            self._run.acceptance_sent = True
            return self._run.receiver.progress()

    def _require_receiver(self, *, allow_stopping=False):
        self._receive_binding()
        if self._run is None or self._run.receiver is None:
            raise TransferError('file_desktop_receive_repair_pending')
        if self._run.stop_requested.is_set() and not allow_stopping:
            raise TransferError('file_desktop_receive_stop_requested')
        return self._run

    def request_next_chunk(self, *, clock=now_ms):
        with self._operation():
            run = self._require_receiver()
            if not run.acceptance_sent:
                raise TransferError('file_desktop_acceptance_not_sent')
            if run.request is None or clock() >= run.request['expires_ms']:
                run.request = run.receiver.next_chunk_request_message(now=clock())
                run.request_sent = False
                run.request_output_started = False
            if run.request is None:
                return None  # No missing bytes is not publication/save/sync END.
            self._send_data(run.request, clock, on_output=lambda:setattr(run, 'request_output_started', True))
            if run.stop_requested.is_set(): raise TransferError('file_desktop_receive_stop_requested')
            run.request_sent = True
            return strict_json(canonical(run.request))

    def _receive_chunk(self, message, clock):
        request_id = message.get('body', {}).get('request_id') if type(message.get('body')) is dict else None
        stopped = self._stopped_receive_run
        if stopped is not None and stopped.last_request is not None and request_id == stopped.last_request['message_id']:
            data = bytearray(parse_chunk(message, stopped.last_request, stopped.accepted, self._receive_binding, now=clock()))
            try:
                if stopped.last_chunk_sha256 is None or message['body']['data_sha256'] != stopped.last_chunk_sha256:
                    raise TransferError('file_desktop_stopped_chunk_changed')
            finally:
                data[:] = b'\x00' * len(data)  # Verified old duplicate, no stage reopen or data authority.
            return
        run = self._require_receiver(allow_stopping=True)
        duplicate = run.last_request is not None and request_id == run.last_request['message_id']
        request = run.last_request if duplicate else run.request
        draining = (run.stop_requested.is_set() and run.request_output_started and request is not None
                    and request_id == request['message_id'])
        if request is None or not duplicate and not run.request_sent and not draining:
            raise TransferError('file_desktop_chunk_not_requested')
        run.receiver.receive_chunk_message(message, request, now=clock())
        self._receive_binding()
        checked = clock()
        if checked >= request['expires_ms'] or checked >= message['expires_ms']:
            raise TransferError('file_desktop_chunk_expired_during_native_io')
        if not duplicate:
            run.last_request = request
            run.last_chunk_sha256 = message['body']['data_sha256']
            run.request = None
            run.request_sent = False
            run.request_output_started = False

    def receive_progress(self):
        with self._operation():
            return self._require_receiver().receiver.progress()

    @contextmanager
    def _saved_media_activity(self, *, run=None, action=None):
        """Pin the shared media lane to the native receive owner, not a wire flag."""
        def current():
            if run is None:self._receive_binding()
            elif self._require_receiver() is not run:
                raise TransferError('file_desktop_receive_owner_changed')
            if action is not None:action.validate(self)
            return True
        if run is not None and run.receiver._index.media_history is None:
            yield current  # Legacy receiver: no managed media mapping.
            return
        from magnolie_media_retention import NativeMediaRetention
        with NativeMediaRetention(self._authority.binding.native_directory) as retention:
            with retention.activity(current) as lease:
                if lease is None:raise TransferError('file_desktop_media_activity_busy')
                yield lease

    def observe_saved_photo(self, file_id):
        """Native read-only conflict input; no wire/UI or deletion authority."""
        with self._operation():
            run = self._require_receiver()
            with self._saved_media_activity(run=run) as current:
                result = run.receiver.observe_saved_photo(file_id)
                current()
                return result

    @contextmanager
    def _relocation_comparison(self, require_activity):
        from magnolie_media_relocation_journal import ProtectedMediaRelocationJournal
        from magnolie_media_relocation_owner import ProtectedRelocationOwner, RelocationComparison
        require_activity()
        with (closing(ProtectedRelocationOwner(self._authority)) as owner,
              closing(ProtectedMediaRelocationJournal(self._authority)) as journal):
            view=RelocationComparison(owner,journal,require_activity,self._mappings)
            yield view
            view.require_current()

    def publish_received(self, action, *, clock=now_ms):
        """Explicit native publication/readback only. Never overwrites a target;
        changed versions use separate immutable targets, not an in-place replace.
        """
        self._take_action(action)
        with self._operation(), ExitStack() as media:
            run = self._require_receiver()
            if not run.acceptance_sent:
                raise TransferError('file_desktop_acceptance_not_sent')
            current=media.enter_context(self._saved_media_activity(run=run,action=action))
            self._mutation_action = action
            try:
                current()
                self._verify_version_parent_targets(run,current)
                run.receiver.publish_completed()
                current()
                run.receiver.commit_saved_receipts()
                self._commit_saved_media(run, action=action)
                run.saved_mapping_ready=run.receiver._index.saved_mapping_receipt() is not None
                confirmation = run.receiver.saved_receipt_message(now=clock())
                current()
                self._send_data(confirmation, clock, action=action)
                return run.receiver.progress()  # Local save != whole-sync END/quota release.
            finally:
                self._mutation_action = None

    def _verify_version_parent_targets(self,run,require_activity):
        """A PC edit during download is still a conflict, not a new baseline.

        Only read the protected original target; publication always uses another
        no-replace path. Never change, rename or lock the user's original file.
        """
        history=run.receiver._index.media_history
        if history is None:return
        with self._relocation_comparison(require_activity) as comparison:
            self._verify_relocation_outputs(run.accepted,history,comparison)
            if history.version_parents:self._compare_version_parents(run.accepted.binding,history,comparison)

    @staticmethod
    def _verify_relocation_outputs(accepted,history,comparison):
        parents={photo for photo,_ in history.version_parents};targets=dict(accepted.targets)
        for entry in history.entries:
            if entry.photo_id not in parents:
                association=PhotoMappingAssociation(history.source_epoch,entry.photo_id,history.media_type)
                comparison.require_unmapped(association)
            comparison.require_unreserved_output(accepted.destination,targets[entry.file_id])

    def _compare_version_parents(self,binding,history,comparison):
        protection=self._authority.protection
        with self._catalog.inspect_jobs() as (parent,jobs):
            owners={job.owner:job for job in jobs}
            for photo,expected in history.version_parents:
                association=PhotoMappingAssociation(history.source_epoch,photo,history.media_type)
                _,(mapping,)=self._mappings.lookup((association,))
                if mapping is None or mapping.protected_record_sha256!=expected:
                    raise TransferError('file_desktop_photo_version_parent_changed')
                original=owners.get(mapping.job_owner)
                if original is None or original.accepted.binding!=binding:
                    raise TransferError('file_desktop_photo_version_parent_changed')
                with ProtectedTransferJobIndex(parent,original.accepted.manifest,original.accepted.binding,self._receive_binding,
                        protection.seal,protection.unseal,owner=original.owner,accepted=original.accepted) as index:
                    self._verify_completed_mapping_job(index,original,index.media_history)
                    receipt=next((receipt for receipt in index.saved_receipts() if receipt.file_id==mapping.source_file_id),None)
                    if receipt is None:raise TransferError('file_desktop_photo_version_parent_changed')
                    observed=comparison.observe(mapping,original.accepted,receipt,self._receive_binding).observation
                    if (observed.state!='present' or not observed.managed
                            or (observed.content.sha256,observed.content.size)!=(mapping.saved_sha256,mapping.saved_size)):
                        raise TransferError('file_desktop_photo_version_parent_edited')
            self._receive_binding()

    def _commit_saved_media(self, run, *, action=None):
        # Use the original protected job anchor, never the current wire cache.
        self._verify_expected_mapping_store()
        history = run.receiver._index.media_history
        self._verify_job_mapping_store(history)
        if history is None:
            if self._source_media_pages:
                raise TransferError('file_desktop_saved_media_history_required')
            return  # Limited legacy photo fixture, not media-feature readiness.
        if action is not None:
            action.validate(self)
        self._receive_binding()
        existing=run.receiver._index.saved_mapping_receipt()
        if existing is None:
            snapshot,records=self._mappings.commit_saved_history(self._mappings.issue_action(),self._mappings.read(),run.receiver)
            checkpoint=self._mappings.checkpoint(self._mappings._store_witness())
            if checkpoint.version!=snapshot.version:
                raise TransferError('file_desktop_saved_mapping_checkpoint_changed')
            run.receiver._index.commit_saved_mapping(records,checkpoint,run.receiver._lease)
        else:
            _,records=self._mappings.lookup_saved(tuple(PhotoMappingAssociation(history.source_epoch,entry.photo_id,history.media_type)
                for entry in history.entries),tuple(entry.saved_receipt_sha256 for entry in existing.entries))
            if (any(record is None for record in records)
                    or tuple(record.protected_record_sha256 for record in records)!=tuple(entry.mapping_record_sha256 for entry in existing.entries)):
                raise TransferError('file_desktop_saved_mapping_receipt_changed')
            self._mappings.verify_checkpoint(existing.store)
        if run.receiver._index.saved_mapping_receipt() is None:
            raise TransferError('file_desktop_saved_mapping_receipt_required')
        self._receive_binding()
        if action is not None:
            action.validate(self)

    def send_saved_confirmation(self, *, clock=now_ms):
        """Retry historical protected receipts without re-publication or overwrite."""
        with self._operation():
            run = self._require_receiver()
            if not run.acceptance_sent:
                raise TransferError('file_desktop_acceptance_not_sent')
            with self._saved_media_activity(run=run) as current:
                self._commit_saved_media(run)
                message = run.receiver.saved_receipt_message(now=clock())
                current()
                self._send_data(message, clock)

    def finish_saved_receive(self, action, *, retire_cache=False):
        """Close a fully saved native receiver, retaining original history/quota.
        This is local completion only, not proof that the phone saw the message.
        """
        if type(retire_cache) is not bool:
            raise TransferError('file_desktop_native_cache_choice_required')
        self._take_action(action)
        with self._operation(), ExitStack() as media:
            run = self._require_receiver()
            if run.resume_source_run_id is not None:
                ended=self._resume_end_confirmation
                if (self._resume_source_id is not None or ended is None or ended[0]!=run.job
                        or ended[1].run_id!=run.resume_source_run_id or not ended[1].run_ended
                        or not ended[1].source_io_ended):
                    raise TransferError('file_desktop_resume_source_end_required')
            current=media.enter_context(self._saved_media_activity(run=run,action=action))
            self._commit_saved_media(run, action=action)
            evidence = run.receiver._index.saved_mapping_receipt()
            if evidence is None:
                raise TransferError('file_desktop_saved_recovery_complete_evidence_required')
            backup_history = run.receiver._index.media_history
            progress = run.receiver.checkpoint()
            if progress.verified_bytes != progress.total_bytes or progress.checkpoint_verified_bytes != progress.total_bytes:
                raise TransferError('file_desktop_saved_receive_incomplete')
            current()
            if retire_cache:
                run.job = self._catalog.retire_saved_cache(run.receiver)
                action.validate(self)
            try:
                run.receiver.close()
            except Exception as error:
                self._cleanup_error = type(error).__name__
                raise
            action.validate(self); self._receive_binding()
            if self._album_worker is not None and self._desktop_session is not None:
                history = backup_history
                if history is not None:
                    for entry in history.entries:
                        proof = next((value for value in evidence.entries if value.file_id == entry.file_id), None)
                        if proof is None:raise TransferError('file_desktop_saved_mapping_receipt_changed')
                        self._album_worker._backup_versions.add((PhotoMappingAssociation(history.source_epoch,entry.photo_id,history.media_type),
                            proof.mapping_record_sha256))
            self._run = None
            self._offer = self._offer_binding = self._offer_policy_version = None
            return progress  # Never a remote ACK, baseline reset or quota cleanup.

    def set_future_animation_layout(self,action,*,separate,historical_choice,_layout_stop=None):
        return self._set_future_layout(action,'animation',separate,historical_choice,_layout_stop)

    def set_future_capture_layout(self,action,*,separate,historical_choice,_layout_stop=None):
        return self._set_future_layout(action,'capture',separate,historical_choice,_layout_stop)

    def _require_layout_idle(self):
        if (self._album_worker is not None or self._run is not None or self._source_pending is not None
                or self._source_run is not None or self._offer is not None
                or self._mapped_worker is not None or self._media_sender is not None
                or (self._media_source is not None and self._media_source._prepared) or self._collection_preparation_active()):
            raise TransferError('file_desktop_receive_already_active')

    def _set_future_layout(self,action,kind,separate,historical_choice,layout_stop=None):
        self._take_action(action)
        with self._operation():
            self._require_layout_idle()
            binding=self._receive_binding();before=self._preferences.read()
            setter=self._preferences.set_animation_layout if kind=='animation' else self._preferences.set_capture_layout
            def current():
                # The inner action must not renew the original choice. The
                # preferences gate is held at commit: do not reenter it via
                # _receive_binding here. Keep the full readback below.
                action.validate(self)
                self._ready();self._require_layout_idle()
                return True
            changed=setter(self._preferences.issue_action(_native_current=current),before,
                separate=separate,historical_choice=historical_choice,_layout_stop=layout_stop)
            action.validate(self)
            if self._receive_binding()!=binding:raise TransferError('photo_preferences_authority_changed')
            return changed

    def inspect_special_folder_origin(self,action,association,mapping_sha256):
        """Authenticate the original job behind one current mapping, not a move permit."""
        from magnolie_photo_destination import special_folder_origin
        if type(association) is not PhotoMappingAssociation:
            raise TransferError('photo_grouping_original_job_required')
        self._take_action(action)
        with self._operation():
            if (self._album_worker is not None or self._run is not None or self._source_pending is not None
                    or self._source_run is not None or self._offer is not None or self._mapped_worker is not None):
                raise TransferError('file_desktop_receive_already_active')
            policy=self._receiving_policy();kind=association.media_type
            binding=self._receive_binding(media_type=kind);destination=self._receive_destination(policy,media_type=kind)
            snapshot,(mapping,)=self._mappings.lookup((association,))
            if (not snapshot.associated or mapping is None or mapping.protected_record_sha256!=mapping_sha256
                    or mapping.destination!=destination or not self._open_catalog(allow_create=False)):
                raise TransferError('photo_grouping_original_job_required')
            protection=self._authority.protection
            with self._catalog.inspect_jobs() as (parent,jobs):
                job=next((candidate for candidate in jobs if candidate.owner==mapping.job_owner),None)
                if (job is None or job.accepted.binding!=binding or job.accepted.destination!=destination
                        or job.saved_mapping_sha256 is None):
                    raise TransferError('photo_grouping_original_job_required')
                with ProtectedTransferJobIndex(parent,job.accepted.manifest,binding,lambda:self._receive_binding(media_type=kind),
                        protection.seal,protection.unseal,owner=job.owner,accepted=job.accepted) as index:
                    history=index.media_history
                    if history is None:raise TransferError('photo_grouping_original_job_required')
                    self._verify_completed_mapping_job(index,job,history)
                    result=special_folder_origin(job.accepted,history,mapping)
                if self._catalog.jobs()!=jobs:raise TransferError('photo_grouping_original_job_changed')
            if (self._mappings.lookup((association,))!=(snapshot,(mapping,)) or self._receiving_policy()!=policy
                    or self._receive_binding(media_type=kind)!=binding):
                raise TransferError('photo_grouping_original_job_changed')
            action.validate(self)
            return result

    def _discover_gif_relocation_page(self,action,*,after=None,expected=None,limit=8):
        """Private native candidate page; discover without accepting or moving."""
        if type(limit) is not int or not 1<=limit<=16:
            raise TransferError('photo_relocation_invalid_selection')
        return self._preview_gif_relocation_selection(action,None,_folder_plan=True,_discovery=(after,expected,limit))

    def _preview_gif_merge(self,action,choices,destination):
        """Only explicit native choices; no discovery, folder plan or policy change."""
        return self._preview_gif_relocation_selection(action,choices,_merge=True,_destination=destination)

    def _gif_reservations(self,destination,records,snapshot,jobs,current):
        from magnolie_media_relocation_record import _GifReservations
        guard=_GifReservations(destination,records)
        def mapping(record):
            return guard.add(record.destination,record.relative_path,record.parent_keys)
        current()
        if self._mappings._inspect_native_history(mapping)!=snapshot:
            raise TransferError('photo_relocation_confirmation_changed')
        protection=self._authority.protection
        with self._catalog.inspect_jobs() as (parent,observed):
            if observed!=jobs:raise TransferError('photo_relocation_confirmation_changed')
            for job in jobs:
                current();accepted=job.accepted
                for _,path in accepted.targets:guard.add(accepted.destination,path)
                # Historical reads only. Even a partially saved job may have
                # parent witnesses absent from the mapping store.
                with ProtectedTransferJobIndex(parent,accepted.manifest,accepted.binding,lambda:None,
                        protection.seal,protection.unseal,owner=job.owner,accepted=accepted) as index:
                    for receipt in index.saved_receipts():
                        guard.add(accepted.destination,receipt.relative_path,receipt.parent_keys)
        guard.check(current);current()
        return guard

    def _preview_gif_relocation_selection(self,action,choices,*,_with_evidence=False,_folder_plan=False,
            _discovery=None,_merge=False,_destination=None):
        """Freeze an exact native selection, without prompting or persisting it."""
        from magnolie_file_control import _hex
        from magnolie_media_relocation_journal import ProtectedMediaRelocationJournal
        from magnolie_media_relocation_owner import ProtectedRelocationOwner
        from magnolie_media_relocation_record import (MediaRelocationRecord, bind_gif_relocation_folder_plan, bind_relocation_selection,
            GifMergeSelection, preview_original_gif_relocation)
        from magnolie_file_acceptance import NativeAcceptedDestination
        if (type(_merge) is not bool or (_merge and (_folder_plan or _discovery is not None
                or type(_destination) is not NativeAcceptedDestination)) or (not _merge and _destination is not None)):
            raise TransferError('photo_relocation_invalid_selection')
        if _discovery is None and (type(choices) is not tuple or not 1<=len(choices)<=128
                or any(type(choice) is not tuple or len(choice)!=2 or type(choice[0]) is not PhotoMappingAssociation
                    or choice[0].media_type!='images' or not _hex(choice[1]) for choice in choices)
                or len({choice[0] for choice in choices})!=len(choices)):
            raise TransferError('photo_relocation_invalid_selection')
        self._take_action(action)
        with self._operation():
            self._require_layout_idle()
            with (closing(ProtectedRelocationOwner(self._authority)) as owner,
                    closing(ProtectedMediaRelocationJournal(self._authority)) as journal):
                policy=self._receiving_policy();binding=self._receive_binding(media_type='images')
                destination=self._receive_destination(policy,media_type='images')
                book=owner.saved_book_version()
                def live_binding():return self._receive_binding(media_type='images')
                def current():
                    action.validate(self)
                    if owner.saved_book_version()!=book or self._receiving_policy()!=policy or live_binding()!=binding:
                        raise TransferError('photo_relocation_preview_changed')
                    return True
                with owner.activity(current) as lease:
                    if lease is None:raise TransferError('photo_relocation_activity_busy')
                    empty=journal.read()
                    if _merge and (destination!=_destination or not _hex(policy.policy.destination_token)):
                        raise TransferError('photo_relocation_original_destination_required')
                    if (empty.associated or empty.records or empty.outcomes or empty.attempts
                            or empty.outcome_version is not None or owner.read_intent() is not None):
                        raise TransferError('photo_relocation_owner_already_recorded')
                    self._verify_expected_mapping_store()
                    if _discovery is None:
                        associations=tuple(association for association,_ in choices)
                        snapshot,mappings=self._mappings.lookup(associations)
                    else:
                        after,expected,limit=_discovery
                        snapshot,page,next_cursor=self._mappings.candidate_page('images',after=after,expected=expected,limit=limit)
                        mappings=tuple(mapping for mapping in page if mapping.destination==destination)
                        associations=tuple(mapping.association for mapping in mappings)
                        choices=tuple((mapping.association,mapping.protected_record_sha256) for mapping in mappings)
                    if (not snapshot.associated or any(mapping is None or mapping.protected_record_sha256!=digest
                            or mapping.destination!=destination for (_,digest),mapping in zip(choices,mappings))
                            or not self._open_catalog(allow_create=False)):
                        raise TransferError('photo_grouping_original_job_required')
                    operation=uuid.uuid4().hex;records=[];eligible=[];protection=self._authority.protection
                    with self._catalog.inspect_jobs() as (parent,jobs):
                        owners={job.owner:job for job in jobs}
                        for mapping in mappings:
                            lease();job=owners.get(mapping.job_owner)
                            if job is None or job.accepted.binding!=binding or job.accepted.destination!=destination:
                                raise TransferError('photo_grouping_original_job_required')
                            with ProtectedTransferJobIndex(parent,job.accepted.manifest,binding,live_binding,
                                    protection.seal,protection.unseal,owner=job.owner,accepted=job.accepted) as index:
                                with index._locked():
                                    history=index.media_history
                                    if history is None:raise TransferError('photo_grouping_original_job_required')
                                    self._verify_completed_mapping_job(index,job,history)
                                    receipt=next((item for item in index.saved_receipts() if item.file_id==mapping.source_file_id),None)
                                    if receipt is None:raise TransferError('photo_grouping_original_job_required')
                                    try:
                                        record=preview_original_gif_relocation(mapping,job.accepted,history,receipt,
                                            operation=operation,book_sha256=book,preferences_sha256=policy.version,
                                            current_binding=live_binding,require_original=lease,_allow_missing_draft=_folder_plan,_merge=_merge)
                                    except TransferError as error:
                                        if _discovery is None or str(error) not in ('photo_relocation_animation_unproven',
                                                'photo_relocation_original_layout_required','photo_grouping_original_layout_required'):
                                            raise
                                        continue
                                    records.append(record);eligible.append((mapping.association,mapping.protected_record_sha256))
                        if self._catalog.jobs()!=jobs:raise TransferError('photo_grouping_original_job_changed')
                    if _discovery is not None:
                        if not records:selection=None
                        elif all(type(record) is MediaRelocationRecord for record in records):
                            selection=bind_relocation_selection(tuple(records),occupied=())
                        else:selection=bind_gif_relocation_folder_plan(tuple(records),destination)
                    else:
                        selection=(bind_gif_relocation_folder_plan(tuple(records),destination) if _folder_plan
                            else bind_relocation_selection(tuple(records),occupied=()))
                    # Bindings above only validate the selection itself. Include
                    # discovery, missing-folder drafts and the post-Yes preview.
                    if records:self._gif_reservations(destination,records,snapshot,jobs,lease)
                    if (self._mappings.lookup(associations)!=(snapshot,mappings) or journal.read()!=empty
                            or owner.read_intent() is not None):
                        raise TransferError('photo_relocation_preview_changed')
                    lease()
                    if _merge:selection=GifMergeSelection(destination,selection)
                    if _discovery is not None:return snapshot,tuple(eligible),selection,next_cursor
                    if _with_evidence:
                        return selection,(policy,binding,destination,snapshot,jobs,tuple(records))
                    return selection

    def _prepare_confirmed_gif_relocation(self,confirmation,choices):
        """Revalidate a private native Yes and prepare its exact journal; never rename."""
        with self._confirmed_gif_existing_folder_preparation(confirmation,choices) as (owner,journal,selected,destination,action):
            return owner.prepare_original(action,journal,selected,destination,selected[0].selection_sha256)

    def _move_confirmed_gif_relocation(self,confirmation,choices):
        """Private live handoff for already existing target folders."""
        with self._confirmed_gif_existing_folder_preparation(confirmation,choices) as (owner,journal,selected,destination,action):
            return owner._move_original_animation_selection(action,journal,selected,destination,selected[0].selection_sha256)

    def _move_confirmed_gif_merge(self,confirmation,choices):
        from magnolie_media_relocation_record import GifMergeSelection, bind_relocation_selection
        from magnolie_photo_relocation_dialog import _ConfirmedGifMerge
        if type(confirmation) is not _ConfirmedGifMerge:
            raise TransferError('photo_relocation_native_confirmation_required')
        selected,require_original=confirmation._claim(self)
        if type(selected) is not GifMergeSelection:
            raise TransferError('photo_relocation_native_confirmation_required')
        probe=NativePhotoDestinationAction(self,lambda:time.monotonic_ns()//1_000_000,native_current=require_original)
        checked,evidence=self._preview_gif_relocation_selection(probe,choices,_with_evidence=True,
            _merge=True,_destination=selected.destination)
        first=selected.members[0]
        if (type(checked) is not GifMergeSelection or checked.destination!=selected.destination
                or bind_relocation_selection(tuple(replace(item,operation=first.operation)
                    for item in checked.members),occupied=())!=selected.members):
            raise TransferError('photo_relocation_confirmation_changed')
        with self._confirmed_gif_preparation(evidence,require_original) as (owner,journal,destination,action):
            if destination!=selected.destination:
                raise TransferError('photo_relocation_confirmation_changed')
            return owner._move_original_animation_selection(action,journal,selected.members,destination,first.selection_sha256)

    @contextmanager
    def _confirmed_gif_existing_folder_preparation(self,confirmation,choices):
        from magnolie_media_relocation_record import bind_relocation_selection
        from magnolie_photo_relocation_dialog import _ConfirmedGifSelection
        if type(confirmation) is not _ConfirmedGifSelection:
            raise TransferError('photo_relocation_native_confirmation_required')
        selected,require_original=confirmation._claim(self)
        # This preview is a new read, not a new dialog, deadline or confirmation.
        # Rebind only its provisional operation ID for exact snapshot equality.
        probe=NativePhotoDestinationAction(self,lambda:time.monotonic_ns()//1_000_000,native_current=require_original)
        checked,evidence=self._preview_gif_relocation_selection(probe,choices,_with_evidence=True)
        first=selected[0]
        if bind_relocation_selection(tuple(replace(record,operation=first.operation) for record in checked),occupied=())!=selected:
            raise TransferError('photo_relocation_confirmation_changed')
        with self._confirmed_gif_preparation(evidence,require_original) as (owner,journal,destination,action):
            yield owner,journal,selected,destination,action

    def _record_confirmed_gif_folder_plan(self,confirmation,choices):
        """Bind the disclosed folder plan; this entry creates no directories."""
        with self._confirmed_gif_folder_preparation(confirmation,choices) as (owner,journal,selected,destination,action):
            return owner._record_confirmed_folder_plan(action,journal,selected,destination)

    def _prepare_confirmed_gif_folder_relocation(self,confirmation,choices):
        """Private native handoff through folder creation and journal preparation only."""
        with self._confirmed_gif_folder_preparation(confirmation,choices) as (owner,journal,selected,destination,action):
            return owner._prepare_after_gif_folder_creation(action,journal,selected,destination)

    def _move_confirmed_gif_folder_relocation(self,confirmation,choices):
        """Private live handoff; not an IPC action or a recovery/resume entry."""
        with self._confirmed_gif_folder_preparation(confirmation,choices) as (owner,journal,selected,destination,action):
            return owner._move_after_confirmed_gif_folder_creation(action,journal,selected,destination)

    @contextmanager
    def _confirmed_gif_folder_preparation(self,confirmation,choices):
        from magnolie_media_relocation_record import bind_gif_relocation_folder_plan
        from magnolie_photo_relocation_dialog import _ConfirmedGifFolderPlan
        if type(confirmation) is not _ConfirmedGifFolderPlan:
            raise TransferError('photo_relocation_native_confirmation_required')
        selected,require_original=confirmation._claim(self)
        probe=NativePhotoDestinationAction(self,lambda:time.monotonic_ns()//1_000_000,native_current=require_original)
        checked,evidence=self._preview_gif_relocation_selection(probe,choices,_with_evidence=True,_folder_plan=True)
        first=selected.members[0]
        if bind_gif_relocation_folder_plan(tuple(replace(member,operation=first.operation)
                for member in checked.members),first.destination)!=selected:
            raise TransferError('photo_relocation_confirmation_changed')
        with self._confirmed_gif_preparation(evidence,require_original) as (owner,journal,destination,action):
            yield owner,journal,selected,destination,action

    @contextmanager
    def _confirmed_gif_preparation(self,evidence,require_original):
        from magnolie_media_relocation_journal import ProtectedMediaRelocationJournal
        from magnolie_media_relocation_owner import ProtectedRelocationOwner
        with self._operation():
            self._require_layout_idle()
            # Never replace the last authenticated views with whatever happens
            # to be current after releasing the preview's shared lease.
            policy,binding,destination,snapshot,jobs,records=evidence
            guard=None
            def exclusive_check(lease):
                nonlocal guard
                guard=self._gif_reservations(destination,records,snapshot,jobs,lease)
            def current():
                require_original()
                if (self._receiving_policy()!=policy or self._receive_binding(media_type='images')!=binding
                        or self._mappings.read()!=snapshot or self._catalog.jobs()!=jobs):
                    raise TransferError('photo_relocation_confirmation_changed')
                if guard is not None:guard.check(require_original)
                return require_original()
            try:
                with (closing(ProtectedRelocationOwner(self._authority,_check_reservations=exclusive_check)) as owner,
                        closing(ProtectedMediaRelocationJournal(self._authority)) as journal):
                    yield owner,journal,destination,owner._issue_confirmed_action(current)
            except sqlite3.OperationalError as error:
                # The rename may already be durable even if its outcome is missing.
                raise TransferError('photo_relocation_selection_held') from error

    def _inspect_gif_relocation_recovery(self,action):
        """Read the original protected selection on this native connection; no replay."""
        from magnolie_media_relocation_journal import ProtectedMediaRelocationJournal, RelocationOwnerCheckpoint
        from magnolie_media_relocation_owner import ProtectedRelocationOwner, RelocationOwnerIntent
        self._take_action(action)
        with self._operation():
            if (self._album_worker is not None or self._run is not None or self._source_pending is not None
                    or self._source_run is not None or self._offer is not None or self._mapped_worker is not None):
                raise TransferError('file_desktop_receive_already_active')
            with (closing(ProtectedRelocationOwner(self._authority)) as owner,
                    closing(ProtectedMediaRelocationJournal(self._authority)) as journal):
                folder,intent,witness=owner._read_comparison_checkpoint()
                prepared=journal.read()
                if intent is None:
                    if prepared.associated or prepared.records or prepared.outcome_version is not None:
                        raise TransferError('photo_relocation_original_owner_required')
                    action.validate(self)
                    return ()  # No visible operation; not evidence of first use.
                binding=self._receive_binding(media_type='images');policy=self._receiving_policy()
                self._verify_expected_mapping_store()
                snapshot,roots=self._mappings._lookup_relocation_originals(intent.mappings)
                destination=roots[0].destination;records={item.original_mapping_sha256:item for item in prepared.records}
                if (RelocationOwnerCheckpoint.from_snapshot(prepared,destination)!=witness
                        or RelocationOwnerIntent.for_selection(prepared.records,destination)!=intent
                        or any(mapping.destination!=destination or (mapping.relative_path,mapping.parent_keys,mapping.file_key)
                            !=(records[mapping.protected_record_sha256].source,records[mapping.protected_record_sha256].source_parents,
                                records[mapping.protected_record_sha256].file.file_key) for mapping in roots)):
                    raise TransferError('photo_relocation_original_mapping_changed')
                def current():
                    action.validate(self)
                    checkpoint_matches=(owner.require_checkpoint(intent)==witness if folder is None
                        else owner.require_folder_checkpoint(folder)==(intent,witness))
                    if (self._receive_binding(media_type='images')!=binding or self._receiving_policy()!=policy
                            or not checkpoint_matches):
                        raise TransferError('photo_relocation_original_owner_changed')
                    return True
                inspect=owner.inspect_bound_recovery if folder is None else owner.inspect_bound_folder_recovery
                result=inspect(journal,destination,require_original=current)
                if self._mappings.read()!=snapshot or journal.read()!=prepared:
                    raise TransferError('photo_relocation_original_mapping_changed')
                current();return result

    def inspect_photo_recovery(self, action):
        """Bounded native metadata overview; never a repair/publication permit.

        No stage, publisher, destination-file read or source lookup is opened.
        Every subsequent explicit recovery action revalidates the original job.
        """
        self._take_action(action)
        with self._operation():
            if self._run is not None or self._source_pending is not None or self._source_run is not None or self._offer is not None:
                raise TransferError('file_desktop_receive_already_active')
            binding=self._receive_binding();snapshot=self._receiving_policy()
            if not self._open_catalog(allow_create=False):return ()
            protection=self._authority.protection;result=[]
            with self._catalog.inspect_jobs() as (parent,jobs):
                events=self._catalog._registry.attempts(jobs) if self._catalog._registry is not None else ()
                for job in jobs:
                    if job.accepted.binding!=binding or job.accepted.destination!=snapshot.policy.destination:continue
                    state='held'
                    try:
                        with ProtectedTransferJobIndex(parent,job.accepted.manifest,binding,self._receive_binding,
                                protection.seal,protection.unseal,owner=job.owner,accepted=job.accepted) as index:
                            history=index.media_history;receipt=index.saved_mapping_receipt()
                            if history is not None:
                                self._verify_expected_mapping_store();self._verify_job_mapping_store(history)
                                if receipt is not None:
                                    self._mappings.verify_checkpoint(receipt.store)
                                    _,records=self._mappings.lookup_saved(tuple(PhotoMappingAssociation(history.source_epoch,entry.photo_id,history.media_type)
                                        for entry in history.entries),tuple(entry.saved_receipt_sha256 for entry in receipt.entries))
                                    if (all(record is not None for record in records) and
                                            tuple(record.protected_record_sha256 for record in records)==tuple(entry.mapping_record_sha256 for entry in receipt.entries)):
                                        state='saved_confirmation'
                                else:
                                    receipts={value.file_id:value for value in index.saved_receipts()}
                                    if set(receipts)=={entry.file_id for entry in history.entries}:
                                        _,records=self._mappings.lookup_saved(tuple(PhotoMappingAssociation(history.source_epoch,entry.photo_id,history.media_type)
                                            for entry in history.entries),tuple(receipts[entry.file_id].protected_record_sha256 for entry in history.entries))
                                        if all(record is not None for record in records):state='mapping_receipt_repair'
                                    elif job.cache_retirement_sha256 is None:
                                        last=next((value for value,_ in reversed(events) if value['owner']==job.owner),None)
                                        if last is not None and last['operation']=='closed':state='resumable'
                    except Exception:
                        # Corrupt/inaccessible metadata is displayed as held, not
                        # reinitialized or converted into missing-file evidence.
                        self._receive_binding();action.validate(self)
                    result.append(dict(job_owner=job.owner,state=state,files=len(job.accepted.manifest.files)))
                if self._catalog.jobs()!=jobs:raise TransferError('file_desktop_saved_recovery_evidence_changed')
            action.validate(self);self._receive_binding()
            return tuple(result)

    def recover_saved_confirmation(self, action, native_job_owner, *, clock=now_ms):
        """Explicit historical media ACK retry, never source/stage recovery.

        Requires a complete original post-mapping receipt. Unfinished or legacy
        jobs need separate repair; no guessed mapping, target read or new worker.
        """
        from magnolie_file_saved_message import create_saved
        self._take_action(action)
        with self._operation(), self._saved_media_activity(action=action) as current:
            action.validate(self)
            if self._run is not None or self._source_pending is not None or self._source_run is not None or self._offer is not None:
                raise TransferError('file_desktop_receive_already_active')
            if not self._open_catalog(allow_create=False):
                raise TransferError('file_desktop_saved_recovery_unavailable')
            binding=self._receive_binding();snapshot=self._receiving_policy()
            protection=self._authority.protection
            with self._catalog.inspect_jobs() as (parent,jobs):
                job=next((job for job in jobs if job.owner==native_job_owner),None)
                if (job is None or job.accepted.binding!=binding or job.accepted.destination!=snapshot.policy.destination):
                    raise TransferError('file_desktop_saved_recovery_original_job_required')
                job.accepted.verify(self._receive_binding);action.validate(self)
                with ProtectedTransferJobIndex(parent,job.accepted.manifest,job.accepted.binding,self._receive_binding,
                        protection.seal,protection.unseal,owner=job.owner,accepted=job.accepted) as index:
                    # Hold the exact original index lock until actual output ends.
                    # A live receiver lease on another instance fails busy.
                    with index._locked():
                        evidence=index.saved_mapping_receipt();history=index.media_history
                        if evidence is None or history is None:
                            raise TransferError('file_desktop_saved_recovery_complete_evidence_required')
                        self._verify_expected_mapping_store();self._verify_job_mapping_store(history)
                        self._mappings.verify_checkpoint(evidence.store)
                        _,records=self._mappings.lookup_saved(tuple(PhotoMappingAssociation(history.source_epoch,entry.photo_id,history.media_type)
                            for entry in history.entries),tuple(entry.saved_receipt_sha256 for entry in evidence.entries))
                        if (any(record is None for record in records)
                                or tuple(record.protected_record_sha256 for record in records)!=tuple(entry.mapping_record_sha256 for entry in evidence.entries)):
                            raise TransferError('file_desktop_saved_mapping_receipt_changed')
                        receipts=index.saved_receipts()
                        message=create_saved(job.accepted,receipts,self._receive_binding,job.owner,now=clock())
                        current()
                        if self._catalog.jobs()!=jobs or index.saved_mapping_receipt()!=evidence:
                            raise TransferError('file_desktop_saved_recovery_evidence_changed')
                        self._send_data(message,clock,action=action)
                        if index.saved_mapping_receipt()!=evidence:
                            raise TransferError('file_desktop_saved_recovery_evidence_changed')
                        return evidence  # Historical only; quota and local bytes stay held.

    def repair_saved_mapping_receipt(self, action, native_job_owner):
        """Explicitly finish only original complete save→mapping evidence.

        No socket confirmation or missing-mapping reconstruction is performed.
        A separate native recovery action is needed to send the historical ACK.
        """
        self._take_action(action)
        with self._operation(), self._saved_media_activity(action=action) as current:
            action.validate(self)
            if self._run is not None or self._source_pending is not None or self._source_run is not None or self._offer is not None:
                raise TransferError('file_desktop_receive_already_active')
            self._mutation_action=action
            try:
                if not self._open_catalog(allow_create=False):
                    raise TransferError('file_desktop_saved_recovery_unavailable')
                binding=self._receive_binding();snapshot=self._receiving_policy();protection=self._authority.protection
                with self._catalog.inspect_jobs() as (parent,jobs):
                    job=next((job for job in jobs if job.owner==native_job_owner),None)
                    if (job is None or job.accepted.binding!=binding or job.accepted.destination!=snapshot.policy.destination):
                        raise TransferError('file_desktop_saved_recovery_original_job_required')
                    job.accepted.verify(self._receive_binding)
                    with ProtectedTransferJobIndex(parent,job.accepted.manifest,job.accepted.binding,self._receive_binding,
                            protection.seal,protection.unseal,owner=job.owner,accepted=job.accepted) as index:
                        lease=index.claim_operation()
                        history=index.media_history
                        if history is None:raise TransferError('file_desktop_saved_recovery_original_history_required')
                        self._verify_expected_mapping_store();self._verify_job_mapping_store(history)
                        receipts={receipt.file_id:receipt for receipt in index.saved_receipts()}
                        if set(receipts)!={entry.file_id for entry in history.entries}:
                            raise TransferError('file_desktop_saved_recovery_complete_evidence_required')
                        snapshot,records=self._mappings.lookup_saved(tuple(PhotoMappingAssociation(history.source_epoch,entry.photo_id,history.media_type)
                            for entry in history.entries),tuple(receipts[entry.file_id].protected_record_sha256 for entry in history.entries))
                        if any(record is None for record in records):
                            raise TransferError('file_desktop_saved_recovery_original_mappings_required')
                        checkpoint=self._mappings.checkpoint(self._mappings._store_witness())
                        if checkpoint.version!=snapshot.version:
                            raise TransferError('file_desktop_saved_mapping_checkpoint_changed')
                        existing=index.saved_mapping_receipt()
                        if existing is not None:
                            if tuple(record.protected_record_sha256 for record in records)!=tuple(entry.mapping_record_sha256 for entry in existing.entries):
                                raise TransferError('file_desktop_saved_mapping_receipt_changed')
                            self._mappings.verify_checkpoint(existing.store)
                        current()
                        if self._catalog.jobs()!=jobs:raise TransferError('file_desktop_saved_recovery_evidence_changed')
                        result=index.commit_saved_mapping(records,checkpoint,lease)
                        if index.saved_mapping_receipt()!=result:raise TransferError('file_desktop_saved_recovery_evidence_changed')
                        self._receive_binding();action.validate(self)
                        return result
            finally:self._mutation_action=None

    def read_preferences(self):
        with self._operation():
            return self._preferences.read()

    def _media_trash_owner(self):
        if self._media_trash is None:
            from magnolie_media_trash import ProtectedMediaTrash
            self._media_trash=ProtectedMediaTrash(self._authority)
        return self._media_trash

    def _media_trash_gate(self,action):
        self._ready();action.validate(self)
        if not self._data_handlers_ready:
            raise TransferError('file_desktop_data_handlers_unavailable')
        if (self._album_worker is not None or self._run is not None or self._source_pending is not None
                or self._source_run is not None or self._offer is not None):
            raise TransferError('file_desktop_receive_already_active')
        self._verify_expected_mapping_store()
        self._ready();action.validate(self)
        return True

    def inspect_media_trash(self,action):
        """Explicit native read only; no absent defaults, moves or remote ACK."""
        self._take_action(action)
        with self._operation():
            action.validate(self)
            result=self._media_trash_owner().read()
            action.validate(self);return result

    def prepare_media_trash(self,action,expected,association,mapping_sha256):
        """Native selected mapping only, never a web path or scan absence."""
        self._take_action(action)
        with self._operation():
            self._media_trash_gate(action);owner=self._media_trash_owner()
            result=owner.prepare_local(owner.issue_action(),expected,self._mappings,association,mapping_sha256)
            self._media_trash_gate(action);return result

    def move_media_to_trash(self,action,expected,operation):
        return self._move_local_media_trash(action,expected,operation,restore=False)

    def restore_media_from_trash(self,action,expected,operation):
        return self._move_local_media_trash(action,expected,operation,restore=True)

    def cancel_prepared_media_trash(self,action,expected,operation):
        self._take_action(action)
        with self._operation():
            self._media_trash_gate(action);owner=self._media_trash_owner()
            result=owner.cancel_prepared(owner.issue_action(),expected,operation,lambda:self._media_trash_gate(action))
            self._media_trash_gate(action);return result

    def _move_local_media_trash(self,action,expected,operation,*,restore):
        self._take_action(action)
        with self._operation():
            self._media_trash_gate(action);owner=self._media_trash_owner()
            method=owner.restore if restore else owner.trash
            result=method(owner.issue_action(),expected,operation,lambda:self._media_trash_gate(action))
            self._media_trash_gate(action);return result

    def close(self):
        with self._desktop_session_gate:
            self._closed.set()
            self._desktop_session_gate.notify_all()
        pending=self._mixed_preflight
        if pending is not None:pending.close()
        mixed=self._mixed_pass
        if mixed is not None:mixed.close()
        if self._mapped_worker is not None:self._mapped_worker.stop()
        self._media_sending_choice=None
        with self._media_collection_gate:
            choice=self._media_collection_choice;self._media_collection_choice=None
            if choice is not None:choice.close()
            destination=self._native_destination_choice;self._native_destination_choice=None
            if destination is not None:destination.close()
        for owner in (self._media_sender,self._media_source,self._media_pc_source,self._media_transport):
            if owner is not None:owner.close() # Signals only; active connection I/O owns cleanup.
        self._wake_album_worker()
        self._authority.revoke()  # Nonwaiting even during blocked native/socket I/O.
        return self._close_resources()

    def _close_resources(self):
        if not self._gate.acquire(blocking=False):
            return False
        try:
            if self._mapped_worker is not None:return False # Its real I/O lane has not drained yet.
            self._mixed_preflight=self._mixed_preflight_scope=self._mixed_pass=None
            failure = None
            if self._source_pending is not None and self._controls is not None:
                try:
                    self._controls.finish_receiver_command(self._source_pending.ticket)
                    self._source_pending = None
                except Exception as error:
                    failure = error
            receiver = self._run.receiver if self._run is not None else None
            for resource in (receiver, self._media_sender, self._media_source, self._media_pc_source, self._media_transport, self._catalog, self._destination, self._media_trash, self._mappings, self._preferences, self._controls, self._authority):
                if resource is not None:
                    try:
                        resource.close()
                    except Exception as error:
                        if failure is None:
                            failure = error
            if failure is not None:
                self._cleanup_error = type(failure).__name__
                raise failure
            if self._cleanup_error is not None:
                return False  # A prior uncertain cleanup is not proof of release.
            if not self._release_reported:
                self._release_reported = True
                self._released(self)
            return True
        finally:
            self._gate.release()


class _NativeMediaOperationConstraint:
    """Deny-only native lifetime; a positive callback can never grant file I/O."""
    def __init__(self,current):
        if not callable(current):raise TransferError('media_incoming_native_operation_required')
        self._current=current;self._failed=threading.Event()

    def close(self):self._failed.set()

    def require_current(self):
        if self._failed.is_set():raise TransferError('media_incoming_operation_ended')
        try:
            if self._current() is not True:raise TransferError('media_incoming_operation_ended')
            if self._failed.is_set():raise TransferError('media_incoming_operation_ended')
            return True
        except BaseException:self._failed.set();raise


@dataclass
class _NativeDesktopReceiveRun:
    policy_version: str
    accepted: NativeAcceptedTransfer
    native_constraint: object = None
    receiver: NativeFileReceiveOperation | None = None
    job: object = None
    acceptance: dict | None = None
    acceptance_sent: bool = False
    request: dict | None = None
    request_sent: bool = False
    last_request: dict | None = None
    last_chunk_sha256: str | None = None
    stop_requested: threading.Event = field(default_factory=threading.Event)
    request_output_started: bool = False
    stop_barrier_confirmed: bool = False
    saved_mapping_ready: bool = False
    media_type: str = 'images'
    resume_source_run_id: str | None = None


@dataclass(frozen=True)
class NativeReceiveStop:
    owner: str
    source_run_id: str
    state: str
    io_ended: bool = False
    checkpoint_committed: bool = False
    resources_closed: bool = False
    verified_bytes: int | None = None
    checkpoint_verified_bytes: int | None = None
    checkpoint_cleanup_pending: bool | None = None

    @property
    def is_saved_receipt(self): return False

    @property
    def grants_write_authority(self): return False

    @property
    def grants_repair_authority(self): return False


@dataclass(frozen=True)
class _NativeDesktopResumeLookup:
    job: object
    policy_version: str
    source_version: str
    media_type: str = 'images'


def _desktop_status_error(error):
    return 'file_desktop_io_error' if isinstance(error,OSError) else str(error)


class NativePhotoAlbumWorker:
    """Actual explicit native album I/O. No pairing-triggered start or dummy data.
    Activity callbacks receive this exact owner, so an old END cannot clear a
    newer worker's tray state. OS/UI consumers must marshal callbacks themselves.
    """
    def __init__(self, connection, album_id, desktop_choice, activity_changed, *, media_type='images',book_fence=None,native_current=None):
        self._connection = connection
        self._album_id = album_id; self._desktop_choice = desktop_choice
        self._media_type = media_type
        self._book_fence=book_fence;self._book_policy=None;self._cleaning=False
        self._native_constraint=_NativeMediaOperationConstraint(native_current) if native_current is not None else None
        self._activity_changed = activity_changed
        self._stop = threading.Event(); self._ended = threading.Event()
        self._state_gate = threading.Lock()
        self._state = 'starting'; self._error = self._activity_error = None
        self._saved = 0; self._known = 0; self._conflicts = []
        self._backup_versions = set()
        self._thread = threading.Thread(target=self._run, name='magnolie-photo-album', daemon=True)

    @property
    def io_ended(self):
        return self._ended.is_set()

    def progress(self):
        with self._state_gate:
            return dict(state=self._state, saved_files=self._saved, known_files=self._known,
                conflicts=tuple(self._conflicts), error=self._error, activity_error=self._activity_error,
                io_ended=self.io_ended)

    def join(self, timeout=None):
        self._thread.join(timeout)
        return self.io_ended

    def stop(self):
        self._stop.set()
        try:
            connection=self._connection
            stop=connection.request_receive_stop if connection._resume_source_id is not None else connection.request_normal_receive_stop
            stop(connection.issue_receive_action(), finish=False)
        except TransferError:
            pass # No receiver/offline is not proof of an END; _run still performs cleanup or reports held.
        self._connection._wake_album_worker()

    def _activity(self, active):
        # The native service observer cannot be replaced by a frontend observer.
        for observer in (self._connection._activity_changed, self._activity_changed):
            if observer is None: continue
            try: observer(self, active)
            except Exception as error:
                with self._state_gate: self._activity_error = type(error).__name__

    def _wait(self, predicate, *, timeout=MAX_TTL_MS/1000):
        connection = self._connection
        deadline = time.monotonic() + timeout
        while True:
            with connection._update_condition:
                generation = connection._update_generation
            if connection._closed.is_set(): raise TransferError('file_desktop_connection_closed')
            self._require_book()
            try:
                value = predicate()
                if value: return value
            except TransferError as error:
                if str(error) != 'file_desktop_connection_busy': raise
            remaining = deadline - time.monotonic()
            if remaining <= 0: raise TransferError('file_desktop_album_reply_timeout')
            with connection._update_condition:
                if generation == connection._update_generation:
                    connection._update_condition.wait(min(remaining, 0.25))

    def _require_book(self):
        if not self._cleaning and self._native_constraint is not None:self._native_constraint.require_current()
        if self._book_fence is not None and not self._cleaning:
            version,started,deadline=self._book_fence
            now=time.monotonic()
            if (now<started or now>=deadline or self._book_policy is None
                    or self._book_policy.saved_book_version()!=version):
                raise TransferError('media_retention_lease_changed')

    def _command(self, operation, **options):
        connection = self._connection
        if not self._cleaning and self._native_constraint is not None:options['native_current']=self._native_constraint.require_current
        if self._media_type == 'video':
            options['media_type'] = self._media_type
        def send():
            return connection.request_source(connection.issue_receive_action(), operation, **options)
        request_id = self._wait(send)
        def received():
            state = connection.source_state(); result = state['result']
            return result if not state['pending'] and getattr(result, 'request_id', None) == request_id else None
        return self._wait(received)

    def _call(self, operation):
        # Dispatch can still own the nonblocking connection gate immediately
        # after waking us. Busy means the operation has NOT begun; retry only
        # that pre-entry boundary, never a failed/uncertain I/O operation.
        return self._wait(lambda:(operation(),))[0]

    def _prepared(self, result, *, resumed=False):
        deadline = time.monotonic() + MAX_TTL_MS/1000
        while result.state == 'preparing':
            if self._stop.wait(0.25): raise TransferError('file_desktop_album_stop_requested')
            if time.monotonic() >= deadline: raise TransferError('file_desktop_album_prepare_timeout')
            result = self._command('resume_status' if resumed else 'run_status')
        if self._stop.is_set(): raise TransferError('file_desktop_album_stop_requested')
        if result.state not in ('snapshot_ready', 'empty_ready'):
            raise TransferError('file_desktop_album_source_held')
        return result

    def _offer(self, *, resumed=False):
        while True:
            page = self._command('resume_media_page' if resumed else 'media_page')
            if page.next_cursor is None: break
        return self._command('offer_resume' if resumed else 'offer_run')

    def _end_source(self):
        resumed=self._connection._resume_source_id is not None
        result = self._command('cancel_resume' if resumed else 'cancel_run')
        deadline = time.monotonic() + MAX_TTL_MS/1000
        while not result.source_io_ended:
            if time.monotonic() >= deadline: raise TransferError('file_desktop_album_stop_timeout')
            with self._connection._update_condition:
                self._connection._update_condition.wait(0.25)
            result = self._command('resume_status' if resumed else 'run_status')
        return self._command('end_resume' if resumed else 'end_run')

    def _backup_completed_versions(self):
        """Same actual media lane, AFTER source END; no timer or UI-thread IO."""
        from hashlib import sha256
        connection = self._connection
        if not self._backup_versions:return
        from magnolie_media_backups import NativeMediaBackups,NativeMediaBackupLocations
        from magnolie_media_retention import NativeMediaRetention
        def native_current():
            self._require_book()
            connection._ready()
            if self._stop.is_set() or connection._album_worker is not self:
                raise TransferError('file_desktop_album_stop_requested')
            # END may legitimately close the phone's data grant. This is only
            # LOCAL Saved-version copying, never another phone READ/WRITE.
            connection._preferences._fresh()
            if connection._preferences._snapshot()!=expected_policy:
                raise TransferError('file_desktop_receive_policy_changed')
            return True
        with connection._operation():
            expected_policy=connection._receiving_policy(media_type=self._media_type)
            prefs=connection._preferences
            with prefs._operation(), prefs._locked(), NativeMediaRetention(connection._authority.binding.native_directory) as policy:
                native_current()
                for association, expected in tuple(self._backup_versions):
                    with policy.active_copy_permit(native_current) as retention:
                        if retention is None:raise TransferError('media_backup_current_saved_book_required')
                        # The permit itself rechecks native_current through its
                        # active-copy lease before validating the saved book.
                        current=retention.require_current
                        # Resolve metadata only through the exact authenticated
                        # historical version, not a current head or a UI path.
                        with connection._mappings.saved_record_lease(association,expected) as (record, _):
                            destination=record.destination
                        # Stable local peer/domain scope, not a transport epoch
                        # or source grant. Passive lookup creates no settings.
                        scope=sha256(canonical(dict(subject=prefs._subject,media_type=self._media_type))).hexdigest()
                        with NativeMediaBackupLocations(connection._authority.binding.native_directory,scope,current) as locations:
                            selected=locations.read()
                            if not selected.parents:
                                # Register the authenticated original default
                                # before any backup bytes, so local/offline
                                # recovery does not depend on a surviving peer.
                                selected=locations.choose(locations.issue_action(),selected,destination,None)
                            storage=selected.current(destination)
                            def storage_current():
                                # The guarded location read checks this permit
                                # on entry and under its store lock.
                                if locations.read()!=selected:raise TransferError('media_backup_locations_changed')
                                return True
                            create=not os.path.lexists(Path(storage.path)/'Backup')
                            with NativeMediaBackups(destination,connection._authority.protection,storage_current,
                                    create=create,storage_parent=storage) as backups:
                                backups.save_from_mappings(connection._mappings,association,expected)
                        current();self._backup_versions.remove((association,expected))

    def _lookup(self, job):
        connection=self._connection
        request_id=self._wait(lambda:connection.request_resume_lookup(connection.issue_receive_action(),job.owner,media_type=self._media_type))
        return self._wait(lambda: self._reply(request_id))

    def _reply(self, request_id):
        state=self._connection.source_state();result=state['result']
        return result if not state['pending'] and getattr(result,'request_id',None)==request_id else None

    def _receive(self):
        connection=self._connection
        while True:
            if self._stop.is_set():raise TransferError('file_desktop_album_stop_requested')
            requested=self._call(connection.request_next_chunk)
            if requested is None:break
            def chunk_arrived():
                with connection._operation():
                    return connection._require_receiver().request is None
            self._wait(chunk_arrived)
        self._call(lambda:connection.publish_received(connection.issue_receive_action()))

    def _resume(self, job):
        connection=self._connection
        # The fresh preview was never accepted. Release its real scan before
        # asking the source to open the original immutable cache/attempt.
        self._end_source()
        if connection._ended_batch is not None and connection._ended_batch.batch_end is not True:
            self._command('end_album')
        self._lookup(job)
        self._prepared(self._command('resume_run',album_id=self._album_id,
            desktop_choice=self._desktop_choice),resumed=True)
        offered=self._offer(resumed=True)
        if self._stop.is_set():raise TransferError('file_desktop_album_stop_requested')
        self._call(lambda:connection.resume_pending_offer(connection.issue_receive_action(),offered.offer_id,job.owner))
        self._receive()
        # Exact Saved receipt + live original receiver authorize END. Retiring
        # locally first would change the selected catalog job and invalidate it.
        self._end_source()
        self._call(lambda:connection.finish_saved_receive(connection.issue_receive_action(),retire_cache=True))
        self._call(self._backup_completed_versions)
        with self._state_gate:self._saved+=len(job.accepted.manifest.files)

    def _cleanup(self):
        connection = self._connection
        state = self._call(connection.source_state)
        if state['pending']: raise TransferError('file_desktop_album_command_held')
        resumed=connection._resume_source_id is not None
        job=connection._resume_lookup_selection.job if resumed else None
        stop=connection.request_receive_stop if resumed else connection.request_normal_receive_stop
        try: self._call(lambda:stop(connection.issue_receive_action()))
        except TransferError as error:
            if str(error) != ('file_desktop_resumed_receiver_required' if resumed else 'file_desktop_normal_receiver_required'): raise
        if state['run'] is not None:
            self._end_source()
        if connection._ended_batch is not None and connection._ended_batch.batch_end is not True:
            self._command('end_album')
        stopped=connection.receive_stop_state()
        if resumed and stopped is not None and stopped.owner==job.owner and stopped.state=='stopped':
            self._lookup(job)
            request_id=self._call(lambda:connection.request_resume_abandonment(connection.issue_receive_action()))
            self._wait(lambda:self._reply(request_id))

    def _run(self):
        connection = self._connection
        self._activity(True)
        with self._state_gate: self._state = 'running'
        activity=ExitStack();admitted=False
        try:
            from magnolie_media_retention import NativeMediaRetention
            policy=activity.enter_context(NativeMediaRetention(connection._authority.binding.native_directory))
            self._book_policy=policy
            self._require_book()
            lease=activity.enter_context(policy.activity(lambda:not connection._closed.is_set()))
            if lease is None:raise TransferError('media_retention_maintenance_busy')
            admitted=True
            if self._stop.is_set(): raise TransferError('file_desktop_album_stop_requested')
            result = self._prepared(self._command('batch_run', album_id=self._album_id, desktop_choice=self._desktop_choice))
            while True:
                if result.state != 'empty_ready':
                    offered = self._offer()
                    pending=self._call(lambda:connection.pending_photo_resume_candidate(connection.issue_receive_action()))
                    if pending is not None:
                        self._resume(pending)
                        if self._stop.is_set():raise TransferError('file_desktop_album_stop_requested')
                        result=self._prepared(self._command('batch_run',album_id=self._album_id,
                            desktop_choice=self._desktop_choice))
                        continue
                    review = self._call(lambda:connection.review_pending_photos(connection.issue_receive_action()))
                    if connection._desktop_session is not None:
                        first=connection._source_media_pages[0]
                        for item in review.items:
                            if item.decision in ('unchanged','copy_phone_version') and item.prior_mapping_sha256 is not None:
                                self._backup_versions.add((PhotoMappingAssociation(first.source_epoch,item.photo_id,self._media_type),item.prior_mapping_sha256))
                    new = [item for item in review.items if item.decision in ('new_photo','copy_phone_version')]
                    with self._state_gate:
                        self._known += sum(item.decision in ('unchanged', 'keep_local_edit') for item in review.items)
                        self._conflicts.extend(item for item in review.items if item.decision not in ('new_photo','copy_phone_version','unchanged','keep_local_edit'))
                    if new:
                        if len(new) != len(review.items) or any(item.decision=='copy_phone_version' for item in new):
                            request_id = self._call(lambda:connection.select_pending_new_photos(connection.issue_receive_action(),include_versions=True))
                            def selected():
                                state = connection.source_state(); value = state['result']
                                return value if not state['pending'] and getattr(value, 'request_id', None) == request_id else None
                            self._prepared(self._wait(selected)); offered = self._offer()
                        if self._stop.is_set(): raise TransferError('file_desktop_album_stop_requested')
                        self._call(lambda:connection.accept_pending_offer(connection.issue_receive_action(), offered.offer_id))
                        self._receive()
                        self._call(lambda:connection.finish_saved_receive(connection.issue_receive_action(), retire_cache=True))
                        with self._state_gate: self._saved += len(new)
                final = self._call(connection.source_state)['run'].batch_end
                self._end_source()
                self._call(self._backup_completed_versions)
                if self._stop.is_set():
                    if final is False: self._command('end_album')
                    with self._state_gate: self._state = 'canceled'
                    break
                if final is True:
                    with self._state_gate: self._state = 'conflicts' if self._conflicts else 'complete'
                    break
                if final is not False: raise TransferError('file_desktop_album_completion_unknown')
                result = self._prepared(self._command('next_batch'))
        except Exception as error:
            cleanup_error = None
            self._cleaning=True # Retired book blocks new work, never the owned END/drain.
            try:
                if admitted:self._cleanup()
            except Exception as failure: cleanup_error = _desktop_status_error(failure)
            with self._state_gate:
                self._state = 'canceled' if self._stop.is_set() and cleanup_error is None else 'held'
                self._error = cleanup_error or _desktop_status_error(error)
        finally:
            try:activity.close()
            finally:
                with connection._gate:
                    if connection._album_worker is self: connection._album_worker = None
                self._ended.set() # All actual worker I/O has returned, not just a cancel request.
                self._activity(False)


class NativePhotoDesktopSession:
    """One real Organizer action lane per authenticated connection.

    UI/IPC returns metadata immediately. All folder/policy/control/source I/O
    and the actual album worker remain on owned native background lanes.
    No action is scheduled by construction, pairing or status inspection.
    """
    READ_WAIT_SECONDS = 120
    AUTO_TICK_SECONDS = 1

    def __init__(self, connection):
        self.connection=connection; self._lock=threading.RLock()
        self._thread=None; self._running=False; self._stop=threading.Event(); self._worker=None
        self._progress_totals=None
        self._state='off'; self._error=None; self._enabled=False
        self._active_media='images'
        self._destination=None; self._albums=[]; self._permission=None
        self._disable_pending=False
        self._video_disable_pending=False
        self._primary=None
        self._draining=self._drain_stopping=False
        self._drain_stop=False
        self._mode_claimed=False
        self._video_supported=False; self._video_enabled=False
        self._video_destination=None; self._video_albums=[]; self._video_permission=None
        self._mode='manual';self._pending_mode=None;self._automatic_paused=False
        self._shared_schedule_token=None;self._shared_automatic=False
        self._wifi_output_started=None
        self._shared_run_constraint=None
        self._timer=None;self._sync_active=False
        self._recovery=[];self._recovery_result=None
        self._separate_animations=False
        self._separate_captures=False
        self._schedule=PhotoSyncSchedule(self._schedule_scope,lambda:time.monotonic_ns()//1_000_000)

    def snapshot(self):
        with self._lock:
            value=dict(available=True,state=self._state,error=self._error,enabled=self._enabled,mode=self._pending_mode or self._mode,
                destination=self._destination,albums=[dict(album) for album in self._albums],permission=self._permission,
                busy=self._running,automatic_supported=True,active_media=self._active_media)
            if self._drain_stopping:value['state']='stopping'
            value.update(recovery_supported=True,recovery=[dict(item) for item in self._recovery],recovery_result=self._recovery_result)
            value.update(animation_grouping_supported=True,separate_animations=self._separate_animations)
            value.update(capture_grouping_supported=True,separate_own_recordings=self._separate_captures)
            if self._video_supported:
                value.update(video_supported=True,video_enabled=self._video_enabled,video_destination=self._video_destination,
                    video_albums=[dict(album) for album in self._video_albums],video_permission=self._video_permission)
            worker=self._worker
            totals=dict(self._progress_totals or {})
        if worker is not None:
            progress=worker.progress()
            for field,count in (('saved_files',progress['saved_files']),('known_files',progress['known_files']),('conflicts',len(progress['conflicts']))):
                totals[field]=totals.get(field,0)+count
        value.update(totals)
        return value

    def _credit_worker_end(self,worker,progress):
        # Called under the session lock only AFTER join proved this worker's
        # actual END. Atomic pointer retirement prevents double-counted snapshots.
        if self._worker is not worker:return
        totals=self._progress_totals
        if totals is None:totals=self._progress_totals=dict(saved_files=0,known_files=0,conflicts=0)
        totals['saved_files']+=progress['saved_files'];totals['known_files']+=progress['known_files']
        totals['conflicts']+=len(progress['conflicts'])
        self._worker=None

    def _notify(self):
        callback=self.connection._status_changed
        if callback is not None:
            try:callback()
            except Exception:pass # A failed frontend cannot replace native ownership.

    @staticmethod
    def _manual_receive_kinds(snapshot):
        policy=snapshot.policy
        kinds=(('images',),('video',),('images','video'))
        if policy is None:return kinds
        if policy.staged_receive_targets:return tuple(scope for scope in kinds if snapshot.staged_receive_available(scope))
        if snapshot.associated and snapshot.independent_video_available:return (('video',),)
        if not snapshot.associated or not snapshot.destination_available:return ()
        if (not policy.enabled or snapshot.direction!='phone_to_desktop' or policy.phone_to_pc_delete
                or policy.pc_to_phone_delete or policy.mapping_store is None or policy.job_catalog is None):
            return ()
        return kinds if snapshot.include_videos else (('images',),)

    @classmethod
    def _automatic_setup_kinds(cls,snapshot):
        allowed=cls._manual_receive_kinds(snapshot)
        policy=snapshot.policy
        if policy is None or policy.staged_receive_targets:return allowed
        pending=policy.pending_automatic_receive
        return (pending.kinds,) if pending is not None and pending.kinds in allowed else ()

    def _first_receive_choice(self,*,automatic=False):
        connection=self.connection
        if connection._media_support is None:return None
        from magnolie_media_sync import effective
        from magnolie_media_retention import NativeMediaRetention
        with connection._operation():
            kinds=connection._private_receive_kinds()
            if not connection._manual_receive_kinds_supported(kinds):return None
            intent=connection._media_transport.intent_for(kinds[0])
            if intent is None or effective(intent.body)['auto_mode']!=('wifi' if automatic else 'manual'):return None
            before=connection._preferences.read()
            if automatic:
                if kinds not in self._automatic_setup_kinds(before):return None
            elif kinds not in self._manual_receive_kinds(before):
                raise TransferError('photo_schedule_not_ready')
            with NativeMediaRetention(connection._authority.binding.native_directory) as book:
                started=time.monotonic()
                fence=(book.saved_book_version(),started,started+book.MAX_ACTIVE_COPY_SECONDS)
            if automatic and before.policy is not None and (pending:=before.policy.pending_automatic_receive) is not None:
                if pending.book_version!=fence[0]:raise TransferError('media_retention_lease_changed')
            return intent,kinds,before,fence

    def start(self, operation, album_id=None, *, schedule_run=None, job_owner=None,historical_choice=None,destination_path=None,video_album_id=None):
        if operation not in ('enable','disable','request_read','discover','sync','stop','mode_manual','mode_automatic','automatic','resume_automatic',
                'inspect_recovery','recover_saved','repair_receipt','animations_separate','animations_together','captures_separate','captures_together',
                'videos_enable','videos_disable','videos_request_read','videos_discover','videos_sync','videos_destination','videos_default_destination',
                'photos_destination','photos_default_destination','sync_selected','sync_shared','setup_automatic_receive'):
            raise TransferError('photo_sync_invalid_action')
        if (video_album_id is not None and (operation!='sync_selected' or type(video_album_id) is not str)
                or operation=='sync_selected' and (album_id is not None and type(album_id) is not str or album_id is None and video_album_id is None)):
            raise TransferError('photo_sync_invalid_action')
        if ((operation in ('videos_destination','photos_destination')) != (destination_path is not None)
                or destination_path is not None and (type(destination_path) is not str or not destination_path or len(destination_path)>4096)):
            raise TransferError('photo_sync_invalid_action')
        if operation in ('animations_separate','animations_together','captures_separate','captures_together'):
            if type(historical_choice) is not str or historical_choice!='keep_existing':
                raise TransferError('photo_preferences_historical_layout_choice_required')
        elif historical_choice is not None:raise TransferError('photo_sync_invalid_action')
        if ((operation in ('recover_saved','repair_receipt')) != (job_owner is not None)
                or job_owner is not None and (type(job_owner) is not str or re.fullmatch('[0-9a-f]{32}',job_owner) is None)):
            raise TransferError('photo_sync_invalid_action')
        transport=getattr(self.connection,'_media_transport',None)
        if (operation in ('sync','videos_sync','sync_selected','sync_shared','automatic','setup_automatic_receive')
                and transport is not None and transport.requires_safe_return()):
            raise TransferError('media_source_native_composition_required')
        with self._lock:
            self.connection._ready() # A retained session cannot admit another action.
            running=self._running
            notify=not (running and (
                operation=='disable' and (self._disable_pending or self._primary==operation) or
                operation=='videos_disable' and (self._video_disable_pending or self._primary==operation) or
                operation=='stop' and (self._drain_stop if self._draining else self._stop.is_set())))
            if operation.startswith('mode_') and running:
                if self._mode_claimed or self._disable_pending or self._primary=='disable':
                    raise TransferError('photo_sync_busy')
                mode=operation.removeprefix('mode_')
                notify=self._pending_mode is None
                if mode!=self._pending_mode:
                    self._pending_mode=mode
                    self._schedule.set_mode(mode) # Commit UI mode after real I/O END.
            elif operation in ('stop','disable','videos_disable') and running:
                self.connection._wifi_output_choice=None
                self._disable_pending=operation=='disable' or self._disable_pending
                self._video_disable_pending=operation=='videos_disable' or self._video_disable_pending
                self._automatic_paused=True
                if self._draining:
                    if operation=='stop':
                        self._drain_stop=True
                        self._stop.set()
                    elif notify:
                        # Keep the actual result even if another call completes meanwhile.
                        self._drain_stopping=True
                elif notify:
                    self._stop.set(); worker=self._worker
                    # Preserve the joined result. The loop records any work STOP actually skips.
                    if operation!='stop' or worker is not None or self._state not in ('complete','held','conflicts','canceled'):
                        self._state='stopping'
                    if worker is not None:worker.stop()
                    self.connection._wake_album_worker()
            elif operation=='stop':
                self.connection._wifi_output_choice=None
                self._automatic_paused=True;self._state='canceled'
                return self.snapshot()
            else:
                if running:raise TransferError('photo_sync_busy')
                if operation=='sync' and not any(album['album_id']==album_id for album in self._albums):
                    raise TransferError('file_desktop_source_album_not_current')
                if operation=='videos_sync' and not any(album['album_id']==album_id for album in self._video_albums):
                    raise TransferError('file_desktop_source_album_not_current')
                if operation=='sync_selected':
                    if album_id is not None and not any(album['album_id']==album_id for album in self._albums):
                        raise TransferError('file_desktop_source_album_not_current')
                    if video_album_id is not None and (not self._video_enabled or not any(album['album_id']==video_album_id for album in self._video_albums)):
                        raise TransferError('file_desktop_source_album_not_current')
                if operation=='automatic' and (schedule_run is None or self._schedule.active is not schedule_run
                        or self._schedule.mode!='automatic'):
                    raise TransferError('photo_sync_invalid_action')
                first_receive=None
                private_output=None
                if operation=='sync_shared' and getattr(self.connection,'_media_support',None) is not None:
                    for kind in ('images','video'):
                        intent=self.connection._private_manual_output(kind)
                        if intent is not None:
                            private_output=(kind,intent)
                            break
                    mixed=self.connection._private_mixed_collection_intent()
                    if private_output is None and mixed is not None:private_output=('mixed',mixed)
                elif operation=='automatic' and getattr(self.connection,'_media_support',None) is not None:
                    wifi_choice=self.connection._wifi_output_choice
                    intent=self.connection._private_automatic_output()
                    if intent is not None:
                        if (wifi_choice is not self.connection._wifi_output_choice
                                or self._wifi_output_started is wifi_choice):
                            raise TransferError('media_source_wifi_automatic_composition_required')
                        self._wifi_output_started=wifi_choice
                        private_output=(wifi_choice.kind,intent)
                if (operation=='sync_shared' and private_output is not None
                        and self.connection.desktop_snapshot().get('collection_manual_outgoing_ready') is not True):
                    raise TransferError('media_source_current_send_control_required')
                if operation=='sync_shared' and private_output is None:first_receive=self._first_receive_choice()
                if operation=='setup_automatic_receive':
                    first_receive=self._first_receive_choice(automatic=True)
                    if first_receive is None:raise TransferError('media_automatic_receive_setup_not_available')
                if operation in ('sync','videos_sync','sync_selected','sync_shared') and first_receive is None and private_output is None:
                    schedule_run=self._schedule.request_now()
                if operation in ('sync','videos_sync','sync_selected','sync_shared','automatic'):
                    self._progress_totals=dict(saved_files=0,known_files=0,conflicts=0)
                self._stop.clear(); self._error=None; self._state=operation;self._recovery_result=None
                if not operation.startswith('mode_'):
                    self._active_media='video' if operation.startswith('videos_') or operation=='sync_selected' and album_id is None else 'images'
                if operation not in ('automatic','inspect_recovery','recover_saved','repair_receipt','animations_separate','animations_together',
                        'captures_separate','captures_together','videos_destination','videos_default_destination','photos_destination','photos_default_destination'):
                    self._automatic_paused=False
                self._running=True
                self._primary=operation
                arguments=(operation,album_id,schedule_run,job_owner,historical_choice,destination_path)
                if operation=='sync_selected':arguments+=(video_album_id,)
                self._thread=threading.Thread(target=self._run,args=arguments,
                    kwargs=({'layout_stop':self._stop} if historical_choice is not None else
                        {'first_receive':first_receive} if first_receive is not None else
                        {'private_output':private_output} if private_output is not None else {}),
                    name='magnolie-photo-desktop-action',daemon=True)
                try:self._thread.start()
                except BaseException:
                    self._running=False
                    self._primary=None
                    if schedule_run is not None:self._schedule.finished(schedule_run)
                    raise
        if notify:self._notify()
        return self.snapshot()

    def join(self, timeout=None):
        thread=self._thread
        if thread is not None:thread.join(timeout)
        timer=self._timer
        if self.connection._closed.is_set() and timer is not None:timer.join(timeout)
        return (thread is None or not thread.is_alive()) and (not self.connection._closed.is_set() or timer is None or not timer.is_alive())

    def _schedule_scope(self):
        # A schedule observation must not run _local()/mapping availability
        # concurrently with native source/control I/O. Busy is simply not due,
        # never a new consent epoch or permission to inspect held cache leases.
        connection=self.connection
        if not connection._gate.acquire(blocking=False):return None
        try:return self._schedule_scope_owned()
        finally:connection._gate.release()

    def _schedule_scope_owned(self):
        # Scheduling is not READ authority. Its generation is the authenticated
        # source-policy witness; every scan/file still obtains fresh native grants.
        # Do not take the UI lock from the schedule's native-scope callback.
        transport=self.connection._media_transport
        if transport is not None and transport.requires_safe_return():return None
        if getattr(self.connection,'_media_support',None) is not None:
            output=self.connection._private_automatic_output()
            if output is not None:
                try:
                    binding=self.connection._controls.binding('0'*64,sender_is_local=True)
                    if binding is not None:
                        from hashlib import sha256
                        return NativePhotoSyncScope(binding,sha256(canonical(output.body)).hexdigest(),self.connection)
                except (TransferError,OSError,InvalidTag):pass
                return None
            kinds=self.connection._private_receive_kinds()
            if not kinds:return None
            try:
                from magnolie_media_sync import effective
                token=transport.intent_for(kinds[0])
                if token is None:return None
                if (effective(token.body)['auto_mode']=='wifi'
                        and self.connection._receiving_policy(media_type=kinds[0]).policy.pending_automatic_receive is not None):
                    return None
                # Every selected type needs its own live native receive binding.
                # No fallback to legacy photo-only scheduling for a mixed run.
                bindings=[self.connection._receive_binding(media_type=kind) for kind in kinds]
                from hashlib import sha256
                return NativePhotoSyncScope(bindings[0],sha256(canonical(token.body)).hexdigest(),self.connection,source_intent=token)
            except (TransferError,OSError,InvalidTag):return None
        if transport is not None:
            sending=self.connection._media_sending_state or {}
            outgoing=next((token for kind in ('images','video')
                if sending.get('photos' if kind=='images' else 'videos') is True
                and (token:=transport.intent_for(kind,to_phone=True)) is not None),None)
            if outgoing is not None:
                try:
                    binding=self.connection._controls.binding('0'*64,sender_is_local=True)
                    if binding is not None:
                        from hashlib import sha256
                        return NativePhotoSyncScope(binding,sha256(canonical(outgoing.body)).hexdigest(),self.connection)
                except (TransferError,OSError):return None
            receiving=getattr(self.connection,'_media_receiving_state',{})
            for kind in ('images','video'):
                incoming=transport.intent_for(kind)
                if incoming is not None and receiving.get('photos' if kind=='images' else 'videos') is True:
                    try:
                        from hashlib import sha256
                        return NativePhotoSyncScope(self.connection._receive_binding(media_type=kind),
                            sha256(canonical(incoming.body)).hexdigest(),self.connection,source_intent=incoming)
                    except (TransferError,OSError):return None
        status=self.connection._source_status
        if not self._enabled or status is None or not status.enabled or not status.associated or status.repair_pending:return None
        try:return NativePhotoSyncScope(self.connection._receive_binding(),status.version,self.connection)
        except (TransferError,OSError):return None

    def shared_settings_changed(self):
        """Only actual matched native transport observations call this hook."""
        if self.connection._closed.is_set():return
        from magnolie_media_sync import effective
        transport=self.connection._media_transport
        sending=self.connection._media_sending_state or {}
        private_media=getattr(self.connection,'_media_support',None) is not None
        output=self.connection._private_automatic_output() if private_media else None
        token=output or (next((value for kind in ('images','video')
            if sending.get('photos' if kind=='images' else 'videos') is True
            and (value:=transport.intent_for(kind,to_phone=True)) is not None),None) if transport is not None and not private_media else None)
        if token is None and transport is not None:
            receiving=getattr(self.connection,'_media_receiving_state',{})
            kinds=self.connection._private_receive_kinds() if private_media else ('images','video')
            token=next((value for kind in kinds
                if receiving.get('photos' if kind=='images' else 'videos') is True
                and (value:=transport.intent_for(kind)) is not None
                and (not private_media or not receiving.get('automatic_pending')
                    or effective(value.body)['auto_mode']!='wifi')),None)
        automatic=token is not None and effective(token.body)['auto_mode']=='wifi'
        with self._lock:
            if self.connection._closed.is_set():return
            previous=self._shared_schedule_token
            if previous is token:return # Duplicate echo cannot undo local Stop/manual mode.
            self._shared_schedule_token=token;self._shared_automatic=automatic
            self._mode='automatic' if automatic else 'manual'
            if (output is not None and not self._running
                    and self._wifi_output_started is not self.connection._wifi_output_choice):
                self._automatic_paused=False
        # Same token/echo never clears _automatic_paused after explicit Stop.
        self._schedule.set_mode('automatic' if automatic else 'manual')
        self._ensure_timer()

    def _ensure_timer(self):
        with self._lock:
            if ((not self._enabled and not self._shared_automatic) or self._mode!='automatic' or self.connection._closed.is_set()
                    or self._timer is not None and self._timer.is_alive()):return
            self._timer=threading.Thread(target=self._automatic_loop,name='magnolie-photo-schedule',daemon=True)
            self._timer.start()

    def _automatic_loop(self):
        try:
            while not self.connection._closed.wait(self.AUTO_TICK_SECONDS):
                with self._lock:
                    if self._running or self._automatic_paused or not self._enabled and not self._shared_automatic:continue
                    if self._shared_automatic and self.connection._native_wifi_current() is not True:continue
                    if (self._wifi_output_started is not None and self._wifi_output_started is self.connection._wifi_output_choice
                            and self.connection._private_automatic_output() is self._shared_schedule_token):
                        continue
                    run=self._schedule.take_due()
                    if run is None:continue
                    try:self.start('automatic',schedule_run=run)
                    except Exception as error:
                        self._schedule.finished(run);self._automatic_paused=True
                        self._state='held';self._error=_desktop_status_error(error)
        except Exception as error:
            with self._lock:self._state='held';self._error=_desktop_status_error(error);self._automatic_paused=True
            self._notify()
        finally:self._schedule.close() # Active token remains held until its real action END.

    def _sync_activity(self, active):
        self._sync_active=active
        observer=self.connection._activity_changed
        if observer is not None:
            try:observer(self,active)
            except Exception:pass

    def _apply_mode(self, mode):
        if self._shared_schedule_token is not None:
            # Shared mode is its own protected register, not receiving consent.
            # A PC-only user must not enable RECEIVE just to choose manual/WLAN.
            with self.connection._operation():
                transport=self.connection._media_transport
                transport.change('auto_mode','wifi' if mode=='automatic' else 'manual')
                transport.send_settings()
                self.shared_settings_changed() # Invalidate scheduling until the new exact ACK/echo.
            return
        prefs=self.connection._preferences
        changed=prefs.set_mode(prefs.issue_action(),prefs.read(),mode)
        with self._lock:self._mode=changed.mode
        self._schedule.set_mode(mode)

    def _wait(self, generation, seconds=.25):
        if self._stop.is_set():raise TransferError('photo_sync_action_stopped')
        if self._shared_run_constraint is not None:self._shared_run_constraint.require_current()
        self.connection._ready()
        with self.connection._update_condition:
            if self.connection._update_generation==generation:
                self.connection._update_condition.wait(seconds)

    def _command(self, operation, *, _preparation=None, _deadline=None, **options):
        current=_preparation or (self._shared_run_constraint.require_current if self._shared_run_constraint is not None else None)
        if current is not None:options['native_current']=current
        if _preparation is not None:
            options.update(_preparation=_preparation,_preparation_deadline=_deadline)
        deadline=_deadline if _deadline is not None else time.monotonic()+MAX_TTL_MS/1000
        sent=False
        while time.monotonic()<deadline:
            generation=self.connection._update_generation
            if self._stop.is_set():raise TransferError('photo_sync_action_stopped')
            if self._shared_run_constraint is not None:self._shared_run_constraint.require_current()
            try:
                if not sent:
                    self.connection.request_source(self.connection.issue_receive_action(),operation,**options)
                    sent=True
                state=self.connection.source_state()
                if not state['pending']:
                    if _preparation is not None:_preparation()
                    return state
            except TransferError as error:
                if str(error) not in ('file_control_receiver_command_not_ready','file_desktop_source_controls_pending','file_desktop_connection_busy'):
                    raise
            self._wait(generation)
        raise TransferError('photo_sync_native_reply_timeout')

    def _start_worker(self,factory,*args,**options):
        # This exact error is raised before the factory owns the connection
        # lane or creates a worker. Never retry an admitted/held worker or any
        # other failure, and never renew the original operation/book deadline.
        deadline=time.monotonic()+MAX_TTL_MS/1000
        while time.monotonic()<deadline:
            generation=self.connection._update_generation
            if self._stop.is_set():raise TransferError('photo_sync_action_stopped')
            if self._shared_run_constraint is not None:self._shared_run_constraint.require_current()
            try:return factory(self.connection.issue_receive_action(),*args,**options)
            except TransferError as error:
                if str(error)!='file_desktop_connection_busy':raise
            self._wait(generation)
        raise TransferError('photo_sync_native_reply_timeout')

    def _local_enabled(self, enabled):
        connection=self.connection; preferences=connection._preferences; before=preferences.read()
        if enabled and (before.policy is None or before.policy.mapping_store is None or before.policy.job_catalog is None):
            from magnolie_media_storage_bootstrap import NativeMediaStorageBootstrap
            bootstrap=NativeMediaStorageBootstrap(connection._authority)
            try:bootstrap.prepare(bootstrap.issue_action(),before)
            finally:bootstrap.close()
            before=preferences.read()
        policy=before.policy
        if enabled and (before.direction!='phone_to_desktop'
                or policy is not None and (policy.phone_to_pc_delete or policy.pc_to_phone_delete)):
            raise TransferError('file_desktop_album_options_unavailable')
        choice=None
        if enabled and (policy is None or policy.destination is None):
            choice=connection._destination.choose_default(connection._destination.issue_action())
        if policy is None or policy.enabled is not enabled or not before.associated:
            options={} if policy is not None else dict(include_videos=False,separate_animations=False,
                separate_own_recordings=False,direction='phone_to_desktop')
            before=preferences.configure(preferences.issue_action(),before,enabled=enabled,mode=before.mode,
                phone_to_pc_delete=policy.phone_to_pc_delete if policy is not None else False,
                destination_choice=choice,**options)
        with self._lock:
            self._enabled=enabled;self._mode=before.mode;self._separate_animations=before.separate_animations
            self._separate_captures=before.separate_own_recordings
            self._destination=before.policy.destination.path if before.policy and before.policy.destination else None
            self._video_enabled=bool(before.policy and before.policy.videos and before.policy.videos.enabled)
            self._video_destination=before.policy.videos.destination.path if before.policy and before.policy.videos and before.policy.videos.destination else None
        self._schedule.set_mode(before.mode if enabled else 'manual')
        connection.send_controls()

    def _local_video_enabled(self, enabled):
        connection=self.connection; preferences=connection._preferences; before=preferences.read()
        if enabled:
            if not connection._video_data_handlers_ready or not connection._authority.video_available():
                raise TransferError('file_desktop_video_data_join_unavailable')
            if (before.policy is None or not before.policy.enabled or not before.associated
                    or before.direction!='phone_to_desktop' or before.policy.mapping_store is None or before.policy.job_catalog is None
                    or before.policy.phone_to_pc_delete or before.policy.pc_to_phone_delete):
                raise TransferError('file_desktop_album_options_unavailable')
            # Restore only the already enabled/associated base session. This
            # never enables an absent/off photo policy or changes its mode.
            self._local_enabled(True)
            before=preferences.read()
        chooser=None
        try:
            choice=None
            if enabled and (before.policy.videos is None or before.policy.videos.destination is None):
                from magnolie_photo_destination import NativeVideoDestinationController
                chooser=NativeVideoDestinationController(connection._authority)
                choice=chooser.choose_default(chooser.issue_action())
            saved=preferences.set_video_scope(preferences.issue_action(),before,enabled=enabled,destination_choice=choice)
        finally:
            if chooser is not None:chooser.close()
        with self._lock:
            self._video_enabled=bool(saved.policy.videos and saved.policy.videos.enabled)
            self._video_destination=saved.policy.videos.destination.path if saved.policy.videos and saved.policy.videos.destination else None
            if enabled:self._video_supported=True
            if not enabled:self._video_albums=[];self._video_permission=None
        return saved

    def _prepare_video(self):
        connection=self.connection
        if not connection._video_data_handlers_ready:
            raise TransferError('file_desktop_video_data_join_unavailable')
        connection._require_video_metadata_scope()
        state=self._command('status')
        if state['status'].repair_pending:raise TransferError('photo_sync_source_repair_pending')
        # Metadata tickets alone are not a data-ACK witness. This exact current
        # native binding must exist BEFORE the positive session configuration.
        connection._receive_binding(media_type='video')
        self._command('configure_videos',enabled=True) # Required even for saved ON/idempotent policy.
        with self._lock:self._video_supported=True

    def _prepare_shared_incoming(self,media_type):
        # Adopt only an already granted native receiver. Do not call the legacy
        # enable/configure path: a shared choice cannot manufacture phone SEND,
        # a local destination/consent or Android OS READ permission.
        connection=self.connection;before=connection._preferences.read()
        if before.policy is None or not before.associated or not (
                before.policy.enabled or media_type=='video' and before.independent_video_available):
            raise TransferError('media_source_shared_incoming_review_required')
        connection._receive_binding(media_type=media_type)
        with self._lock:
            self._enabled=before.policy.enabled
            self._destination=before.policy.destination.path if before.policy.destination is not None else None
            self._separate_animations=before.separate_animations;self._separate_captures=before.separate_own_recordings
            videos=before.policy.videos
            self._video_enabled=bool(videos is not None and videos.enabled)
            self._video_destination=videos.destination.path if videos is not None and videos.destination is not None else None
        state=self._command('status');status=state['status']
        if status.repair_pending or not status.send_enabled_for(media_type) or not status.associated:
            raise TransferError('media_source_shared_incoming_review_required')
        if media_type=='video':
            connection._require_video_metadata_scope()
            if before.policy.video_only_receive:
                armed=self._command('configure_videos',enabled=True)['status']
                if armed!=replace(status,request_id=armed.request_id,operation='configure_videos'):
                    raise TransferError('media_source_shared_incoming_review_required')
            with self._lock:self._video_supported=True

    def _prepare_first_receive(self, choice, require_current, *, automatic_setup=False):
        from magnolie_media_storage_bootstrap import NativeMediaStorageBootstrap
        connection=self.connection
        _,kinds,before,fence=choice
        deadline=fence[1]+min(10,MAX_TTL_MS/1000)

        def current():
            require_current()
            if (time.monotonic()>=deadline or connection._private_receive_kinds()!=kinds
                    or not connection._manual_receive_kinds_supported(kinds)):
                raise TransferError('media_first_receive_admission_ended')
            return True

        def inspect(action, retry):
            while True:
                current()
                generation=connection._update_generation
                try:
                    with connection._operation():
                        return action()
                except TransferError as error:
                    if str(error) not in ('file_desktop_connection_busy',retry):raise
                self._wait(generation,min(.25,max(0,deadline-time.monotonic())))

        def prepare():
            current()
            if connection._preferences.read()!=before:
                raise TransferError('photo_preferences_cas_conflict')
            saved=before
            if before.policy is None or before.policy.staged_receive_targets:
                bootstrap=NativeMediaStorageBootstrap(connection._authority)
                try:saved=bootstrap.prepare_first_receive(bootstrap.issue_action(_native_current=current),before,kinds,
                    automatic_book=fence[0] if automatic_setup else None)
                finally:bootstrap.close()
            if 'video' in kinds:connection._require_video_metadata_scope()
            current()
            connection._send_controls(now_ms)
            return saved

        saved=inspect(prepare,None)
        with self._lock:
            self._enabled=saved.policy.enabled
            self._destination=saved.policy.destination.path if saved.policy.destination is not None else None
            self._separate_animations=saved.separate_animations;self._separate_captures=saved.separate_own_recordings
            videos=saved.policy.videos
            self._video_enabled=bool(videos and videos.enabled)
            self._video_destination=videos.destination.path if videos and videos.destination else None
            self._state='waiting'
        self._notify()

        def command(operation,**options):
            try:return self._command(operation,_preparation=current,_deadline=deadline,**options)
            finally:connection._retire_receive_preparation(current)

        # A genuine no-policy response may bootstrap phone SEND. A saved OFF
        # or foreign association stays held, and neither result grants READ.
        status=command('status')['status']
        if status.revision==0 and not status.repair_pending:
            if kinds==('video',):
                status=command('configure_videos',enabled=True,_first_policy=status)['status']
                if status.enabled:raise TransferError('media_source_shared_incoming_review_required')
            else:
                status=command('configure',enabled=True,kinds=tuple(sorted(source_messages.KINDS)),_first_policy=status)['status']
        if status.repair_pending or not status.associated or 'images' in kinds and not status.enabled:
            raise TransferError('media_source_shared_incoming_review_required')

        if 'video' in kinds:
            previous=status
            video=previous.videos
            if video is None or not video.enabled and (kinds==('video',) or video.revision!=0):
                raise TransferError('media_source_shared_incoming_review_required')
            if kinds==('video',):
                # A first video grant changes the aggregate SEND bit. The
                # Android owner can rearm only after the positive file echo.
                inspect(lambda:connection._receive_binding(media_type='video'),'file_desktop_receive_controls_not_agreed')
            status=command('configure_videos',enabled=True,_first_policy=previous)['status']
            if (not status.send_enabled_for('video') or 'images' in kinds and not status.enabled or not status.associated
                    or status.repair_pending or video.enabled
                    and status!=replace(previous,request_id=status.request_id,operation='configure_videos')):
                raise TransferError('media_source_shared_incoming_review_required')

        # Every selected type needs a current SEND/RECEIVE binding and its own
        # Android READ observation before a single transfer owner is reserved.
        for kind in kinds:
            inspect(lambda:connection._receive_binding(media_type=kind),'file_desktop_receive_controls_not_agreed')
        for kind in kinds:
            if not self._manual_read_covered(kind,self._discover(kind,command=command)):
                options={'media_type':'video'} if kind=='video' else {}
                permission=command('request_read',**options)['result'].state
                with self._lock:
                    self._active_media=kind
                    if kind=='video':self._video_permission=permission
                    else:self._permission=permission
                    self._state='permission_required'
                return None

        if automatic_setup:
            def arm():
                for kind in kinds:connection._receive_binding(media_type=kind)
                preferences=connection._preferences
                # Serialize Stop with the protected commit, never with a network wait.
                with self._lock:
                    current()
                    preferences.complete_automatic_receive(preferences.issue_action(_native_current=current),saved)
                    self._state='waiting'
                connection._local()
            inspect(arm,None)
            self.shared_settings_changed()
            return None

        while True:
            generation=connection._update_generation
            with self._lock:
                current()
                try:return self._schedule.request_now()
                except TransferError as error:
                    if str(error)!='photo_schedule_not_ready':raise
            self._wait(generation,min(.25,max(0,deadline-time.monotonic())))

    def _manual_read_covered(self,kind,catalog):
        if catalog.coverage=='none':return False
        if catalog.coverage!='selected_only':return True
        with self._lock:return bool(self._video_albums if kind=='video' else self._albums)

    def _retain_backup_destination(self,before,media_type,previous,selected,*,_native_current=None):
        if previous is None or previous==selected:return
        connection=self.connection;preferences=connection._preferences
        from magnolie_media_backups import NativeMediaBackupLocations
        from hashlib import sha256
        scope=sha256(canonical(dict(subject=preferences._subject,media_type=media_type))).hexdigest()
        def current():
            if _native_current is not None:_native_current()
            connection._ready()
            if preferences.read()!=before:raise TransferError('photo_preferences_cas_conflict')
            return True
        with NativeMediaBackupLocations(connection._authority.binding.native_directory,scope,current) as locations:
            retained=locations.read()
            if retained.parents and previous not in retained.parents:
                locations.choose(locations.issue_action(),retained,previous,retained.selected)

    def _choose_photo_destination(self,path):
        connection=self.connection;preferences=connection._preferences;before=preferences.read();policy=before.policy
        if policy is None or policy.enabled or not before.associated:
            raise TransferError('photo_preferences_destination_choice_requires_off')
        chooser=connection._destination
        choice=(chooser.choose_default(chooser.issue_action()) if path is None else chooser.choose_custom(chooser.issue_action(),path))
        self._retain_backup_destination(before,'images',policy.destination,choice.destination)
        saved=preferences.set_photo_destination(preferences.issue_action(),before,choice,historical_choice='keep_existing')
        self._destination_choice_committed('images',saved)

    def _choose_video_destination(self, path):
        connection=self.connection;preferences=connection._preferences;before=preferences.read()
        if not connection._video_data_handlers_ready or not connection._authority.video_available():
            raise TransferError('file_desktop_video_data_join_unavailable')
        if (before.policy is None or not before.policy.enabled or not before.associated
                or before.policy.videos is not None and before.policy.videos.enabled):
            raise TransferError('video_preferences_destination_choice_requires_off')
        from magnolie_photo_destination import NativeVideoDestinationController
        chooser=NativeVideoDestinationController(connection._authority)
        try:
            choice=(chooser.choose_default(chooser.issue_action()) if path is None else chooser.choose_custom(chooser.issue_action(),path))
            previous=before.policy.videos.destination if before.policy.videos is not None else None
            self._retain_backup_destination(before,'video',previous,choice.destination)
            saved=preferences.set_video_scope(preferences.issue_action(),before,enabled=False,destination_choice=choice,historical_choice='keep_existing')
        finally:chooser.close()
        self._destination_choice_committed('video',saved)

    def _destination_choice_committed(self,kind,saved):
        # Passive metadata only; never starts a transfer, changes consent or
        # sends controls while reflecting an explicitly selected destination.
        with self._lock:
            self._active_media=kind
            if kind=='images':
                self._destination=saved.policy.destination.path;self._state='off';self._albums=[];self._permission=None
                self._error=None
            else:
                self._video_supported=True;self._video_enabled=False
                self._video_destination=saved.policy.videos.destination.path
                self._state='videos_off';self._video_albums=[];self._video_permission=None

    def _disable_video(self):
        saved=self._local_video_enabled(False) # Local consent closes before any remote output or failure.
        if saved.policy.video_only_receive:
            self.connection.send_controls()
        elif saved.policy.enabled:
            self._command('status')
            self._command('configure_videos',enabled=False)
        with self._lock:self._state='videos_off';self._active_media='video'

    def _discover(self, media_type='images', *, command=None):
        command=command or self._command
        options={'media_type':'video'} if media_type=='video' else {}
        state=command('discover',**options)
        while state['catalog'].next_cursor is not None:state=command('catalog_page',**options)
        albums=[dict(album_id=album.album_id,display_name=album.display_name,kind=album.kind,
            visible_images=album.visible_images,needs_choice=album.needs_choice) for album in state['albums']]
        with self._lock:
            if media_type=='video':self._video_albums=albums
            else:self._albums=albums
            self._state='albums' if state['catalog'].coverage!='none' else 'permission_required'
        return state['catalog']

    def _run(self, operation, album_id, schedule_run=None, job_owner=None,historical_choice=None,destination_path=None,video_album_id=None,
            *,first_receive=None,private_output=None,layout_stop=None):
        syncing=operation in ('sync','videos_sync','sync_selected','sync_shared','automatic')
        automatic_setup=operation=='setup_automatic_receive'
        reported=syncing and first_receive is None
        if reported:self._sync_activity(True)
        shared_constraint=None
        mixed_admission=None
        skipped_on_stop=False
        try:
            book_fence=None
            shared_token=None
            transport=self.connection._media_transport
            private_media=getattr(self.connection,'_media_support',None) is not None
            if private_output is not None:
                kind,intent=private_output
                current=(self.connection._private_mixed_collection_intent() if kind=='mixed'
                    else self.connection._private_outgoing_intent(kind))
                if current is not intent:raise TransferError('media_source_current_intent_required')
            if (operation=='automatic' and private_output is not None
                    and self.connection._private_automatic_output(private_output[0]) is not private_output[1]):
                raise TransferError('media_source_wifi_automatic_composition_required')
            if automatic_setup and (first_receive is None or not private_media):
                raise TransferError('media_automatic_receive_setup_not_available')
            if (syncing or automatic_setup) and transport is not None and transport.requires_safe_return():
                raise TransferError('media_source_native_composition_required')
            if (syncing or automatic_setup) and private_media:
                if private_output is None and any(transport.intent_for(kind,to_phone=True) is not None for kind in ('images','video')):
                    # Do not silently complete the phone half of a two-way run.
                    raise TransferError('media_source_native_composition_required')
                if private_output is None and not self.connection._private_receive_kinds():
                    raise TransferError('media_source_current_intent_required')
            if (syncing or automatic_setup) and transport is not None and (private_media or transport._display_body is not None):
                # Once shared settings exist, legacy selected-album actions
                # cannot bypass OFF/pending settings using receiving consent.
                # The cache only selects this restrictive gate; actual intent
                # identity, never display values, decides whether work may start.
                if operation=='sync_selected':
                    kinds=(['images'] if album_id is not None else [])+(['video'] if video_album_id is not None else [])
                elif operation in ('sync','videos_sync'):kinds=['video'] if operation=='videos_sync' else ['images']
                else:kinds=[kind for kind in ('images','video')
                    if transport.intent_for(kind) is not None or transport.intent_for(kind,to_phone=True) is not None]
                if not kinds or any(transport.intent_for(kind) is None and transport.intent_for(kind,to_phone=True) is None for kind in kinds):
                    raise TransferError('media_source_current_intent_required')
                shared_token=transport.intent_for(kinds[0]) or transport.intent_for(kinds[0],to_phone=True)
                if operation=='automatic' and (not self._shared_automatic or self._shared_schedule_token is not shared_token):
                    raise TransferError('media_source_wifi_automatic_composition_required')
            if syncing and shared_token is None:
                from magnolie_media_retention import maintain_native_media_trash
                maintain_native_media_trash(self.connection._authority.binding.native_directory,
                    lambda:not self._stop.is_set() and not self.connection._closed.is_set())
            if first_receive is not None:
                if shared_token is not first_receive[0] or tuple(kinds)!=first_receive[1]:
                    raise TransferError('media_first_receive_original_intent_lost')
                from magnolie_media_retention import NativeMediaRetention
                book_fence=first_receive[3]
            elif operation in ('sync_selected','sync_shared') or shared_token is not None:
                from magnolie_media_retention import NativeMediaRetention
                with NativeMediaRetention(self.connection._authority.binding.native_directory) as policy:
                    started=time.monotonic()
                    book_fence=(policy.saved_book_version(),started,started+policy.MAX_ACTIVE_COPY_SECONDS)
                if operation=='automatic' and private_output is not None:
                    choice=self.connection._wifi_output_choice
                    if (choice is None or choice.book_version!=book_fence[0]
                            or self.connection._private_automatic_output(private_output[0]) is not private_output[1]):
                        raise TransferError('media_source_original_book_required')
            if shared_token is not None:
                original_book=book_fence
                original_kinds=tuple(kinds)
                def original_current():
                    self.connection._ready();now=time.monotonic()
                    if (self._stop.is_set() or not original_book[1]<=now<original_book[2]
                            or self.connection._native_metadata_current() is not True
                             or (operation=='automatic' or automatic_setup) and self.connection._native_wifi_current() is not True
                            or any(transport.intent_for(kind) is not shared_token
                                and transport.intent_for(kind,to_phone=True) is not shared_token for kind in original_kinds)):
                        raise TransferError('media_incoming_operation_ended')
                    # Socket callbacks use their own protected DB owner, never
                    # the album worker's SQLite object from another thread.
                    with NativeMediaRetention(self.connection._authority.binding.native_directory) as current_book:
                        if current_book.saved_book_version()!=original_book[0]:raise TransferError('media_retention_lease_changed')
                    return True
                shared_constraint=_NativeMediaOperationConstraint(original_current)
                self._shared_run_constraint=shared_constraint
                shared_constraint.require_current()
                if first_receive is not None:
                    schedule_run=self._prepare_first_receive(first_receive,shared_constraint.require_current,automatic_setup=automatic_setup)
                    if schedule_run is None:return
                    self._sync_activity(True)
                    reported=True
                if private_output is not None and private_output[0]=='mixed':
                    pending=self.connection.begin_mixed_pc_preflight(shared_constraint.require_current)
                    matched=pending.wait_for_reply(self._stop.is_set)
                    mixed_admission=self.connection.finish_mixed_pc_preflight(pending,accept=matched)
                    if mixed_admission is None:raise TransferError('media_mixed_preflight_current_owner_required')
                    mixed_admission.claim(self)
                    mixed_admission.require_unmapped_sources(self,self.connection._mappings)
                if operation=='sync_shared' and private_output is not None:
                    output_kinds=('images','video') if mixed_admission is not None else (private_output[0],)
                    self.connection.recover_pending_pc_source_end(shared_constraint.require_current,output_kinds,mixed_admission)
                    self.connection.recover_pending_pc_source(
                        shared_constraint.require_current,output_kinds,self._stop.is_set,mixed_admission)
                from magnolie_media_retention import maintain_native_media_trash
                if not private_media or private_output is None:
                    maintain_native_media_trash(self.connection._authority.binding.native_directory,shared_constraint.require_current)
            if operation in ('enable','resume_automatic'):
                if operation=='resume_automatic':
                    before=self.connection._preferences.read();policy=before.policy
                    if (policy is None or not before.associated or not policy.enabled or before.mode!='automatic'
                            or not before.destination_available or policy.mapping_store is None or policy.job_catalog is None
                            or before.direction!='phone_to_desktop'
                            or policy.phone_to_pc_delete or policy.pc_to_phone_delete):
                        raise TransferError('photo_sync_resume_consent_changed')
                    with self._lock:
                        self._enabled=True;self._mode=before.mode;self._destination=policy.destination.path
                        self._separate_animations=before.separate_animations
                        self._separate_captures=before.separate_own_recordings
                        self._video_enabled=bool(policy.videos and policy.videos.enabled)
                        self._video_destination=policy.videos.destination.path if policy.videos and policy.videos.destination else None
                    self._schedule.set_mode(before.mode)
                    self.connection.send_controls()
                else:self._local_enabled(True)
                state=self._command('status'); status=state['status']
                if status.repair_pending:raise TransferError('photo_sync_source_repair_pending')
                if not status.enabled or not status.associated:
                    if operation=='resume_automatic':raise TransferError('photo_sync_source_consent_changed')
                    self._command('configure',enabled=True,kinds=tuple(sorted(source_messages.KINDS)))
                self._discover() # Existing OS READ needs no new prompt.
                if self.snapshot()['state']=='permission_required' and operation=='enable':
                    state=self._command('request_read')
                    with self._lock:self._permission=state['result'].state
                    self._notify()
                    deadline=time.monotonic()+self.READ_WAIT_SECONDS
                    while time.monotonic()<deadline:
                        self._discover() # Actual current coverage, never reply-as-READ.
                        self._notify()
                        if self.snapshot()['state']!='permission_required':break
                        self._wait(self.connection._update_generation,2)
            elif operation=='disable':
                with self._lock:self._disable_pending=True
            elif operation=='request_read':
                state=self._command('request_read')
                with self._lock:self._permission=state['result'].state; self._state='permission_required'
            elif operation=='discover':self._discover()
            elif operation in ('videos_enable','videos_discover','videos_request_read'):
                if operation=='videos_enable':self._local_video_enabled(True)
                self._prepare_video()
                if operation=='videos_request_read':
                    state=self._command('request_read',media_type='video')
                    with self._lock:self._video_permission=state['result'].state
                self._discover('video') # Actual native coverage, never a permission reply as READ.
            elif operation=='videos_disable':
                with self._lock:self._video_disable_pending=True
            elif operation in ('videos_destination','videos_default_destination'):self._choose_video_destination(destination_path)
            elif operation in ('photos_destination','photos_default_destination'):self._choose_photo_destination(destination_path)
            elif operation in ('animations_separate','animations_together','captures_separate','captures_together'):
                if layout_stop is None:layout_stop=self._stop
                if layout_stop.is_set():raise TransferError('photo_sync_action_stopped')
                setter=self.connection.set_future_animation_layout if operation.startswith('animations_') else self.connection.set_future_capture_layout
                changed=setter(self.connection.issue_receive_action(),
                    separate=operation.endswith('_separate'),historical_choice=historical_choice,_layout_stop=layout_stop)
                with self._lock:
                    self._separate_animations=changed.separate_animations
                    self._separate_captures=changed.separate_own_recordings
                    actual=self._separate_animations if operation.startswith('animations_') else self._separate_captures
                    self._state='layout' if actual==operation.endswith('_separate') else 'canceled'
            elif operation in ('inspect_recovery','recover_saved','repair_receipt'):
                if self._stop.is_set():raise TransferError('photo_sync_action_stopped')
                if operation=='recover_saved':
                    self.connection.recover_saved_confirmation(self.connection.issue_receive_action(),job_owner)
                elif operation=='repair_receipt':
                    self.connection.repair_saved_mapping_receipt(self.connection.issue_receive_action(),job_owner)
                if self._stop.is_set():raise TransferError('photo_sync_action_stopped')
                recovery=self.connection.inspect_photo_recovery(self.connection.issue_receive_action())
                with self._lock:
                    self._recovery=list(recovery);self._state='recovery'
                    self._recovery_result={'recover_saved':'confirmation_sent','repair_receipt':'receipt_repaired'}.get(operation)
            elif operation.startswith('mode_'):
                self._apply_mode(operation.removeprefix('mode_'))
                with self._lock:self._state='albums' if self._albums else 'permission_required'
            elif syncing:
                media_types=['video'] if operation=='videos_sync' else ['images']
                if operation=='sync_shared' or operation=='automatic' and self._shared_automatic:
                    transport=self.connection._media_transport
                    media_types=[kind for kind in ('images','video') if transport is not None and (
                        transport.intent_for(kind) is not None or transport.intent_for(kind,to_phone=True) is not None)]
                    if not media_types:raise TransferError('media_source_current_intent_required')
                if operation=='sync_selected':media_types=(['images'] if album_id is not None else [])+(['video'] if video_album_id is not None else [])
                if (operation=='automatic' and not private_media and 'video' not in media_types and self._video_enabled and self.connection._video_data_handlers_ready
                        and self.connection._authority.video_available()):media_types.append('video')
                for media_type in media_types:
                    if self._stop.is_set():
                        skipped_on_stop=True
                        break
                    if shared_constraint is not None:shared_constraint.require_current()
                    if book_fence is not None:
                        with NativeMediaRetention(self.connection._authority.binding.native_directory) as policy:
                            if policy.saved_book_version()!=book_fence[0]:raise TransferError('media_retention_lease_changed')
                    with self._lock:self._active_media=media_type
                    transport=self.connection._media_transport
                    outgoing=transport.intent_for(media_type,to_phone=True) if transport is not None else None
                    if outgoing is not None:
                        if operation=='automatic' and (not self._shared_automatic or self._shared_schedule_token is not outgoing):
                            raise TransferError('media_source_wifi_automatic_composition_required')
                        worker=self._start_worker(self.connection.start_mapped_media_worker,kind=media_type,
                            book_fence=book_fence,automatic=operation=='automatic',
                            native_current=shared_constraint.require_current if shared_constraint is not None else None,
                            **({'mixed':mixed_admission} if mixed_admission is not None else {}))
                        with self._lock:self._worker=worker;self._state='syncing'
                        self._notify()
                        while not worker.join(.25):
                            if self._stop.is_set():worker.stop()
                        progress=worker.progress()
                        with self._lock:
                            self._credit_worker_end(worker,progress)
                            self._state=progress['state'];self._error=progress['error']
                        if progress['state']!='complete':break
                        if not outgoing.requested_for(media_type):continue # PC-only never requests phone READ.
                    if first_receive is None:
                        if shared_constraint is not None and (private_media or operation in ('automatic','sync_shared')):
                            self._prepare_shared_incoming(media_type)
                        elif media_type=='video':self._prepare_video()
                        catalog=self.connection._source_catalog
                        if operation in ('automatic','sync_shared') or media_type=='video' or catalog is None or catalog.media_type!=media_type:
                            self._discover(media_type)
                    else:
                        catalog=self.connection._source_catalog
                        if catalog is None or catalog.media_type!=media_type:
                            catalog=self._discover(media_type)
                        if not self._manual_read_covered(media_type,catalog):
                            with self._lock:self._state='permission_required'
                            break
                    current=self._video_albums if media_type=='video' else self._albums
                    if not current and (first_receive is not None or len(media_types)==1) and operation in ('automatic','sync_shared'):
                        catalog=self.connection._source_catalog
                        if (catalog is not None and catalog.media_type==media_type and catalog.next_cursor is None
                                and catalog.coverage==('full_videos' if media_type=='video' else 'full_images')):
                            # Empty current inventory completes this observation,
                            # never deletion, restore or historic mapping authority.
                            with self._lock:self._state='complete'
                    selected_album=video_album_id if operation=='sync_selected' and media_type=='video' else album_id
                    if operation=='sync_shared' and any(album['needs_choice'] for album in current):
                        raise TransferError('file_desktop_source_album_choice_required')
                    albums=[album['album_id'] for album in current if not album['needs_choice']] if operation in ('automatic','sync_shared') else [selected_album]
                    if any(selected not in {album['album_id'] for album in current} for selected in albums):
                        raise TransferError('file_desktop_source_album_not_current')
                    complete=True
                    for selected in albums:
                        if self._stop.is_set():
                            skipped_on_stop=True
                            complete=False
                            break
                        if shared_constraint is not None:shared_constraint.require_current()
                        options=dict(media_type=media_type,activity_changed=lambda owner,active:self._notify())
                        if book_fence is not None:options['book_fence']=book_fence
                        if shared_constraint is not None:options['native_current']=shared_constraint.require_current
                        worker=self._start_worker(self.connection.start_album_worker,selected,True,**options)
                        with self._lock:self._worker=worker; self._state='syncing'
                        self._notify()
                        while not worker.join(.25):
                            if self._stop.is_set():worker.stop()
                        progress=worker.progress()
                        with self._lock:
                            self._credit_worker_end(worker,progress)
                            self._state=('syncing' if operation=='sync_selected' and media_type!=media_types[-1] and progress['state']=='complete' else progress['state'])
                            self._error=progress['error']
                        if progress['state']!='complete':complete=False;break
                    if not complete:break
                if operation=='sync_selected' and self._stop.is_set():
                    with self._lock:
                        if self._state in ('stopping','syncing','albums','discover'):self._state='canceled'
        except Exception as error:
            with self._lock:self._state='held';self._error=_desktop_status_error(error)
        finally:
            if mixed_admission is not None:
                try:self.connection.finish_mixed_pc_pass(mixed_admission)
                except TransferError:mixed_admission.close()
            if shared_constraint is not None:
                shared_constraint.close()
                if self._shared_run_constraint is shared_constraint:self._shared_run_constraint=None
            photos=videos=False
            failure=None
            with self._lock:
                # A joined worker can finish before STOP skips the next item.
                # A late STOP alone says nothing about unfinished work.
                if skipped_on_stop and self._state in ('stopping','syncing','complete','albums','discover'):
                    self._state='canceled'
                self._draining=True
            # Keep each decrease latched until idle. Claim before calling out:
            # callbacks can add the other kind, never retry an uncertain effect.
            while True:
                with self._lock:
                    primary_video=operation=='videos_disable' and self._video_disable_pending and not videos
                    if self._disable_pending and not photos and not primary_video:
                        photos=True
                        action='disable'
                    elif self._video_disable_pending and not videos:
                        videos=True
                        if operation!='videos_disable' and not self._drain_stop:
                            self._stop.clear() # Only discard the previous worker's stop.
                        action='videos_disable'
                    elif self._pending_mode is not None and not self._mode_claimed:
                        self._mode_claimed=True
                        mode=self._pending_mode
                        action='mode'
                    elif reported:
                        reported=False
                        action='activity'
                    elif schedule_run is not None:
                        run,schedule_run=schedule_run,None
                        action='schedule'
                    else:
                        self._disable_pending=self._video_disable_pending=False
                        self._pending_mode=self._primary=None
                        self._mode_claimed=False
                        self._drain_stopping=self._drain_stop=False
                        if failure is not None:self._state='held';self._error=failure
                        if self._state in ('held','conflicts','canceled'):self._automatic_paused=True
                        self._draining=self._running=False
                        break
                try:
                    if action=='disable':
                        self._local_enabled(False)
                        with self._lock:self._state='off'
                    elif action=='videos_disable':self._disable_video()
                    elif action=='mode':
                        # Never re-arm scheduling behind a full disable.
                        if operation!='mode_'+mode:
                            if photos:raise TransferError('photo_sync_busy')
                            self._apply_mode(mode)
                    elif action=='activity':self._sync_activity(False)
                    else:self._schedule.finished(run)
                except Exception as error:
                    if failure is None:failure=_desktop_status_error(error)
            self._notify()
            self._ensure_timer()


@dataclass(frozen=True)
class _NativeDesktopPhotoSelection:
    manifest: object
    source_run_id: str
    file_ids: tuple
    entries: tuple
    source_epoch: str
    media_type: str
    insertion_witness: bool
    mapping_snapshot: object
    version_parents: tuple = ()


@dataclass
class _NativeDesktopSourceCommand:
    ticket: object
    message: dict
    command: source_messages.SourceCommand
    remote_witness: tuple
    native_constraint: object = None
    sent: bool = False
    album_kind: str | None = None
    video_negotiated: bool = False
    video_policy_version: str | None = None
    preparation: object = None
