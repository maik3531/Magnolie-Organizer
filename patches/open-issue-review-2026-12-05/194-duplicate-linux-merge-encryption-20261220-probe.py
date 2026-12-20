#!/usr/bin/env python3
import ast, copy, hashlib, hmac, json, os, re, shutil, sys, tempfile, threading, unittest, uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path
from types import SimpleNamespace
from functools import wraps
from contextlib import contextmanager

# Actual extracted native functions; filesystem listing and quotas controlled.
names = {'journal_snapshot_erzeugen','journal_snapshot_lesen','_gesamtarchiv_kanonisch','_gesamtarchiv_tokens_pruefen','gesamtarchiv_erzeugen','_gesamtarchiv_data_urls','gesamtarchiv_lesen_text','_schluessel_ableiten','verschluesseln','ist_verschluesselt','entschluesseln','journal_inhalt_geaendert'}
source = Path(sys.argv.pop(1)).read_text()
ns = dict(globals())
lock = threading.RLock()
def exclusive(fn):
    @wraps(fn)
    def call(*args, **kw):
        with lock: return fn(*args, **kw)
    return call

def root(basis):
    p=Path(basis)/'wiederherstellungsstaende';p.mkdir(exist_ok=True);return str(p)
def list_(basis=None, **kw):
    out=[]
    for p in Path(root(basis)).iterdir():
        if p.name.startswith('.') or not p.is_dir(): continue
        m=json.loads((p/'manifest.json').read_text()); payload=(p/'payload.magnolie').read_bytes()
        m.update(path=str(p),integrity='ok' if len(payload)==m['payload']['size'] and hashlib.sha256(payload).hexdigest()==m['payload']['sha256'] else 'damaged');out.append(m)
    return sorted(out,key=lambda m:m['createdAt'],reverse=True)
def uuid_(v):
    try: return str(uuid.UUID(v))
    except (TypeError,ValueError,AttributeError): raise RuntimeError('invalid uuid')
def atomic(p,v):
    p=Path(p);tmp=p.with_suffix('.tmp');tmp.write_bytes(v if isinstance(v,bytes) else v.encode());os.replace(tmp,p)
def time_(v=None): return datetime.now(timezone.utc) if v is None else v

