"""Prepare a bounded startup delay in a private copy of the exact Store XPI."""

import argparse
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile


HOOK = """// Private regression fixture for a slow but finite startup.
if (await browser.ProfileFiles.exists("magnolie-1195-fixture.json")) {
  console.info("magnolie-1195: provider waiting");
  for (let attempt = 0; attempt < 120; attempt++) {
    if (await browser.ProfileFiles.exists("magnolie-1195-release.json")) break;
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  console.info("magnolie-1195: provider continuing");
}

"""


def build(archive, expected_digest, output):
    source = archive.read_bytes()
    if sha256(source).hexdigest() != expected_digest:
        raise ValueError("The TbSync input does not match the certified Store payload")
    if output.name != "tbsync-delayed-fixture.xpi" or output.exists():
        raise ValueError("Choose a fresh diagnostic XPI path")
    with ZipFile(archive) as original:
        name = "background.mjs"
        script = original.read(name).decode()
        anchor = "await ensureSchema();"
        if script.count(anchor) != 1 or "magnolie-1195" in script:
            raise ValueError("Expected the original, unpatched TbSync boot module")
        inserted = script.replace(anchor, HOOK + anchor, 1).encode()
        if any(member.filename.upper().startswith("META-INF/") for member in original.infolist()):
            raise ValueError("Do not modify a signed extension archive")
        with ZipFile(output, mode="x") as destination:
            for entry in original.infolist():
                destination.writestr(entry, inserted if entry.filename == name else original.read(entry))
    with ZipFile(archive) as original, ZipFile(output) as fixture:
        assert original.namelist() == fixture.namelist()
        modified = [name for name in fixture.namelist() if fixture.read(name) != original.read(name)]
        assert modified == ["background.mjs"], modified


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("sha256")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.archive, args.sha256, args.output)
