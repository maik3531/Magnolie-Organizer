"""Saved-book continuity follows native saves, never restores or move grants."""
from contextlib import closing
from hashlib import sha256
import os
from pathlib import Path
import sqlite3
import sys

import pytest
from cryptography.exceptions import InvalidTag

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'bin'))
from magnolie_file_transfer import TransferError
from magnolie_media_retention import NativeMediaRetention,saved_book_retention
from magnolie_native_book_json import canonical_book
from magnolie_telefon import PhoneStore,canonical


OWNER=sha256(b'synthetic independently confirmed relocation owner').hexdigest()


def book(note='original note'):
    return dict(einstellungen=dict(papierkorb=dict(an=True,tage=0)),notizen=[dict(text=note)])


@pytest.fixture
def saved_native_book(tmp_path):
    directory=tmp_path/'telefon'
    PhoneStore(str(directory),'Synthetic book continuity')
    path=tmp_path/'daten.json';path.write_bytes(canonical_book(book()));path.chmod(0o600)
    with NativeMediaRetention(str(directory)) as policy:
        assert policy.adopt_existing_saved()
        assert policy._read_relocation_book() is None
    return directory,path


def pin(directory):
    with NativeMediaRetention(str(directory)) as policy:
        original=policy.saved_book_version()
        with policy._transaction():policy._pin_relocation_book(original,OWNER)
        assert policy._relocation_book_version(original,OWNER)==original
    return original


def replace_book(path,raw):
    """Use a new private inode, as the real atomic book writer does."""
    temporary=path.with_name('synthetic-book-save.tmp')
    fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_CLOEXEC,0o600)
    with os.fdopen(fd,'wb') as target:
        target.write(raw);target.flush();os.fsync(target.fileno())
    os.replace(temporary,path)
    fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_CLOEXEC)
    try:os.fsync(fd)
    finally:os.close(fd)


def save(directory,path,value,*,atomic=True):
    raw=canonical_book(value)
    with saved_book_retention(str(directory),value) as result:
        if atomic:replace_book(path,raw)
        else:path.write_bytes(raw)
    assert result=={}
    assert path.read_bytes()==raw


def stored_anchor(policy):
    return policy._db.execute('SELECT value FROM meta WHERE key=?',(policy._RELOCATION_BOOK_KEY,)).fetchone()


@pytest.mark.parametrize('changed',[False,True],ids=['same_bytes','changed_bytes'])
@pytest.mark.parametrize('atomic',[False,True],ids=['same_inode','atomic_replacement'])
def test_normal_saved_book_continues_the_original_read_anchor_after_reopen(saved_native_book,changed,atomic):
    directory,path=saved_native_book;original=pin(directory)
    before=path.stat().st_ino;value=book('unrelated note change' if changed else 'original note')
    save(directory,path,value,atomic=atomic)
    with NativeMediaRetention(str(directory)) as policy:
        current=policy.saved_book_version()
        assert current!=original
        assert policy._relocation_book_version(original,OWNER)==current
        anchor=policy._read_relocation_book()
        assert (anchor['original_version'],anchor['current_version'],anchor['pending_token'])==(original,current,None)
        cipher,=stored_anchor(policy)
        assert original.encode() not in cipher and OWNER.encode() not in cipher
    assert (path.stat().st_ino!=before) is atomic
    with NativeMediaRetention(str(directory)) as reopened:
        assert reopened._relocation_book_version(original,OWNER)==current
        assert reopened._read_relocation_book()==anchor


def test_many_successive_saves_keep_one_original_anchor_instead_of_growing_history(saved_native_book):
    directory,path=saved_native_book;original=pin(directory);versions={original}
    for number in range(4):
        save(directory,path,book('edit '+str(number)))
        with NativeMediaRetention(str(directory)) as policy:
            current=policy.saved_book_version();assert current not in versions;versions.add(current)
            assert policy._relocation_book_version(original,OWNER)==current
            anchor=policy._read_relocation_book()
            assert anchor['original_version']==original and anchor['owner_sha256']==OWNER
            assert policy._db.execute('SELECT COUNT(*) FROM meta WHERE key=?',
                (policy._RELOCATION_BOOK_KEY,)).fetchone()==(1,)
            assert len(stored_anchor(policy)[0])<=4096


