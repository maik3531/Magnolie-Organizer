#!/usr/bin/env python3
"""Independent Python model of the Windows source ordering, not a C# execution.
Requires cryptography; uses synthetic books and real fsync/replace + AES-GCM.
"""
import base64, json, os, tempfile, itertools
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag
from hashlib import pbkdf2_hmac

OLD, NEW = b"synthetic-old", b"synthetic-new"
BEFORE, AFTER = '{"generation":1}', '{"generation":2}'
ROUNDS = 240000
MARKER = "magnolie-verschluesselt"
b64 = lambda b: base64.b64encode(b).decode()
un64 = base64.b64decode
def aad(purpose, dek_id):
    return b"magnolie-daten-v2\0" + purpose + b"\0" + dek_id

def wrap(dek, dek_id, password):
    salt, nonce = os.urandom(16), os.urandom(12)
    kek = pbkdf2_hmac("sha256", password, salt, ROUNDS, 32)
    return dict(magnolie=MARKER, fassung=2, verfahren="AES-256-GCM+DEK/PBKDF2-SHA256",
                dekKennung=b64(dek_id), runden=ROUNDS, salz=b64(salt),
                dekNonce=b64(nonce), dekDaten=b64(AESGCM(kek).encrypt(nonce,dek,aad(b"dek",dek_id))))

def protect(plain, dek, env):
    nonce = os.urandom(12)
    return json.dumps(dict(env, datenNonce=b64(nonce),
        daten=b64(AESGCM(dek).encrypt(nonce,plain.encode(),aad(b"inhalt",un64(env["dekKennung"]))))))

def unlock(text, password):
    env=json.loads(text)
    dek_id=un64(env["dekKennung"])
    kek=pbkdf2_hmac("sha256",password,un64(env["salz"]),env["runden"],32)
    dek=AESGCM(kek).decrypt(un64(env["dekNonce"]),un64(env["dekDaten"]),aad(b"dek",dek_id))
    return AESGCM(dek).decrypt(un64(env["datenNonce"]),un64(env["daten"]),aad(b"inhalt",dek_id)).decode()

def require_wrong(text, password):
    try: unlock(text,password)
    except InvalidTag: return
    raise AssertionError("Wrong password unlocked")

def write(path, content, inject="", stage="primary"):
    temp=path.with_suffix(path.suffix+".tmp")
    try:
        with temp.open("wb") as stream:
            stream.write(content.encode())
            stream.flush()
            os.fsync(stream.fileno())
        if inject == "before-"+stage: raise OSError("TemporaryFlushed")
        os.replace(temp,path)
    finally:
        temp.unlink(missing_ok=True)

def recoverable(path, content, stage="success"):
    write(path,content,stage,"primary")
    if stage=="after-primary": raise OSError("PrimaryReplaced")
    write(Path(str(path)+".bak"),content,stage,"backup")
    if stage=="after-backup": raise OSError("BackupReplaced")

def run(mode, operation, stage):
    with tempfile.TemporaryDirectory() as td:
        p=Path(td)/"book.json"; backup=Path(str(p)+".bak")
        dek, dek_id=os.urandom(32), os.urandom(16)
        oldwrap=wrap(dek,dek_id,OLD)
        old=protect(BEFORE,dek,oldwrap)
        recoverable(p,old)
        newwrap=wrap(dek,dek_id,NEW)
        if operation=="change":
            new=json.dumps(dict(json.loads(old),**newwrap))
        else: new=BEFORE
        currentwrap=oldwrap
        blocked=False
        try:
            recoverable(p,new,stage)
            if stage=="after-write": raise OSError("protected-copy interruption")
            currentwrap=newwrap if operation=="change" else None
            assert stage=="success"
        except OSError:
            assert stage!="success"
            blocked=mode=="fence" and p.read_text()!=old
        expected_primary=old if stage=="before-primary" else new
        expected_backup=old if stage in ("before-primary","after-primary","before-backup") else new
        assert p.read_text()==expected_primary and backup.read_text()==expected_backup
        if not blocked:
            recoverable(p,AFTER if currentwrap is None else protect(AFTER,dek,currentwrap))
        else:
            assert (p.read_text(),backup.read_text())==(expected_primary,expected_backup)
        raw=p.read_text()
        # A failed transition after primary replacement should not resurrect OLD.
        encrypted=json.loads(raw).get("magnolie")==MARKER
        should_have_new=stage!="before-primary"
        defect=mode=="baseline" and stage not in ("success","before-primary")
        if defect:
            assert encrypted and unlock(raw,OLD)==AFTER
            require_wrong(raw,NEW)
            return "REPRODUCED: stale password reinstalled; both copies replaced"
        if operation=="remove" and should_have_new:
            assert not encrypted and raw==(BEFORE if blocked else AFTER)
            reopened=raw
        else:
            password=NEW if should_have_new else OLD
            reopened=unlock(raw,password)
            require_wrong(raw,OLD if should_have_new else NEW)
            assert reopened==(BEFORE if blocked else AFTER)
        # Reopening authorizes a fresh normal save and mirror refresh.
        recoverable(p,AFTER if not encrypted else protect(AFTER,dek,newwrap if should_have_new else oldwrap))
        assert p.read_text()==backup.read_text()
        assert (unlock(p.read_text(),password) if encrypted else p.read_text())==AFTER
        return "PASS: reopen and save" if not blocked else "PASS: blocked, both copies retained, reopen and save"

if __name__=="__main__":
    stages=("success","before-primary","after-primary","before-backup","after-backup","after-write")
    for mode,operation,stage in itertools.product(("baseline","fence"),("change","remove"),stages):
        print(f"{mode:8} {operation:6} {stage:14} {run(mode,operation,stage)}")
