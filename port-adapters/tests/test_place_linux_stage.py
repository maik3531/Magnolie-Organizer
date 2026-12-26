"""Offline source checks with a supplied, read-only reference bundle. No GUI."""
import argparse
import hashlib
import hmac
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "places-offline"))
import linux_stage as linux
sys.path.insert(0, str(linux.LINUX / "werkzeuge"))
import web_startskripte_pruefen

args = None


def handlers(host):
    source = host.decode()
    scope = dict(os=os, hmac=hmac, hashlib=hashlib, UNTERSTUETZTE_SPRACHEN=[],
                 Gio=SimpleNamespace(MemoryInputStream=SimpleNamespace(new_from_bytes=bytes)),
                 GLib=SimpleNamespace(Bytes=SimpleNamespace(new=bytes)))
    for begin, end in [("ORGANIZER_URI =", "def organizer_navigation("),
                       ("def organizer_http_ressource(", "class OrganizerHTTPServer"),
                       ("    def _bei_organizer_anfrage(", "    def _bei_laden(")]:
        start = source.index(begin)
        exec(textwrap.dedent(source[start:source.index(end, start)]), scope)
    return SimpleNamespace(**scope)


class StageTests(unittest.TestCase):
    def setUp(self):
        if args is None:
            self.skipTest("run directly with --artifacts")
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.out = self.root / "stage"
        self.source = self.root / "artifacts"
        self.source.mkdir()
        for name in (linux.BOOT, linux.WORKER, linux.LICENSES):
            (self.source / name).write_bytes(linux.read(args.artifacts / name, 2 * linux.MIB))

    def run_tool(self, *options, succeeds=True):
        result = subprocess.run([sys.executable, "-IB", linux.__file__, "--artifacts", self.source,
                                 "--cache", args.cache, *options, self.out],
                                capture_output=True, timeout=12)
        self.assertEqual(result.returncode, 0 if succeeds else 2, result.stderr)
        return result.stdout

    def test_explicit_and_reproducible(self):
        self.run_tool(succeeds=False)
        self.assertFalse(self.out.exists())
        first = self.run_tool(PRIVATE)
        self.run_tool(PRIVATE, succeeds=False)
        self.assertEqual(self.run_tool(PRIVATE, "--verify-only"), first)
        self.out = self.root / "second"
        self.assertEqual(self.run_tool(PRIVATE), first)
        web = self.out / "web"
        self.assertEqual(set(os.listdir(web)), {"index.html", "places-NOTICE.txt", linux.BOOT, linux.LICENSES})
        tag = b'<script src="places-bootstrap.js"></script>\n'
        index = (web / "index.html").read_bytes()
        self.assertEqual(index.count(tag + b'<script src="anwendung.js"></script>'), 1)
        self.assertEqual(index.replace(tag, b""), (linux.LINUX / linux.INDEX).read_bytes())
        for name in (linux.HOST, linux.INDEX, "web/" + linux.BOOT, "web/" + linux.LICENSES):
            file = self.out / name
            data = file.read_bytes()
            file.write_bytes(data + b"x")
            self.run_tool(PRIVATE, "--verify-only", succeeds=False)
            self.assertEqual(file.read_bytes(), data + b"x")
            file.write_bytes(data)
        (web / linux.WORKER).touch()
        self.run_tool(PRIVATE, "--verify-only", succeeds=False)

    def test_entry_points(self):
        self.run_tool(PRIVATE)
        # Exercise the existing checker on synthetic script files, without
        # generating timezones or modifying any actual package manifest.
        web = self.root / "web"
        web.mkdir()
        normal = linux.LINUX / "web"
        for script in normal.glob("*.js"):
            (web / script.name).touch()
        (web / "normative-timezones.js").touch()
        index = web / "index.html"
        index.write_bytes((normal / "index.html").read_bytes())
        manifest = linux.LINUX / "debian/install"
        count = web_startskripte_pruefen.pruefen(web, manifest)
        index.write_bytes((self.out / linux.INDEX).read_bytes())
        (web / linux.BOOT).write_bytes((self.out / "web" / linux.BOOT).read_bytes())
        self.assertEqual(web_startskripte_pruefen.pruefen(web), count + 1)
        with self.assertRaisesRegex(ValueError, "missing from Debian manifest"):
            web_startskripte_pruefen.pruefen(web, manifest)

    def test_reject_inputs(self):
        for file in self.source.iterdir():
            data = file.read_bytes()
            file.write_bytes(data + b"x")
            self.run_tool(PRIVATE, succeeds=False)
            file.unlink()
            file.symlink_to(args.artifacts / file.name)
            self.run_tool(PRIVATE, succeeds=False)
            file.unlink()
            file.write_bytes(data)
        (self.source / "extra").touch()
        self.run_tool(PRIVATE, succeeds=False)
        (self.source / "extra").unlink()
        self.assertFalse(self.out.exists())
        with self.assertRaises(ValueError):
            linux.stage(self.source / "forbidden", self.source, args.cache, False)
        self.out.symlink_to(self.source)
        self.run_tool(PRIVATE, succeeds=False)
        self.run_tool(PRIVATE, "--verify-only", succeeds=False)

    def test_webkit_only(self):
        self.run_tool(PRIVATE)
        web = self.out / "web"
        host = (self.out / linux.HOST).read_bytes()
        self.assertIn(b"\n_ORTSSUCHE_PAKETIERT = False\n", host)
        private = handlers(host)
        normal = handlers((linux.LINUX / linux.HOST).read_bytes())
        base = "magnolie-organizer://app/"
        uri = base + linux.BOOT
        self.assertIsNone(normal.organizer_ressource(uri, web))
        self.assertIsNone(private.organizer_http_ressource("/token/" + linux.BOOT, "token", web))
        for suffix in (linux.LICENSES, linux.WORKER, linux.BOOT + "?x", linux.BOOT + "#x",
                       "../web/" + linux.BOOT, "%70laces-bootstrap.js"):
            self.assertIsNone(private.organizer_ressource(base + suffix, web))
        window = SimpleNamespace(_web_verzeichnis=web, _regional={"language": "de"})
        replies = []
        request = SimpleNamespace(get_uri=lambda: uri, finish=lambda *a: replies.append(a))
        private._bei_organizer_anfrage(window, request)
        data = (web / linux.BOOT).read_bytes()
        self.assertEqual(replies.pop(), (data, len(data), "application/javascript"))
        (web / linux.BOOT).write_bytes(data + b"x")
        private._bei_organizer_anfrage(window, request)
        self.assertEqual(replies.pop(), (b"", 0, "text/plain"))


PRIVATE = "--private-linux-source-check"
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", required=True, type=Path)
    parser.add_argument("--cache", type=Path, default=Path.home() / ".npm/_cacache")
    args = parser.parse_args()
    unittest.main(argv=[sys.argv[0]])
