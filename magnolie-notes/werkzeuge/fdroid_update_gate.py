#!/usr/bin/env python3
"""Check Notes' F-Droid update metadata using the real installed F-Droid CLI.

No build, signing, installation, push or publication is performed. Synthetic
commits and tags exist only in a disposable clone. Run with the Python from the
same environment as fdroidserver (including its YAML 1.2/androguard libraries).
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request

from ruamel.yaml import YAML


APP_ID = "io.gitlab.maik3531.magnolienotes"
SOURCE_URL = "https://github.com/maik3531/Magnolie-Organizer.git"
SIGNER = "ae0966d5d576ac98b2d2b844aca133815cfdd0324ea20af9ede53f0db99f008a"
GRADLE = "magnolie-notes/app/build.gradle.kts"
NOTES_TAG = re.compile(r"notes-v([0-9]+\.[0-9]+\.[0-9]+)\Z")
MAX_APK_BYTES = 128 * 1024 * 1024
INVARIANTS = ("RepoType", "Repo", "AutoUpdateMode", "UpdateCheckMode",
              "UpdateCheckData", "UpdateCheckName", "VercodeOperation",
              "AllowedAPKSigningKeys", "Binaries")


class GateError(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise GateError(message)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_yaml(path):
    parser = YAML(typ="safe")
    parser.version = (1, 2)
    parser.allow_duplicate_keys = False
    with Path(path).open(encoding="utf-8") as stream:
        value = parser.load(stream)
    require(isinstance(value, dict), f"YAML mapping required: {path}")
    return value


def write_yaml(path, value):
    writer = YAML()
    writer.default_flow_style = False
    with Path(path).open("w", encoding="utf-8") as stream:
        writer.dump(value, stream)


@dataclass(frozen=True)
class Version:
    name: str
    code: int

    @property
    def tag(self):
        return "notes-v" + self.name

    def next(self):
        major, minor, patch = (int(part) for part in self.name.split("."))
        require(self.code < 2100000000, "No higher Android versionCode available")
        return Version(f"{major}.{minor}.{patch + 1}", self.code + 1)


def source_version(text):
    # Only literal, unambiguous defaultConfig identities are supported. A future
    # Gradle refactor must update this gate explicitly, never guess a version.
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"(?m)^\s*//.*$", "", text)
    def one(pattern, name):
        values = re.findall(pattern, text, flags=re.M)
        require(len(values) == 1, f"Expected one literal {name} in {GRADLE}")
        return values[0]
    app_id = one(r'^\s*applicationId\s*=\s*"([^"\n]+)"\s*$', "applicationId")
    name = one(r'^\s*versionName\s*=\s*"([0-9]+\.[0-9]+\.[0-9]+)"\s*$', "versionName")
    code = int(one(r"^\s*versionCode\s*=\s*([0-9]+)\s*$", "versionCode"))
    require(app_id == APP_ID, "Source applicationId is not Magnolie Notes")
    require(0 < code <= 2100000000, "Invalid source versionCode")
    return Version(name, code)


def validate_metadata(data, version):
    require(data.get("RepoType") == "git" and data.get("Repo") == SOURCE_URL,
            "Metadata must name the canonical public Notes source repository")
    require(not data.get("Disabled"), "App is disabled in F-Droid metadata")
    require(data.get("AutoUpdateMode") in ("Version", "Version notes-v%v"),
            "AutoUpdateMode must preserve automatic Version builds")
    keys = data.get("AllowedAPKSigningKeys")
    if isinstance(keys, str):
        keys = [keys]
    require(keys == [SIGNER], "Existing Notes signing-key pin must be preserved")
    mode = data.get("UpdateCheckMode", "")
    require(isinstance(mode, str) and mode.startswith("Tags "),
            "UpdateCheckMode requires an explicit Notes tag filter")
    try:
        pattern = re.compile(mode[5:])
    except re.error as error:
        raise GateError(f"Invalid Notes tag filter: {error}") from error
    require(pattern.match(version.tag) and pattern.match(version.next().tag),
            "Tag filter does not admit the current and next Notes versions")
    bad_tags = ("v" + version.name, "v999.0.0", "notes-v" + version.name + "-rc1",
                version.tag + "/extra", "prefix-" + version.tag, "notes-v1.2", "main")
    require(not any(pattern.match(tag) for tag in bad_tags),
            "Tag filter admits desktop, partial or non-release tags")
    require(not data.get("VercodeOperation") and not data.get("UpdateCheckIgnore"),
            "Notes version codes must be used unchanged and without ignored releases")
    builds = data.get("Builds")
    require(isinstance(builds, list) and builds, "At least one reusable build recipe is required")
    codes = [build.get("versionCode") for build in builds]
    require(all(type(code) is int and code > 0 for code in codes), "Invalid build versionCode")
    require(codes == sorted(set(codes)), "Build version codes must be unique and increasing")
    require(codes[-1] <= version.code, "Selected tag is older than the latest metadata build")
    require(not builds[-1].get("disable"), "Latest reusable build is disabled")
    require(builds[-1].get("subdir") == "magnolie-notes/app", "Unexpected Notes build directory")
    require(type(data.get("CurrentVersionCode")) is int
            and 0 < data["CurrentVersionCode"] <= version.code,
            "CurrentVersionCode is missing, invalid or newer than the selected tag")


def effective_reference(data, build):
    # This precedence is the one used by fdroidserver.build, not a preference
    # for the global Binaries value. A stale per-build binary must be visible.
    template = build.get("binary") or data.get("Binaries")
    require(isinstance(template, str) and template, "Signed reference URL is missing")
    url = template.replace("%v", build["versionName"]).replace("%c", str(build["versionCode"]))
    parsed = urllib.parse.urlsplit(url)
    require(parsed.scheme == "https" and parsed.hostname
            and not parsed.username and not parsed.password and not parsed.fragment,
            "Reference URL must be public HTTPS without credentials or fragment")
    require(not re.search(r"%[vc]", url), "Unexpanded reference placeholder")
    require(not re.search(r"/(?:latest|main|master)(?:/|$)", parsed.path),
            "Reference must be version-bound, not a moving branch/latest URL")
    return template, url


def require_reusable_reference(template):
    require("%v" in template or "%c" in template,
            "Effective binary must be a reusable version template; a fixed per-build URL masks Binaries")
    parsed = urllib.parse.urlsplit(template)
    revision = None
    if parsed.hostname == "gitlab.com":
        if re.match(r"/api/v4/projects/[^/]+/repository/files/.+/raw$", parsed.path):
            refs = urllib.parse.parse_qs(parsed.query, keep_blank_values=True).get("ref", [])
            require(len(refs) == 1 and refs[0], "GitLab raw API reference needs one explicit versioned ref")
            revision = refs[0]
        else:
            match = re.search(r"/-/raw/(?:refs/tags/)?([^/]+)/", parsed.path)
            revision = match[1] if match else None
    elif parsed.hostname == "github.com":
        match = re.match(r"/[^/]+/[^/]+/(?:raw|blob)/(?:refs/tags/)?([^/]+)/", parsed.path)
        revision = match[1] if match else None
    elif parsed.hostname == "raw.githubusercontent.com":
        match = re.match(r"/[^/]+/[^/]+/(?:refs/tags/)?([^/]+)/", parsed.path)
        revision = match[1] if match else None
    if revision is not None:
        # A filename placeholder behind an immutable source SHA cannot make new
        # APKs appear in that old commit. The raw-file revision must also advance.
        require("%v" in revision or "%c" in revision,
                "Raw reference revision is fixed; a filename placeholder cannot provide future APKs")


def clean_git_environment():
    env = dict(os.environ)
    for key in list(env):
        if key.startswith("GIT_"):
            del env[key]
    # F-Droid's gettext honors LANGUAGE even when LC_ALL is set to C.UTF-8.
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="https:file",
               LC_ALL="C.UTF-8", LANGUAGE="C")
    return env


class Runner:
    def __init__(self, output, timeout=180):
        self.output = Path(output)
        self.timeout = timeout
        self.commands = []
        self.environment = clean_git_environment()

    def run(self, args, cwd, label, env=None, ok=True):
        args = [str(arg) for arg in args]
        log = self.output / (label + ".log")
        record = {"step": label, "command": args, "log": log.name}
        self.commands.append(record)
        try:
            done = subprocess.run(args, cwd=cwd, env=env or self.environment,
                                  stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, timeout=self.timeout)
        except subprocess.TimeoutExpired as error:
            log.write_bytes(error.stdout or b"")
            record["timed_out"] = True
            raise GateError(f"{label} timed out; see {log.name}") from error
        except OSError as error:
            raise GateError(f"Cannot execute {label}: {error}") from error
        log.write_text(done.stdout, encoding="utf-8")
        record["returncode"] = done.returncode
        if ok:
            require(done.returncode == 0, f"{label} failed ({done.returncode}); see {log.name}")
        return done

    def git(self, source, args, label, **kwargs):
        return self.run(["git", "-c", "core.hooksPath=" + os.devnull, "-C", source, *args],
                        source, label, **kwargs).stdout.strip()


def resolved_commit(runner, source, ref, label):
    require(isinstance(ref, str) and ref and not ref.startswith("-"), "Missing/invalid source ref")
    return runner.git(source, ["rev-parse", "--verify", ref + "^{commit}"], label)


def public_tag_commit(text, tag):
    refs = dict(line.split("\t", 1)[::-1] for line in text.splitlines() if "\t" in line)
    direct = "refs/tags/" + tag
    result = refs.get(direct + "^{}", refs.get(direct))
    require(result and re.fullmatch(r"[0-9a-f]{40}", result), "Public Notes tag is missing")
    return result


def public_notes_refs(runner, work, label):
    args = ["git", "ls-remote", "--tags", SOURCE_URL, "refs/tags/notes-v*"]
    return "\n".join(sorted(runner.run(args, work, label).stdout.splitlines()))


def require_same_public_notes_refs(runner, work, expected, label):
    require(public_notes_refs(runner, work, label) == expected,
            "Public Notes tags changed during verification; repeat with the new snapshot")


def clone_release_source(runner, work, tag, commit, *, candidate_repo=None):
    require(NOTES_TAG.fullmatch(tag), "Select an explicit notes-vX.Y.Z release tag")
    require(re.fullmatch(r"[0-9a-f]{40}", commit), "A full expected source commit is required")
    refs = public_notes_refs(runner, work, "public-tags-before")
    if candidate_repo is None:
        require(public_tag_commit(refs, tag) == commit, "Public Notes tag/commit binding differs")
    else:
        require(not any(line.endswith("\trefs/tags/" + tag) for line in refs.splitlines()),
                "Notes tag is already public; use the public-tag check")
    target = tuple(int(part) for part in NOTES_TAG.fullmatch(tag)[1].split("."))
    prior_tags = []
    for line in refs.splitlines():
        name = line.split("\t")[-1].removeprefix("refs/tags/")
        match = NOTES_TAG.fullmatch(name)
        if match:
            require(tuple(map(int, match[1].split("."))) <= target,
                    "A newer public Notes release exists; do not validate an older release as current")
            if name != tag:
                prior_tags.append(name)
    source = work / "source"
    if candidate_repo is None:
        runner.run(["git", "clone", "--depth", "1", "--single-branch", "--branch", tag,
                    SOURCE_URL, source], work, "clone-public-source")
    else:
        runner.run(["git", "init", "--quiet", source], work, "init-candidate-source")
        runner.git(source, ["fetch", "--depth", "1", "--no-tags", candidate_repo.as_uri(), commit],
                   "fetch-candidate-commit")
        runner.git(source, ["checkout", "--detach", "FETCH_HEAD"], "checkout-candidate-commit")
        runner.git(source, ["-c", "tag.gpgsign=false", "tag", tag], "private-candidate-tag")
    require(resolved_commit(runner, source, "refs/tags/" + tag, "source-tag") == commit,
            "Cloned Notes tag does not resolve to the expected commit")
    require(resolved_commit(runner, source, "HEAD", "source-head") == commit,
            "Cloned source HEAD differs from selected Notes release")
    version = source_version((source / GRADLE).read_text(encoding="utf-8"))
    require(tag == version.tag, "Selected Notes tag does not match the source versionName")
    history = []
    if prior_tags:
        runner.git(source, ["fetch", "--depth", "1", "--no-tags", SOURCE_URL,
                           *["refs/tags/" + name + ":refs/tags/" + name for name in prior_tags]],
                   "fetch-public-predecessors")
    for index, name in enumerate(prior_tags):
        expected = public_tag_commit(refs, name)
        require(resolved_commit(runner, source, "refs/tags/" + name,
                                f"public-predecessor-{index}") == expected,
                "A public predecessor tag changed during verification")
        text = runner.git(source, ["show", expected + ":" + GRADLE],
                          f"public-predecessor-source-{index}")
        previous = source_version(text)
        require(previous.tag == name and previous.code < version.code,
                "Selected versionCode must exceed every already published Notes versionCode")
        history.append({"tag": name, "commit": expected, "versionCode": previous.code})
    require_same_public_notes_refs(runner, work, refs, "public-tags-after")
    if candidate_repo is None:
        runner.git(source, ["remote", "remove", "origin"], "isolate-source")
    # F-Droid's Git adapter needs origin/HEAD in its subsequent clone. A tag-only
    # detached source has no such branch; use a branch confined to this clone.
    runner.git(source, ["checkout", "-b", "notes-fdroid-probe"], "private-source-branch")
    return source, history, refs


def copy_fdroid_inputs(fdroiddata, destination):
    metadata_file = fdroiddata / "metadata" / (APP_ID + ".yml")
    require(metadata_file.is_file(), f"Missing metadata: {metadata_file}")
    require(not (fdroiddata / "metadata").is_symlink()
            and not (fdroiddata / "config").is_symlink(), "Input directories must not be symlinks")
    require((fdroiddata / "config/categories.yml").is_file(),
            "Use a fdroiddata checkout with its config/categories.yml for real lint")
    (destination / "metadata").mkdir(parents=True)
    (destination / "config").mkdir()
    copied = {}
    # lint's localized configuration loader also reads/copies referenced icons.
    # Keep the actual data resources and translations, not executable config.
    extensions = {".yml", ".yaml", ".png", ".svg", ".webp", ".jpg", ".jpeg"}
    resources = sorted(path for path in (fdroiddata / "config").rglob("*")
                       if path.is_file() and path.suffix.lower() in extensions)
    for path in [metadata_file, *resources]:
        require(path.is_file() and not path.is_symlink(), "Input must be an ordinary YAML file")
        relative = path.relative_to(fdroiddata)
        (destination / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination / relative)
        copied[str(relative)] = sha256(destination / relative)
    # Never copy config.py, credentials, signing config or repository hooks.
    (destination / "config.yml").write_text("{}\n", encoding="utf-8")
    return copied


def assert_result(runner, source, before, after, version, commit, count, label):
    require(after.get("CurrentVersion") == version.name
            and after.get("CurrentVersionCode") == version.code,
            f"{label}: current version was not detected exactly")
    builds = after.get("Builds", [])
    require(len(builds) == count, f"{label}: expected exactly {count} build entries")
    codes = [build.get("versionCode") for build in builds]
    require(len(codes) == len(set(codes)), f"{label}: duplicate build versionCode")
    target = [build for build in builds if build.get("versionCode") == version.code]
    require(len(target) == 1 and target[0].get("versionName") == version.name,
            f"{label}: missing or mismatched automatically generated build")
    require(not target[0].get("disable"), f"{label}: generated build is disabled")
    require(resolved_commit(runner, source, target[0].get("commit"), label + "-commit") == commit,
            f"{label}: generated build does not use the expected source commit")
    def invariant(data, key):
        value = data.get(key)
        # F-Droid writes a single AllowedAPKSigningKeys item as a scalar. Its
        # accepted input forms must compare equally, without relaxing the pin.
        if key == "AllowedAPKSigningKeys" and isinstance(value, str):
            return [value]
        return value
    require(all(invariant(before, key) == invariant(after, key) for key in INVARIANTS),
            f"{label}: update policy/source/signing fields changed")
    require(builds[:len(before["Builds"])] == before["Builds"],
            f"{label}: existing build recipes changed")
    return target[0]


def check_scandelete(source, build):
    from fdroidserver.common import getpaths_map
    from fdroidserver.exception import FDroidException

    paths = build.get("scandelete", [])
    require(isinstance(paths, list), "scandelete must list paths relative to the Notes source checkout")
    for path in paths:
        require(isinstance(path, str) and path.strip(), "Invalid scandelete path")
        relative = Path(path.strip())
        require(not relative.is_absolute() and ".." not in relative.parts,
                "scandelete must list paths relative to the Notes source checkout")
    try:
        getpaths_map(source, paths)
    except FDroidException as error:
        raise GateError(f"scandelete no longer matches the selected Notes source: {error}") from error


def synthetic_commit(runner, source, base, version, tag, label, timestamp):
    runner.git(source, ["checkout", "-B", "notes-fdroid-probe", base], label + "-checkout")
    path = source / GRADLE
    text = path.read_text(encoding="utf-8")
    source_version(text)  # Reject ambiguous declarations before replacement.
    text, names = re.subn(r'(?m)^(\s*versionName\s*=\s*)"[0-9]+\.[0-9]+\.[0-9]+"\s*$',
                         lambda m: m[1] + '"' + version.name + '"', text)
    text, codes = re.subn(r"(?m)^(\s*versionCode\s*=\s*)[0-9]+\s*$",
                         lambda m: m[1] + str(version.code), text)
    require(names == codes == 1, "Cannot prepare an unambiguous private synthetic version")
    path.write_text(text, encoding="utf-8")
    require(source_version(text) == version, "Synthetic source identity mismatch")
    env = dict(runner.environment, GIT_AUTHOR_NAME="Notes gate fixture",
               GIT_AUTHOR_EMAIL="notes-gate@example.invalid", GIT_COMMITTER_NAME="Notes gate fixture",
               GIT_COMMITTER_EMAIL="notes-gate@example.invalid",
               GIT_AUTHOR_DATE=f"{timestamp} +0000", GIT_COMMITTER_DATE=f"{timestamp} +0000")
    runner.git(source, ["add", "--", GRADLE], label + "-add")
    runner.git(source, ["-c", "commit.gpgsign=false", "commit", "--allow-empty", "-m",
                       "Private F-Droid update probe: " + label], label + "-commit-source", env=env)
    runner.git(source, ["tag", tag], label + "-tag")  # No --force; never replace any tag.
    return resolved_commit(runner, source, "HEAD", label + "-head")


def run_update_probes(runner, source, metadata_dir, fdroid, version, commit):
    metadata_file = metadata_dir / "metadata" / (APP_ID + ".yml")
    original = read_yaml(metadata_file)
    # Only Git transport is redirected; F-Droid sees the original public Repo
    # in both checkupdates and lint. No update/signature/recipe field is fixed.
    environment = dict(runner.environment, GIT_CONFIG_COUNT="1",
                       GIT_CONFIG_KEY_0="url." + source.as_uri() + ".insteadOf",
                       GIT_CONFIG_VALUE_0=SOURCE_URL)
    def check(label, ok=True):
        result = runner.run([fdroid, "checkupdates", "--auto", "--allow-dirty", APP_ID],
                            metadata_dir, label, env=environment, ok=ok)
        shutil.copyfile(metadata_file, runner.output / (label + ".yml"))
        return result, read_yaml(metadata_file)

    _, current = check("current")
    current_count = len(original["Builds"]) + int(original["Builds"][-1]["versionCode"] < version.code)
    current_build = assert_result(runner, source, original, current, version, commit,
                                  current_count, "current")
    check_scandelete(source, current_build)
    runner.run([fdroid, "lint", APP_ID], metadata_dir, "lint-current", env=environment)
    template, current_url = effective_reference(current, current_build)
    # Historical tag dates can exceed the current tag date. F-Droid checks only
    # five newest matching tags, so the probes must follow every copied tag.
    timestamps = runner.git(source, ["log", "--tags", "--format=%ct"], "source-times").splitlines()
    timestamp = max(int(value) for value in timestamps)

    # A newer desktop tag carries a deliberately higher Notes code. Tags filtering
    # must keep the actual Notes release selected, despite this distracting tag.
    next_version = version.next()
    synthetic_commit(runner, source, commit, next_version.next(), "v999.0.0",
                     "desktop-source", timestamp + 1)
    _, desktop = check("desktop-tag")
    require(desktop == current, "Desktop tag changed Notes update metadata")

    # The next Notes release must be generated once; no real release/tag is made.
    next_commit = synthetic_commit(runner, source, commit, next_version, next_version.tag,
                                   "next-source", timestamp + 2)
    _, following = check("next")
    next_build = assert_result(runner, source, current, following, next_version, next_commit,
                              len(current["Builds"]) + 1, "next")
    next_template, next_url = effective_reference(following, next_build)
    require(template == next_template, "Reference template changed while generating the next build")
    require_reusable_reference(template)
    require(next_url != current_url, "Next build still refers to the previous signed APK")
    runner.run([fdroid, "lint", APP_ID], metadata_dir, "lint-next", env=environment)
    _, repeated = check("repeat")
    require(repeated == following, "Repeated checkupdates changed metadata or duplicated a build")

    # Same/lower codes under a later Notes name must not create another build.
    for offset, code in enumerate((next_version.code, version.code), start=3):
        bad_name = Version(next_version.next().name, code)
        bad_tag = "notes-v" + bad_name.name
        synthetic_commit(runner, source, commit, bad_name, bad_tag,
                         "bad-code-" + str(code), timestamp + offset)
        _, bad = check("non-increasing-" + str(code))
        require(bad == following, "Non-increasing Notes versionCode produced an update")
        runner.git(source, ["tag", "--delete", bad_tag], "remove-private-bad-code-" + str(code))
        # F-Droid fetch does not prune deleted tags: remove this test-only clone
        # before the next case, not a public tag or input checkout.
        shutil.rmtree(metadata_dir / "build", ignore_errors=True)

    # With no Notes tag available F-Droid must fail, even though a desktop tag exists.
    notes_tags = runner.git(source, ["tag", "--list", "notes-v*"], "private-notes-tags").splitlines()
    for tag in notes_tags:
        runner.git(source, ["tag", "--delete", tag], "remove-private-" + tag)
    shutil.rmtree(metadata_dir / "build", ignore_errors=True)
    failed, missing = check("missing-notes-tag", ok=False)
    require(failed.returncode != 0 and "No matching tags found" in failed.stdout and missing == following,
            "Missing Notes tag was not rejected without metadata changes")
    return {"current": {"versionName": version.name, "versionCode": version.code,
                         "commit": commit, "reference": current_url},
            "next": {"versionName": next_version.name, "versionCode": next_version.code,
                      "commit": next_commit, "reference": next_url},
            "checks": ["current", "lint-current", "desktop-tag", "next", "lint-next",
                       "repeat", "equal-code", "lower-code", "missing-notes-tag"]}


class HTTPSRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        require(urllib.parse.urlsplit(newurl).scheme == "https", "Reference redirected away from HTTPS")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download_reference(url, destination):
    require(urllib.parse.urlsplit(url).scheme == "https", "Reference requires HTTPS")
    opener = urllib.request.build_opener(HTTPSRedirects())
    request = urllib.request.Request(url, headers={"User-Agent": "Magnolie-Notes-FDroid-Gate/1"})
    size = 0
    with opener.open(request, timeout=30) as response, destination.open("xb") as stream:
        require(response.status == 200, "Signed reference is not available")
        while chunk := response.read(1024 * 1024):
            size += len(chunk)
            require(size <= MAX_APK_BYTES, "Reference exceeds the APK size limit")
            stream.write(chunk)
    require(size > 0, "Empty signed reference")


def find_apksigner(explicit):
    if explicit:
        return str(Path(explicit).resolve())
    found = shutil.which("apksigner")
    if found:
        return found
    sdk = os.environ.get("ANDROID_SDK_ROOT") or os.environ.get("ANDROID_HOME")
    if sdk:
        candidates = sorted((Path(sdk) / "build-tools").glob("*/apksigner"),
                            key=lambda p: tuple(int(n) for n in re.findall(r"\d+", p.parent.name)))
        if candidates:
            return str(candidates[-1])
    raise GateError("apksigner is required for the actual signed reference")


def verify_reference(runner, apk, version, apksigner, *, approved_sha256):
    digest = sha256(apk)
    require(digest == approved_sha256,
            "Downloaded F-Droid reference differs from the approved APK SHA-256")
    output = runner.run([apksigner, "verify", "--verbose", "--print-certs", apk],
                        apk.parent, "reference-apksigner").stdout
    # Build Tools 37 uses 'V2 Signer:'; older supported tools use 'Signer #1'.
    certs = re.findall(r"(?m)^.*(?:Signer(?: #\d+)?)[ :]+certificate SHA-256 digest: ([0-9a-fA-F]{64})\s*$", output)
    require(certs and set(value.lower() for value in certs) == {SIGNER},
            "Signed reference does not have the preserved Notes certificate")
    from androguard.core.apk import APK
    from loguru import logger
    logger.disable("androguard")
    parsed = APK(str(apk))
    require(parsed.get_package() == APP_ID
            and parsed.get_androidversion_name() == version.name
            and str(parsed.get_androidversion_code()) == str(version.code),
            "Signed reference applicationId/versionName/versionCode differs from the Notes tag")
    return {"sha256": digest, "size": apk.stat().st_size, "certificate_sha256": SIGNER,
            "applicationId": APP_ID, "versionName": version.name, "versionCode": version.code}


def tool_identity(fdroid):
    import fdroidserver
    root = Path(fdroidserver.__file__).parent
    return {"executable": str(fdroid), "executable_sha256": sha256(fdroid),
            "distribution_version": importlib.metadata.version("fdroidserver"),
            "source_sha256": {name: sha256(root / name) for name in
                              ("checkupdates.py", "common.py", "metadata.py", "lint.py")}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fdroiddata", required=True, type=Path,
                        help="Reviewed fdroiddata checkout with candidate metadata and complete config/ data resources")
    parser.add_argument("--tag", required=True)
    parser.add_argument("--commit", required=True, help="Exact Notes source commit (40 hex digits)")
    parser.add_argument("--candidate-repo", type=Path,
                        help="Check an unpublished Notes tag using this local Git repository")
    parser.add_argument("--approved-apk-sha256", required=True,
                        help="Same approved signed APK SHA-256 for the pre-tag and public-tag checks")
    parser.add_argument("--output", required=True, type=Path, help="New directory for actual logs and result.json")
    parser.add_argument("--apksigner", help="Existing Android SDK apksigner executable")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[a-f0-9]{64}", args.approved_apk_sha256):
        parser.error("--approved-apk-sha256 must be 64 lowercase hex digits")
    output = args.output.resolve()
    try:
        output.mkdir(parents=True, exist_ok=False)
    except OSError as error:
        print(f"F-Droid update gate rejected: new output directory required: {error}", file=sys.stderr)
        return 2
    runner = Runner(output)
    report = {"passed": False, "scope": "F-Droid update metadata and current signed reference",
              "mode": "pre-tag" if args.candidate_repo is not None else "public-tag",
              "tag": args.tag, "expected_commit": args.commit, "commands": runner.commands,
              "approved_apk_sha256": args.approved_apk_sha256,
              "not_verified": ["prebuild execution and full scanner run", "reproducible APK build",
                               "installed upgrade", "upstream merge and catalogue publication"]}
    input_hashes = {}
    fdroiddata = args.fdroiddata.resolve()
    try:
        fdroid = Path(sys.executable).with_name("fdroid")
        require(fdroid.is_file(), "Run with the Python from the fdroidserver virtual environment")
        report["tool"] = tool_identity(fdroid)
        report["tool"]["cli_version"] = runner.run([fdroid, "--version"], output, "fdroid-version").stdout.strip()
        with tempfile.TemporaryDirectory(prefix="magnolie-fdroid-gate-") as temporary:
            work = Path(temporary)
            metadata_dir = work / "fdroiddata"
            input_hashes = copy_fdroid_inputs(fdroiddata, metadata_dir)
            report["input_sha256"] = input_hashes
            metadata_file = metadata_dir / "metadata" / (APP_ID + ".yml")
            original = read_yaml(metadata_file)
            require(NOTES_TAG.fullmatch(args.tag), "Select an explicit notes-vX.Y.Z release tag")
            # Basic policy errors are reported before a network clone. The source
            # version/code itself is read exclusively from the verified commit below.
            require(original.get("Repo") == SOURCE_URL, "Unexpected public source repository")
            candidate_repo = args.candidate_repo.resolve() if args.candidate_repo is not None else None
            source, history, public_refs = clone_release_source(runner, work, args.tag, args.commit,
                                                                candidate_repo=candidate_repo)
            report["public_predecessors"] = history
            version = source_version((source / GRADLE).read_text(encoding="utf-8"))
            require(args.tag == version.tag, "Selected Notes tag does not match the source versionName")
            validate_metadata(original, version)
            report["probes"] = run_update_probes(runner, source, metadata_dir, fdroid, version, args.commit)
            apk = work / "reference.apk"
            download_reference(report["probes"]["current"]["reference"], apk)
            report["reference"] = verify_reference(runner, apk, version, find_apksigner(args.apksigner),
                                                   approved_sha256=args.approved_apk_sha256)
        require(all(sha256(fdroiddata / path) == digest for path, digest in input_hashes.items()),
                "Input metadata/configuration changed while the gate was running")
        require_same_public_notes_refs(runner, output, public_refs, "public-tags-final")
        report["passed"] = True
    except Exception as error:
        report["error"] = str(error)
        print(f"F-Droid update gate rejected: {error}", file=sys.stderr)
    finally:
        if input_hashes:
            report["inputs_unchanged"] = all((fdroiddata / path).is_file()
                                            and sha256(fdroiddata / path) == digest
                                            for path, digest in input_hashes.items())
            if not report["inputs_unchanged"]:
                report["passed"] = False
        (output / "result.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if report["passed"]:
        print("F-Droid update metadata and signed reference passed; build/upgrade/catalogue remain separate.")
    print(f"Evidence: {output / 'result.json'}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
