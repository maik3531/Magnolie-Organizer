"""Startup owns its SQLite connections; a passive read must not have to collect them."""
from contextlib import closing, nullcontext
from pathlib import Path
import sqlite3
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'bin'))
import magnolie_telefon as phone


@pytest.mark.parametrize('point', ['fresh', 'upgrade', 'reader', 'schema', 'migration', 'expiry', 'scope'])
def test_phone_store_closes_startup_connections(tmp_path, monkeypatch, point):
    root = tmp_path / 'phone'
    path = root / 'phone.db'
    connect = sqlite3.connect
    opened, closed = [], []
    errors = {
        'schema': 'PRAGMA table_info(outbox)',
        'migration': 'DROP TABLE sms_effect',
        'expiry': 'DELETE FROM time_batch',
        'scope': "DELETE FROM meta WHERE key LIKE 'personal_scope:",
    }
    if point != 'fresh':
        phone.PhoneStore(str(root), 'Test')
        with closing(connect(path)) as db, db:
            db.execute('CREATE TABLE sms_effect(client_ref TEXT PRIMARY KEY, state TEXT, first_seen_ms INTEGER)')
            db.execute('INSERT INTO sms_effect VALUES (?,?,?)', ('old', 'done', phone.now_ms()))
            db.execute("INSERT INTO time_batch VALUES ('peer','expired',0,X'01')")
            db.execute("INSERT INTO meta VALUES ('personal_scope:orphan',X'02')")

    class Traced(sqlite3.Connection):
        def execute(self, sql, *args, **kwargs):
            cursor = super().execute(sql, *args, **kwargs)
            if point in errors and sql.startswith(errors[point]):
                raise sqlite3.OperationalError('synthetic startup interruption')
            return cursor

        def close(self):
            closed.append((opened.index(self), self.in_transaction))
            super().close()

    def trace(name, *args, **kwargs):
        if str(name) != str(path):
            return connect(name, *args, **kwargs)
        db = connect(name, *args, factory=Traced, **kwargs)
        opened.append(db)  # Keep a reference: disposal must not depend on cyclic GC.
        return db

    try:
        with closing(connect(path)) if point == 'reader' else nullcontext() as reader:
            if reader is not None:
                reader.execute('BEGIN')
                assert reader.execute('SELECT client_ref FROM sms_effect').fetchall() == [('old',)]
            with monkeypatch.context() as patch:
                patch.setattr(sqlite3, 'connect', trace)
                if point in errors:
                    with pytest.raises(sqlite3.OperationalError, match='^synthetic startup interruption$'):
                        phone.PhoneStore(str(root), 'Test')
                else:
                    phone.PhoneStore(str(root), 'Test')
            if reader is not None:
                assert reader.in_transaction
                assert reader.execute('SELECT client_ref FROM sms_effect').fetchall() == [('old',)]
                assert reader.execute('SELECT count(*) FROM command_effect').fetchone() == (0,)
            with closing(connect(path)) as fresh:
                migrated = point not in ('fresh', 'schema', 'migration')
                assert fresh.execute('SELECT client_ref FROM command_effect').fetchall() == (
                    [('old',)] if migrated else [])
                assert bool(fresh.execute("SELECT 1 FROM sqlite_master WHERE name='sms_effect'").fetchone()) == (
                    point in ('schema', 'migration'))
                assert fresh.execute('SELECT count(*) FROM time_batch').fetchone() == (
                    int(point in ('schema', 'migration', 'expiry')),)
                assert fresh.execute("SELECT count(*) FROM meta WHERE key='personal_scope:orphan'").fetchone() == (
                    int(point in errors),)
                assert fresh.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
            expected = {'schema': 1, 'migration': 2, 'expiry': 3}.get(point, 4)
            assert len(opened) == expected
            assert closed == [(i, False) for i in range(expected)]
            for connection in opened:
                with pytest.raises(sqlite3.ProgrammingError):
                    connection.execute('SELECT 1')
    finally:
        for connection in opened:
            sqlite3.Connection.close(connection)
    if point in errors:
        phone.PhoneStore(str(root), 'Test')
        with closing(connect(path)) as after:
            assert after.execute('SELECT client_ref FROM command_effect').fetchall() == [('old',)]
            assert after.execute('SELECT count(*) FROM time_batch').fetchone() == (0,)
            assert not after.execute("SELECT 1 FROM meta WHERE key='personal_scope:orphan'").fetchone()
