"""A new read may follow a save; a live read or incomplete move may not."""
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from test_file_authenticated_desktop import native,bind
from test_file_desktop_receive import receiving
from test_media_book_continuity import replace_book
from test_media_relocation_journal import two_members
from test_media_relocation_record import ANIMATED
from magnolie_file_transfer import TransferError
from magnolie_media_relocation_journal import ProtectedMediaRelocationJournal
from magnolie_media_relocation_owner import ProtectedRelocationOwner,RelocationComparison
from magnolie_media_relocation_record import bind_relocation_selection
from magnolie_media_retention import NativeMediaRetention,saved_book_retention
from magnolie_telefon import strict_json


def selection(receiving,tmp_path):
    authority=receiving[3]._authority
    records,destination,source,target,raw=two_members(tmp_path/'relocation',ANIMATED)
    with NativeMediaRetention(authority.binding.native_directory) as book:
        version=book.saved_book_version()
    records=bind_relocation_selection(tuple(replace(r,book_sha256=version) for r in records),occupied=())
    return authority,records,destination,source,target,raw


def save_same_book(directory):
    path=Path(directory).parent/'daten.json';raw=path.read_bytes()
    with saved_book_retention(directory,strict_json(raw)) as result:replace_book(path,raw)
    assert not result


@pytest.mark.parametrize('boundary',['save','restore','lock'])
def test_completed_comparison_pins_its_current_revision_and_native_owner(receiving,tmp_path,boundary):
    authority,records,destination,source,target,raw=selection(receiving,tmp_path)
    directory=authority.binding.native_directory
    with closing(ProtectedRelocationOwner(authority)) as owner,closing(ProtectedMediaRelocationJournal(authority)) as journal:
        ticket=owner._issue_confirmed_action(lambda:True)
        intent,witness=owner._move_original_animation_selection(ticket,journal,records,destination,records[0].selection_sha256)
        original=journal.read()
        save_same_book(directory)
        with owner.activity() as activity:
            comparison=RelocationComparison(owner,journal,activity,receiving[3]._mappings)
            assert comparison.require_current() is True
            if boundary=='save':save_same_book(directory)
            elif boundary=='restore':
                path=Path(directory).parent/'daten.json';replace_book(path,path.read_bytes())
            else:authority.revoke()
            with pytest.raises(TransferError):comparison.require_current()
            if boundary=='save':
                fresh=RelocationComparison(owner,journal,activity,receiving[3]._mappings)
                assert fresh.require_current() is True
                # The new comparison cannot make an earlier one current again.
                with pytest.raises(TransferError,match='original_book_changed'):comparison.require_current()
                observed=owner.inspect_bound_recovery(journal,destination,require_original=lambda:True)
                assert len(observed)==2 and all(item.state=='moved' and not item.grants_write_authority for item in observed)
                assert owner.require_checkpoint(intent)==witness and journal.read()==original
                with pytest.raises(TransferError,match='action_not_current'):
                    owner._move_original_animation_selection(ticket,journal,records,destination,records[0].selection_sha256)
            else:
                with pytest.raises(TransferError):RelocationComparison(owner,journal,activity,receiving[3]._mappings)
    assert not source.exists() and target.read_bytes()==raw and target.stat().st_ino==records[0].file.file_key[1]


@pytest.mark.parametrize('partial',[False,True],ids=['prepared_only','one_of_two_moved'])
def test_save_continuity_never_admits_an_incomplete_selection(receiving,tmp_path,monkeypatch,partial):
    authority,records,destination,source,target,raw=selection(receiving,tmp_path)
    directory=authority.binding.native_directory
    with closing(ProtectedRelocationOwner(authority)) as owner,closing(ProtectedMediaRelocationJournal(authority)) as journal:
        ticket=owner._issue_confirmed_action(lambda:True)
        if partial:
            complete=journal._complete_member
            def stop_before_second(action,expected,index,*args,**kwargs):
                if index==1:raise OSError('synthetic interruption between members')
                return complete(action,expected,index,*args,**kwargs)
            with monkeypatch.context() as patch:
                patch.setattr(journal,'_complete_member',stop_before_second)
                with pytest.raises(OSError,match='interruption between members'):
                    owner._move_original_animation_selection(ticket,journal,records,destination,records[0].selection_sha256)
        else:owner.prepare_original(ticket,journal,records,destination,records[0].selection_sha256)
        before=journal.read();intent=owner.read_intent();checkpoint=owner.require_checkpoint(intent)
        assert len(before.outcomes)==int(partial)
        save_same_book(directory)
        with owner.activity() as activity:
            with pytest.raises(TransferError,match='selection_held'):
                RelocationComparison(owner,journal,activity,receiving[3]._mappings)
        with pytest.raises(TransferError,match='selection_held'):
            owner.inspect_bound_recovery(journal,destination,require_original=lambda:True)
        with pytest.raises(TransferError,match='original_book_changed'):
            owner._move_original_animation_selection(owner._issue_confirmed_action(lambda:True),journal,
                records,destination,records[0].selection_sha256)
        assert journal.read()==before and owner.require_checkpoint(intent)==checkpoint
    assert (target if partial else source).read_bytes()==raw
    assert source.exists()!=partial and target.exists()==partial
    assert source.with_name('later.gif').read_bytes()==raw and not target.with_name('later.gif').exists()
