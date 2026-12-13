"""Prepare a bounded startup delay in a private copy of the exact Store XPI."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile


HOOK = """// Private regression fixture for a slow but finite startup.
if (await browser.ProfileFiles.exists("magnolie-1195-fixture.json")) {
  await browser.ProfileFiles.mark1195Boundary("waiting");
  for (let attempt = 0; attempt < 120; attempt++) {
    if (await browser.ProfileFiles.exists("magnolie-1195-release.json")) break;
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  await browser.ProfileFiles.mark1195Boundary("continuing");
}

"""

MARKER_API = '''          async mark1195Boundary(state) {
            if (!["waiting", "continuing"].includes(state) ||
                !await IOUtils.exists(profileFilePath("magnolie-1195-fixture.json"))) {
              throw new Error("Missing isolated startup fixture");
            }
            await IOUtils.writeUTF8(profileFilePath(`magnolie-1195-${state}.json`), "{}");
          },
'''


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
        implementation = "experiments/ProfileFiles/implementation.js"
        schema_path = "experiments/ProfileFiles/schema.json"
        experiment = original.read(implementation).decode()
        method_anchor = "          async exists(relativePath) {\n"
        if experiment.count(method_anchor) != 1:
            raise ValueError("Unexpected ProfileFiles API source")
        schema = json.loads(original.read(schema_path))
        if len(schema) != 1 or schema[0]["namespace"] != "ProfileFiles":
            raise ValueError("Unexpected ProfileFiles API schema")
        schema[0]["functions"].append({
            "name": "mark1195Boundary",
            "type": "function",
            "async": True,
            "parameters": [{"name": "state", "type": "string", "enum": ["waiting", "continuing"]}],
        })
        changed = {
            name: script.replace(anchor, HOOK + anchor, 1).encode(),
            implementation: experiment.replace(method_anchor, MARKER_API + method_anchor, 1).encode(),
            schema_path: json.dumps(schema).encode(),
        }
        if any(member.filename.upper().startswith("META-INF/") for member in original.infolist()):
            raise ValueError("Do not modify a signed extension archive")
        with ZipFile(output, mode="x") as destination:
            for entry in original.infolist():
                destination.writestr(entry, changed[entry.filename] if entry.filename in changed else original.read(entry))
    with ZipFile(archive) as original, ZipFile(output) as fixture:
        assert original.namelist() == fixture.namelist()
        modified = {name for name in fixture.namelist() if fixture.read(name) != original.read(name)}
        assert modified == changed.keys(), modified


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("sha256")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.archive, args.sha256, args.output)
