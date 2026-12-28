"""Verify SQLite RESERVED independently while the real selection awaits its anchor."""
from contextlib import closing
from pathlib import Path
import subprocess
import sys

import pytest

from test_file_authenticated_desktop import native
from test_file_desktop_receive import receiving
from test_media_relocation_journal import relocation_owner_case
from magnolie_file_transfer import TransferError
from magnolie_media_relocation_journal import ProtectedMediaRelocationJournal


@pytest.mark.parametrize('event', ['control', 'busy', 'close'])
@pytest.mark.parametrize('withdraw', [False, True], ids=['commit', 'rollback'])
def test_relocation_selection_keeps_reserved_byte(relocation_owner_case, event, withdraw):
    authority, records, destination, source, target, raw = relocation_owner_case
    with closing(ProtectedMediaRelocationJournal(authority)) as writer, \
            closing(ProtectedMediaRelocationJournal(authority)) as other:
        assert writer._open(create=True)
        initial = writer.read()
        assert initial.associated and not initial.records
        if event == 'close':
            assert other.read() == initial
        path = Path(writer._native_directory()) / writer._name / 'prefs.sqlite'
        def lock_state():
            # Do not let a second SQLite connection recover the open journal.
            probe = """
import fcntl, sys
with open(sys.argv[1], 'r+b') as db:
    try:
        fcntl.lockf(db, fcntl.LOCK_EX | fcntl.LOCK_NB, 1, 0x40000001)
    except BlockingIOError:
        print('held')
    else:
        print('free')
"""
            return subprocess.check_output([sys.executable, '-IBS', '-c', probe, str(path)],
                                           text=True, timeout=5).strip()
        assert lock_state() == 'free'
        seen = []
        def current():
            if writer._db.in_transaction and not seen and writer._db.execute(
                    'SELECT count(*) FROM selection').fetchone() == (len(records),):
                assert path.with_name(path.name + '-journal').exists()
                seen.append(lock_state())
                if event == 'busy':
                    with pytest.raises(TransferError, match='^photo_preferences_busy$'):
                        other.read()
                elif event == 'close':
                    assert other.close()
                assert writer._db.in_transaction
                seen.append(lock_state())
                return not withdraw
            return True

        def prepare():
            return writer.prepare(writer.issue_action(), initial, records, records[0].selection_sha256,
                                  destination, require_original=current)
        if withdraw:
            with pytest.raises(TransferError, match='^photo_relocation_original_owner_ended$'):
                prepare()
            result = initial
        else:
            result = prepare()
            assert result.records == records
        assert not writer._db.in_transaction and lock_state() == 'free'
    with closing(ProtectedMediaRelocationJournal(authority)) as reopened:
        assert reopened.read() == result
    assert source.read_bytes() == raw and not target.exists()
    assert seen == ['held', 'held']
