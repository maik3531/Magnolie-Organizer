"""Offline pin and artifact checks. Never invokes Bun."""
import base64
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "places-offline"))
import bundle


class BundleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lock = json.loads(bundle.LOCK.read_bytes())
        cls.cache = Path.home() / ".npm/_cacache"

    def test_inventory(self):
        inputs, notices = bundle.sources(self.lock, self.cache)
        self.assertEqual(len(inputs), 34)
        self.assertEqual(bundle.sha(notices), self.lock["outputs"][bundle.LICENSES])
        self.assertFalse(any("node_modules" in p or "package.json" in p for p in inputs))
        launcher = (bundle.HERE.parents[1] / "magnolie-organizer/bin/magnolie-organizer").read_text()
        self.assertIn('ORGANIZER_URI = "magnolie-organizer://app/index.html"', launcher)
        self.assertIn('self._bruecken_name = "bridge_" + os.urandom(16).hex()', launcher)

    def test_source_changes(self):
        for field in ("version", "license", "foreign", "missing", "local", "notice"):
            with self.subTest(field=field):
                lock = copy.deepcopy(self.lock)
                package = lock["packages"]["hyparquet"]
                if field == "foreign":
                    package["files"]["src/read.js"] = "0" * 64
                elif field == "missing":
                    package["files"]["src/missing.js"] = "0" * 64
                elif field == "local":
                    lock["local"]["place-client.mjs"] = "0" * 64
                elif field == "notice":
                    lock["licenses"] = "0" * 64
                else:
                    package[field] = "unexpected"
                with self.assertRaises(ValueError):
                    bundle.sources(lock, self.cache)

    def test_cache(self):
        record = self.lock["packages"]["fzstd"]
        digest = base64.b64decode(record["integrity"][7:]).hex()
        with tempfile.TemporaryDirectory() as d:
            cache = Path(d)
            path = cache / "content-v2/sha512" / digest[:2] / digest[2:4] / digest[4:]
            path.parent.mkdir(parents=True)
            with self.assertRaises(FileNotFoundError):
                bundle.archive(cache, record)
            path.write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "archive digest"):
                bundle.archive(cache, record)
            path.unlink()
            path.symlink_to(bundle.LOCK)
            with self.assertRaises(OSError):
                bundle.archive(cache, record)

    def test_output_binding(self):
        files = {bundle.WORKER: b"worker", bundle.BOOT: bundle.DATA + base64.b64encode(b"worker")}
        lock = {"outputs": {name: bundle.sha(data) for name, data in files.items()}}
        bundle.verify(files, lock)
        files[bundle.WORKER] = b"other"
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            bundle.verify(files, lock)
        lock["outputs"][bundle.WORKER] = bundle.sha(b"other")
        with self.assertRaisesRegex(ValueError, "worker mismatch"):
            bundle.verify(files, lock)


if __name__ == "__main__":
    unittest.main()
