"""Read-only Windows ExactBook validation, separate from ordinary archive migration."""
from dataclasses import dataclass
from datetime import datetime
import hashlib
import hmac
import json
import math
import re

from archive_payload import MAXIMUM_BYTES, _Number, _unique, _nonfinite, _validate_tree
from desktop_archive import _gesamtarchiv_tokens_pruefen


@dataclass(frozen=True)
class ExactBook:
    data: bytes
    sha256: str
    schema: int


def _quoted(value):
    # NativeBookJson uses JsonSerializer's default .NET 8 BasicLatin encoder.
    # UTF-16 code units, uppercase hex, short escapes only for these controls.
    short = {8: r"\b", 9: r"\t", 10: r"\n", 12: r"\f", 13: r"\r", 92: r"\\"}
    escaped = re.compile(r"[^ -~]|[<>&'\"+`\\]")
    yield '"'
    for offset in range(0, len(value), 65536):
        chunk = value[offset:offset + 65536]
        start = 0
        for match in escaped.finditer(chunk):
            yield chunk[start:match.start()]
            char = match.group()
            unit = ord(char)
            if unit in short:
                yield short[unit]
            else:
                units = char.encode("utf-16-be")
                for i in range(0, len(units), 2):
                    yield f"\\u{int.from_bytes(units[i:i + 2], 'big'):04X}"
            start = match.end()
        yield chunk[start:]
    yield '"'


def _parts(value):
    if isinstance(value, dict):
        yield "{"
        for index, key in enumerate(sorted(value, key=lambda k: k.encode("utf-16-be"))):
            if index:
                yield ","
            yield from _quoted(key)
            yield ":"
            yield from _parts(value[key])
        yield "}"
    elif isinstance(value, list):
        yield "["
        for index, item in enumerate(value):
            if index:
                yield ","
            yield from _parts(item)
        yield "]"
    elif isinstance(value, _Number):
        # NativeBookJson checks finite Double but writes the original number token.
        if not math.isfinite(float(value)):
            raise ValueError("Non-finite exact book number.")
        yield str(value)
    elif isinstance(value, str):
        yield from _quoted(value)
    else:
        yield json.dumps(value, allow_nan=False)


def read_exact_book(raw):
    """Return canonical original data bytes, never a migrated or authorized restore."""
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAXIMUM_BYTES:
        raise ValueError("Invalid exact book size.")
    try:
        root = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                          parse_int=_Number, parse_float=_Number, parse_constant=_nonfinite)
    except RecursionError as error:
        raise ValueError("Exact book nesting limit exceeded.") from error
    _validate_tree(root)
    if (not isinstance(root, dict) or root.get("exactBook") is not True
            or root.get("magnolie") != "magnolie-gesamtarchiv"
            or type(root.get("fassung")) is not _Number or root["fassung"] != "1"
            or type(root.get("datenschema")) is not _Number or root["datenschema"] not in ("1", "2", "3")
            or root.get("plattform") != "windows" or type(root.get("appversion")) is not str
            or not isinstance(root.get("daten"), dict)):
        raise ValueError("Unsupported exact book format.")
    created = root.get("erstellt")
    if type(created) is not str:
        raise ValueError("Invalid exact book creation date.")
    created = re.sub(r"(\.\d{6})\d+(?=[+-]\d{2}:\d{2}$)", r"\1", created.replace("Z", "+00:00"))
    if datetime.fromisoformat(created).tzinfo is None:
        raise ValueError("Exact book creation date has no timezone.")
    expected = root.get("sha256")
    if type(expected) is not str or not re.fullmatch(r"[0-9a-fA-F]{64}", expected):
        raise ValueError("Invalid exact book SHA-256.")
    output = bytearray()
    for part in _parts(root["daten"]):
        output.extend(part.encode("ascii"))
        if len(output) > MAXIMUM_BYTES:
            raise ValueError("Exact book canonical size exceeded.")
    actual = hashlib.sha256(output).hexdigest()
    if not hmac.compare_digest(actual, expected.lower()):
        raise ValueError("Exact book SHA-256 mismatch.")
    _gesamtarchiv_tokens_pruefen(root["daten"])
    return ExactBook(bytes(output), actual, int(root["datenschema"]))