def test_exact_old_revision_lookup_is_read_only_and_save_never_creates_a_missing_anchor(saved_native_book):
    directory,path=saved_native_book
    with NativeMediaRetention(str(directory)) as policy:
        original=policy.saved_book_version();before=tuple(policy._db.execute('SELECT key,value FROM meta ORDER BY key'))
        assert policy._relocation_book_version(original,OWNER)==original
        assert tuple(policy._db.execute('SELECT key,value FROM meta ORDER BY key'))==before
        assert stored_anchor(policy) is None
    save(directory,path,book('ordinary save without an operation'))
    with NativeMediaRetention(str(directory)) as policy:
        assert stored_anchor(policy) is None
        with pytest.raises(TransferError,match='original_book_changed'):
            policy._relocation_book_version(original,OWNER)
        assert stored_anchor(policy) is None


def test_anchor_registration_requires_original_revision_and_rolls_back_with_owner_transaction(saved_native_book):
    directory,_=saved_native_book
    with NativeMediaRetention(str(directory)) as policy:
        original=policy.saved_book_version()
        with pytest.raises(TransferError):policy._pin_relocation_book(original,OWNER)
        assert stored_anchor(policy) is None
        with pytest.raises(TransferError):
            with policy._transaction():policy._pin_relocation_book('f'*64,OWNER)
        assert stored_anchor(policy) is None
        with pytest.raises(RuntimeError,match='owner preparation interrupted'):
            with policy._transaction():
                policy._pin_relocation_book(original,OWNER)
                raise RuntimeError('owner preparation interrupted')
        assert stored_anchor(policy) is None
        with policy._transaction():policy._pin_relocation_book(original,OWNER)
        before=stored_anchor(policy)
        with pytest.raises(TransferError,match='owner_already_recorded'):
            with policy._transaction():policy._pin_relocation_book(original,'b'*64)
        assert stored_anchor(policy)==before


@pytest.mark.parametrize('atomic',[False,True],ids=['rewritten_same_inode','restored_new_inode'])
def test_restore_of_identical_bytes_breaks_continuity_even_after_further_regular_saves(saved_native_book,atomic):
    directory,path=saved_native_book;original=pin(directory)
    save(directory,path,book('saved before restore'))
    raw=path.read_bytes()
    if atomic:replace_book(path,raw)
    else:path.write_bytes(raw)
    assert path.read_bytes()==raw
    with NativeMediaRetention(str(directory)) as policy:
        with pytest.raises(TransferError,match='book_changed'):
            policy._relocation_book_version(original,OWNER)
    for note in ('saved before restore','later ordinary edit'):
        save(directory,path,book(note))
        with NativeMediaRetention(str(directory)) as policy:
            assert policy.saved_book_version()!=original
            with pytest.raises(TransferError,match='original_book_changed'):
                policy._relocation_book_version(original,OWNER)
            anchor=policy._read_relocation_book()
            assert anchor['current_version'] is None and anchor['pending_token'] is None


@pytest.mark.parametrize('written',[False,True],ids=['failed_before_write','failed_after_write'])
def test_failed_native_save_does_not_restore_the_previous_anchor_on_a_later_save(saved_native_book,written):
    directory,path=saved_native_book;original=pin(directory)
    with pytest.raises(OSError,match='synthetic native save failure'):
        with saved_book_retention(str(directory),book('failed save')):
            if written:replace_book(path,canonical_book(book('failed save')))
            raise OSError('synthetic native save failure')
    with NativeMediaRetention(str(directory)) as policy:
        with pytest.raises(TransferError,match='current_saved_book_required'):
            policy._relocation_book_version(original,OWNER)
    save(directory,path,book('successful retry'))
    with NativeMediaRetention(str(directory)) as policy:
        assert policy.saved_book_version()!=original
        with pytest.raises(TransferError,match='original_book_changed'):
            policy._relocation_book_version(original,OWNER)


