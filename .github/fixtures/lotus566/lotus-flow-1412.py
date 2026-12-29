"""Synthetic OR6 contact-only replay. No user book or desktop session."""
from copy import deepcopy
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = Path.cwd()
UI = HERE / "lotus-ui-1412.cjs"
NATIVE = HERE / "lotus-native-1412.py"
PYTHON = [sys.executable, "-IB", NATIVE]
ADDRESSES = ("postfach", "zusatz", "strasse", "plz", "ort", "region", "land")
SCALARS = ("uid", "vorname", "nachname", "firma", "notiz", "telefon", "mobil", "email", "geburtstag")


def encode(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def digest(value):
    return hashlib.sha256(encode(value)).hexdigest()


def run(args, data=None):
    result = subprocess.run(args, input=encode(data) if data is not None else b"",
                            stdout=subprocess.PIPE, timeout=60, check=True)
    return json.loads(result.stdout)


def fields(contact):
    phones = [(e["wert"], e["typen"]) for e in contact["telefone"]]
    addresses = [([e.get(k, "") for k in ADDRESSES], e["typen"]) for e in contact["anschriften"]]
    return [[contact.get(k, "") for k in SCALARS], phones, addresses, contact["emails"],
            contact.get("vcardRoundtrip", [])]


def check_fields(actual, source):
    assert fields(actual) == fields(source), "OR6 values, list order or type assignments changed"
    first = next(iter(source["anschriften"]), {})
    assert all(actual.get(k, "") == first.get(k, "") for k in ("strasse", "plz", "ort"))
    assert not actual.get("sync")


def verify_inputs(contacts):
    ada, grace = contacts
    expected = []
    for suffix in ("fixtures", "extensions"):
        path = ROOT / "contracts" / ("or6-native-" + suffix + ".json")
        expected.append(json.loads(path.read_bytes())["expected"]["contact"])
    for entry, reference in zip(contacts, expected):
        for key in ("vorname", "nachname", "firma", "email"):
            assert entry[key] == reference[key]
        assert entry["uid"].startswith("or6:")
    assert ada["telefon"] == expected[0]["telefon"]
    assert all(ada["anschriften"][0][k] == expected[0][k] for k in ("strasse", "plz", "ort", "land"))
    assert len(grace["telefone"]) == 3
    assert {e["wert"]: e["typen"] for e in grace["telefone"]} == expected[1]["phoneTypes"]
    assert "CATEGORIES:" + expected[1]["categories"][0] in grace["vcardRoundtrip"]
    assert ada["uid"] != grace["uid"]


def ids(book):
    values = [entry["id"] for entry in book["kontakte"]]
    assert all(isinstance(value, str) and value for value in values)
    assert len(set(values)) == len(values)
    return values


def ui(platform, mode, book, contacts):
    value = run(["node", "--max-old-space-size=512", UI, platform, mode],
                {"book": book, "contacts": contacts})
    assert isinstance(value["book"]["kontakte"], list)
    committing = mode in ("first", "individual", "bulk-before", "bulk-after")
    assert value["imports"] == int(mode != "reopen")
    assert value["snapshots"] == int(committing)
    assert value["saves"] == value["saveAcks"] == 2 * int(committing)
    assert value["added"] == (len(contacts) if committing else 0)
    assert value["manualNew"] == {"individual": 3, "bulk-before": 1, "bulk-after": 1, "cancel": 1}.get(mode, 0)
    if mode == "first":
        assert value["initial"] == ["new", "new"]
    if committing:
        assert len(value["saveSha256"]) == 64
        assert value["choices"] == ["new"] * len(contacts)
    return value


def reopen(platform, book):
    persisted = persist(book)
    assert encode(persisted) == encode(book), "AtomicStore changed the submitted book"
    restored = ui(platform, "reopen", persisted, [])["book"]
    assert ids(restored) == ids(book)
    assert [fields(x) for x in restored["kontakte"]] == [fields(x) for x in book["kontakte"]]
    return restored


def persist(book):
    return run(PYTHON + ["persist"], book)


def exercise(platform, contacts, duplicate):
    first = ui(platform, "first", None, contacts)["book"]
    assert len(ids(first)) == 2
    saved = reopen(platform, first)
    for card, source in zip(saved["kontakte"], contacts):
        check_fields(card, source)
    print("LOTUS566", platform, "first saved=2 reopened=2", flush=True)
    repeat = ui(platform, "repeat-preview", saved, contacts)
    assert repeat["book"]["kontakte"] == saved["kontakte"]
    assert len(repeat["initial"]) == 2 and all(v in ("keep", "merge", "") for v in repeat["initial"])
    print("LOTUS566", platform, "repeat", encode(repeat["initial"]).decode(), flush=True)
    # Force real content conflicts without altering either reader's output.
    local = deepcopy(saved)
    for i, card in enumerate(local["kontakte"]):
        card["firma"] = "Local fixture " + str(i)
    seed = reopen(platform, local)
    incoming = contacts + [duplicate]
    cancelled = ui(platform, "cancel", seed, incoming)["book"]
    assert cancelled["kontakte"] == seed["kontakte"]
    print("LOTUS566", platform, "cancel unchanged=2", flush=True)
    reference = None
    for action in ("individual", "bulk-before", "bulk-after"):
        submitted = ui(platform, action, seed, incoming)["book"]
        assert len(ids(submitted)) == 5 and submitted["kontakte"][:2] == seed["kontakte"]
        restored = reopen(platform, submitted)
        assert restored["kontakte"][:2] == seed["kontakte"]
        for card, source in zip(restored["kontakte"][2:], incoming):
            check_fields(card, source)
        signature = digest([fields(entry) for entry in restored["kontakte"]])
        assert signature == "3e8c7a757a0bfab89550db1994bb8a2de77f7abe905160d2186429185c87b0a7"
        if reference is None:
            reference = signature
        assert signature == reference
        print("LOTUS566", platform, action, "preserved=2 created=3 unique=5 reopened=5", signature, flush=True)
    return reference, repeat["initial"]


if __name__ == "__main__":
    if not __debug__ or os.name != "nt" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        raise SystemExit("Requires a fresh hosted Windows runner")
    one, two = run(PYTHON + ["imports"])["fixtures"]
    assert one["name"] == "known-values.or6" and two["name"] == "contact-context-222.or6"
    for row in (one, two):
        assert encode(row["python"]["kontakte"]) == encode(row["csharp"]["kontakte"])
    for source in ("csharp", "python"):
        old, = one[source]["kontakte"]
        pair = two[source]["kontakte"]
        verify_inputs(pair)
        assert encode(pair[0]) == encode(old)
        assert digest([old, *pair]) == "2a4ef2ab60d4a74fd722108b9c60b67879a9bc566d44160247ea0fdf803c81df"
    print("LOTUS566 reader-pairs=2 contacts=1+2 exact=true", flush=True)
    win = exercise("windows", two["csharp"]["kontakte"], one["csharp"]["kontakte"][0])
    linux = exercise("linux", two["python"]["kontakte"], one["python"]["kontakte"][0])
    assert win == linux
    print("LOTUS566 parity=exact stores=10 frontend-reopens=10 installed=false")
