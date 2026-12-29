"""Exercise the release archive checks on synthetic tar members only."""

import hashlib
import io
import os
from pathlib import Path
import random
import re
import subprocess
import tarfile
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "werkzeuge" / "release_bauen.sh"
MARKER = "archive-check-returned"
SYNTHETIC_HASH = "a" * 64
LONG_NAME = "data/" + "x" * 120 + ".bin"
GREP_ERROR = r"""
grep() {
    case "$1" in
        -*E*) printf '%s\n' 'simulated grep read error' >&2; return 2 ;;
        *) command grep "$@" ;;
    esac
}
"""


def archive_functions():
    source = SCRIPT.read_text(encoding="utf-8")
    start = source.index("\npruefe_archivausschluss() {\n") + 1
    check = source.index("\npruefe_quellarchiv() {\n", start)
    end = source.index("\n}\n", check) + 2
    definitions = source[start:end]
    gap = r"(?:[ \t]*(?:#[^\n]*)?\n)*"
    function = r"\(\) \{\n(?:(?!^\}).)*^\}"
    pattern = (r"pruefe_archivausschluss" + function + r"\n" + gap +
               r"pruefe_quellarchiv" + function)
    if not re.fullmatch(pattern, definitions.rstrip(), re.DOTALL | re.MULTILINE):
        raise ValueError("Unexpected archive function block")
    return definitions


class ReleaseArchiveListTests(unittest.TestCase):
    def check_archive(self, *members, grep_error=False):
        return self.run_archive([(name, b"") for name in members], grep_error=grep_error)

    def check_xz(self, *tail):
        # Keep even the compressed input larger than several read buffers.
        payload = random.Random(899).randbytes(256 * 1024 + 17)
        return self.run_archive([
            ("required.txt", b"fixture\n"),
            ("data/", None),
            ("data/large.bin", payload),
            ("data/empty.txt", b""),
            *tail,
        ], xz=True)

    def run_archive(self, members, *, xz=False, grep_error=False):
        with tempfile.TemporaryDirectory() as stage:
            archive = Path(stage) / ("fixture.tar.xz" if xz else "fixture.tar")
            mode = "w:xz" if xz else "w"
            options = {"preset": 0} if xz else {}
            with tarfile.open(archive, mode, format=tarfile.PAX_FORMAT, **options) as output:
                for name, data in members:
                    if isinstance(name, tarfile.TarInfo):
                        output.addfile(name)
                        continue
                    member = tarfile.TarInfo("sample/" + name)
                    if data is None:
                        member.type = tarfile.DIRTYPE
                        output.addfile(member)
                    else:
                        member.size = len(data)
                        output.addfile(member, io.BytesIO(data))

            # Keep the call outside conditionals so that sh -e stays active.
            script = "\n".join((
                archive_functions(),
                GREP_ERROR if grep_error else "",
                'pruefe_quellarchiv "$1" sample required.txt',
                f"echo {MARKER}",
            ))
            return subprocess.run(
                ["/bin/sh", "-eu", "-c", script, "archive-test", str(archive)],
                cwd=stage, capture_output=True, text=True, timeout=15,
                env={"PATH": os.defpath, "STAGE": stage, "LC_ALL": "C",
                     "MAGNOLIE_CONTRIBUTOR_HASH": SYNTHETIC_HASH if xz else "0" * 64},
            )

    def assert_rejected(self, result, category=None):
        self.assertGreater(result.returncode, 0, result)
        self.assertNotIn(MARKER, result.stdout, result)
        if category:
            self.assertIn("fixture.tar: Unzulässiger Archiveintrag (" + category + ")", result.stderr)
            self.assertNotIn("sample/", result.stdout + result.stderr)

    def test_required_member_type_and_uniqueness(self):
        def special(kind, target="", name="required.txt"):
            member = tarfile.TarInfo("sample/" + name)
            member.type = kind
            member.linkname = target
            return member, None

        normal = ("required.txt", b"content\n")
        link = special(tarfile.SYMTYPE, "missing.txt")
        hard = special(tarfile.LNKTYPE, "sample/missing.txt")
        fifo = special(tarfile.FIFOTYPE)
        optional = special(tarfile.SYMTYPE, "missing.txt", "other.txt")
        cases = (
            ("normal", [normal], True),
            ("missing", [], False),
            ("symlink", [link], False),
            ("hardlink", [hard], False),
            ("fifo", [fifo], False),
            ("directory", [("required.txt", None)], False),
            ("regular-first", [normal, link], False),
            ("symlink-first", [link, normal], False),
            ("duplicate-regular", [normal, normal], False),
            ("unrelated-link", [normal, optional], True),
        )
        for xz in (False, True):
            for label, members, accepted in cases:
                with self.subTest(xz=xz, case=label):
                    result = self.run_archive(members, xz=xz)
                    if accepted:
                        self.assertEqual(result.returncode, 0, result)
                        self.assertIn(MARKER, result.stdout.splitlines(), result)
                    else:
                        self.assert_rejected(result)

    def test_normal_archive(self):
        result = self.check_archive("required.txt", "docs/guide.txt")
        self.assertEqual(result.returncode, 0, result)
        self.assertIn(MARKER, result.stdout.splitlines(), result)

    def test_normal_xz_archive(self):
        result = self.check_xz((LONG_NAME, b"ordinary content"), ("last.txt", b"end"))
        self.assertEqual(result.returncode, 0, result)
        self.assertIn(MARKER, result.stdout.splitlines(), result)

    def assert_hash_rejected(self, result, name):
        self.assert_rejected(result)
        self.assertIn("Quellarchiv enthaelt den Contributor-Hash: sample/" + name,
                      result.stderr.splitlines())

    def test_hash_in_late_xz_member(self):
        data = b"x" * (128 * 1024 - 17) + SYNTHETIC_HASH.encode("ascii") + b"end"
        self.assert_hash_rejected(self.check_xz((LONG_NAME, data)), LONG_NAME)

    def test_hash_in_either_duplicate_xz_member(self):
        clean = (LONG_NAME, b"ordinary content")
        marked = (LONG_NAME, b"prefix:" + SYNTHETIC_HASH.encode("ascii"))
        for position, pair in (("first", (marked, clean)), ("last", (clean, marked))):
            with self.subTest(position=position):
                self.assert_hash_rejected(self.check_xz(*pair), LONG_NAME)

    def test_missing_required_file(self):
        result = self.check_archive("docs/required.txt")
        self.assert_rejected(result)
        self.assertIn("sample/required.txt", result.stderr)

    def test_checksum_file(self):
        self.assert_rejected(self.check_archive(
            "required.txt", "Magnolie-Organizer-PRUEFSUMMEN.sha256"), "Prüfsummen")

    def test_build_output(self):
        self.assert_rejected(self.check_archive("required.txt", "build/output"),
                             "Arbeitsverzeichnisse und Bauartefakte")

    def test_review_notes(self):
        self.assert_rejected(self.check_archive("required.txt", "docs/Review.md"),
                             "Interne Markdown-Dokumente")

    def test_build_config(self):
        self.assert_rejected(self.check_archive("required.txt", "build-config.json"), "Baukonfiguration")

    def test_grep_read_error_on_clean_archive(self):
        result = self.check_archive("required.txt", grep_error=True)
        self.assert_rejected(result)
        self.assertIn("fixture.tar: Lese- oder grep-Fehler", result.stderr)
        self.assertNotIn("Unzulässiger Archiveintrag", result.stderr)