def normalize(d): d['version']=max(7,d.get('version',0))
ns.update(_=lambda s:s,_journal_exklusiv=exclusive,journal_bereinigen=root,journal_liste=list_,_journal_zeit=time_,_journal_uuid=uuid_,journal_komprimieren=lambda *a,**k:None,_journal_retention_plan=lambda *a,**k:{'size':0,'budget':2**30,'delete':[]},journal_retention=lambda *a,**k:None,_journal_anzahl=int,atomar_binaer_schreiben=atomic,atomar_text_schreiben=atomic,_verzeichnis_sync=lambda p:None,_journal_payload_lesen=lambda s:(Path(s['path'])/'payload.magnolie').read_bytes(),_text_dekodieren=lambda v:v.decode(),_gesamtarchiv_wiederholungen_normalisieren=normalize,PROGRAMM_FASSUNG='2.0.30',JOURNAL_GRUENDE={'pre-contact-merge','pre-contact','pre-change','manual'},JOURNAL_KENNUNG='magnolie-snapshot',JOURNAL_FASSUNG=1,JOURNAL_PAYLOAD_SCHEMA=1,JOURNAL_RESERVE=2**30,GESAMTARCHIV_DATEI_MAX=384*1024**2,GESAMTARCHIV_KENNUNG='magnolie-gesamtarchiv',GESAMTARCHIV_FASSUNG=1,GESAMTARCHIV_DATENSCHEMA=3,GESAMTARCHIV_DATENSCHEMATA_LESBAR=(1,2,3),KENNWORT_RUNDEN=240000,KENNWORT_RUNDEN_MIN=50000,KENNWORT_RUNDEN_MAX=1000000,KENNWORT_KENNUNG='magnolie-verschluesselt',KENNWORT_VERFAHREN='AES-256-GCM/PBKDF2-SHA256')
t=ast.parse(source);nodes=[n for n in t.body if isinstance(n,ast.FunctionDef) and n.name in names];assert {n.name for n in nodes}==names
exec(compile(ast.fix_missing_locations(ast.Module(body=nodes,type_ignores=[])),'product fragments','exec'),ns)
write=ns['journal_snapshot_erzeugen'];read=ns['journal_snapshot_lesen']; encrypted=ns['ist_verschluesselt']
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.book={'version':6,'kontakte':[{'id':'a'},{'id':'b'}],'aufgaben':[{'id':'task','kontaktId':'b'}],'einstellungen':{'allgemein':{'wiederherstellungsmodus':'weekly'}}};self.now=datetime(2026,12,20,tzinfo=timezone.utc)
    def create(self,pw='',reason='pre-contact-merge',exact=True,data=None):
        self.now+=timedelta(seconds=1)
        return write(self.book if data is None else data,reason,pw,basis=self.tmp.name,jetzt=self.now,exakt=exact,disk_usage=lambda p:SimpleNamespace(free=10*2**30))
    def verify(self,point,pw,data=None):
        m,d=read(point['snapshotId'],pw,basis=self.tmp.name,exakt=True);self.assertIs(m.get('exactBook'),True);self.assertEqual(d['daten'],self.book if data is None else data);self.assertEqual(d['verschluesselt'],bool(pw));self.assertEqual(encrypted((Path(m['path'])/'payload.magnolie').read_text()),bool(pw))
    def test_plain_to_encrypted(self):
        old=self.create();new=self.create('synthetic-password');self.assertNotEqual(old['snapshotId'],new['snapshotId']);self.verify(new,'synthetic-password');self.verify(old,'')
    def test_provider_exact_plain_to_merge_encrypted(self):
        old=self.create(reason='pre-contact');new=self.create('synthetic-password');self.assertNotEqual(old['snapshotId'],new['snapshotId']);self.verify(new,'synthetic-password')
    def test_encrypted_to_plain(self):
        old=self.create('synthetic-password');new=self.create();self.assertNotEqual(old['snapshotId'],new['snapshotId']);self.verify(new,'')
    def test_plain_same(self):
        old=self.create();new=self.create();self.assertEqual(old['snapshotId'],new['snapshotId']);self.verify(new,'')
    def test_encrypted_same(self):
        old=self.create('synthetic-password');new=self.create('synthetic-password');self.assertEqual(old['snapshotId'],new['snapshotId']);self.verify(new,'synthetic-password')
    def test_wrong_password(self):
        old=self.create('synthetic-password');new=self.create('other-synthetic-password');self.assertNotEqual(old['snapshotId'],new['snapshotId']);self.verify(new,'other-synthetic-password');self.verify(old,'synthetic-password')
    def test_changed_settings(self):
        old=self.create();newbook=copy.deepcopy(self.book);newbook['einstellungen']['test']=1;new=self.create(data=newbook);self.assertNotEqual(old['snapshotId'],new['snapshotId']);self.verify(new,'',newbook)
    def test_ordinary_unchanged(self):
        old=self.create(reason='pre-change',exact=False);new=self.create('synthetic-password',reason='pre-change',exact=False);self.assertEqual(old['snapshotId'],new['snapshotId'])
    def test_other_exact_reason_unchanged(self):
        old=self.create(reason='pre-contact');new=self.create('synthetic-password',reason='pre-contact');self.assertEqual(old['snapshotId'],new['snapshotId'])
    def test_bad_payload_not_reused(self):
        old=self.create();(Path(old['path'])/'payload.magnolie').write_text('corrupt');new=self.create('synthetic-password');self.assertNotEqual(old['snapshotId'],new['snapshotId']);self.verify(new,'synthetic-password')
if __name__=='__main__': unittest.main(verbosity=2)
