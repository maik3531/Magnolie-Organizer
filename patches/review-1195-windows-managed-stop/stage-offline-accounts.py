"""Adapt the existing two-Google/two-Microsoft lifecycle fixture for an isolated runner."""

import argparse
from pathlib import Path
from zipfile import ZipFile


GOOGLE_SEED = r'''
      if (message.op === "environment" &&
          /(?:^|[\\/])accounts38-lifecycle-[0-9a-f]{32}$/i.test(PathUtils.profileDir)) {
        Services.io.offline = true;
        if (!Services.prefs.getBoolPref("extensions.magnolie.fixture38", false)) {
          for (const email of ["one@example.invalid", "two@example.invalid"]) {
            const pref = MailServices.ab.newAddressBook("Fixture38-" + email, "", Ci.nsIAbManager.CARDDAV_DIRECTORY_TYPE);
            const directory = MailServices.ab.getDirectoryFromId(pref);
            directory.setStringValue("carddav.url", "https://www.googleapis.com/carddav/v1/principals/" + email + "/lists/default/");
            directory.setStringValue("carddav.username", email);
            directory.setIntValue("carddav.syncinterval", 0);
          }
          Services.prefs.setBoolPref("extensions.magnolie.fixture38", true);
          Services.prefs.savePrefFile(null);
        }
      }

'''

MICROSOFT_SEED = '''
if (await browser.ProfileFiles.exists("magnolie-1195-offline-accounts.json") &&
    !(await accounts.list()).length) {
  await accounts.create({ provider: "eas", accountName: "Fixture38-one" });
  await accounts.create({ provider: "eas", accountName: "Fixture38-two" });
}

'''


def insert(original, anchor, seed):
    if original.count(anchor) != 1 or seed in original:
        raise ValueError(f"Expected one unmodified fixture anchor: {anchor}")
    return original.replace(anchor, seed + anchor, 1)


def stage(bridge, tbsync, output):
    if output.exists():
        raise ValueError("Choose a fresh diagnostic output directory")
    output.mkdir()

    original = bridge.read_text(encoding="utf-8")
    content = insert(original, '      if (message.op === "environment") {', GOOGLE_SEED)
    (output / "api.js").write_text(content, encoding="utf-8", newline="\n")

    member = "modules/tbsync-managed.mjs"
    with ZipFile(tbsync) as source:
        if any(entry.filename.upper().startswith("META-INF/") for entry in source.infolist()):
            raise ValueError("Use the existing unsigned integrated test addon, not a signed extension")
        original = source.read(member).decode()
        content = insert(original, "browser.runtime.onMessageExternal.addListener", MICROSOFT_SEED)
        with ZipFile(output / "tbsync-offline-fixture.xpi", "x") as target:
            for entry in source.infolist():
                target.writestr(entry, content.encode() if entry.filename == member else source.read(entry))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bridge", type=Path)
    parser.add_argument("tbsync", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    stage(args.bridge, args.tbsync, args.output)
