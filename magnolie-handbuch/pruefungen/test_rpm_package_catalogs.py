"""RPM/SRPM readback tests. CPIO fixtures are not real RPM files.
The native test builds and reads genuine synthetic RPM/SRPM pairs when
rpmbuild, rpm2cpio, rpm, node and GNU msgfmt are installed.
"""
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "werkzeuge"))
import rpm_kataloge_pruefen as gate

LANGUAGES = (ROOT / "po/LINGUAS").read_text().split()
NVR = "magnolie-handbuch-9.8.7"
BIN = [gate.NAME, "9.8.7", "1", "noarch", NVR + "-1.src.rpm"]
SRC = [gate.NAME, "9.8.7", "1", "noarch", "(none)"]
REGULAR = stat.S_IFREG | 0o644


def write_po(path, language):
    path.parent.mkdir(parents=True, exist_ok=True)
    headers = ("Project-Id-Version: Synthetic 9.8.7\n",
               "PO-Revision-Date: 2026-01-01 00:00+0000\n",
               "Last-Translator: Synthetic Test <test@example.invalid>\n",
               "Language-Team: Synthetic Test\n", f"Language: {language}\n",
               "MIME-Version: 1.0\n", "Content-Type: text/plain; charset=UTF-8\n",
               "Content-Transfer-Encoding: 8bit\n")
    path.write_text('msgid ""\nmsgstr ""\n' +
                    "\n".join(json.dumps(value) for value in headers) +
                    '\n\nmsgid "Chapter"\nmsgstr ' +
                    json.dumps(f"Current {language} translation") + "\n", encoding="utf-8")


def cpio(entries):
    data = bytearray()
    for name, mode, links, content in [*entries, ("TRAILER!!!", 0, 1, b"")]:
        raw = name.encode() + b"\0"
        values = [1, mode, 0, 0, links, 0, len(content), 0, 0, 0, 0, len(raw), 0]
        data.extend(b"070701" + "".join(f"{n:08x}" for n in values).encode())
        data.extend(raw)
        data.extend(b"\0" * (-len(data) % 4))
        data.extend(content)
        data.extend(b"\0" * (-len(data) % 4))
    return bytes(data)


