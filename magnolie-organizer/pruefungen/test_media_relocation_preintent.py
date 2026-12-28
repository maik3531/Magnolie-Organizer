"""Native move preflight: stale selections must not consume durable owner state."""
from contextlib import closing, contextmanager
from hashlib import sha256
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'bin'))
import magnolie_media_relocation_record as relocation
from magnolie_file_acceptance import NativeAcceptedDestination
from magnolie_file_transfer import TransferError
from magnolie_media_relocation_journal import ProtectedMediaRelocationJournal
from magnolie_media_relocation_owner import ProtectedRelocationOwner
from magnolie_media_relocation_record import (MissingGifTargetDraft, RelocationFileWitness, _GifReservations,
    bind_gif_relocation_folder_plan, inspect_relocation_target_parents)
from test_file_authenticated_desktop import native
from test_file_desktop_receive import receiving
from test_media_relocation_continuity import selection
from test_photo_version_history_safety import version


def test_missing_old_version_alone_reserves_its_saved_path(receiving):
    connection, association = version(receiving)
    owner = connection._mappings
    before, (current,) = owner.lookup((association,))
    (_, head), (_, old) = owner._mapping_records(association)
    assert current == head and old.relative_path != head.relative_path
    root = receiving[4]
    original = root / old.relative_path
    latest = root / head.relative_path
    assert original.read_bytes() == b'hello' and latest.read_bytes() == b'world'
    original.unlink()
    latest_key = latest.stat().st_ino
    sent = receiving[2].send.call_count
    targets = (SimpleNamespace(target=old.relative_path),)
    # No catalog, job or receipt fed into either guard: isolate the older record.
    simple = relocation._GifReservations(old.destination, targets)
    simple.add(head.destination, head.relative_path, head.parent_keys)
    simple.check(lambda: True)
    protected = relocation._GifReservations(old.destination, targets)
    seen = []

    def claim(record):
        seen.append(record)
        return protected.add(record.destination, record.relative_path, record.parent_keys)

    assert owner._inspect_native_history(claim) == before
    assert seen == [head, old]
    with pytest.raises(TransferError, match='^photo_relocation_selection_held$'):
        protected.check(lambda: True)
    assert owner.lookup((association,)) == (before, (head,))
    assert tuple(record for _, record in owner._mapping_records(association)) == (head, old)
    assert receiving[2].send.call_count == sent and not original.exists()
    assert latest.stat().st_ino == latest_key and latest.read_bytes() == b'world'


@pytest.mark.parametrize('name', ['X.gif', 'x.gif/other', 'Other/x.gif'])
def test_live_parent_rename_without_any_historical_parent_keys(tmp_path, monkeypatch, name):
    root = tmp_path / 'photos'
    root.mkdir(mode=0o700)
    target = root / 'Album'
    target.mkdir(mode=0o700)
    destination = NativeAcceptedDestination.capture(root)
    guard = relocation._GifReservations(destination, (SimpleNamespace(target='Album/x.gif'),))
    guard.add(destination, 'New/' + name)
    assert guard.paths == {'New/' + name}
    assert all(key == destination.ancestor_keys[0] for key, _ in guard.claims)
    original = relocation.inspect_relocation_target_parents
    checked = []

    def inspect(where, path, current):
        value = original(where, path, current)
        checked.append((path, value.existing))
        if path == 'Album/x.gif':
            target.rename(root / 'New')
        return value

    monkeypatch.setattr(relocation, 'inspect_relocation_target_parents', inspect)
    if name == 'Other/x.gif':
        guard.check(lambda: True)
    else:
        with pytest.raises(TransferError, match='^photo_relocation_selection_held$'):
            guard.check(lambda: True)
    assert len(checked) == 2 and checked[0][1] == checked[1][1]
    assert checked[0][0] == 'Album/x.gif' and checked[1][0].startswith('New/')
    assert not target.exists() and not list((root / 'New').iterdir())


