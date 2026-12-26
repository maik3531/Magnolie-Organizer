"""Exercise source packaging and catalog checks without building a package."""
import importlib.util
import io
import lzma
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

import pytest

ROOT = Path(__file__).resolve().parents[1]
SELECTOR = ROOT / "werkzeuge/source_selection.py"


@pytest.fixture
def archive_check(tmp_path):
    spec = importlib.util.spec_from_file_location("source_archive", ROOT / "pruefungen/source_archive.py")
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    checked = "po/example.po"
    runtime = "bin/pdf-runtime/runtime-manifest.json"
    inputs = {checked: b"x" * (checker.CHUNK + 1), runtime: b"{}",
              "web/kaffee-qr.mga": b"coffee", "web/maik-walter.mga": b"photo",
              "pruefungen/source_archive.py": b"raise RuntimeError('never execute')"}
    for name, data in inputs.items():
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def check(*, omit=None, change=None, extra=None, link=None, damage=None):
        raw = io.BytesIO()
        with tarfile.open(fileobj=raw, mode="w") as tar:
            for name in [*inputs, *([extra] if extra else [])]:
                if name == omit:
                    continue
                entry = tarfile.TarInfo("book/" + name)
                data = inputs.get(name, b"")
                if change and change[0] == name:
                    data = change[1]
                if link and name == checked:
                    entry.type = link
                    entry.linkname = "book/" + runtime
                    data = b""
                entry.size = len(data)
                tar.addfile(entry, io.BytesIO(data))
        payload = raw.getvalue()
        if damage == "tar":
            payload = payload[:-1] + b"!"
        compressed = lzma.compress(payload, preset=0)
        if damage == "footer":
            compressed = compressed[:-1] + b"!"
        if damage == "truncated":
            compressed = compressed[:-4]
        if damage == "trailing":
            compressed += b"!"
        archive = tmp_path / "source.tar.xz"
        archive.write_bytes(compressed)
        checker.verify(archive, tmp_path, [runtime], [checked])

    return check


def test_streamed_source_archive(archive_check):
    archive_check()


@pytest.mark.parametrize(("options", "error"), [
    ({"omit": "bin/pdf-runtime/runtime-manifest.json"}, "offline PDF rebuild input"),
    ({"omit": "pruefungen/source_archive.py"}, "lacks current check"),
    ({"omit": "web/kaffee-qr.mga"}, "missing protected asset"),
    ({"change": ("web/maik-walter.mga", b"other")}, "stale"),
    ({"change": ("po/example.po", b"short")}, "stale"),
    ({"extra": "po/example.po"}, "duplicate"),
    ({"extra": "backup/po/example.po"}, "ambiguous"),
    ({"extra": "po/../example.po"}, "ambiguous"),
    ({"extra": "po//example.po"}, "ambiguous"),
    ({"extra": "web/maik-walter.jpg"}, "plaintext"),
    ({"extra": "web/kaffee-qr.png"}, "plaintext"),
    ({"extra": "Magnolie-Handbuch-PRUEFSUMMEN.sha256"}, "external release checksum"),
    ({"link": tarfile.SYMTYPE}, "regular file"),
    ({"link": tarfile.LNKTYPE}, "regular file"),
])
def test_invalid_source_member(archive_check, options, error):
    with pytest.raises(ValueError, match=error):
        archive_check(**options)


@pytest.mark.parametrize("damage", ["tar", "footer", "truncated", "trailing"])
def test_invalid_archive_end(archive_check, damage):
    with pytest.raises((ValueError, lzma.LZMAError)):
        archive_check(damage=damage)


