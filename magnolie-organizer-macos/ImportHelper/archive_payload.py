"""Read-only verification of the ordinary desktop .magnolie payload.

The input is UTF-8 bytes from the native file/AEAD boundary. This module does
not authenticate an encrypted envelope, open a file or grant restore authority.
"""
import hashlib
import hmac
import json
import math
import re
from datetime import datetime

from desktop_archive import _gesamtarchiv_kanonisch, _gesamtarchiv_tokens_pruefen

MAXIMUM_BYTES = 384 * 1024 * 1024
MAXIMUM_DEPTH = 64


class _Number(str):
    """Original JSON number lexeme, only used for Windows canonical hashing."""


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate archive property.")
        result[key] = value
    return result


def _nonfinite(_value):
    raise ValueError("Non-finite archive number.")


def _validate_tree(value, depth=0):
    if depth >= MAXIMUM_DEPTH:
        raise ValueError("Archive nesting limit exceeded.")
    if isinstance(value, dict):
        for key, item in value.items():
            key.encode("utf-8")
            _validate_tree(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _validate_tree(item, depth + 1)
    elif isinstance(value, str):
        value.encode("utf-8")
    elif isinstance(value, float) and not math.isfinite(value):
        raise ValueError("Non-finite archive number.")


def _windows_parts(value):
    # MagnolienbaumCrypto.WriteCanonical: ordinal UTF-16 key ordering,
    # custom ASCII string escaping, original number tokens lowercased.
    if isinstance(value, dict):
        yield "{"
        for index, key in enumerate(sorted(value, key=lambda name: name.encode("utf-16-be"))):
            if index:
                yield ","
            yield json.dumps(key, ensure_ascii=True)
            yield ":"
            yield from _windows_parts(value[key])
        yield "}"
    elif isinstance(value, list):
        yield "["
        for index, item in enumerate(value):
            if index:
                yield ","
            yield from _windows_parts(item)
        yield "]"
    elif isinstance(value, _Number):
        yield value.lower()
    else:
        yield json.dumps(value, ensure_ascii=True, allow_nan=False)


def _windows_hash(text):
    root = json.loads(text, object_pairs_hook=_unique, parse_constant=_nonfinite,
                      parse_int=_Number, parse_float=_Number)
    digest = hashlib.sha256()
    for part in _windows_parts(root["daten"]):
        digest.update(part.encode("ascii"))
    return digest.hexdigest()


def read_archive_payload(raw):
    """Return verified, unchanged container data; never normalize before hashing."""
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAXIMUM_BYTES:
        raise ValueError("Invalid complete archive size.")
    text = raw.decode("utf-8")
    try:
        root = json.loads(text, object_pairs_hook=_unique, parse_constant=_nonfinite)
    except RecursionError as error:
        raise ValueError("Archive nesting limit exceeded.") from error
    _validate_tree(root)
    if (not isinstance(root, dict) or root.get("magnolie") != "magnolie-gesamtarchiv"
            or type(root.get("fassung")) is not int or root["fassung"] != 1
            or type(root.get("datenschema")) is not int or root["datenschema"] not in (1, 2, 3)
            or root.get("plattform") not in ("linux", "windows")
            or not isinstance(root.get("appversion"), str)
            or not isinstance(root.get("daten"), dict)):
        raise ValueError("Unsupported complete archive format.")
    if "exactBook" in root and type(root["exactBook"]) is not bool:
        raise ValueError("Invalid exact-book marker.")
    if root.get("exactBook"):
        raise ValueError("Exact-book archives require a separate validator.")
    created = root.get("erstellt")
    if not isinstance(created, str):
        raise ValueError("Invalid archive creation date.")
    # Windows round-trip timestamps can contain seven fractional digits.
    created = re.sub(r"(\.\d{6})\d+(?=[+-]\d{2}:\d{2}$)", r"\1", created.replace("Z", "+00:00"))
    if datetime.fromisoformat(created).tzinfo is None:
        raise ValueError("Archive creation date has no timezone.")
    expected = root.get("sha256")
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected):
        raise ValueError("Invalid archive SHA-256.")
    expected = expected.lower()
    # The platform label is not a hash-algorithm marker: Linux also creates
    # containers labelled Windows. Both existing ordinary canonical forms
    # are allowed, but never a hash of arbitrary raw/pretty-printed bytes.
    actual = hashlib.sha256(_gesamtarchiv_kanonisch(root["daten"])).hexdigest()
    if not hmac.compare_digest(actual, expected) and not hmac.compare_digest(_windows_hash(text), expected):
        raise ValueError("Complete archive SHA-256 mismatch.")
    _gesamtarchiv_tokens_pruefen(root["daten"])
    return root