@pytest.mark.parametrize('point', ['saved_parent', 'empty_parent', 'second_source', 'second_target'])
def test_preintent_change_before_exclusive_activity(receiving, tmp_path, monkeypatch, point):
    authority, records, destination, source, target, raw = selection(receiving, tmp_path)
    root = Path(destination.path)
    assert len(records) == 2 and target.parent.is_dir()
    later = source.with_name('later.gif')
    taken = target.with_name('later.gif')
    assert source.read_bytes() == later.read_bytes() == raw and not target.exists() and not taken.exists()
    original_key = source.stat().st_ino
    alternate = target.parent.with_name('Else')
    alternate.mkdir(mode=0o700)
    def witness(directory):
        info = directory.stat()
        return info.st_dev, info.st_ino
    parents = tuple(map(witness, (root, target.parent.parent, alternate)))
    claimed = 'Animationen/Else/' + target.name
    events = []

    def scan(lease):
        guard = _GifReservations(destination, records)
        if point == 'saved_parent':
            guard.add(destination, claimed, parents)
        guard.check(lease)

    def exclusive_check(lease):
        events.append('exclusive')
        scan(lease)

    scan(lambda: True)
    with closing(ProtectedRelocationOwner(authority, _check_reservations=exclusive_check)) as owner, \
            closing(ProtectedMediaRelocationJournal(authority)) as journal:
        start = journal.read()
        assert not start.associated and owner.read_intent() is None
        issue = owner._issue_confirmed_action(lambda: True)
        activity = owner.activity

        @contextmanager
        def intervene(*args, **kwargs):
            if kwargs.get('exclusive') and not events:
                events.append('switch')
                if point in ('empty_parent', 'saved_parent'):
                    target.parent.rename(root / 'before')
                    alternate.rename(target.parent)
                    assert witness(target.parent) == parents[-1] != records[0].target_parents[-1]
                elif point == 'second_source':
                    later.write_bytes(b'changed since confirmation')
                else:
                    taken.write_bytes(b'occupied since confirmation')
            with activity(*args, **kwargs) as result:
                yield result

        monkeypatch.setattr(owner, 'activity', intervene)
        with pytest.raises(TransferError) as err:
            owner.prepare_original(issue, journal, records, destination, records[0].selection_sha256)
        assert events == ['switch', 'exclusive']
        assert source.stat().st_ino == original_key and source.read_bytes() == raw and not target.exists()
        assert later.read_bytes() == (b'changed since confirmation' if point == 'second_source' else raw)
        if point == 'second_target':
            assert taken.read_bytes() == b'occupied since confirmation'
        else:
            assert not taken.exists()
        assert journal.read() == start and owner.read_folder_intent() is None
        if point == 'saved_parent':
            assert str(err.value) == 'photo_relocation_selection_held'
        assert owner.read_intent() is None
    with closing(ProtectedRelocationOwner(authority)) as again:
        assert again.read_intent() is None and again.read_folder_intent() is None


@pytest.mark.parametrize('missing', [False, True])
@pytest.mark.parametrize('change', ['edit', 'replace', 'alias'])
def test_first_member_changes_during_second_read(receiving, tmp_path, monkeypatch, missing, change):
    authority, records, destination, source, target, raw = selection(receiving, tmp_path)
    root = Path(destination.path)
    first, second = records
    source, target = root / first.source, root / first.target
    if missing:
        target.parent.rmdir()
        drafts = tuple(MissingGifTargetDraft(r.operation, r.book_sha256, r.preferences_sha256,
            r.original_mapping_sha256, destination, r.source, r.source_parents, r.target,
            inspect_relocation_target_parents(destination, r.target, lambda: True), r.file) for r in records)
        plan = bind_gif_relocation_folder_plan(drafts, destination)
        assert tuple(m.source for m in plan.members) == (first.source, second.source)
    read = os.read
    events = []

    def intervene(fd, size):
        part = read(fd, size)
        info = os.fstat(fd)
        key = info.st_dev, info.st_ino
        if key == first.file.file_key and not part:
            events.append('eof')
        if key == second.file.file_key and part and events == ['eof']:
            events.append('change')
            if change == 'edit':
                old = source.stat()
                source.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
                os.utime(source, ns=(old.st_atime_ns, old.st_mtime_ns - 2_000_000_000))
            elif change == 'replace':
                source.rename(root / 'saved')
                source.write_bytes(raw)
            else:
                source.with_name(source.name.upper()).write_bytes(b'alias')
        return part

    with closing(ProtectedRelocationOwner(authority)) as owner, \
            closing(ProtectedMediaRelocationJournal(authority)) as journal:
        before = journal.read()
        ticket = owner._issue_confirmed_action(lambda: True)
        with monkeypatch.context() as patch:
            patch.setattr(os, 'read', intervene)
            with pytest.raises(TransferError):
                if missing:
                    owner._record_confirmed_folder_plan(ticket, journal, plan, destination)
                else:
                    owner.record_confirmed_intent(ticket, records, destination, first.selection_sha256)
        assert events == ['eof', 'change']
        assert journal.read() == before and not owner._activity_held
        assert not target.exists() and (root / second.source).read_bytes() == raw
    with closing(ProtectedRelocationOwner(authority)) as again:
        assert again.read_folder_intent() is None and again.read_intent() is None


