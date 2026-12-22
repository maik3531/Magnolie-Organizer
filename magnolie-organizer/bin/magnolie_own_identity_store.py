"""Private native eigenidentity choice, no bridge, export or provider permissions.

The host must hold its native book lock during each entry point. The pin callback
is a native source-registry observation, not a document/renderer permission.
No startup registration or UI confirmation path is supplied by this module.
"""
import hashlib
import hmac
import json
import os
from dataclasses import dataclass, field

from magnolie_contact_book_save_chain import NativeContactBookSaveChain, _strict_pairs
from magnolie_native_book_json import book_hash
from magnolie_contact_source_authority import NativeContactSourceApprovalStore as _Files
from magnolie_own_identity_resolver import capture, resolve

_DOMAIN = b'Magnolie/native-own-identity/v1\0'
_LIMIT = 256 * 1024


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def _hex(value):
    return isinstance(value, str) and len(value) == 64 and all(c in '0123456789abcdef' for c in value)


@dataclass(frozen=True)
class _Selection:
    saved: object = field(repr=False)
    primary: object = field(repr=False)
    binding: str = field(repr=False)
    stamp: str = field(repr=False)
    choices: bytes = field(repr=False)


class NativeOwnIdentityStore(NativeContactBookSaveChain):
    """Separate encrypted record, linked to the exact recognized native book.

    A selection token is operation-local. Only the native dialog acceptance
    path may call confirm; never deserialize a token or a user-supplied pin.
    The existing writer must call prepare/confirm under its native data lock.
    """
    _private = staticmethod(_Files._private)
    _locked = _Files._locked
    _read = _Files._read
    _write = _Files._write

    def __init__(self, root, capture_saved, current_binding, capture_primary, source_pin, current_native_data):
        if not isinstance(root, str) or not os.path.isabs(root) or not all(
                callable(x) for x in (capture_saved, current_binding, capture_primary, source_pin, current_native_data)):
            raise TypeError('own_identity_native_context_required')
        self.root, self._capture, self._binding = root, capture_saved, current_binding
        self._capture_primary, self._source_pin = capture_primary, source_pin
        self._native_data = current_native_data
        self._pending = None

    @staticmethod
    def _tag(key, label, value):
        return hmac.new(key, _DOMAIN + label + b'\0' + value, hashlib.sha256).hexdigest()

    def _save_chain_active(self, payload):
        return bool(payload['choices'])

    def _record(self, directory):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        if self._read(directory, '.transaction', 32) != b'clean\n':
            raise PermissionError('own_identity_store_pending')
        key = self._read(directory, '.key', 32)
        blob = self._read(directory, 'identity.aes', _LIMIT)
        if len(key) != 32 or len(blob) < 29 or blob[0] != 1:
            raise PermissionError('own_identity_store_invalid')
        clear = AESGCM(key).decrypt(blob[1:13], blob[13:], _DOMAIN)
        p = json.loads(clear)
        if (not isinstance(p, dict) or set(p) != {'version','generation','book','content','choices'}
                or type(p['version']) is not int or p['version'] != 1
                or not _hex(p['generation']) or not _hex(p['book']) or _json(p) != clear
                or not isinstance(p['choices'], list) or len(p['choices']) > 64
                or (not _hex(p['content']) if p['choices'] else p['content'] is not None)):
            raise PermissionError('own_identity_store_invalid')
        for c in p['choices']:
            if not isinstance(c, dict) or set(c) != {'proof','pin'} or not isinstance(c['proof'], dict) or not _hex(c['pin']):
                raise PermissionError('own_identity_store_invalid')
        return key, p

    def _write_chain_record(self, directory, key, payload):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        clear = _json(payload)
        if len(clear) + 29 > _LIMIT:
            raise ValueError('own_identity_store_budget')
        nonce = os.urandom(12)
        self._write(directory, 'identity.aes', b'\x01' + nonce + AESGCM(key).encrypt(nonce, clear, _DOMAIN))

    def _present(self):
        try:
            self._private(os.lstat(self.root), directory=True)
        except FileNotFoundError:
            return False
        return any(os.path.lexists(os.path.join(self.root, n)) for n in
                   ('.key','.transaction','identity.aes','.book-intent.json'))

    def _active_record(self):
        if not self._present():
            return None
        with self._locked() as d:
            key, p = self._record(d)
        return (key,p) if p['choices'] else None

    def _stamp(self):
        if not self._present():
            return ''
        with self._locked() as d:
            key,p = self._record(d)
            if self._intent(d,key,p) is not None:
                raise PermissionError('own_identity_save_pending')
            return self._tag(key,b'stamp',_json(p))

    def _publish(self, d, key, p):
        try:
            self._write(d,'.transaction',b'pending\n')
            self._remove_intent(d)
            self._write(d,'.key',key)
            self._write_chain_record(d,key,p)
            self._write(d,'.transaction',b'clean\n')
            if self._record(d) != (key,p):
                raise PermissionError('own_identity_write_unconfirmed')
        except Exception:
            try:
                self._write(d,'.transaction',b'pending\n')
            except Exception:
                pass
            raise

    def _observed(self):
        saved,binding = self._saved()
        primary,other = self._primary()
        if binding != other or primary.content_sha256 != saved.content_sha256:
            raise PermissionError('own_identity_primary_changed')
        return saved,primary,binding

    def _pin(self, snapshot, proof):
        # The callback must independently attest the exact local/provider/import
        # provenance from native state. A source ID by itself is insufficient.
        value = self._source_pin(snapshot,dict(proof))
        if not isinstance(value,str) or not value or len(value) > 8192:
            raise PermissionError('own_identity_source_not_recognized')
        return hashlib.sha256(b'Magnolie/own-identity/source-pin/v1\0'+value.encode('utf-8')).hexdigest()

    def begin_selection(self, selections):
        self._pending = None
        saved,primary,binding = self._observed()
        stamp = self._stamp()
        if not isinstance(selections,list) or not 1 <= len(selections) <= 64:
            raise ValueError('own_identity_selection_required')
        choices = []
        book = saved.book()
        seen = set()
        for item in selections:
            if not isinstance(item,dict) or set(item) != {'contact_id','kind','source','object_id'}:
                raise ValueError('own_identity_selection_invalid')
            proof = capture(book, **item, confirmed=True)
            if proof is None:
                raise PermissionError('own_identity_ambiguous_selection')
            identity = (proof['kind'],proof['source'],proof['object_id'])
            if identity in seen:
                raise PermissionError('own_identity_ambiguous_selection')
            seen.add(identity)
            choices.append({'proof':proof,'pin':self._pin(saved,proof)})
        if self._observed() != (saved,primary,binding) or self._stamp() != stamp:
            raise PermissionError('own_identity_selection_changed')
        token = _Selection(saved,primary,binding,stamp,_json(choices))
        self._pending = token
        return token

    def cancel(self, token):
        if token is self._pending:
            self._pending = None

    def confirm(self, token):
        pending,self._pending = self._pending,None
        if type(token) is not _Selection or token is not pending:
            raise PermissionError('own_identity_native_selection_required')
        if self._observed() != (token.saved,token.primary,token.binding) or self._stamp() != token.stamp:
            raise PermissionError('own_identity_selection_changed')
        choices = json.loads(token.choices)
        if not self._valid(token.saved, choices):
            raise PermissionError('own_identity_source_changed')
        with self._locked(create=True) as d:
            if self._present():
                key,p = self._record(d)
                if self._intent(d,key,p) is not None or self._tag(key,b'stamp',_json(p)) != token.stamp:
                    raise PermissionError('own_identity_selection_changed')
            elif token.stamp:
                raise PermissionError('own_identity_selection_changed')
            key = os.urandom(32)
            p = {'version':1,'generation':os.urandom(32).hex(),
                 'book':self._tag(key,b'book',token.binding.encode('utf-8')),
                 'content':token.saved.content_sha256,'choices':choices}
            self._publish(d,key,p)
        if self._observed() != (token.saved,token.primary,token.binding):
            raise PermissionError('own_identity_selection_changed')
        return self.load_current()

    def _valid(self, saved, choices, *, proposed=None):
        book = saved.book() if proposed is None else proposed
        for c in choices:
            proof = c['proof']
            if resolve(book,proof) != proof['contact_id']:
                return False
            if self._pin(saved,proof) != c['pin']:
                return False
        return True

    def load_current(self):
        active = self._active_record()
        if active is None:
            return ()
        key,p = active
        saved,primary,binding = self._observed()
        if p['content'] != saved.content_sha256 or p['book'] != self._tag(key,b'book',binding.encode('utf-8')):
            raise PermissionError('own_identity_book_changed')
        if not self._valid(saved,p['choices']):
            raise PermissionError('own_identity_source_changed')
        with self._locked() as d:
            if self._record(d) != active or self._intent(d,key,p) is not None:
                raise PermissionError('own_identity_save_pending')
        if self._observed() != (saved,primary,binding):
            raise PermissionError('own_identity_book_changed')
        return tuple(sorted({c['proof']['contact_id'] for c in p['choices']}))

    def prepare_current_save(self, text):
        """Keep valid choices over ordinary saves; revoke on identity removal.

        Conservative: a proposed identity-changing save revokes the selection
        even if the later book write fails. The writer must not suppress a
        revocation error and then treat old choices as current.
        """
        self._pending = None
        active = self._active_record()
        if active is None:
            return None
        # On restart before the first writer ACK, an authenticated primary
        # may advance the signed chain, but is never a selection/read witness.
        observation = self._capture()
        if observation is None:
            observation,binding = self._primary()
            self.recover_primary(observation)
            current = self._native_data()
            if not isinstance(current,dict) or book_hash(current) != observation.content_sha256:
                raise PermissionError('own_identity_primary_changed')
            current = json.loads(_json(current))
            if self._primary() != (observation,binding):
                raise PermissionError('own_identity_primary_changed')
        else:
            observation,primary,binding = self._observed()
            self.recover_saved(observation)
            current = observation.book()
        active = self._active_record()
        if active is None:
            return None
        key,p = active
        if p['content'] != observation.content_sha256 or p['book'] != self._tag(key,b'book',binding.encode('utf-8')):
            raise PermissionError('own_identity_book_changed')
        proposed = json.loads(text,object_pairs_hook=_strict_pairs)
        if not isinstance(proposed,dict):
            raise ValueError('own_identity_book_invalid')
        # Check *all* structural identities before consulting the registry.
        # An unavailable pin for one choice cannot hide removal of another.
        if any(resolve(current,c['proof']) != c['proof']['contact_id'] or
               resolve(proposed,c['proof']) != c['proof']['contact_id'] for c in p['choices']):
            self.revoke()
            return None
        if any(self._pin(observation,c['proof']) != c['pin'] for c in p['choices']):
            self.revoke()
            return None
        return super().prepare_save(observation,text)

    def revoke(self):
        self._pending = None
        active = self._active_record()
        if active is None:
            return
        key,p = active
        with self._locked() as d:
            if self._record(d) != active:
                raise PermissionError('own_identity_selection_changed')
            self._publish(d,key,dict(p,generation=os.urandom(32).hex(),content=None,choices=[]))
