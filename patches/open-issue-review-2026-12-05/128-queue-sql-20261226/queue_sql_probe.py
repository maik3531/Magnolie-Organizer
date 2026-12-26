import sqlite3
import hashlib

# SQL projected from TelefonDatenbank.kt, blob f8d93b72936ac68ee86e7710ed7ec5a627466a0d.
# Opaque deterministic test bytes, NOT production encryption or Android execution.
DDL = "CREATE TABLE outbox(message_id TEXT PRIMARY KEY,peer_id TEXT NOT NULL,kind TEXT NOT NULL,created_ms INTEGER NOT NULL,expires_ms INTEGER NOT NULL,payload BLOB NOT NULL,attempts INTEGER NOT NULL,next_attempt_ms INTEGER NOT NULL,last_error TEXT NOT NULL,transport_policy TEXT NOT NULL DEFAULT 'any')"
ORDER = "CASE kind WHEN 'capabilities.update' THEN 0 WHEN 'grants.update' THEN 1 WHEN 'personal_sync.settings' THEN 2 WHEN 'personal_sync.note_settings' THEN 3 WHEN 'personal_sync.time_settings' THEN 4 WHEN 'personal_sync.custom_settings' THEN 5 WHEN 'personal_sync.shared_settings' THEN 6 WHEN 'personal_sync.content_scope' THEN 7 WHEN 'personal_sync.request' THEN 8 ELSE 9 END,created_ms,message_id"
PARK = "UPDATE outbox SET next_attempt_ms=? WHERE peer_id=? AND message_id=?"
MAX = 2**63 - 1
NOW = 1000
ids = [f'actor-{i:03}' for i in range(65)]
db = sqlite3.connect(':memory:')
db.execute(DDL)
for i, ident in enumerate(ids + ['ordinary', 'neighbor', 'foreign', 'channel']):
    peer = 'B' if ident == 'foreign' else 'A'
    policy = 'connection_only:fixture' if ident == 'channel' else 'any'
    db.execute('INSERT INTO outbox VALUES(?,?,?,?,?,?,?,?,?,?)', (ident, peer, 'personal_sync.deletion_decision' if ident in ids else 'fixture.event', i, 100000, hashlib.sha256(ident.encode()).digest(), 0, 0, '', policy))
db.commit()
def snapshot():
    return db.execute('SELECT * FROM outbox ORDER BY message_id').fetchall()
def due(peer='A', policy="transport_policy NOT GLOB 'connection_only:*'"):
    return [r[0] for r in db.execute('SELECT message_id,peer_id,kind,created_ms,expires_ms,transport_policy,payload FROM outbox WHERE peer_id=? AND next_attempt_ms<=? AND '+policy+' ORDER BY '+ORDER+' LIMIT 32', (peer, NOW))]
# IDs represent the output of the product's encrypted marker scan; not tested here.
def park():
    with db:
        for ident in ids:
            db.execute(PARK, (MAX, 'A', ident))
before = snapshot()
assert due() == ids[:32] and 'ordinary' not in due()
print('PASS precondition: 65 due rows obscure ordinary row in first 32')
db.execute("CREATE TRIGGER injected_failure BEFORE UPDATE OF next_attempt_ms ON outbox WHEN NEW.message_id='actor-032' BEGIN SELECT RAISE(ABORT,'injected failure'); END")
try:
    park()
except sqlite3.IntegrityError as e:
    assert 'injected failure' in str(e)
else:
    raise AssertionError('missing injected failure')
assert snapshot() == before and due() == ids[:32]
print('PASS SQL ABORT at row 33 rolls back first 32 updates; every row unchanged')
db.execute('DROP TRIGGER injected_failure')
park()
after = snapshot()
expected = [tuple(MAX if j == 7 and row[0] in ids else value for j, value in enumerate(row)) for row in before]
assert after == expected
assert due() == ['ordinary','neighbor'] and due('B') == ['foreign']
print('PASS retry parks exactly 65 rows; opaque payload bytes and unrelated rows unchanged')
assert due(policy="transport_policy='any'") == ['ordinary','neighbor']
assert due(policy="transport_policy GLOB 'connection_only:*' AND last_error=''") == ['channel']
print('PASS independent Bluetooth and connection-only SQL selection preserved')
park()
assert snapshot() == after
print('PASS idempotent retry leaves every row unchanged')
print('SQLite', sqlite3.sqlite_version, '5/5 SQL-only groups passed')