class ArchiveRecheckTests(unittest.TestCase):
    version = "2.0.35"
    layouts = {
        "handbook-deb": ("magnolie-handbuch", "magnolie-handbuch",
                         "bin/magnolie-handbuch web/handbuch.js debian/control"),
        "handbook-deb-versioned": ("magnolie-handbuch", f"magnolie-handbuch-{version}",
                                   "bin/magnolie-handbuch web/handbuch.js debian/control"),
        "handbook-rpm": ("magnolie-handbuch", f"magnolie-handbuch-{version}",
                         "bin/magnolie-handbuch web/handbuch.js rpm/magnolie-handbuch.spec"),
        "kde-deb": ("magnolie-organizer-kde", "akonadi-helper",
                    "CMakeLists.txt main.cpp serialization-test.cpp build.py profiles.py "
                    "launcher.py tests/test_launcher.py debian/rules debian/control "
                    "debian/source/format magnolie-organizer-kde.spec"),
        "kde-rpm": ("magnolie-organizer-kde", f"magnolie-organizer-kde-{version}",
                    "CMakeLists.txt main.cpp debian/copyright magnolie-organizer-kde.spec"),
    }

    @classmethod
    def setUpClass(cls):
        source = SCRIPT.read_text(encoding="utf-8")
        prefix, boundary, _ = source.partition('\npython3 "$LIVE_ROOT/tools/sync_mobile_downloads.py" --check\n')
        entry = 'if [ "${1:-}" = --recheck-source-archive ]; then'
        if not boundary or not prefix.startswith("#!/bin/sh\n") or entry not in prefix.splitlines():
            raise ValueError("Missing isolated archive recheck entry point")
        cls.script = prefix + '\necho recheck-fell-through >&2\nexit 99\n'

    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="archive recheck ")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.scratch = self.root / "temporary files"
        self.scratch.mkdir()

    def fixture(self, kind="handbook-deb", *, content=b"sample", extra=(), omit=None):
        package, prefix, required = self.layouts[kind]
        separator = "-" if kind.endswith("-rpm") else "_"
        archive = self.root / f"{package}{separator}{self.version}.tar.xz"
        with tarfile.open(archive, "w:xz", preset=0) as output:
            for name in [*required.split(), *extra]:
                if name == omit:
                    continue
                member = tarfile.TarInfo(f"{prefix}/{name}")
                member.size = len(content)
                output.addfile(member, io.BytesIO(content))
        return archive, hashlib.sha256(archive.read_bytes()).hexdigest()

    def snapshot(self):
        self.assertEqual(list(self.scratch.iterdir()), [])
        state = {}
        for path in self.root.iterdir():
            if path == self.scratch:
                continue
            info = path.lstat()
            data = os.readlink(path) if path.is_symlink() else path.read_bytes()
            state[path] = (info.st_ino, info.st_mode, info.st_mtime_ns, data)
        return state

    def recheck(self, *args, contributor=True, accept=False):
        env = {"PATH": os.defpath, "LC_ALL": "C", "TMPDIR": str(self.scratch)}
        if contributor:
            env["MAGNOLIE_CONTRIBUTOR_HASH"] = "0" * 64
        before = self.snapshot()
        result = subprocess.run(
            ["/bin/sh", "-eu", "-c", self.script, "archive-test",
             "--recheck-source-archive", *args],
            cwd=self.root, env=env, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(self.snapshot(), before)
        self.assertNotEqual(result.returncode, 99, result)
        self.assertNotIn("recheck-fell-through", result.stdout + result.stderr, result)
        if accept:
            kind, version, _, digest = args
            self.assertEqual(result.returncode, 0, result)
            self.assertEqual(result.stdout, f"archive-check-only {kind} {version} {digest}\n")
        else:
            self.assertGreater(result.returncode, 0, result)
            self.assertNotIn("archive-check-only", result.stdout + result.stderr, result)

    def test_valid_archives_and_repeat(self):
        for kind in self.layouts:
            with self.subTest(kind=kind):
                args = (kind, self.version, *self.fixture(kind))
                self.recheck(*args, accept=True)
                if kind == "handbook-deb":
                    self.recheck(*args, accept=True)

    def test_handbook_deb_roots_are_not_interchangeable(self):
        kind = "handbook-deb-versioned"
        self.recheck(kind, self.version, *self.fixture("handbook-deb"))
        versioned = self.fixture(kind)
        self.recheck("handbook-deb", self.version, *versioned)
        self.recheck(kind, self.version + "0", *versioned)

    def test_versioned_handbook_deb_requires_debian_control(self):
        kind = "handbook-deb-versioned"
        archive = self.fixture(kind, omit="debian/control", extra=("rpm/magnolie-handbuch.spec",))
        self.recheck(kind, self.version, *archive)

    def test_changed_content_at_same_path(self):
        path, old = self.fixture()
        replacement, current = self.fixture(content=b"edited")
        self.assertEqual(path, replacement)
        self.assertNotEqual(old, current)
        self.recheck("handbook-deb", self.version, path, old)
        self.recheck("handbook-deb", self.version, path, current, accept=True)

    def test_invalid_members_with_matching_digest(self):
        for change in ({"omit": "debian/control"}, {"extra": ("build/output",)}):
            with self.subTest(change=change):
                self.recheck("handbook-deb", self.version, *self.fixture(**change))

    def test_invalid_requests(self):
        path, digest = self.fixture()
        valid = ("handbook-deb", self.version, path, digest)
        for args in (("handbook-rpm", *valid[1:]), ("unknown", *valid[1:]),
                     (valid[0], "2.0/35", path, digest), (valid[0], "2.0", path, digest),
                     (*valid[:-1], digest[:-1]), (*valid[:-1], digest + "0"), valid[:-1],
                     (*valid, "extra")):
            with self.subTest(args=args):
                self.recheck(*args)
        self.recheck(*valid, contributor=False)

    def test_symlink_with_matching_digest(self):
        path, digest = self.fixture()
        target = path.rename(self.root / "target.tar.xz")
        path.symlink_to(target)
        self.recheck("handbook-deb", self.version, path, digest)


if __name__ == "__main__":
    unittest.main()
