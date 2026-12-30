#!/usr/bin/env python3
"""Prepare the pinned, application-local account runtime for Windows packages.

This is a build-time operation. End users need neither an installer for the
helper nor a separately configured Thunderbird profile.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import urllib.request
import zipfile
import zlib

COMPONENTS = {
    "thunderbird": {
        "version": "158.0.1",
        "url": "https://archive.mozilla.org/pub/thunderbird/releases/158.0.1/win64/de/Thunderbird%20Setup%20158.0.1.exe",
        "sha256": "4471045a1da4dd792c0bcb51771bb499ff6b5b7c40f06047a97a8a65bfb6477e",
    },
    "tbsync": {
        "version": "5.3.8",
        "id": "tbsync@jobisoft.de",
        "url": "https://github.com/jobisoft/TbSync/releases/download/v5.3.8/tbsync_5_3_8_beta.xpi",
        "sha256": "a6e59db46deb7ee096c1b2bbbca7b75cdbc2b4a216c0fa0bbd90ae8a243f9a0b",
    },
    "eas": {
        "version": "5.3.11",
        "id": "eas4tbsync@jobisoft.de",
        "url": "https://github.com/jobisoft/EAS-4-TbSync/releases/download/v5.3.11/eas-4-tbsync_5_3_11_beta.xpi",
        "sha256": "6d464761d934209f26e76e615edc2914bc54a10e6b132a0dfc3bd031540098c2",
    },
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def cached_download(spec, cache):
    path = cache / spec["sha256"]
    if path.is_file() and digest(path) == spec["sha256"]:
        return path
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=cache, suffix=".part", delete=False) as stream:
            temporary = Path(stream.name)
            with urllib.request.urlopen(spec["url"], timeout=60) as response:
                size = 0
                while chunk := response.read(1024 * 1024):
                    size += len(chunk)
                    if size > 300 * 1024 * 1024:
                        raise ValueError("Account runtime download exceeds its limit")
                    stream.write(chunk)
            stream.flush()
            os.fsync(stream.fileno())
        if digest(temporary) != spec["sha256"]:
            raise ValueError("Account runtime checksum mismatch")
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return path


def _integrated_version(name):
    return COMPONENTS[name]["version"] + (".11" if name == "tbsync" else ".2")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate provider JSON key")
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValueError("Invalid provider JSON number")


def _provider_inventory(directory, name):
    """Read one closed XPI from the build's exclusively owned staging directory."""
    identity = COMPONENTS[name]["id"]
    path = directory / (identity + ".xpi")
    limit = 8 * 1024 * 1024
    meta_limit = 256 * 1024
    before = path.lstat()
    if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or
            getattr(before, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT or
            not 0 < before.st_size <= limit):
        raise ValueError("Invalid staged provider file")

    def opener(filename, flags):
        return os.open(filename, flags | getattr(os, "O_NOFOLLOW", 0))

    with open(path, "rb", opener=opener) as stream:
        if not os.path.samestat(before, os.fstat(stream.fileno())):
            raise ValueError("Replaced staged provider file")
        data = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
        if (len(data) != before.st_size or after.st_size != before.st_size or
                after.st_mtime_ns != before.st_mtime_ns or after.st_nlink != 1):
            raise ValueError("Changed staged provider file")

    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if len(archive.infolist()) > 4096:
            raise ValueError("Too many provider entries")
        manifests = []
        for entry in archive.infolist():
            filename = entry.orig_filename
            if ("\0" in filename or "\\" in filename or filename.startswith("/") or
                    ".." in filename.split("/") or stat.S_ISLNK(entry.external_attr >> 16)):
                raise ValueError("Unexpected provider entry")
            if filename.rstrip("/").rsplit("/", 1)[-1].casefold() == "manifest.json":
                manifests.append(entry)
        if len(manifests) != 1 or manifests[0].orig_filename != "manifest.json":
            raise ValueError("Expected one provider root manifest")
        entry = manifests[0]
        if (not 0 < entry.file_size <= meta_limit or entry.flag_bits & 1 or
                entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
            raise ValueError("Invalid provider manifest entry")
        with archive.open(entry) as stream:
            payload = stream.read(meta_limit + 1)
        if len(payload) != entry.file_size:
            raise ValueError("Changed provider manifest size")

    manifest = json.loads(payload.decode("utf-8-sig"), object_pairs_hook=_unique_object,
                          parse_constant=_invalid_constant)
    settings = manifest.get("browser_specific_settings") if isinstance(manifest, dict) else None
    gecko = settings.get("gecko") if isinstance(settings, dict) else None
    if not isinstance(gecko, dict) or gecko.get("id") != identity:
        raise ValueError("Unexpected integrated provider ID")
    version = manifest.get("version")
    low, high = gecko.get("strict_min_version"), gecko.get("strict_max_version")
    if version != _integrated_version(name) or (low, high) != ("153.0", "158.*"):
        raise ValueError("Unexpected integrated provider metadata")
    return {"id": gecko["id"], "version": version, "strict_min_version": low,
            "strict_max_version": high, "sha256": hashlib.sha256(data).hexdigest()}


def _provider_set_inventory(stage):
    # Observations are all-or-nothing. Keep the existing package checks independent.
    try:
        return {name: _provider_inventory(stage, name) for name in ("tbsync", "eas")}
    except (OSError, ValueError, RuntimeError, EOFError, zipfile.BadZipFile,
            zlib.error, OverflowError):
        return None


class IncompleteInventory(ValueError):
    """The staged provider pair could not be observed in full."""


def prepare_extensions(output, cache):
    target = output / "magnolie-extensions"
    # Never ship a previous run's unverified recovery files.
    if any(item.name.startswith("magnolie-providers-") for item in output.iterdir()):
        raise RuntimeError(f"Unresolved provider staging in {output}")
    stage = Path(tempfile.mkdtemp(prefix="magnolie-providers-", dir=output))
    notices = stage / "MAGNOLIE-NOTICES.txt"
    try:
        extensions = _stage_extensions(stage, cache)
        providers = _provider_set_inventory(stage)
        if providers is None:
            raise IncompleteInventory("Account runtime inventory incomplete.")
    except BaseException:
        # Only the three private staging names can have been opened so far.
        for name in ("tbsync", "eas"):
            (stage / (COMPONENTS[name]["id"] + ".xpi")).unlink(missing_ok=True)
        notices.unlink(missing_ok=True)
        stage.rmdir()
        raise
    files = [(path, target / path.name) for path in extensions]
    _publish_extensions(stage, target, files + [(notices, output / notices.name)])
    return providers


def _file_state(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise OSError(f"Unexpected provider file: {path}")
    return (info.st_dev, info.st_ino, info.st_mode, info.st_mtime_ns, digest(path))


def _publish_extensions(stage, target, files):
    # The build owns this output exclusively. Checks detect observed changes,
    # but cannot lock out concurrent writers between a check and a rename.
    # Only each replace is atomic; recovery requires a running process.
    private = {}
    pending = []
    replaced = []
    directory = None
    created = False
    conflicts = []
    try:
        for source, _ in files:
            private[source] = _file_state(source)
            if private[source] is None:
                del private[source]
                raise OSError(f"Missing staged provider file: {source}")
        try:
            directory = target.lstat()
        except FileNotFoundError:
            target.mkdir()
            created = True
            directory = target.lstat()
        if not stat.S_ISDIR(directory.st_mode) or getattr(directory, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise OSError(f"Unexpected provider directory: {target}")

        for source, dest in files:
            old = _file_state(dest)
            backup = stage / (source.name + ".old")
            if old is not None:
                # Exclusive creation; keep the original file and its metadata.
                os.link(dest, backup)
                private[backup] = old
            pending.append((source, dest, backup, old))
        for source, dest, backup, old in pending:
            if not os.path.samestat(directory, target.lstat()):
                raise OSError(f"Provider directory changed: {target}")
            if _file_state(dest) != old or _file_state(source) != private[source]:
                raise OSError(f"Provider changed before publication: {dest}")
            try:
                os.replace(source, dest)
            except BaseException:
                # A failed call with uncertain effects is not proof of ownership.
                try:
                    if _file_state(dest) != old or _file_state(source) != private[source]:
                        conflicts.append(dest)
                except OSError:
                    conflicts.append(dest)
                raise
            replaced.append((dest, private.pop(source), backup, old))
    except BaseException as error:
        for dest, installed, backup, old in reversed(replaced):
            try:
                if dest.parent == target and not os.path.samestat(directory, target.lstat()):
                    conflicts.append(dest)
                    continue
                if _file_state(dest) != installed or (old is not None and _file_state(backup) != old):
                    conflicts.append(dest)
                    continue
                if old is None:
                    dest.unlink()
                else:
                    os.replace(backup, dest)
                    del private[backup]
                if _file_state(dest) != old:
                    conflicts.append(dest)
            except OSError:
                conflicts.append(dest)
        if created and not conflicts:
            try:
                if directory is not None and os.path.samestat(directory, target.lstat()):
                    target.rmdir()
                else:
                    conflicts.append(target)
            except OSError:
                conflicts.append(target)
        if conflicts:
            names = ", ".join(map(str, conflicts))
            raise RuntimeError(f"Provider rollback incomplete ({names}); recovery files: {stage}") from error
        raise
    finally:
        if not conflicts:
            for path, state in private.items():
                if _file_state(path) != state:
                    raise RuntimeError(f"Provider cleanup refused; recovery files: {stage}")
            for path in private:
                path.unlink()
            stage.rmdir()


def _stage_extensions(stage, cache):
    source = Path(__file__).resolve().parents[1] / "app/account-bridge"
    extensions = []
    for name in ("tbsync", "eas"):
        spec = COMPONENTS[name]
        upstream = cached_download(spec, cache)
        with zipfile.ZipFile(upstream) as archive:
            files = {entry.filename: archive.read(entry) for entry in archive.infolist() if not entry.is_dir()}
        manifest = json.loads(files["manifest.json"])
        if manifest["version"] != spec["version"] or manifest["browser_specific_settings"]["gecko"]["id"] != spec["id"]:
            raise ValueError("Unexpected account provider identity")
        gecko = manifest["browser_specific_settings"]["gecko"]
        if gecko.get("strict_min_version") != "153.0" or gecko.get("strict_max_version") != "157.*":
            raise ValueError("Unexpected upstream account-provider compatibility range")
        # This is the Magnolie-integrated variant, whose adapter/native gates
        # are checked against the supported stable Thunderbird 158 runtime.
        gecko["strict_max_version"] = "158.*"
        manifest["version"] = _integrated_version(name)
        manifest["name"] = ("TbSync Manager" if name == "tbsync" else "Exchange ActiveSync") + " (Magnolie integration)"
        manifest["browser_specific_settings"]["gecko"].pop("update_url", None)
        files["manifest.json"] = json.dumps(manifest, indent=2).encode()
        adapter = name + "-managed.mjs"
        files["modules/" + adapter] = (source / adapter).read_bytes()
        files["background.mjs"] += ('\nimport "./modules/' + adapter + '";\n').encode()
        if name == "tbsync":
            original = files["background.mjs"].decode()
            old = 'async function openManagerTab() {\n  if (await focusManagerTab()) return;\n  await browser.tabs.create({ url: "manager/manager.html" });\n}'
            if original.count(old) != 1:
                raise ValueError("Unsupported account manager entry point")
            files["background.mjs"] = original.replace(old, "async function openManagerTab() { /* Managed account UI is supplied by Magnolie. */ }").encode()
            original = files["background.mjs"].decode()
            old = "async function focusManagerTab() {\n  const id = await getManagerTabId();"
            if original.count(old) != 1:
                raise ValueError("Unsupported account manager focus entry point")
            files["background.mjs"] = original.replace(old,
                "async function focusManagerTab() {\n  const id = null; // Magnolie owns the account UI.").encode()
        if name == "eas":
            original = files["modules/eas-provider.mjs"].decode()
            old = 'setupPath: "dialogs/setup/setup.html"'
            if original.count(old) != 1:
                raise ValueError("Unsupported provider setup entry point")
            files["modules/eas-provider.mjs"] = original.replace(old, 'setupPath: "magnolie-login.html"').encode()
            for file in ("magnolie-login.html", "magnolie-login.mjs"):
                files[file] = (source / file).read_bytes()
        files["MAGNOLIE-CHANGES.txt"] = (
            "This is a locally integrated variant for Magnolie Organizer.\n"
            "Upstream: " + spec["url"] + "\n"
            "Added a caller-scoped control adapter and a provider-owned sign-in page.\n"
            "Upstream OAuth implementation and registered authentication identity are unchanged.\n"
            "Magnolie integration compatibility: Thunderbird 153.0 through 158.*.\n"
            "Adapter source: https://github.com/maik3531/Magnolie-Organizer/tree/main/magnolie-organizer-windows/app/account-bridge\n"
            "Modified/additional files are provided under MPL-2.0.\n"
        ).encode()
        temporary = stage / (spec["id"] + ".xpi")
        with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as archive:
            for filename, data in sorted(files.items()):
                info = zipfile.ZipInfo(filename, (2026, 9, 22, 0, 0, 0))
                # Preserve the Unix ZIP creator of the 2.0.34 Direct XPIs on Windows too.
                info.create_system = 3
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, data)
        extensions.append(temporary)
    (stage / "MAGNOLIE-NOTICES.txt").write_text(
        f"Mozilla Thunderbird {COMPONENTS['thunderbird']['version']} is redistributed unmodified (MPL-2.0); see license.html.\n"
        f"Source: https://archive.mozilla.org/pub/thunderbird/releases/{COMPONENTS['thunderbird']['version']}/source/\n"
        "TbSync 5.3.8 and EAS-4-TbSync 5.3.11 are locally integrated variants (MPL-2.0).\n"
        "Their upstream OAuth implementations are unchanged.\n"
        "See MAGNOLIE-CHANGES.txt inside each extension for the exact integration and source links.\n"
        "Upstream sources: https://github.com/jobisoft/TbSync/tree/v5.3.8\n"
        "https://github.com/jobisoft/EAS-4-TbSync/tree/v5.3.11\n"
        "The upstream add-ons are beta releases; the Magnolie-integrated variants support Thunderbird 153.0 through 158.*.\n",
        encoding="utf-8")
    return extensions


def _check_application(core):
    path = core / "application.ini"
    limit = 256 * 1024
    try:
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or not 1 <= info.st_size <= limit or
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError(f"Invalid Thunderbird application.ini: {path}")
        with path.open("rb") as stream:
            data = stream.read(limit + 1)
        if len(data) != info.st_size:
            raise ValueError(f"Changed Thunderbird application.ini: {path}")
        text = data.decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as error:
        raise ValueError(f"Cannot read Thunderbird application.ini: {path}") from error

    # Match ManagedAccountRuntimeResolver.ReadIni: ordinal keys, first '=' only.
    app = {}
    section = ""
    for line in re.split(r"\r\n?|\n", text):
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            continue
        if section != "App" or line.startswith((";", "#")):
            continue
        key, separator, value = line.partition("=")
        if not key or not separator:
            continue
        if key in app:
            raise ValueError(f"Duplicate [App] key in application.ini: {key}")
        app[key] = value
    # The release package must match its exact pin; BuildID is not pinned.
    if (app.get("Name") != "Thunderbird" or
            app.get("ID") != "{3550f703-e582-4d05-9a08-453d09bdfdc6}" or
            app.get("Version") != COMPONENTS["thunderbird"]["version"] or
            not re.fullmatch(r"[0-9]{14}", app.get("BuildID", ""))):
        raise ValueError(f"Unexpected Thunderbird [App] metadata in application.ini: {path}")
    return {"id": app["ID"], "name": app["Name"], "version": app["Version"],
            "build_id": app["BuildID"]}


def prepare(output, cache, seven_zip):
    """Return the complete inventory after successful publication."""
    cache.mkdir(parents=True, exist_ok=True)
    marker = output / "runtime.json"
    if marker.is_file() and (output / "thunderbird.exe").is_file():
        if json.loads(marker.read_text(encoding="utf-8")) == COMPONENTS:
            application = _check_application(output)
            providers = prepare_extensions(output, cache)
            print("Account runtime already prepared.")
            return {"thunderbird": application, **providers}
    if output.exists():
        raise ValueError("Refusing to replace a different runtime directory: " + str(output))
    output.parent.mkdir(parents=True, exist_ok=True)
    installer = cached_download(COMPONENTS["thunderbird"], cache)
    with tempfile.TemporaryDirectory(prefix="magnolie-account-runtime-", dir=output.parent) as temporary:
        stage = Path(temporary)
        subprocess.run([seven_zip, "x", "-y", "-o" + str(stage), str(installer)],
                       check=True, stdout=subprocess.DEVNULL)
        core = stage / "core"
        if not (core / "thunderbird.exe").is_file():
            raise ValueError("The official archive has an unexpected layout")
        application = _check_application(core)
        size = sum(file.stat().st_size for file in core.rglob("*") if file.is_file())
        if size > 1500 * 1024 * 1024:
            raise ValueError("Account runtime exceeds its extracted size limit")
        extensions = core / "magnolie-extensions"
        extensions.mkdir()
        providers = prepare_extensions(core, cache)
        (core / "runtime.json").write_text(json.dumps(COMPONENTS, indent=2) + "\n", encoding="utf-8")
        core.rename(output)
    print("Prepared application-local account runtime: " + str(output))
    return {"thunderbird": application, **providers}


def _bridge_snapshot(directory):
    """Observe the four loose bridge files in a source or publish directory."""
    names = ("manifest.json", "background.js", "api.js", "schema.json")

    def state(info):
        if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError
        return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size, info.st_mtime_ns)

    def snapshot():
        root = directory.lstat()
        stamp = state(root)
        if not stat.S_ISDIR(root.st_mode) or {p.name for p in directory.iterdir()} != set(names):
            raise ValueError
        return stamp, {name: state((directory / name).lstat()) for name in names}

    def opener(filename, flags):
        return os.open(filename, flags | getattr(os, "O_NOFOLLOW", 0))

    def check_open_file(stream, expected):
        actual = os.fstat(stream.fileno())
        if (not os.path.samestat(expected, actual) or actual.st_nlink != 1 or
                actual.st_size != expected.st_size or actual.st_mtime_ns != expected.st_mtime_ns):
            raise ValueError

    try:
        before = snapshot()
        parts = {}
        for name in names:
            path = directory / name
            limit = 256 * 1024 if name == "manifest.json" else 1024 * 1024
            info = path.lstat()
            if (state(info) != before[1][name] or not stat.S_ISREG(info.st_mode) or
                    info.st_nlink != 1 or not 0 < info.st_size <= limit):
                raise ValueError
            with open(path, "rb", opener=opener) as stream:
                check_open_file(stream, info)
                data = stream.read(limit + 1)
                check_open_file(stream, info)
                if len(data) != info.st_size:
                    raise ValueError
            parts[name] = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
            if name == "manifest.json":
                manifest = json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique_object,
                                      parse_constant=_invalid_constant)
        gecko = manifest["browser_specific_settings"]["gecko"]
        api = manifest["experiment_apis"]["magnolie"]
        version = manifest["version"]
        if (type(manifest["manifest_version"]) is not int or manifest["manifest_version"] != 2 or
                not isinstance(version, str) or len(version) > 128 or
                not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", version) or
                "applications" in manifest or
                gecko != {"id": "magnolie-bridge@magnolie-organizer.org", "strict_min_version": "140.0"} or
                manifest["permissions"] != ["nativeMessaging"] or
                manifest["background"] != {"scripts": ["background.js"]} or
                set(manifest["experiment_apis"]) != {"magnolie"} or
                api["schema"] != "schema.json" or api["parent"]["script"] != "api.js" or
                snapshot() != before):
            raise ValueError
        return before, {**gecko, "strict_max_version": None, "version": version, "parts": parts}
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        raise IncompleteInventory("Bridge inventory incomplete") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--bridge-dir", type=Path)
    parser.add_argument("--cache", type=Path, default=Path.home() / ".local/share/magnolie-release-tools/account-runtime")
    parser.add_argument("--seven-zip", default=os.environ.get("MAGNOLIE_7Z") or shutil.which("7z") or shutil.which("7zz"))
    args = parser.parse_args()
    if not args.seven_zip:
        raise SystemExit("The release builder requires 7-Zip (MAGNOLIE_7Z). End users do not.")
    try:
        if args.bridge_dir is not None:
            source = Path(__file__).resolve().parents[1] / "app/thunderbird"
            _, expected = _bridge_snapshot(source)
            bridge = _bridge_snapshot(args.bridge_dir)
            if bridge[1] != expected:
                raise IncompleteInventory("Bridge inventory differs from build source")
        inventory = prepare(args.output.resolve(), args.cache.resolve(), args.seven_zip)
        if args.bridge_dir is not None:
            if _bridge_snapshot(args.bridge_dir) != bridge:
                raise IncompleteInventory("Bridge inventory changed")
            inventory["bridge"] = bridge[1]
    except IncompleteInventory as error:
        raise SystemExit(str(error)) from error
    # Build evidence only: no paths, credentials, or profile contents.
    print("ACCOUNT_RUNTIME_INVENTORY " + json.dumps(inventory, sort_keys=True))


if __name__ == "__main__":
    main()
