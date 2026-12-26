"""Exact-book host probes; independent source-derived vectors, no native restore."""
import hashlib
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
BETA = HERE.parent
if (BETA / "tools/project_import_helper.py").is_file():
    sys.path.insert(0, str(BETA / "tools"))
    import project_import_helper as project
    rule = json.loads((BETA / "ImportHelper/closure-policy.json").read_bytes())["projections"]["desktop_archive.py"]
    source = (BETA.parent / rule["source"]).read_text(encoding="utf-8")
    selected, imports, description = project.closure(source, rule["source"], rule["roots"], rule["adapters"])
    if description != rule["reviewed"]:
        raise AssertionError("Archive projection dependency closure changed.")
    module = types.ModuleType("desktop_archive")
    exec(project.emit_module(source, rule["source"], selected, imports, rule["adapters"]), module.__dict__)
    sys.modules["desktop_archive"] = module
sys.path.insert(0, str(BETA / "ImportHelper"))
from archive_payload import read_archive_payload
from archive_exact_book import read_exact_book

# Content from ContactSourceExactProtectionTests.ExactArchiveBoundaries, with
# ordinal order applied by hand from NativeBookJson.Write. No migration.
BOOK = b'{"drawing":{"x":0.125},"einstellungen":{"original":true},"keep":[null,false,1],"termine":[{"id":"t","wiederholung":{"art":"monthly_weekday"}}],"version":6}'


def archive(data=BOOK, canonical=None, **fields):
    root = {"magnolie": "magnolie-gesamtarchiv", "fassung": 1, "datenschema": 3,
            "erstellt": "2026-11-30T02:00:00.0000000+00:00", "plattform": "windows",
            "appversion": "2.0.30", "exactBook": True,
            "sha256": hashlib.sha256(data if canonical is None else canonical).hexdigest(), **fields}
    return json.dumps(root).encode()[:-1] + b',"daten":' + data + b'}'


class ExactBookTests(unittest.TestCase):
    def test_original_schema_and_fractional_data(self):
        checked = read_exact_book(archive())
        self.assertEqual(checked.data, BOOK)
        self.assertEqual(checked.sha256, hashlib.sha256(BOOK).hexdigest())
        self.assertEqual(checked.schema, 3)

    def test_canonical_numbers_and_utf16_order(self):
        raw = b'{"\\ue000":"\\u6771\\u4eac", "\\ud800\\udc00":1E+02,"a":[-0,1.00,1e-324,9007199254740993]}'
        canonical = b'{"a":[-0,1.00,1e-324,9007199254740993],"\\uD800\\uDC00":1E+02,"\\uE000":"\\u6771\\u4EAC"}'
        self.assertEqual(read_exact_book(archive(raw, canonical)).data, canonical)
        for old, new in ((b'1E+02', b'1e+02'), (b'1.00', b'1.0'), (b'-0', b'0')):
            with self.subTest(old=old), self.assertRaises(ValueError):
                read_exact_book(archive(raw.replace(old, new), canonical))

    def test_default_dotnet_escaping(self):
        raw = json.dumps({"k": "<>&'\"+`/\\\b\t\n\f\r\x00\x7fä😀"}, ensure_ascii=False).encode()
        canonical = br'{"k":"\u003C\u003E\u0026\u0027\u0022\u002B\u0060/\\\b\t\n\f\r\u0000\u007F\u00E4\uD83D\uDE00"}'
        self.assertEqual(read_exact_book(archive(raw, canonical)).data, canonical)

    def test_long_ascii_and_chunk_boundary(self):
        body = 'a' * 65535 + '😀<&' + 'z' * 65537
        raw = json.dumps({"a": body}, ensure_ascii=False).encode()
        canonical = b'{"a":"' + b'a' * 65535 + br'\uD83D\uDE00\u003C\u0026' + b'z' * 65537 + b'"}'
        self.assertEqual(read_exact_book(archive(raw, canonical)).data, canonical)

    def test_tampering_and_other_hash_domains(self):
        for raw in (archive().replace(b'"version":6', b'"version":7'),
                    archive(b'{"z": 1, "a": 2}'),
                    archive(b'{"k":"\\u00e4"}'),
                    archive(b'{"k":1E+02}', b'{"k":1e+02}')):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                read_exact_book(raw)
        self.assertEqual(read_exact_book(archive(b'{"z": 1, "a": 2}', b'{"a":2,"z":1}')).data, b'{"a":2,"z":1}')

    def test_marker_and_metadata(self):
        for change in ({"exactBook": False}, {"exactBook": 1}, {"exactBook": "true"},
                       {"fassung": True}, {"fassung": "1"}, {"datenschema": 1.0},
                       {"datenschema": "3"}, {"datenschema": 4}, {"plattform": "linux"},
                       {"appversion": 1}, {"erstellt": "2026-11-30"}, {"sha256": "g" * 64}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                read_exact_book(archive(**change))
        for schema in (1, 2, 3):
            self.assertEqual(read_exact_book(archive(datenschema=schema)).schema, schema)
        with self.assertRaises(ValueError):
            read_exact_book(archive().replace(b'"exactBook": true, ', b''))

    def test_duplicate_unicode_and_nonfinite(self):
        for data in (br'{"a":1,"\u0061":2}', br'{"a":"\ud800"}', b'{"a":NaN}',
                     b'{"a":1e999}', b'{"a":' + b'[' * 70 + b'0' + b']' * 70 + b'}'):
            with self.subTest(data=data), self.assertRaises(ValueError):
                read_exact_book(archive(data))
        with self.assertRaises(ValueError):
            read_exact_book(archive().replace(b'"exactBook": true', b'"exactBook":true,"exactBook":true'))

    def test_integration_tokens(self):
        for key in ("graphToken", "ACCESS_TOKEN", "refresh-token", "clientSecret"):
            data = json.dumps({"future": [{key: "synthetic"}]}, separators=(",", ":")).encode()
            with self.subTest(key=key), self.assertRaises(RuntimeError):
                read_exact_book(archive(data))

    def test_limits_and_type(self):
        with patch("archive_exact_book.MAXIMUM_BYTES", 2):
            for raw in (b"", b"123", "{}", bytearray(b"{}")):
                with self.subTest(raw=raw), self.assertRaises(ValueError):
                    read_exact_book(raw)
        raw = archive(json.dumps({"x": "ä" * 1000}, ensure_ascii=False).encode(), b'{}')
        with patch("archive_exact_book.MAXIMUM_BYTES", len(raw)):
            with self.assertRaisesRegex(ValueError, "canonical size"):
                read_exact_book(raw)

    def test_ordinary_remains_separate(self):
        with self.assertRaisesRegex(ValueError, "separate validator"):
            read_archive_payload(archive())
        ordinary = archive(BOOK, exactBook=False)
        self.assertEqual(read_archive_payload(ordinary)["daten"]["version"], 6)
        with self.assertRaises(ValueError):
            read_exact_book(ordinary)


if __name__ == "__main__":
    unittest.main(verbosity=2)