def test_superseding_save_cannot_inherit_the_first_saves_continuity_token(saved_native_book):
    directory,path=saved_native_book;original=pin(directory)
    with NativeMediaRetention(str(directory)) as first,NativeMediaRetention(str(directory)) as second:
        first_token=first._pause_for_save()
        assert first._read_relocation_book()['pending_token']==first_token
        second_token=second._pause_for_save()
        assert second_token!=first_token
        assert second._read_relocation_book()['pending_token'] is None
        replace_book(path,canonical_book(book('second writer')))
        with pytest.raises(TransferError,match='save_superseded'):first.publish_saved(first_token,book('first writer'))
        second.publish_saved(second_token,book('second writer'))
        assert second.saved_book_version()!=original
        with pytest.raises(TransferError,match='original_book_changed'):
            second._relocation_book_version(original,OWNER)
    save(directory,path,book('later third writer'))
    with NativeMediaRetention(str(directory)) as policy:
        with pytest.raises(TransferError,match='original_book_changed'):
            policy._relocation_book_version(original,OWNER)


def test_explicit_pause_is_not_a_normal_save_continuation(saved_native_book):
    directory,path=saved_native_book;original=pin(directory)
    with NativeMediaRetention(str(directory)) as policy:
        token=policy.pause();replace_book(path,canonical_book(book()))
        policy.publish_saved(token,book())
        assert policy.saved_book_version()!=original
        with pytest.raises(TransferError,match='original_book_changed'):
            policy._relocation_book_version(original,OWNER)
        assert policy._read_relocation_book()['pending_token'] is None


def test_failed_continuity_publication_rolls_back_both_derived_rows_but_preserves_the_saved_book(saved_native_book,monkeypatch):
    directory,path=saved_native_book;original=pin(directory);value=book('committed native book')
    write=NativeMediaRetention._write_relocation_book
    def fail_after_advance(policy,record):
        write(policy,record)
        if record['current_version'] is not None:raise OSError('synthetic continuity commit failure')
    with monkeypatch.context() as patch:
        patch.setattr(NativeMediaRetention,'_write_relocation_book',fail_after_advance)
        with saved_book_retention(str(directory),value) as result:
            replace_book(path,canonical_book(value))
    assert result=={'repair_error':'OSError'} and path.read_bytes()==canonical_book(value)
    with NativeMediaRetention(str(directory)) as policy:
        retention=policy._read();anchor=policy._read_relocation_book()
        assert retention['days'] is None and anchor['current_version'] is None
        assert anchor['pending_token']==retention['token']
        with pytest.raises(TransferError,match='current_saved_book_required'):
            policy._relocation_book_version(original,OWNER)
    save(directory,path,book('later successful save'))
    with NativeMediaRetention(str(directory)) as policy:
        with pytest.raises(TransferError,match='original_book_changed'):
            policy._relocation_book_version(original,OWNER)


@pytest.mark.parametrize('damage',['missing','corrupt','changed_tag'])
def test_lost_or_damaged_anchor_is_never_rebuilt_by_ordinary_save(saved_native_book,damage):
    directory,path=saved_native_book;original=pin(directory)
    with NativeMediaRetention(str(directory)) as policy:
        with policy._transaction():
            if damage=='missing':policy._db.execute('DELETE FROM meta WHERE key=?',(policy._RELOCATION_BOOK_KEY,))
            else:
                blob=stored_anchor(policy)[0]
                broken=blob[:-1]+bytes([blob[-1]^1]) if damage=='changed_tag' else b'broken-authentication'
                policy._db.execute('UPDATE meta SET value=? WHERE key=?',(broken,policy._RELOCATION_BOOK_KEY))
        damaged=stored_anchor(policy)
    save(directory,path,book('normal save preserves the user data'))
    with NativeMediaRetention(str(directory)) as policy:
        assert policy.saved_book_version()!=original and stored_anchor(policy)==damaged
        with pytest.raises((TransferError,InvalidTag)):policy._relocation_book_version(original,OWNER)
        assert stored_anchor(policy)==damaged


