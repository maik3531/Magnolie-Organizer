"""Exercise the release archive checks on synthetic tar members only."""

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
    # Include an adjacent helper, but never run the surrounding release steps.
    source = SCRIPT.read_text(encoding="utf-8")
    start = '\nrm -f "$ARCHIV_MANIFEST"\n'
    stop = '\npruefe_quellarchiv "$SOURCE_TAR" "$SOURCE_NAME"\n'
    _, begin, tail = source.partition(start)
    definitions, end, _ = tail.partition(stop)
    if not begin or not end:
        raise ValueError("Missing archive function boundaries")
    gap = r"(?:[ \t]*(?:#[^\n]*)?\n)*"
    function = r"\(\) \{\n(?:(?!^\}).)*^\}"
    pattern = (gap + r"(?:[a-zA-Z_]\w*" + function + r"\n" + gap + r")?"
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


if __name__ == "__main__":
    unittest.main()