class ArchiveTests(unittest.TestCase):
    def test_identity_matching_and_mismatch(self):
        self.assertEqual(gate.matching_source(BIN, SRC), NVR)
        for index, value in [(0, "other"), (1, "9.8.6"), (2, "2"), (4, "other.src.rpm")]:
            altered = SRC.copy()
            altered[index] = value
            with self.subTest(index=index), self.assertRaises(ValueError):
                gate.matching_source(BIN, altered)

    def test_cpio_parse_and_skip(self):
        items = [("./one", REGULAR, 1, b"abc"), ("two", REGULAR, 1, b"defgh")]
        stream = io.BytesIO(cpio(items))
        self.assertEqual([(name, stream.read(size)) for name, _, _, size in gate.cpio_entries(stream)],
                         [("one", b"abc"), ("two", b"defgh")])

    def test_malformed_cpio(self):
        good = cpio([("one", REGULAR, 1, b"x")])
        cases = [good[:-15], b"bad", good + b"x",
                 cpio([("one", REGULAR, 1, b"x"), ("./one", REGULAR, 1, b"y")]),
                 cpio([("../one", REGULAR, 1, b"x")])]
        for payload in cases:
            with self.subTest(payload=payload[:20]), self.assertRaises(ValueError):
                list(gate.cpio_entries(io.BytesIO(payload)))

    def test_exact_inventory(self):
        select = gate.binary_selector(LANGUAGES)
        js, mo = gate.expected_catalogs(LANGUAGES)
        self.assertEqual((len(js), len(mo)), (20, 19))
        for name in js | mo:
            self.assertEqual(select(name), "file")
        for extra in (gate.WEB + "/i18n/extra.js", gate.WEB + "/i18n/extra",
                      gate.WEB + "/i18n/subdir", gate.LOCALE + "/en/LC_MESSAGES/magnolie-handbuch.mo",
                      gate.LOCALE + "/de/LC_MESSAGES/extra.mo"):
            with self.subTest(extra=extra), self.assertRaisesRegex(ValueError, "additional RPM"):
                select(extra)

    def test_links_and_nonregular_ancestors(self):
        select = gate.binary_selector(LANGUAGES)
        for name, mode, links in [(gate.WEB + "/i18n", stat.S_IFLNK, 1),
                                  (gate.WEB + "/i18n/de.js", stat.S_IFLNK, 1),
                                  (gate.WEB + "/i18n/de.js", REGULAR, 2),
                                  (gate.LOCALE + "/de", REGULAR, 1)]:
            payload = cpio([(name, mode, links, b"foo")])
            with tempfile.TemporaryDirectory() as temp, self.subTest(name=name, mode=mode):
                def unpack(args, stdout, check):
                    stdout.write(payload)
                with patch.object(gate.subprocess, "run", side_effect=unpack):
                    with self.assertRaisesRegex(ValueError, "non-"):
                        gate.extract_rpm("fixture.rpm", Path(temp), select)

    def test_source_archive_missing_duplicate_and_link(self):
        for kind in ("missing", "duplicate", "link"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as temp:
                temp = Path(temp)
                archive = temp / "input.tar.xz"
                with tarfile.open(archive, "w:xz") as tar:
                    if kind != "missing":
                        info = tarfile.TarInfo(NVR + "/po/LINGUAS")
                        if kind == "link":
                            info.type = tarfile.SYMTYPE
                            info.linkname = "/etc/passwd"
                        tar.addfile(info)
                        if kind == "duplicate":
                            tar.addfile(info)
                with self.assertRaises(ValueError):
                    gate.source_inputs(archive, NVR, temp / "source")


    def test_build_wrapper_checks_fresh_pair_for_all_profiles(self):
        for profile in ("fedora", "opensuse", "mageia", "openmandriva", "pclinuxos", "rosa"):
            with self.subTest(profile=profile), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                source = root / "source"
                (source / "werkzeuge").mkdir(parents=True)
                (source / "rpm").mkdir()
                for name in ("rpm_bauen.sh", "source_selection.py", "paket_kataloge.js"):
                    shutil.copyfile(ROOT / "werkzeuge" / name, source / "werkzeuge" / name)
                shutil.copyfile(ROOT / "rpm/magnolie-handbuch.spec", source / "rpm/magnolie-handbuch.spec")
                # Simulate the external build, not the catalog checker itself:
                # the wrapper must pass the fresh pair, and never move a
                # rejected artifact into its established output directory.
                (source / "werkzeuge/rpm_kataloge_pruefen.py").write_text(
                    "import os, pathlib, sys\n"
                    "rpm, srpm = map(pathlib.Path, sys.argv[1:])\n"
                    "assert rpm.read_text() == 'fresh binary'\n"
                    "assert srpm.read_text() == 'fresh source'\n"
                    "assert rpm.parent.parent.parent == srpm.parent.parent\n"
                    "sys.exit(int(os.environ['FIXTURE_GATE_RC']))\n")
                bin_dir = root / "bin"
                bin_dir.mkdir()
                build = bin_dir / "rpmbuild"
                build.write_text("#!" + sys.executable + "\n"
                    "import pathlib, sys\n"
                    "defs = dict(x.split(' ', 1) for x in sys.argv[1:] if x.startswith('_'))\n"
                    "rpm = pathlib.Path(defs['_rpmdir']) / 'noarch' / 'fixture.noarch.rpm'\n"
                    "srpm = pathlib.Path(defs['_srcrpmdir']) / 'fixture.src.rpm'\n"
                    "rpm.parent.mkdir(parents=True, exist_ok=True)\n"
                    "rpm.write_text('fresh binary')\n"
                    "srpm.write_text('fresh source')\n")
                build.chmod(0o755)
                for utility in ("rpm", "rpm2cpio"):
                    tool = bin_dir / utility
                    tool.write_text("#!/bin/sh\nexit 1\n")
                    tool.chmod(0o755)
                topbase = root / "build output"
                top = topbase / profile
                old = top / "RPMS/noarch/fixture.noarch.rpm"
                old.parent.mkdir(parents=True)
                old.write_text("old binary")
                for code in (1, 0):
                    result = subprocess.run(
                        ["sh", str(source / "werkzeuge/rpm_bauen.sh"), "--distro", profile, str(topbase)],
                        env=dict(os.environ, PATH=str(bin_dir) + os.pathsep + os.environ["PATH"],
                                 FIXTURE_GATE_RC=str(code)), capture_output=True, text=True)
                    self.assertEqual(result.returncode, code, result.stdout + result.stderr)
                    self.assertEqual(old.read_text(), "old binary" if code else "fresh binary")
                    self.assertEqual((top / "SRPMS/fixture.src.rpm").exists(), not code)
                    self.assertFalse(list(top.glob(".rpm-check.*")))


@unittest.skipUnless(shutil.which("node") and shutil.which("msgfmt"),
                     "requires real node and GNU msgfmt")
class CatalogReadbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = tempfile.TemporaryDirectory()
        cls.addClassCleanup(fixture.cleanup)
        cls.root = Path(fixture.name)
        cls.source = cls.root / NVR
        cls.prefix = cls.root / "payload"
        for name in ("po", "werkzeuge", "web"):
            (cls.source / name).mkdir(parents=True, exist_ok=True)
        for name in gate.BOOT:
            shutil.copyfile(ROOT / "web" / name, cls.source / "web" / name)
            target = cls.prefix / gate.WEB / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(cls.source / "web" / name, target)
        shutil.copyfile(ROOT / "po/LINGUAS", cls.source / "po/LINGUAS")
        shutil.copyfile(ROOT / "werkzeuge/po_zu_js.py", cls.source / "werkzeuge/po_zu_js.py")
        for language in ["en", *LANGUAGES]:
            po = cls.source / "po" / ("english/protected.po" if language == "en" else language + ".po")
            write_po(po, language)
            js = cls.prefix / gate.WEB / "i18n" / (language + ".js")
            subprocess.run([sys.executable, "-B", str(cls.source / "werkzeuge/po_zu_js.py"),
                            language, str(po), str(js)], check=True)
            if language != "en":
                mo = cls.prefix / gate.LOCALE / language / "LC_MESSAGES/magnolie-handbuch.mo"
                mo.parent.mkdir(parents=True, exist_ok=True)
                subprocess.run(["msgfmt", "--check", "--check-format", "-o", str(mo), str(po)], check=True)
        cls.entries = [(str(p.relative_to(cls.prefix)), REGULAR, 1, p.read_bytes())
                       for p in sorted(cls.prefix.rglob("*")) if p.is_file()]
        cls.archive = cls.root / (NVR + ".tar.xz")
        with tarfile.open(cls.archive, "w:xz") as tar:
            tar.add(cls.source, arcname=NVR)
        cls.source_payload = cpio([(cls.archive.name, REGULAR, 1, cls.archive.read_bytes())])

    def verify_fixture(self, entries):
        # Only the RPM utility boundary is doubled; the CPIO/TAR reader,
        # shared Node checker and PO compilers execute normally.
        original = subprocess.run
        binary_payload = cpio(entries)

        def run(args, **kwargs):
            if args[0] == "rpm2cpio":
                kwargs["stdout"].write(self.source_payload if args[1].endswith("source.rpm") else binary_payload)
                return subprocess.CompletedProcess(args, 0)
            return original(args, **kwargs)

        with patch.object(gate, "rpm_info", side_effect=[BIN, SRC]), patch.object(gate.subprocess, "run", side_effect=run):
            gate.verify("binary.rpm", "source.rpm")

    def test_complete(self):
        self.verify_fixture(self.entries)

    def test_missing_and_stale_catalogs(self):
        for target in (gate.WEB + "/i18n/en.js", gate.LOCALE + "/de/LC_MESSAGES/magnolie-handbuch.mo"):
            with self.subTest(target=target, kind="missing"), self.assertRaises(subprocess.CalledProcessError):
                self.verify_fixture([item for item in self.entries if item[0] != target])
            with self.subTest(target=target, kind="stale"), self.assertRaises(subprocess.CalledProcessError):
                self.verify_fixture([(n, m, l, b"stale" if n == target else b) for n, m, l, b in self.entries])

    def test_extra_catalogs(self):
        for target in (gate.WEB + "/i18n/extra.js", gate.LOCALE + "/en/LC_MESSAGES/magnolie-handbuch.mo"):
            with self.subTest(target=target), self.assertRaisesRegex(ValueError, "additional RPM"):
                self.verify_fixture([*self.entries, (target, REGULAR, 1, b"extra")])

    @unittest.skipUnless(all(shutil.which(x) for x in ("rpm", "rpm2cpio", "rpmbuild")),
                         "requires native RPM tools")
    def test_real_synthetic_rpm_pairs(self):
        # No product installation/signing: build actual small RPM/SRPM pairs.
        for variant in ("complete", "missing-js", "stale-js", "extra-js",
                        "missing-mo", "stale-mo", "extra-mo"):
            with self.subTest(variant=variant), tempfile.TemporaryDirectory() as temp:
                top = Path(temp)
                for name in ("BUILD", "BUILDROOT", "RPMS", "SOURCES", "SPECS", "SRPMS"):
                    (top / name).mkdir()
                shutil.copyfile(self.archive, top / "SOURCES" / self.archive.name)
                payload = top / "payload"
                shutil.copytree(self.prefix, payload)
                target = payload / (gate.LOCALE + "/de/LC_MESSAGES/magnolie-handbuch.mo"
                                    if variant.endswith("-mo") else gate.WEB + "/i18n/en.js")
                if variant.startswith("missing-"):
                    target.unlink()
                elif variant.startswith("stale-"):
                    target.write_bytes(b"stale")
                elif variant.startswith("extra-"):
                    target.with_name("extra" + target.suffix).write_bytes(b"extra")
                spec = top / "SPECS/fixture.spec"
                spec.write_text(f"""Name: {gate.NAME}
Version: 9.8.7
Release: 1
Summary: Synthetic catalog fixture
License: GPL-3.0-or-later
BuildArch: noarch
Source0: {self.archive.name}
%description
Synthetic catalog fixture
%prep
%setup -q
%install
mkdir -p %{{buildroot}}
cp -a {payload}/usr %{{buildroot}}/
%files
/usr/share/magnolie-handbuch/
/usr/share/locale/
""")
                subprocess.run(["rpmbuild", "-ba", "--nodeps", "--define", f"_topdir {top}",
                                str(spec)], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                binary, = (top / "RPMS").rglob("*.rpm")
                source, = (top / "SRPMS").glob("*.src.rpm")
                if variant == "complete":
                    gate.verify(binary, source)
                else:
                    with self.assertRaises((ValueError, subprocess.CalledProcessError)):
                        gate.verify(binary, source)


if __name__ == "__main__":
    unittest.main()