def test_continuity_is_bound_to_the_original_owner_and_cannot_replay_an_older_sealed_head(saved_native_book):
    directory,path=saved_native_book;original=pin(directory)
    save(directory,path,book('first edit'))
    with NativeMediaRetention(str(directory)) as policy:
        prior=stored_anchor(policy)
        for requested_origin,requested_owner in ((original,'c'*64),('d'*64,OWNER)):
            with pytest.raises(TransferError,match='original_book_changed'):
                policy._relocation_book_version(requested_origin,requested_owner)
        assert stored_anchor(policy)==prior
    save(directory,path,book('second edit'))
    with NativeMediaRetention(str(directory)) as policy:
        with policy._transaction():policy._db.execute('UPDATE meta SET value=? WHERE key=?',
            (prior[0],policy._RELOCATION_BOOK_KEY))
        with pytest.raises(TransferError,match='original_book_changed'):
            policy._relocation_book_version(original,OWNER)
    save(directory,path,book('third edit cannot repair a replayed anchor'))
    with NativeMediaRetention(str(directory)) as policy:
        with pytest.raises(TransferError,match='original_book_changed'):
            policy._relocation_book_version(original,OWNER)


def test_same_key_database_replacement_cannot_adopt_a_foreign_inode_anchor(saved_native_book):
    directory,path=saved_native_book;original=pin(directory)
    save(directory,path,book('continuity before DB replacement'))
    with NativeMediaRetention(str(directory)) as prior:
        old_inode=prior._identity
        replacement=directory/'synthetic-phone-replacement.db'
        with closing(sqlite3.connect(replacement)) as copied:
            prior._db.backup(copied)
        replacement.chmod(0o600);os.replace(replacement,directory/'phone.db')
        # The old descriptor is now unlinked; either that private-entry fence
        # or the named-inode check must retire the original owner.
        with pytest.raises(TransferError,match='database_changed|unsafe_native_entry'):
            prior._relocation_book_version(original,OWNER)
        with NativeMediaRetention(str(directory)) as reopened:
            assert reopened._identity!=old_inode
            # The actual saved file still matches; only the outer DB witness changed.
            assert reopened.saved_book_version()!=original
            with pytest.raises(TransferError,match='invalid_book_continuity'):
                reopened._relocation_book_version(original,OWNER)


@pytest.mark.parametrize('mutation',['extra_field','boolean_format','foreign_db','hybrid_pending'])
def test_authenticated_malformed_continuity_record_is_rejected_without_repair(saved_native_book,mutation):
    directory,path=saved_native_book;original=pin(directory)
    save(directory,path,book('saved before malformed record'))
    with NativeMediaRetention(str(directory)) as policy:
        value=policy._read_relocation_book()
        if mutation=='extra_field':value['permission']=True
        elif mutation=='boolean_format':value['format']=True
        elif mutation=='foreign_db':value['db']=[value['db'][0],value['db'][1]+1]
        else:value['pending_token']='a'*64
        cipher=policy._protection.seal(canonical(value),policy._RELOCATION_BOOK_DOMAIN)
        with policy._transaction():policy._db.execute('UPDATE meta SET value=? WHERE key=?',
            (cipher,policy._RELOCATION_BOOK_KEY))
        with pytest.raises(TransferError,match='invalid_book_continuity'):policy._read_relocation_book()
        with pytest.raises(TransferError,match='invalid_book_continuity'):
            policy._relocation_book_version(original,OWNER)
    save(directory,path,book('ordinary save despite held derived record'))
    with NativeMediaRetention(str(directory)) as policy:
        assert stored_anchor(policy)==(cipher,)
        with pytest.raises(TransferError,match='invalid_book_continuity'):
            policy._relocation_book_version(original,OWNER)
