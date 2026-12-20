#!/usr/bin/env python3
"""Exercise the real Linux _journal_snapshot function; journal IO is controlled.
Usage: python3 probe.py path/to/bin/magnolie-organizer
No GTK, IPC, or real user data. The real method is extracted and compiled from
its source; the archive backend is a synthetic test double, not a native pass.
"""
import ast
import copy
import json
import sys
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

source = Path(sys.argv.pop(1)).read_text(encoding='utf-8')
tree = ast.parse(source)
method = next(n for c in tree.body if isinstance(c, ast.ClassDef) and c.name == 'Fenster'
              for n in c.body if isinstance(n, ast.FunctionDef) and n.name == '_journal_snapshot')
method_module = ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[]))


def canonical(data):
    return json.dumps(data, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


class Backend:
    def __init__(self, mode='weekly', password='', old=True):
        self.now = datetime(2026, 12, 20, 6, 0, tzinfo=timezone.utc)
        self.host = SimpleNamespace(_daten_sperre=threading.RLock(), _kennwort=password,
            _aktuelle_daten={'version': 6, 'kontakte': [{'id': 'a', 'uid': 'a'}, {'id': 'b', 'uid': 'b'}],
                'aufgaben': [{'id': 'task', 'kontaktId': 'b'}], 'notizen': [{'id': 'note', 'text': 'new'}],
                'einstellungen': {'allgemein': {'wiederherstellungsmodus': mode,
                    'wiederherstellungsminuten': 30, 'wiederherstellungsaufbewahrung': 'count',
                    'wiederherstellungsanzahl': 9, 'wiederherstellungstage': 17}}})
        self.records = {}
        self.creates = []
        self.reads = []
        self.readback_fault = None
        self.write_fails = False
        self.read_fails = False
        if old:
            data = copy.deepcopy(self.host._aktuelle_daten)
            data['notizen'][0]['text'] = 'old'
            self.add('old', data, False, bool(password))
        ns = {'_': lambda s: s, 'journal_liste': self.list,
              'journal_snapshot_lesen': self.read, 'journal_snapshot_erzeugen': self.create,
              '_journal_zeit': self.time, '_journal_aufbewahrung': self.retention,
              '_gesamtarchiv_kanonisch': canonical}
        exec(compile(method_module, str(source_path), 'exec'), ns)
        self.call = lambda reason='pre-contact-merge': ns['_journal_snapshot'](self.host, reason)

    def add(self, ident, data, exact, encrypted):
        manifest = {'snapshotId': ident, 'createdAt': (self.now - timedelta(minutes=1)).isoformat()}
        if exact:
            manifest['exactBook'] = True
        self.records[ident] = (manifest, {'daten': copy.deepcopy(data), 'verschluesselt': encrypted})
        return copy.deepcopy(manifest)

    def list(self, **kw):
        return [copy.deepcopy(m) for m, _ in reversed(list(self.records.values()))]

    def time(self, val=None):
        return self.now if val is None else datetime.fromisoformat(val)

    def retention(self, settings):
        return (settings['wiederherstellungsaufbewahrung'], settings['wiederherstellungsanzahl'], settings['wiederherstellungstage'])

    def read(self, ident, password, *, exakt=False):
        self.reads.append((ident, exakt))
        if self.read_fails:
            raise OSError('synthetic read failure')
        m, d = copy.deepcopy(self.records[ident])
        if ident != 'old' and self.readback_fault:
            if self.readback_fault == 'content':
                d['daten']['notizen'][0]['text'] = 'wrong readback'
            elif self.readback_fault == 'marker':
                m.pop('exactBook', None)
            elif self.readback_fault == 'encryption':
                d['verschluesselt'] = not bool(password)
        return m, d

    def create(self, data, reason, password, *, maximum=None, tage=None, exakt=False):
        self.creates.append((reason, maximum, tage, exakt))
        if self.write_fails:
            raise OSError('synthetic write failure')
        # Ordinary archive dedup/migration is deliberately represented by a
        # distinguishable wrong full book; exact archive by the full input.
        if not exakt:
            data = copy.deepcopy(data)
            data['version'] = 7
        ident = 'created' + str(len(self.creates))
        return self.add(ident, data, exakt, bool(password))


class Tests(unittest.TestCase):
    def require_exact(self, b, point):
        m, d = b.records[point['snapshotId']]
        self.assertIs(m.get('exactBook'), True)
        self.assertEqual(canonical(d['daten']), canonical(b.host._aktuelle_daten))
        self.assertEqual(d['verschluesselt'], bool(b.host._kennwort))
        self.assertIn((point['snapshotId'], True), b.reads)

    def test_weekly(self):
        b = Backend('weekly'); self.require_exact(b, b.call())
    def test_daily(self):
        b = Backend('daily'); self.require_exact(b, b.call())
    def test_interval(self):
        b = Backend('interval'); self.require_exact(b, b.call())
    def test_startup(self):
        b = Backend('startup'); self.require_exact(b, b.call())
    def test_change_mode(self):
        b = Backend('change'); self.require_exact(b, b.call())
    def test_no_old_snapshot(self):
        b = Backend(old=False); self.require_exact(b, b.call())
    def test_password_and_retention_count(self):
        b = Backend(password='synthetic-key', old=False); self.require_exact(b, b.call())
        self.assertEqual(b.creates, [('pre-contact-merge', 9, None, True)])
    def test_retention_days(self):
        b = Backend(old=False)
        b.host._aktuelle_daten['einstellungen']['allgemein']['wiederherstellungsaufbewahrung'] = 'days'
        self.require_exact(b, b.call()); self.assertEqual(b.creates, [('pre-contact-merge', None, 17, True)])
    def test_reject_wrong_content(self):
        b = Backend(old=False); b.readback_fault = 'content'
        with self.assertRaises(RuntimeError): b.call()
    def test_reject_missing_marker(self):
        b = Backend(old=False); b.readback_fault = 'marker'
        with self.assertRaises(RuntimeError): b.call()
    def test_reject_wrong_encryption(self):
        b = Backend(old=False); b.readback_fault = 'encryption'
        with self.assertRaises(RuntimeError): b.call()
    def test_reject_write_failure(self):
        b = Backend(old=False); b.write_fails = True
        with self.assertRaises(OSError): b.call()
    def test_reject_read_failure(self):
        b = Backend(old=False); b.read_fails = True
        with self.assertRaises(OSError): b.call()
    def test_ordinary_periodic_reuse_unchanged(self):
        b = Backend('weekly')
        self.assertEqual(b.call('pre-change')['snapshotId'], 'old')
        self.assertEqual(b.call('pre-contact')['snapshotId'], 'old')
        self.assertEqual(b.creates, [])
    def test_ordinary_manual_unchanged(self):
        b = Backend('weekly'); b.call('manual')
        self.assertEqual(b.creates, [('manual', 9, None, False)])
    def test_ordinary_restore_unchanged(self):
        b = Backend('weekly'); b.call('pre-restore')
        self.assertEqual(b.creates, [('pre-restore', 9, None, False)])


if __name__ == '__main__':
    # The source path is supplied before unittest arguments.
    source_path = '<source>'
    unittest.main()