def test_standalone_source_archive_allowlist(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    for name in ("web/index.html", "pruefungen/fixtures/schema.sql", ".private-testing/person.json",
                 "an-claude.md", "--checkpoint=1", "line\nbreak.txt"):
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("SYNTHETIC NON-SECRET INPUT")
    (source / "werkzeuge").mkdir()
    shutil.copyfile(SELECTOR, source / "werkzeuge/source_selection.py")
    listing = tmp_path / "list"
    with listing.open("wb") as output:
        subprocess.run([sys.executable, "-B", str(SELECTOR), str(source)], stdout=output, check=True)
    script = (ROOT / "werkzeuge/rpm_bauen.sh").read_text()
    command = script[script.index("tar --sort=name"):script.index("\n\nsed ")]
    archive = tmp_path / "synthetic.tar.xz"
    env = dict(os.environ, WURZEL=str(source), NAME="synthetic", FASSUNG="9.8.7", EPOCH="1700000000",
               QUELLLISTE=str(listing), ARCHIV=str(archive))
    subprocess.run(["sh", "-eu", "-c", command], env=env, check=True)
    with tarfile.open(archive) as content:
        assert set(content.getnames()) == {"synthetic-9.8.7/" + name for name in (
            "web/index.html", "pruefungen/fixtures/schema.sql", "--checkpoint=1", "line\nbreak.txt",
            "werkzeuge/source_selection.py")}
        assert all(item.isfile() for item in content.getmembers())
        extracted = tmp_path / "standalone-selector.py"
        extracted.write_bytes(content.extractfile("synthetic-9.8.7/werkzeuge/source_selection.py").read())
    result = subprocess.run([sys.executable, "-I", "-B", str(extracted), str(source)], capture_output=True, check=True)
    assert result.stdout == listing.read_bytes()


@pytest.mark.parametrize("name", ["synthetic.token", "synthetic.pem", "build-config.json", "link.txt"])
def test_unsafe_input_aborts_before_emitting_allowlist(tmp_path, name):
    (tmp_path / "safe.txt").write_text("synthetic")
    path = tmp_path / name
    if name == "link.txt":
        path.symlink_to(tmp_path / "safe.txt")
    else:
        path.write_text("SYNTHETIC NON-CREDENTIAL")
    result = subprocess.run([sys.executable, "-B", str(SELECTOR), str(tmp_path)], capture_output=True)
    assert result.returncode != 0 and result.stdout == b""


def test_selector_is_self_contained_and_packaged():
    spec = importlib.util.spec_from_file_location("handbook_source_selection", SELECTOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.SECRET.search("synthetic.token")
    # The selector has no sibling-project import and is an ordinary source file.
    assert SELECTOR.suffix == ".py" and not module.ARCHIVE.search(SELECTOR.name)


@pytest.mark.parametrize(("omit_language", "edit_index", "message"), [
    (True, "none", "20 distinct catalogs"),
    (False, "omit", "relative catalog scripts"),
    (False, "duplicate", "relative catalog scripts"),
    (True, "omit", "20 distinct catalogs"),
])
def test_incomplete_catalog_inventory_fails_before_output(tmp_path, omit_language, edit_index, message):
    for name in ("werkzeuge/kataloge_bauen.py", "werkzeuge/po_zu_js.py", "po/LINGUAS", "web/index.html"):
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    languages = tmp_path / "po/LINGUAS"
    if omit_language:
        languages.write_text("\n".join(code for code in languages.read_text().split() if code != "hsb") + "\n")
    index = tmp_path / "web/index.html"
    tag = '<script src="i18n/hsb.js"></script>'
    assert index.read_text().count(tag) == 1
    if edit_index == "omit":
        index.write_text(index.read_text().replace(tag, ""))
    if edit_index == "duplicate":
        index.write_text(index.read_text().replace(tag, f"{tag}\n{tag}"))
    output = tmp_path / "generated"
    generator = tmp_path / "werkzeuge/kataloge_bauen.py"
    result = subprocess.run([sys.executable, "-B", str(generator), "--web-catalog-dir", str(output)],
                            capture_output=True, text=True)
    assert result.returncode != 0 and message in result.stderr
    assert not output.exists()


@pytest.mark.parametrize(("name", "defect", "message"), [
    ("po/hsb.po", "missing", "Cannot compile handbook PO catalog"),
    ("po/hsb.po", "empty", "Cannot compile handbook PO catalog"),
    ("po/hsb.po", "header-only", "Handbook PO catalog has no translated messages"),
    ("po/english/protected.po", "header-only", "Handbook PO catalog has no translated messages"),
])
def test_invalid_po_catalog_fails_before_output(tmp_path, name, defect, message):
    shutil.copytree(ROOT / "po", tmp_path / "po")
    for relative in ("werkzeuge/kataloge_bauen.py", "werkzeuge/po_zu_js.py", "web/index.html"):
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, target)
    source = tmp_path / name
    if defect == "missing":
        source.unlink()
    elif defect == "empty":
        source.write_bytes(b"")
    else:
        source.write_bytes(source.read_bytes().partition(b"\n\n")[0] + b"\n")
    generator = tmp_path / "werkzeuge/kataloge_bauen.py"
    output = tmp_path / "generated"
    for arguments in (("--check-languages",), ("--web-catalog-dir", str(output)), ()):
        result = subprocess.run([sys.executable, "-B", str(generator), *arguments], capture_output=True, text=True)
        assert result.returncode != 0 and f"{message}: {name}" in result.stderr
        assert not output.exists()
        assert not (tmp_path / "web/i18n").exists()
        assert not (tmp_path / "locale").exists()
