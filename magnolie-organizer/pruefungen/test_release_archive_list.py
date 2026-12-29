"""Exercise the release archive checks on synthetic tar members only."""

import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "werkzeuge" / "release_bauen.sh"
MARKER = "archive-check-returned"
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
        with tempfile.TemporaryDirectory() as stage:
            archive = Path(stage) / "fixture.tar"
            with tarfile.open(archive, "w") as output:
                for name in members:
                    output.addfile(tarfile.TarInfo("sample/" + name))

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
                     "MAGNOLIE_CONTRIBUTOR_HASH": "0" * 64},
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
