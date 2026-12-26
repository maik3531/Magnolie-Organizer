"""Independent, synthetic exact/ordinary archive vectors; no personal data."""
import base64
import hashlib
import json
import sys
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

root = Path(sys.argv[1])
root.mkdir(parents=True, exist_ok=False)
def digest(data):
    return hashlib.sha256(data).hexdigest()

def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()

def archive(book, canonical, exact):
    return encode({"magnolie": "magnolie-gesamtarchiv", "fassung": 1, "datenschema": 3,
                   "plattform": "windows" if exact else "linux", "appversion": "2.0.34",
                   "erstellt": "2026-12-26T00:00:00Z", "exactBook": exact,
                   "daten": book, "sha256": digest(canonical)})

# Explicit independent Windows canonical bytes; no call into the candidate.
value = "😀" * 65537 + "ä東京<&e\u0301"
book = {"aufgaben": [], "einstellungen": {"allgemein": {"handbuchHinweisGezeigt": True}}, "futureRoot": {"unicode": value}, "kontakte": [], "notizen": [], "termine": []}
quoted = br'\uD83D\uDE00' * 65537 + br'\u00E4\u6771\u4EAC\u003C\u0026e\u0301'
canonical = b'{"aufgaben":[],"einstellungen":{"allgemein":{"handbuchHinweisGezeigt":true}},"futureRoot":{"unicode":"' + quoted + b'"},"kontakte":[],"notizen":[],"termine":[]}'
exact = archive(book, canonical, True)
(root / "exact.magnolie").write_bytes(exact)
(root / "tampered.magnolie").write_bytes(exact.replace("😀".encode(), "😁".encode(), 1))
token_book = {**book, "graphToken": "synthetic"}
token_canonical = canonical.replace(b',"kontakte"', b',"graphToken":"synthetic","kontakte"')
(root / "token.magnolie").write_bytes(archive(token_book, token_canonical, True))
ordinary_book = {"aufgaben": [], "kontakte": [], "notizen": [], "termine": [], "futureRoot": {"plain": "ordinary"}}
ordinary_canonical = encode(ordinary_book)
(root / "ordinary.magnolie").write_bytes(archive(ordinary_book, ordinary_canonical, False))
# Independent V1 AES-GCM fixture. Fixed synthetic salt, nonce, password only
# for a one-off test vector, never used for actual user encryption.
salt, nonce = bytes(range(16)), bytes(range(12))
password = b"synthetic-archive-password"
key = hashlib.pbkdf2_hmac("sha256", password, salt, 240000, 32)
cipher = AESGCM(key).encrypt(nonce, exact, b"magnolie-verschluesselt")
b64 = lambda data: base64.b64encode(data).decode()
(root / "encrypted.magnolie").write_bytes(encode({"magnolie": "magnolie-verschluesselt", "fassung": 1,
    "verfahren": "AES-256-GCM/PBKDF2-SHA256", "runden": 240000, "salz": b64(salt),
    "nonce": b64(nonce), "daten": b64(cipher)}))
(root / "oracle.json").write_bytes(encode({"exactSHA": digest(canonical), "ordinarySHA": digest(ordinary_canonical)}))