@pytest.mark.parametrize('point', ['edited', 'replaced', 'renamed', 'missing', 'occupied_parent', 'current'])
def test_missing_folder_not_spent_on_changed_source(receiving, tmp_path, point):
    authority, records, destination, source, target, raw = selection(receiving, tmp_path)
    target.parent.rmdir()
    target.parent.parent.rmdir()
    members = tuple(MissingGifTargetDraft(r.operation, r.book_sha256, r.preferences_sha256,
        r.original_mapping_sha256, destination, r.source, r.source_parents, r.target,
        inspect_relocation_target_parents(destination, r.target, lambda: True), r.file) for r in records)
    plan = bind_gif_relocation_folder_plan(members, destination)
    later = source.with_name('later.gif')
    root = source.parent.parent

    def evidence():
        return {p.relative_to(root): (p.stat().st_ino, p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
            for p in root.rglob('*')}

    with closing(ProtectedRelocationOwner(authority)) as owner, closing(ProtectedMediaRelocationJournal(authority)) as journal:
        start = journal.read()
        assert not start.associated and owner.read_intent() is owner.read_folder_intent() is None
        issue = owner._issue_confirmed_action(lambda: True)
        if point == 'edited':
            old = later.stat()
            later.write_bytes(raw[:-1] + b'?')
            os.utime(later, ns=(old.st_atime_ns, old.st_mtime_ns))
            assert later.read_bytes() != raw and later.stat().st_size == old.st_size
            assert later.stat().st_mtime_ns == old.st_mtime_ns and later.stat().st_ino == old.st_ino
        if point == 'replaced':
            later.rename(root / 'saved')
            later.write_bytes(raw)
        if point == 'renamed':
            source.parent.rename(root / 'previous')
            source.parent.mkdir(mode=0o700)
            for path in (source, later):
                (root / 'previous' / path.name).rename(path)
        if point == 'missing':
            later.unlink()
        if point == 'occupied_parent':
            target.parent.parent.mkdir(mode=0o700)
        before = evidence()
        try:
            owner._record_confirmed_folder_plan(issue, journal, plan, destination)
        except (TransferError, OSError) as exc:
            assert point != 'current'
            result = type(exc).__name__
        else:
            result = 'persisted'
        assert journal.read() == start
        assert owner._db.execute('SELECT 1 FROM meta WHERE key IN (?,?)',
            (owner._INTENT_KEY, owner._PREPARED_KEY)).fetchone() is None
        if owner.read_folder_intent() is None:
            assert owner.read_intent() is None
        else:
            with pytest.raises(TransferError, match='^photo_relocation_folder_plan_held$'):
                owner.read_intent()
        assert evidence() == before and not target.parent.exists()
    with closing(ProtectedRelocationOwner(authority)) as again:
        intent = again.read_folder_intent()
        if point == 'current':
            assert result == 'persisted' and intent.selection_sha256 == plan.selection_sha256
        else:
            assert intent is None
            assert result != 'persisted'


@pytest.mark.parametrize('point', ['current', 'occupied', 'alias', 'revoke', 'expire', 'read', 'truncated', 'edit', 'swap'])
def test_mixed_preintent_preserves_both_originals(receiving, tmp_path, monkeypatch, point):
    authority, records, destination, source, target, raw = selection(receiving, tmp_path)
    root = Path(destination.path)
    folder = root / 'Other'
    folder.mkdir(mode=0o700)
    other = folder / 'later.gif'
    source.with_name('later.gif').rename(other)
    payload = b'Z' * (1024*1024) + b'end'
    other.write_bytes(payload)
    def key(p):
        info = p.stat()
        return info.st_dev, info.st_ino
    drafts = []
    for record, path, data in zip(records, (source, other), (raw, payload)):
        name = path.relative_to(root).as_posix()
        goal = 'Animationen/' + name
        drafts.append(MissingGifTargetDraft(record.operation, record.book_sha256, record.preferences_sha256,
            record.original_mapping_sha256, destination, name, (key(root), key(path.parent)), goal,
            inspect_relocation_target_parents(destination, goal, lambda: True),
            RelocationFileWitness(key(path), len(data), sha256(data).hexdigest())))
    plan = bind_gif_relocation_folder_plan(tuple(drafts), destination)
    assert not plan.members[0].target_parents.missing and plan.members[1].target_parents.missing == ('Other',)
    clock = [0]
    live = [True]
    calls = []
    read = os.read
    expected = key(other)
    bad = target.with_name(target.name.upper()) if point == 'alias' else target
    with closing(ProtectedRelocationOwner(authority, monotonic_ms=lambda: clock[0])) as owner, \
            closing(ProtectedMediaRelocationJournal(authority)) as journal:
        initial = journal.read()
        ticket = owner._issue_confirmed_action(lambda: live[0])
        if point in ('occupied', 'alias'):
            bad.write_bytes(b'foreign')

        def guarded(fd, size):
            part = read(fd, size)
            info = os.fstat(fd)
            if (info.st_dev, info.st_ino) != expected:
                return part
            calls.append(len(part))
            if len(calls) == 1:
                if point == 'revoke':
                    live[0] = False
                elif point == 'expire':
                    clock[0] = 60_000
                elif point == 'read':
                    raise OSError('synthetic file read failure')
                elif point == 'truncated':
                    return b''
                elif point == 'edit':
                    with other.open('r+b') as out:
                        out.write(b'Y')
                elif point == 'swap':
                    other.rename(root / 'saved')
                    other.write_bytes(payload)
            return part

        before = set(os.listdir('/proc/self/fd'))
        with monkeypatch.context() as patch:
            patch.setattr(os, 'read', guarded)
            if point == 'current':
                proof = owner._record_confirmed_folder_plan(ticket, journal, plan, destination)
                assert proof.selection_sha256 == plan.selection_sha256
                assert calls == [1024*1024, 3, 0]
            else:
                with pytest.raises(OSError if point == 'read' else TransferError) as err:
                    owner._record_confirmed_folder_plan(ticket, journal, plan, destination)
                if point in ('occupied', 'alias'):
                    assert not calls and bad.read_bytes() == b'foreign'
                elif point in ('expire', 'revoke', 'read', 'truncated'):
                    assert calls == [1024*1024]
                    assert str(err.value) == {
                        'expire': 'photo_destination_action_not_current',
                        'revoke': 'photo_destination_native_guard_changed',
                        'read': 'synthetic file read failure',
                        'truncated': 'photo_relocation_original_file_changed',
                    }[point]
                else:
                    assert calls == [1024*1024, 3, 0] and str(err.value) == 'media_source_content_changed'
        assert set(os.listdir('/proc/self/fd')) == before
        assert journal.read() == initial and not owner._activity_held
        with pytest.raises(TransferError, match='^photo_destination_action_not_current$'):
            owner._record_confirmed_folder_plan(ticket, journal, plan, destination)
        assert source.read_bytes() == raw and other.read_bytes() == (b'Y'+payload[1:] if point == 'edit' else payload)
        if point == 'swap':
            assert (root / 'saved').read_bytes() == payload and key(root / 'saved') == expected
        assert not (root / 'Animationen/Other').exists()
    with closing(ProtectedRelocationOwner(authority)) as again:
        assert (again.read_folder_intent() is not None) == (point == 'current')
        assert not again._db.execute('SELECT 1 FROM meta WHERE key=?', (again._FOLDER_ATTEMPT_KEY,)).fetchone()


@pytest.mark.parametrize('boundary', ['book_pin', 'final_callback'])
@pytest.mark.parametrize('folder', [False, True])
@pytest.mark.parametrize('point', ['control', 'edit', 'replace', 'occupied', 'alias', 'source_parent', 'source_alias'])
def test_last_intent_transaction_rechecks_all_names(receiving, tmp_path, monkeypatch, folder, point, boundary):
    """Changes after the last hash, even during final approval, leave no durable intent."""
    authority, records, destination, _, _, raw = selection(receiving, tmp_path)
    root = Path(destination.path)
    source, later = (root / record.source for record in records)
    target = root / records[0].target
    before = source.stat()
    if folder:
        target.parent.rmdir()
        target.parent.parent.rmdir()
        members = tuple(MissingGifTargetDraft(r.operation, r.book_sha256, r.preferences_sha256,
            r.original_mapping_sha256, destination, r.source, r.source_parents, r.target,
            inspect_relocation_target_parents(destination, r.target, lambda: True), r.file) for r in records)
        plan = bind_gif_relocation_folder_plan(members, destination)
    changes = []
    entered = []
    def intervene():
        assert owner._db.in_transaction and not changes
        changes.append(point)
        if point == 'source_alias':
            alias = source.with_name(source.name.swapcase())
            alias.write_bytes(b'foreign')
            assert source.read_bytes() == raw
        elif point == 'edit':
            source.write_bytes(raw[:-1] + b'?')
            os.utime(source, ns=(before.st_atime_ns, before.st_mtime_ns))
            assert source.stat().st_mtime_ns == before.st_mtime_ns and source.stat().st_ino == before.st_ino
        elif point == 'replace':
            source.rename(root / 'saved')
            source.write_bytes(raw)
            assert source.stat().st_ino != before.st_ino
        elif point in ('occupied', 'alias'):
            path = target.parent.parent if folder else target
            path = path.with_name(path.name.swapcase()) if point == 'alias' else path
            path.write_bytes(b'foreign')
        elif point == 'source_parent':
            source.parent.rename(root / 'old-parent')
            source.parent.mkdir(mode=0o700)
            for path in (source, later):
                (root / 'old-parent' / path.name).rename(path)
    with closing(ProtectedRelocationOwner(authority)) as owner, closing(ProtectedMediaRelocationJournal(authority)) as journal:
        initial = journal.read()
        assert not initial.associated and owner._read_relocation_book() is None
        if boundary == 'book_pin':
            original = owner._pin_relocation_book

            def pin(*args):
                original(*args)
                entered.append(True)
                intervene()

            def current():
                return True

            monkeypatch.setattr(owner, '_pin_relocation_book', pin)
        else:
            import magnolie_media_relocation_owner as owner_module
            original = owner_module._require_intent_signatures
            post = []
            def watch(*a, **kw):
                proof = original(*a, **kw)
                if owner._db.in_transaction:
                    entered.append(True)
                return proof
            def current():
                if entered and owner._db.in_transaction:
                    post.append(True)
                    if not changes:
                        intervene()
                return True
            monkeypatch.setattr(owner_module, '_require_intent_signatures', watch)
        action = owner._issue_confirmed_action(current)
        try:
            if folder:
                owner._record_confirmed_folder_plan(action, journal, plan, destination)
            else:
                owner.record_confirmed_intent(action, records, destination, records[0].selection_sha256)
        except (TransferError, OSError):
            assert point != 'control'
            failed = True
        else:
            failed = False
        assert entered == [True] and changes == [point]
        if boundary == 'final_callback':
            assert post == [True]
        if point == 'source_alias':
            assert source.with_name(source.name.swapcase()).read_bytes() == b'foreign'
        assert not owner._db.in_transaction and not owner._activity_held
        assert journal.read() == initial
        assert source.read_bytes() == (raw[:-1] + b'?' if point == 'edit' else raw)
        assert later.read_bytes() == raw
        if point in ('occupied','alias'):
            path = target.parent.parent if folder else target
            path = path.with_name(path.name.swapcase()) if point == 'alias' else path
            assert path.read_bytes() == b'foreign'
        if point == 'replace':
            assert (root / 'saved').read_bytes() == raw
    with closing(ProtectedRelocationOwner(authority)) as again:
        rows = again._db.execute('SELECT key FROM meta WHERE key IN (?,?,?)',
                                  (again._INTENT_KEY, again._FOLDER_KEY, again._RELOCATION_BOOK_KEY)).fetchall()
        if point == 'control':
            assert not failed and len(rows) == 2 and again._read_relocation_book() is not None
        else:
            assert not rows, 'stale original committed during first intent transaction'
            assert failed and again.read_intent() is None and again.read_folder_intent() is None
