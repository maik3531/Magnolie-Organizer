"""Probe SQLite RESERVED across catalog peers, without opening a live journal in SQLite."""
from concurrent.futures import ThreadPoolExecutor
import os
import subprocess
import sys

import pytest

from test_transfer_job_catalog import fixture
from magnolie_file_transfer import TransferError


def reserved(path):
    probe = """
import fcntl, sys
with open(sys.argv[1], 'r+b') as handle:
    try:
        fcntl.lockf(handle, fcntl.LOCK_EX | fcntl.LOCK_NB, 1, 0x40000001)
    except BlockingIOError:
        print('held')
    else:
        print('free')
"""
    return subprocess.check_output([sys.executable,'-IBS','-c',probe,str(path)],
                                   timeout=5,text=True).strip()


@pytest.mark.parametrize('operation',['reserve','closed','consumed'])
@pytest.mark.parametrize('withdraw',[False,True],ids=['commit','rollback'])
@pytest.mark.parametrize('peer',['control','close','thread','reopen'])
def test_catalog_membership_holds_reserved_until_end(fixture, operation, withdraw, peer):
    f = fixture
    writer = f.open(create=True)
    registry = writer._registry
    path = f.root / registry.NAME
    identity = path.stat().st_ino
    assert reserved(path)=='free'
    accepted = f.accepted()
    if operation!='reserve':
        job = writer.reserve(accepted,lambda:f.current)
        # Exercise only membership bookkeeping, not a publication permit.
        evidence = dict(accepted_sha256=accepted.fingerprint,checkpoint_sha256='1'*64,
                        database_key=[1,2],index_key=[1,3],journal_key=[1,4],stage_key=[1,5],publication_key=[1,6])
        if operation=='consumed':
            with writer._locked():
                digest = registry.append_attempt(writer.jobs(),job,'closed',evidence,validate=lambda:None)
            evidence = dict(accepted_sha256=accepted.fingerprint,closed_sha256=digest)
    other = f.open()
    jobs = writer.jobs()
    assert other.jobs()==jobs
    original = registry.db.execute('SELECT payload FROM head').fetchone()
    seen = []

    def current():
        if not seen and registry.db.in_transaction:
            assert registry.db.execute('SELECT payload FROM head').fetchone()!=original
            assert (f.root/(registry.NAME+'-journal')).is_file()
            seen.append(reserved(path))
            if peer=='close':
                other.close()
            elif peer=='thread':
                pool = ThreadPoolExecutor(max_workers=1)
                try:
                    pool.submit(other.close).result(timeout=5)
                finally:
                    pool.shutdown(wait=False)
            elif peer=='reopen':
                with pytest.raises(TransferError):
                    f.open()
            assert registry.db.in_transaction and os.fstat(registry.fd).st_ino==identity
            seen.append(reserved(path))
            if withdraw:
                raise TransferError('synthetic_catalog_withdrawal')
        return f.current

    def write():
        if operation=='reserve':
            return writer.reserve(accepted,current)
        with writer._locked():
            return registry.append_attempt(jobs,job,operation,evidence,validate=current)

    if withdraw:
        with pytest.raises(TransferError,match='^synthetic_catalog_withdrawal$'):
            write()
    else:
        result = write()
    assert not registry.db.in_transaction and reserved(path)=='free'
    assert path.stat().st_ino==identity and not (f.root/(registry.NAME+'-journal')).exists()
    assert (registry.db.execute('SELECT payload FROM head').fetchone()==original)==withdraw
    writer.close()
    other.close()
    if withdraw and operation=='reserve':
        # Reservation file was already written; no rollback of unrelated I/O.
        leftovers = list(f.root.glob('job-*.enc'))
        assert len(leftovers)==1
        with pytest.raises(TransferError,match='^file_job_catalog_membership_changed$'):
            f.open()
        assert leftovers[0].is_file()
    else:
        fresh = f.open()
        if operation=='reserve':
            assert fresh.jobs()==(result,)
        else:
            assert fresh.jobs()==jobs
            with fresh._locked():
                items = fresh._registry.attempts(jobs)
            assert len(items)==int(operation=='consumed')+int(not withdraw)
            if not withdraw:
                assert items[-1][1]==result and items[-1][0]['operation']==operation
                assert items[-1][0]['evidence']==evidence
        fresh.close()
    assert seen==['held','held'], 'membership lost RESERVED during the transaction'
