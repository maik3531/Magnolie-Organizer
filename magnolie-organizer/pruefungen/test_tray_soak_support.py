"""Evidence helper regressions, including real generated JS; no GTK acceptance."""

import hashlib
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import tray_soak_support as support


class NodeBook:
    """Keep only a synthetic book in a child Node VM, behind the real JS callback."""
    SCRIPT = r"""
const vm = require('node:vm');
const readline = require('node:readline');
const context = vm.createContext({});
readline.createInterface({input: process.stdin}).on('line', line => {
  try {
    const script = JSON.parse(line);
    const value = vm.runInContext(script, context, {timeout: 2000});
    process.stdout.write(JSON.stringify({value: JSON.parse(value)}) + '\n');
  } catch (error) {
    process.stdout.write(JSON.stringify({error: String(error)}) + '\n');
  }
});
"""

    def __init__(self, book):
        self.process = subprocess.Popen([shutil.which("node"), "-e", self.SCRIPT],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, text=True)
        self.max_reply_bytes = 0
        self.scripts = []
        self("globalThis.book = " + json.dumps(book, ensure_ascii=True) +
             "; globalThis.OrganizerTest = {daten: () => book}; JSON.stringify(true)")

    def __call__(self, script):
        self.scripts.append(script)
        self.process.stdin.write(json.dumps(script) + "\n")
        self.process.stdin.flush()
        if not select.select([self.process.stdout], [], [], 5)[0]:
            raise RuntimeError("Synthetic Node callback timed out")
        line = self.process.stdout.readline()
        self.max_reply_bytes = max(self.max_reply_bytes, len(line.encode("utf-8")))
        reply = json.loads(line)
        if "error" in reply:
            raise RuntimeError(reply["error"])
        return reply["value"]

    def close(self):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=5)
        self.process.stdout.close()
        self.process.stderr.close()


class FileEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.path = self.root / "book.json"

    def tearDown(self):
        self.temporary.cleanup()

    def test_stream_hash_matches_bytes_without_whole_file_read(self):
        data = b"owned-fixture" * 30000
        self.path.write_bytes(data)
        real_read = os.read
        reads = []
        def bounded(descriptor, size):
            reads.append(size)
            return real_read(descriptor, size)
        with patch.object(support.os, "read", side_effect=bounded):
            result = support.file_fingerprint(self.path)
        self.assertEqual(result, {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
        self.assertGreater(len(reads), 2)
        self.assertLessEqual(max(reads), 128 * 1024)

    def test_link_and_directory_are_not_fingerprint_inputs(self):
        self.path.write_bytes(b"fixture")
        link = self.root / "linked.json"
        link.symlink_to(self.path)
        with self.assertRaises(OSError):
            support.file_fingerprint(link)
        with self.assertRaises(ValueError):
            support.file_fingerprint(self.root)

    def test_in_place_mutation_and_replacement_are_rejected(self):
        for replacement in (False, True):
            with self.subTest(replacement=replacement):
                self.path.write_bytes(b"a" * 300000)
                real_read, changed = os.read, []
                def mutate(descriptor, size):
                    block = real_read(descriptor, size)
                    if not changed:
                        changed.append(True)
                        if replacement:
                            other = self.root / "new.json"
                            other.write_bytes(b"a" * 300000)
                            other.replace(self.path)
                        else:
                            self.path.write_bytes(b"b" * 300000)
                    return block
                with patch.object(support.os, "read", side_effect=mutate):
                    with self.assertRaisesRegex(RuntimeError, "changed while reading"):
                        support.file_fingerprint(self.path)

    def sources(self):
        for name in ("bin", "web", "pruefungen"):
            (self.root / name).mkdir()
        for name, data in (("bin/product.py", b"product"), ("web/app.js", b"web"),
                           ("pruefungen/mcp_native_probe.py", b"probe"),
                           ("pruefungen/tray_soak_support.py", b"helper")):
            (self.root / name).write_bytes(data)
        return self.root / "pruefungen/mcp_native_probe.py"

    def test_source_manifest_binds_paths_bytes_and_helpers_but_not_bytecode(self):
        probe = self.sources()
        first = support.source_fingerprint(self.root, probe)
        self.assertEqual([item["path"] for item in first["files"]],
                         ["bin/product.py", "pruefungen/mcp_native_probe.py",
                          "pruefungen/tray_soak_support.py", "web/app.js"])
        cache = self.root / "bin/__pycache__"
        cache.mkdir(); (cache / "product.pyc").write_bytes(b"cache")
        (self.root / "web/ignored.pyc").write_bytes(b"cache")
        self.assertEqual(first, support.source_fingerprint(self.root, probe))
        (self.root / "bin/product.py").write_bytes(b"changed")
        self.assertNotEqual(first["sha256"], support.source_fingerprint(self.root, probe)["sha256"])

    def test_source_addition_during_scan_is_not_accepted_as_one_snapshot(self):
        probe = self.sources()
        original = support.file_fingerprint
        changed = []
        def add_file(path):
            result = original(path)
            if not changed:
                changed.append(True)
                (self.root / "web/added.js").write_bytes(b"new")
            return result
        with patch.object(support, "file_fingerprint", side_effect=add_file):
            with self.assertRaisesRegex(RuntimeError, "source changed"):
                support.source_fingerprint(self.root, probe)


@unittest.skipUnless(shutil.which("node"), "Node is required to exercise generated renderer JavaScript")
class RendererEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.book = {"termine": [], "aufgaben": [], "kontakte": [], "jahrestage": [],
                     "notizen": [{"id": str(i), "text": "Ä🌸中文\\\"\n\u0000" + str(i)} for i in range(1100)],
                     "einstellungen": {"locale": "de", "flags": [False, True, None]}, "version": 6}
        self.node = NodeBook(self.book)

    def tearDown(self):
        self.node.close()

    def test_real_js_hashes_all_rows_in_bounded_chunks_independent_of_chunk_size(self):
        result = support.renderer_fingerprint(self.node, chunk_rows=17)
        other = support.renderer_fingerprint(self.node, chunk_rows=256)
        self.assertEqual(result["sha256"], other["sha256"])
        self.assertEqual(result["counts"], {name: len(value) for name, value in self.book.items() if isinstance(value, list)})
        self.assertLess(self.node.max_reply_bytes, 100000)
        self.assertFalse(any("JSON.stringify(OrganizerTest.daten())" in script for script in self.node.scripts))

    def test_last_row_order_and_metadata_changes_are_observable(self):
        original = support.renderer_fingerprint(self.node)["sha256"]
        for script in ("book.notizen[1099].text += 'changed'", "book.notizen.reverse()",
                       "book.einstellungen.locale = 'en'", "book.added = {value: true}"):
            with self.subTest(script=script):
                self.node(script + "; JSON.stringify(true)")
                current = support.renderer_fingerprint(self.node)["sha256"]
                self.assertNotEqual(current, original)
                original = current

    def test_missing_book_and_non_json_values_are_rejected(self):
        self.node("book = null; JSON.stringify(true)")
        with self.assertRaisesRegex(RuntimeError, "unavailable"):
            support.renderer_fingerprint(self.node)
        self.node("book = {bad: undefined}; JSON.stringify(true)")
        with self.assertRaisesRegex(RuntimeError, "JSON limit"):
            support.renderer_fingerprint(self.node)

    def test_empty_book_and_empty_arrays_have_distinct_complete_hashes(self):
        self.node("book = {}; JSON.stringify(true)")
        empty = support.renderer_fingerprint(self.node)
        self.node("book = {notizen: []}; JSON.stringify(true)")
        array = support.renderer_fingerprint(self.node)
        self.assertNotEqual(empty["sha256"], array["sha256"])
        self.assertEqual(array["counts"], {"notizen": 0})

    def test_growing_array_during_scan_is_rejected(self):
        changed = []
        def callback(script):
            result = self.node(script)
            if ".slice(" in script and not changed:
                changed.append(True)
                self.node("book.notizen.push({id:'added'}); JSON.stringify(true)")
            return result
        with self.assertRaisesRegex(RuntimeError, "shape changed"):
            support.renderer_fingerprint(callback, chunk_rows=17)

    def test_descriptor_change_after_last_chunk_is_rejected(self):
        descriptor_calls = []
        def callback(script):
            if "const keys = Object.keys(book).sort()" in script:
                descriptor_calls.append(True)
                if len(descriptor_calls) == 2:
                    self.node("book.added = 1; JSON.stringify(true)")
            return self.node(script)
        with self.assertRaisesRegex(RuntimeError, "shape changed"):
            support.renderer_fingerprint(callback)

    def test_oversized_metadata_and_utf8_chunk_are_rejected(self):
        for value, message in (("'a'.repeat(1048576)", "JSON limit"),
                               ("'中'.repeat(400000)", "UTF-8 limit")):
            with self.subTest(value=value):
                self.node("book = {metadata:" + value + "}; JSON.stringify(true)")
                with self.assertRaisesRegex((RuntimeError, ValueError), message):
                    support.renderer_fingerprint(self.node)

    def test_cancellation_and_invalid_chunk_size_stop_before_scan(self):
        def interrupted():
            raise InterruptedError("synthetic interruption")
        with self.assertRaises(InterruptedError):
            support.renderer_fingerprint(self.node, check=interrupted)
        for value in (0, -1, 1025, True, 3.5):
            with self.subTest(value=value), self.assertRaises(ValueError):
                support.renderer_fingerprint(self.node, chunk_rows=value)


if __name__ == "__main__":
    unittest.main(verbosity=2)
