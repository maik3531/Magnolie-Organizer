"""Host-only integration of native saved witness, encrypted choice and save chain."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'bin'))
from magnolie_contact_source_book import NativeContactSourceBook
from magnolie_contact_book_save_chain import NativeContactSourcePrimaryBook
from magnolie_native_book_json import book_hash
from magnolie_own_identity_store import NativeOwnIdentityStore

CHOICE = dict(contact_id='self',kind='provider',source='dav-a',object_id='card-1')

@pytest.fixture
def ctx(tmp_path):
    book = {'syncEpoch':'epoch-a','eigenesProfil':{'version':1,'kind':'own_profile','id':'profile-a','data':{}},
            'kontakte':[{'id':'self','uid':'uid-1','syncQuellen':{'dav-a':{'id':'card-1','etag':'a'}}}]}
    state = {'binding':'synthetic-book-a','pin':'native-account-a','available':True,'primary':copy.deepcopy(book)}
    owner = NativeContactSourceBook()
    owner.set_ready(True)
    def save(data):
        owner.invalidate_saved()
        book.clear(); book.update(copy.deepcopy(data))
        state['primary'] = copy.deepcopy(book)
        owner.record_saved(state['binding'],state['available'],json.dumps(book))
    owner.record_saved(state['binding'],True,json.dumps(book))
    def current():
        return owner.capture(state['binding'],state['available'],book)
    def primary():
        data=state['primary']
        return NativeContactSourcePrimaryBook(state['binding'],hashlib.sha256(json.dumps(data).encode()).hexdigest(),book_hash(data))
    def pin(snapshot,proof):
        return state['pin']
    def new():
        return NativeOwnIdentityStore(str(tmp_path/'choice'),current,lambda:state['binding'],primary,pin,lambda:book)
    return new(),book,state,owner,save,current,new,tmp_path/'choice'

def approve(ctx):
    store=ctx[0]
    assert store.confirm(store.begin_selection([CHOICE])) == ('self',)

def test_read_no_files(ctx):
    assert ctx[0].load_current() == ()
    assert not ctx[-1].exists()

def test_confirmation_and_encrypted_private_record(ctx):
    approve(ctx)
    assert ctx[0].load_current() == ('self',)
    assert b'card-1' not in (ctx[-1]/'identity.aes').read_bytes()
    assert (ctx[-1].stat().st_mode & 0o077)==0
    assert (ctx[-1]/'identity.aes').stat().st_mode & 0o077 == 0
    assert ctx[6]().load_current() == ('self',)
    assert 'identity' not in ctx[1]

def test_one_use_and_cancellation(ctx):
    store=ctx[0]; token=store.begin_selection([CHOICE])
    store.cancel(token)
    with pytest.raises(PermissionError): store.confirm(token)
    token=store.begin_selection([CHOICE]); store.confirm(token)
    with pytest.raises(PermissionError): store.confirm(token)

@pytest.mark.parametrize('change',['book','primary','pin','save','lock','revoke'])
def test_selection_cannot_confirm_after_context_change(ctx,change):
    store,book,state,owner,save,*_=ctx
    token=store.begin_selection([CHOICE])
    if change=='book': state['binding']='other-book'
    if change=='primary': state['primary']['unconfirmed']=True
    if change=='pin': state['pin']='other-account'
    if change=='save': save(dict(book,note='unrelated'))
    if change=='lock': owner.set_ready(False)
    if change=='revoke': store.revoke()
    with pytest.raises(PermissionError): store.confirm(token)

def test_ordinary_save_preserves_choice_and_pending_is_held(ctx):
    approve(ctx)
    store,book,state,owner,save,current,*_=ctx
    next_book=copy.deepcopy(book); next_book['note']='ordinary'; next_book['kontakte'][0]['syncQuellen']['dav-a']['etag']='b'
    intent=store.prepare_current_save(json.dumps(next_book))
    with pytest.raises(PermissionError): store.load_current()
    save(next_book); store.confirm_save(intent,current())
    assert store.load_current()==('self',)

@pytest.mark.parametrize('change',['remove','replace','epoch','profile','conflict'])
def test_identity_change_revokes_and_old_data_cannot_revive(ctx,change):
    approve(ctx)
    store,book,state,owner,save,*_=ctx
    original=copy.deepcopy(book); proposed=copy.deepcopy(book)
    if change=='remove': proposed['kontakte']=[]
    if change=='replace': proposed['kontakte'][0]['syncQuellen']['dav-a']['id']='other'
    if change=='epoch': proposed['syncEpoch']='new'
    if change=='profile': proposed['eigenesProfil']['id']='new'
    if change=='conflict': proposed['kontakte'][0]['kontaktProviderKonflikte']={'dav-a':{}}
    assert store.prepare_current_save(json.dumps(proposed)) is None
    save(proposed); assert store.load_current()==()
    save(original); assert store.load_current()==()

@pytest.mark.parametrize('change',['binding','pin','unsaved','disk'])
def test_load_rejects_unrecognized_context(ctx,change):
    approve(ctx)
    store,book,state,owner,save,*_=ctx
    if change=='binding': state['binding']='other'
    if change=='pin': state['pin']='different-provider'
    if change=='unsaved': book['unsaved']=True
    if change=='disk': state['primary']['changed']=True
    with pytest.raises(PermissionError): store.load_current()

def test_duplicate_and_invalid_source_selection(ctx):
    store=ctx[0]
    with pytest.raises(PermissionError): store.begin_selection([CHOICE,CHOICE])
    with pytest.raises(PermissionError): store.begin_selection([dict(CHOICE,source='wrong')])
    ctx[2]['pin']=None
    with pytest.raises(PermissionError): store.begin_selection([CHOICE])
    assert not ctx[-1].exists()

def test_restart_pending_old_and_new(ctx):
    approve(ctx)
    store,book,state,owner,save,current,new,*_=ctx
    next_book=copy.deepcopy(book); next_book['note']='pending'
    store.prepare_current_save(json.dumps(next_book))
    recovered=new(); recovered.recover_saved(current())
    assert recovered.load_current()==('self',)
    recovered.prepare_current_save(json.dumps(next_book))
    save(next_book)
    recovered=new(); recovered.recover_saved(current())
    assert recovered.load_current()==('self',)

def test_tampering_is_not_silently_accepted(ctx):
    approve(ctx)
    blob=ctx[-1]/'identity.aes'; raw=bytearray(blob.read_bytes()); raw[-1]^=1; blob.write_bytes(raw)
    from cryptography.exceptions import InvalidTag
    with pytest.raises(InvalidTag): ctx[0].load_current()

def test_first_save_after_restart_requires_primary_not_renderer_ack(ctx):
    approve(ctx)
    store,book,state,owner,save,current,new,*_=ctx
    owner.set_ready(False); owner.set_ready(True)
    assert current() is None
    with pytest.raises(PermissionError): new().load_current()
    next_book=copy.deepcopy(book); next_book['note']='first after restart'
    restarted=new()
    intent=restarted.prepare_current_save(json.dumps(next_book))
    assert intent is not None
    with pytest.raises(PermissionError): restarted.load_current()
    save(next_book); restarted.confirm_save(intent,current())
    assert restarted.load_current()==('self',)

def test_restart_primary_must_match_native_memory(ctx):
    approve(ctx)
    store,book,state,owner,save,current,new,*_=ctx
    owner.set_ready(False); owner.set_ready(True)
    book['unconfirmed']=True
    with pytest.raises(PermissionError): new().prepare_current_save(json.dumps(book))
    assert not (ctx[-1]/'.book-intent.json').exists()

def test_removal_revokes_even_if_native_source_unavailable(ctx):
    approve(ctx)
    store,book,state,owner,save,*_=ctx
    state['pin']=None
    next_book=copy.deepcopy(book); next_book['kontakte']=[]
    assert store.prepare_current_save(json.dumps(next_book)) is None
    state['pin']='native-account-a'
    assert store.load_current()==()

def test_duplicate_json_does_not_change_private_state(ctx):
    approve(ctx)
    store,book,*_=ctx
    with pytest.raises(PermissionError):
        store.prepare_current_save('{"kontakte":[],"kontakte":[]}')
    assert store.load_current()==('self',)

def test_failed_private_publication_marks_pending(ctx,monkeypatch):
    store=ctx[0]
    token=store.begin_selection([CHOICE])
    def fail(*args): raise OSError('synthetic write failure')
    monkeypatch.setattr(store,'_write_chain_record',fail)
    with pytest.raises(OSError): store.confirm(token)
    assert (ctx[-1]/'.transaction').read_bytes()==b'pending\n'
    with pytest.raises(PermissionError): store.load_current()
