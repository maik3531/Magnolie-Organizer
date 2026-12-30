import hashlib
import importlib.util
import io
import json
from pathlib import Path
import zipfile

import pytest


def load_tool():
    path = Path(__file__).resolve().parents[1] / "werkzeuge/account_runtime.py"
    spec = importlib.util.spec_from_file_location("account_runtime", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cached_providers(tmp_path, monkeypatch):
    tool = load_tool()
    cache = tmp_path / "cache"
    cache.mkdir()
    oauth = b"// Original provider authentication, not implemented by Magnolie.\n"
    specifications = {}
    for name, addon_id in (("tbsync", "tbsync@jobisoft.de"), ("eas", "eas4tbsync@jobisoft.de")):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr("manifest.json", json.dumps({"version": "5.0.0", "name": "Upstream",
                "browser_specific_settings": {"gecko": {"id": addon_id,
                    "strict_min_version": "153.0", "strict_max_version": "157.*"}}}))
            archive.writestr("background.mjs", 'async function openManagerTab() {\n  if (await focusManagerTab()) return;\n  await browser.tabs.create({ url: "manager/manager.html" });\n}\nasync function focusManagerTab() {\n  const id = await getManagerTabId();\n  return id !== null;\n}\n')
            archive.writestr("modules/eas-provider.mjs", 'const config = { setupPath: "dialogs/setup/setup.html" };')
            archive.writestr("modules/eas/oauth.mjs", oauth)
        data = stream.getvalue()
        digest = hashlib.sha256(data).hexdigest()
        (cache / digest).write_bytes(data)
        specifications[name] = {"id": addon_id, "version": "5.0.0", "sha256": digest, "url": "https://example.invalid/unused"}
    tool.COMPONENTS = {**tool.COMPONENTS, **specifications}
    monkeypatch.setattr(tool.urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(AssertionError("Cached components must be reused")))
    return tool, cache, specifications, oauth


def test_provider_stage_preserves_direct_zip_creator(tmp_path, monkeypatch):
    tool, cache, specifications, _ = cached_providers(tmp_path, monkeypatch)

    def build(default):
        class LocalZip:
            ZipFile = zipfile.ZipFile
            ZIP_DEFLATED = zipfile.ZIP_DEFLATED

            @staticmethod
            def ZipInfo(*args, **kwargs):
                info = zipfile.ZipInfo(*args, **kwargs)
                info.create_system = default
                return info

        stage = tmp_path / str(default)
        stage.mkdir()
        with monkeypatch.context() as patch:
            patch.setattr(tool, "zipfile", LocalZip)
            paths = tool._stage_extensions(stage, cache)
        assert len(paths) == 2
        assert {p.name for p in paths} == {specifications[k]["id"] + ".xpi" for k in ("tbsync", "eas")}
        return {p.name: p.read_bytes() for p in paths}

    windows, unix = build(0), build(3)
    assert windows == unix
    for data in windows.values():
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            assert {entry.create_system for entry in archive.infolist()} == {3}


def test_control_adapter_preserves_provider_authentication(tmp_path, monkeypatch):
    tool, cache, specifications, oauth = cached_providers(tmp_path, monkeypatch)
    output = tmp_path / "output"
    output.mkdir()
    tool.prepare_extensions(output, cache)
    first = {}
    for name, spec in specifications.items():
        path = output / "magnolie-extensions" / (spec["id"] + ".xpi")
        first[name] = path.read_bytes()
        with zipfile.ZipFile(path) as archive:
            assert archive.read("modules/eas/oauth.mjs") == oauth
            manifest = json.loads(archive.read("manifest.json"))
            assert "Magnolie integration" in manifest["name"]
            assert manifest["version"] == ("5.0.0.11" if name == "tbsync" else "5.0.0.2")
            assert manifest["browser_specific_settings"]["gecko"]["strict_max_version"] == "158.*"
            assert "MAGNOLIE-CHANGES.txt" in archive.namelist()
    tool.prepare_extensions(output, cache)
    for name, spec in specifications.items():
        assert (output / "magnolie-extensions" / (spec["id"] + ".xpi")).read_bytes() == first[name]


def test_download_rejects_changed_bytes_and_cleans_partial_file(tmp_path, monkeypatch):
    tool = load_tool()
    monkeypatch.setattr(tool.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"changed download"))
    try:
        tool.cached_download({"sha256": "0" * 64, "url": "https://example.invalid/component"}, tmp_path)
    except ValueError as error:
        assert "checksum" in str(error)
    else:
        raise AssertionError("An unverified component was accepted")
    assert list(tmp_path.iterdir()) == []



def synthetic_runtime(tmp_path, monkeypatch):
    tool, cache, providers, _ = cached_providers(tmp_path, monkeypatch)
    installer = b"synthetic installer"
    digest = hashlib.sha256(installer).hexdigest()
    (cache / digest).write_bytes(installer)
    tool.COMPONENTS["thunderbird"]["sha256"] = digest
    version = tool.COMPONENTS["thunderbird"]["version"]
    ini = (f"\ufeff[App]\r\nName=Thunderbird\r\nID={{3550f703-e582-4d05-9a08-453d09bdfdc6}}\r\n"
           f";Version=ignored\r\nVersion={version}\r\nBuildID=20261019221403\r\n"
           "[Gecko]\r\nVersion=ignored\r\n").encode()

    def extract(command, **kwargs):
        assert command[-1] == str(cache / digest)
        core = Path(command[3][2:]) / "core"
        core.mkdir()
        (core / "thunderbird.exe").write_bytes(b"synthetic")
        (core / "application.ini").write_bytes(ini)

    monkeypatch.setattr(tool.subprocess, "run", extract)
    return tool, cache, providers, ini


def test_inventory_uses_closed_archives_and_checked_application(tmp_path, monkeypatch):
    tool, cache, specs, ini = synthetic_runtime(tmp_path, monkeypatch)
    output = tmp_path / "runtime"
    first = tool.prepare(output, cache, "fake-7z")
    assert set(first) == {"thunderbird", "tbsync", "eas"}
    assert first["thunderbird"] == {
        "id": "{3550f703-e582-4d05-9a08-453d09bdfdc6}", "name": "Thunderbird",
        "version": tool.COMPONENTS["thunderbird"]["version"], "build_id": "20261019221403"}
    for name, suffix in (("tbsync", ".11"), ("eas", ".2")):
        spec = specs[name]
        path = output / "magnolie-extensions" / (spec["id"] + ".xpi")
        data = path.read_bytes()
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            manifest = json.loads(archive.read("manifest.json"))
        assert manifest["version"] == spec["version"] + suffix
        assert first[name] == {"id": spec["id"], "version": manifest["version"],
                               "strict_min_version": "153.0", "strict_max_version": "158.*",
                               "sha256": hashlib.sha256(data).hexdigest()}
        assert first[name]["sha256"] != spec["sha256"]

    marker = output / "runtime.json"
    assert json.loads(marker.read_bytes()) == tool.COMPONENTS
    assert set(p.name for p in output.iterdir()) == {
        "runtime.json", "application.ini", "thunderbird.exe",
        "magnolie-extensions", "MAGNOLIE-NOTICES.txt"}

    def snapshot():
        return {p.relative_to(output): p.read_bytes() for p in output.rglob("*") if p.is_file()}

    before = snapshot()
    assert tool.prepare(output, cache, "fake-7z") == first
    assert snapshot() == before
    (output / "application.ini").write_bytes(ini.replace(b"20261019221403", b"00000000000001"))
    refreshed = tool.prepare(output, cache, "fake-7z")
    assert refreshed == {**first, "thunderbird": {**first["thunderbird"], "build_id": "00000000000001"}}
    assert marker.read_bytes() == before[Path("runtime.json")]


@pytest.mark.parametrize("case", ["id", "upstream", "range", "missing", "ambiguous",
                                  "duplicate-key", "oversize", "bad-zip", "bad-utf8"])
def test_inventory_rejects_ambiguous_or_unintegrated_provider(tmp_path, monkeypatch, case):
    tool, cache, specs, _ = cached_providers(tmp_path, monkeypatch)
    stage = tmp_path / "stage"
    stage.mkdir()
    tool._stage_extensions(stage, cache)
    path = stage / (specs["eas"]["id"] + ".xpi")
    with zipfile.ZipFile(path) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    gecko = manifest["browser_specific_settings"]["gecko"]
    if case == "id":
        gecko["id"] = specs["tbsync"]["id"]
    if case == "upstream":
        manifest["version"] = specs["eas"]["version"]
    if case == "range":
        gecko["strict_max_version"] = "157.*"
    if case == "missing":
        del gecko["strict_min_version"]
    payload = json.dumps(manifest).encode()
    if case == "duplicate-key":
        payload = b'{"version":"upstream",' + payload[1:]
    if case == "oversize":
        payload += b" " * (256 * 1024)
    if case == "bad-utf8":
        payload += b"\xff"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("manifest.json", payload)
        if case == "ambiguous":
            archive.writestr("Manifest.json", payload)
    if case == "bad-zip":
        path.write_bytes(b"broken")
    assert tool._provider_set_inventory(stage) is None


@pytest.mark.parametrize("existing", [False, True], ids=["fresh", "refresh"])
def test_incomplete_inventory_stops_before_publication(tmp_path, monkeypatch, capsys, existing):
    import sys
    tool, cache, _, _ = synthetic_runtime(tmp_path, monkeypatch)
    output = tmp_path / "runtime"
    if existing:
        tool.prepare(output, cache, "fake-7z")
        capsys.readouterr()
    marker = output / "runtime.json"
    old_marker = marker.read_bytes() if existing else None
    monkeypatch.setattr(sys, "argv", ["account_runtime.py", "--output", str(output),
                                     "--cache", str(cache), "--seven-zip", "fake-7z"])

    def snapshot():
        return {p.relative_to(tmp_path): p.read_bytes() if p.is_file() else None
                for p in tmp_path.rglob("*")}

    before = snapshot()
    observe = tool._provider_inventory
    stages = []

    def unavailable(stage, name):
        if name == "eas":
            stages.append(stage)
            raise OSError("synthetic observation failure")
        return observe(stage, name)

    with monkeypatch.context() as fault:
        fault.setattr(tool, "_provider_inventory", unavailable)
        fault.setattr(tool, "_publish_extensions", lambda *args: pytest.fail("premature publication"))
        with pytest.raises(SystemExit, match="inventory incomplete") as failure:
            tool.main()
        assert failure.value.code == "Account runtime inventory incomplete."
    assert not capsys.readouterr().out
    stage, = stages
    assert not stage.exists() and not list(tmp_path.glob("magnolie-account-runtime-*"))
    assert output.exists() == existing and snapshot() == before
    assert (marker.read_bytes() if marker.exists() else None) == old_marker

    tool.prepare(output, cache, "fake-7z")
    assert json.loads((output / "runtime.json").read_bytes()) == tool.COMPONENTS
    (output / "application.ini").write_bytes(b"[App]\n")
    with pytest.raises(ValueError, match="application.ini"):
        tool.prepare(output, cache, "fake-7z")
    assert not list(output.glob("magnolie-providers-*"))


@pytest.mark.parametrize("existing", [False, True], ids=["fresh", "refresh"])
@pytest.mark.parametrize("case", ["valid", "wrong-version", "missing-version", "duplicate-version",
                                  "missing-ini", "wrong-name", "wrong-id", "short-build", "unicode-build"])
def test_runtime_checks_application_before_adapters(tmp_path, monkeypatch, existing, case):
    tool, cache, _, ini = synthetic_runtime(tmp_path, monkeypatch)
    output = tmp_path / "runtime"
    if existing:
        tool.prepare(output, cache, "fake-7z")
    version = b"Version=" + tool.COMPONENTS["thunderbird"]["version"].encode()
    data = {
        "valid": ini.replace(b"20261019221403", b"00000000000000"),
        "wrong-version": ini.replace(version, b"Version=153.0"),
        "missing-version": ini.replace(version, b""),
        "duplicate-version": ini.replace(version, version + b"\r\n" + version),
        "missing-ini": None,
        "wrong-name": ini.replace(b"Name=Thunderbird", b"Name=Other"),
        "wrong-id": ini.replace(b"3550f703", b"3550f704"),
        "short-build": ini.replace(b"20261019221403", b"2026101922140"),
        "unicode-build": ini.replace(b"20261019221403", "2026101922140\u0663".encode()),
    }[case]

    def install_ini(core):
        path = core / "application.ini"
        if data is None:
            path.unlink()
        else:
            path.write_bytes(data)

    if existing:
        install_ini(output)
    else:
        extract = tool.subprocess.run

        def unpack(command, **kwargs):
            extract(command, **kwargs)
            install_ini(Path(command[3][2:]) / "core")

        monkeypatch.setattr(tool.subprocess, "run", unpack)

    calls = []
    prepare_extensions = tool.prepare_extensions

    def observed(core, cache):
        calls.append(core)
        return prepare_extensions(core, cache)

    monkeypatch.setattr(tool, "prepare_extensions", observed)
    if case == "valid":
        tool.prepare(output, cache, "fake-7z")
        assert len(calls) == 1
        assert (output / "application.ini").read_bytes() == data
        return

    def snapshot():
        return {p.relative_to(tmp_path): p.read_bytes() if p.is_file() else None
                for p in tmp_path.rglob("*")}

    before = snapshot()
    with pytest.raises(ValueError, match=r"application\.ini"):
        tool.prepare(output, cache, "fake-7z")
    assert not calls
    assert snapshot() == before


@pytest.mark.parametrize("existing", [False, True], ids=["fresh", "refresh"])
@pytest.mark.parametrize("failure", ["eas", "notices"])
def test_runtime_stages_both_providers_before_publication(tmp_path, monkeypatch, existing, failure):
    tool, cache, providers, _ = synthetic_runtime(tmp_path, monkeypatch)
    output = tmp_path / "runtime"
    target = output / "magnolie-extensions"
    notices = output / "MAGNOLIE-NOTICES.txt"
    foreign = target / (providers["tbsync"]["id"] + ".tmp")

    def snapshot():
        return {path.relative_to(tmp_path): path.read_bytes() if path.is_file() else None
                for path in tmp_path.rglob("*")}

    if existing:
        tool.prepare(output, cache, "fake-7z")
        foreign.write_bytes(b"unrelated temporary file")
        (output / "keep.txt").write_bytes(b"unrelated")
    before = snapshot()
    read = Path.read_bytes
    write = Path.write_text

    def adapter(path):
        if path.name == "tbsync-managed.mjs":
            return read(path) + b"\n// changed adapter\n"
        if failure == "eas" and path.name == "eas-managed.mjs":
            raise OSError("synthetic EAS read failure")
        return read(path)

    def write_notice(path, *args, **kwargs):
        if path.name == notices.name:
            raise OSError("synthetic notice write failure")
        return write(path, *args, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(Path, "read_bytes", adapter)
        if failure == "notices":
            fault.setattr(Path, "write_text", write_notice)
        with pytest.raises(OSError, match="synthetic .* failure"):
            tool.prepare(output, cache, "fake-7z")

    assert snapshot() == before
    tool.prepare(output, cache, "fake-7z")
    assert json.loads((output / "runtime.json").read_text(encoding="utf-8")) == tool.COMPONENTS
    text = notices.read_text(encoding="utf-8")
    assert "locally integrated variants (MPL-2.0)" in text
    for name, spec in providers.items():
        with zipfile.ZipFile(target / (spec["id"] + ".xpi")) as archive:
            assert f"modules/{name}-managed.mjs" in archive.namelist()
            assert b"MPL-2.0" in archive.read("MAGNOLIE-CHANGES.txt")
    if existing:
        assert snapshot() == before
    else:
        foreign.write_bytes(b"unrelated temporary file")
    ready = snapshot()
    tool.prepare(output, cache, "fake-7z")
    assert snapshot() == ready


@pytest.mark.parametrize("failure", ["eas", "notices"])
@pytest.mark.parametrize("missing", [None, "tbsync", "eas", "both"])
def test_provider_replace_failure_restores_output(tmp_path, monkeypatch, failure, missing):
    tool, cache, providers, _ = cached_providers(tmp_path, monkeypatch)
    output = tmp_path / "output"
    output.mkdir()
    target = output / "magnolie-extensions"
    paths = {name: target / (spec["id"] + ".xpi") for name, spec in providers.items()}
    paths["notices"] = output / "MAGNOLIE-NOTICES.txt"
    if missing != "both":
        target.mkdir()
        (target / "tbsync@jobisoft.de.tmp").write_bytes(b"foreign")
    for name, path in paths.items():
        if name != missing and (missing != "both" or name == "notices"):
            path.write_bytes(b"old " + name.encode())
    (output / "MAGNOLIE-NOTICES.txt.tmp").write_bytes(b"foreign")

    def snapshot():
        return {p.relative_to(output): p.read_bytes() if p.is_file() else None
                for p in output.rglob("*")}

    before = snapshot()
    replace = tool.os.replace

    def fail(source, dest):
        if dest == paths[failure]:
            assert paths["tbsync"].read_bytes().startswith(b"PK")
            if failure == "notices":
                assert paths["eas"].read_bytes().startswith(b"PK")
            raise OSError("synthetic replace failure")
        return replace(source, dest)

    with monkeypatch.context() as fault:
        fault.setattr(tool.os, "replace", fail)
        with pytest.raises(OSError, match="synthetic replace failure"):
            tool.prepare_extensions(output, cache)
    assert snapshot() == before
    tool.prepare_extensions(output, cache)
    assert all(path.is_file() for path in paths.values())
    assert not list(output.glob("magnolie-providers-*"))


@pytest.mark.parametrize("change", ["write", "same-bytes", "missing", "restore-error", "backup"])
def test_provider_rollback_keeps_conflicts_and_backup(tmp_path, monkeypatch, change):
    tool, cache, providers, _ = cached_providers(tmp_path, monkeypatch)
    output = tmp_path / "output"
    target = output / "magnolie-extensions"
    target.mkdir(parents=True)
    first, second = [target / (providers[name]["id"] + ".xpi") for name in ("tbsync", "eas")]
    first.write_bytes(b"first original")
    second.write_bytes(b"second original")
    replace = tool.os.replace
    observed = {}

    def fail(source, dest):
        if dest == output / "MAGNOLIE-NOTICES.txt":
            if change == "write":
                second.write_bytes(b"foreign edit")
            elif change == "same-bytes":
                other = output / "other"
                tool.shutil.copy2(second, other)
                replace(other, second)
            elif change == "missing":
                second.unlink()
            elif change == "backup":
                (source.parent / (second.name + ".old")).write_bytes(b"damaged")
            if second.exists():
                observed["bytes"] = second.read_bytes()
                observed["identity"] = second.stat()
            (source.parent / "foreign.tmp").write_bytes(b"unrelated")
            raise OSError("synthetic notice replace failure")
        if change == "restore-error" and dest == second and "bytes" in observed:
            raise OSError("synthetic restore failure")
        return replace(source, dest)

    monkeypatch.setattr(tool.os, "replace", fail)
    with pytest.raises(RuntimeError, match="rollback incomplete") as caught:
        tool.prepare_extensions(output, cache)
    assert "synthetic notice replace failure" in str(caught.value.__cause__)
    assert first.read_bytes() == b"first original"
    if change == "missing":
        assert not second.exists()
    else:
        assert second.read_bytes() == observed["bytes"]
        assert tool.os.path.samestat(second.stat(), observed["identity"])
    stage, = output.glob("magnolie-providers-*")
    assert str(stage) in str(caught.value)
    assert (stage / "foreign.tmp").read_bytes() == b"unrelated"
    assert (stage / (second.name + ".old")).read_bytes() == (b"damaged" if change == "backup" else b"second original")
    with pytest.raises(RuntimeError, match="Unresolved provider staging"):
        tool.prepare_extensions(output, cache)


@pytest.mark.parametrize("failure", ["link", "late"])
def test_provider_backup_and_uncertain_publication(tmp_path, monkeypatch, failure):
    tool, cache, providers, _ = cached_providers(tmp_path, monkeypatch)
    output = tmp_path / "output"
    target = output / "magnolie-extensions"
    target.mkdir(parents=True)
    first, second = [target / (providers[name]["id"] + ".xpi") for name in ("tbsync", "eas")]
    first.write_bytes(b"original one")
    second.write_bytes(b"original two")
    link, replace = tool.os.link, tool.os.replace

    def fail_link(source, dest):
        if source == second:
            raise OSError("no hard links")
        return link(source, dest)

    def late_error(source, dest):
        replace(source, dest)
        if dest == second:
            raise OSError("lost completion")

    if failure == "link":
        monkeypatch.setattr(tool.os, "link", fail_link)
        with pytest.raises(OSError, match="no hard links"):
            tool.prepare_extensions(output, cache)
        assert second.read_bytes() == b"original two"
        assert not list(output.glob("magnolie-providers-*"))
    else:
        monkeypatch.setattr(tool.os, "replace", late_error)
        with pytest.raises(RuntimeError, match="rollback incomplete"):
            tool.prepare_extensions(output, cache)
        stage, = output.glob("magnolie-providers-*")
        assert (stage / (second.name + ".old")).read_bytes() == b"original two"
        assert second.read_bytes().startswith(b"PK")
    assert first.read_bytes() == b"original one"


@pytest.mark.parametrize("available", [True, False])
def test_cli_reports_only_complete_component_inventory(tmp_path, monkeypatch, capsys, available):
    import sys
    tool, cache, _, _ = synthetic_runtime(tmp_path, monkeypatch)
    output = tmp_path / "output"
    monkeypatch.setattr(sys, "argv", ["account_runtime.py", "--output", str(output),
                                     "--cache", str(cache), "--seven-zip", "fake-7z"])
    if not available:
        monkeypatch.setattr(tool, "_provider_set_inventory", lambda stage: None)
        with pytest.raises(SystemExit, match="inventory incomplete"):
            tool.main()
    else:
        tool.main()
    prefix = "ACCOUNT_RUNTIME_INVENTORY "
    lines = [line[len(prefix):] for line in capsys.readouterr().out.splitlines() if line.startswith(prefix)]
    if not available:
        assert not lines
        return
    record, = lines
    assert str(output) not in record and str(cache) not in record
    assert record == json.dumps(json.loads(record), sort_keys=True)
    assert json.loads(record) == tool.prepare(output, cache, "fake-7z")


@pytest.fixture
def bridge_cli(tmp_path, monkeypatch):
    import sys
    tool = load_tool()
    folder = tmp_path / "thunderbird"
    folder.mkdir()
    source = Path(__file__).resolve().parents[1] / "app" / "thunderbird"
    build = tmp_path / "build"
    staged = build / "app" / "thunderbird"
    staged.mkdir(parents=True)
    monkeypatch.setattr(tool, "__file__", str(build / "werkzeuge" / "account_runtime.py"))
    for name in ("manifest.json", "background.js", "api.js", "schema.json"):
        data = (source / name).read_bytes()
        (folder / name).write_bytes(data)
        (staged / name).write_bytes(data)
    monkeypatch.setattr(sys, "argv", ["account_runtime.py", "--output", str(tmp_path / "account-runtime"),
                                     "--bridge-dir", str(folder), "--seven-zip", "fake-7z"])
    monkeypatch.setattr(tool, "prepare", lambda *args: pytest.fail("unexpected prepare"))
    return tool, folder


@pytest.mark.parametrize("case", ["missing", "extra", "empty", "large", "large_manifest", "duplicate",
                                  "id", "version", "minimum", "maximum", "background", "schema", "script"])
def test_bridge_rejected_before_prepare(bridge_cli, capsys, case):
    tool, folder = bridge_cli
    path = folder / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8-sig"))
    gecko = manifest["browser_specific_settings"]["gecko"]
    api = manifest["experiment_apis"]["magnolie"]
    if case == "missing":
        (folder / "api.js").unlink()
    elif case == "extra":
        (folder / "other.js").touch()
    elif case in ("empty", "large"):
        (folder / "schema.json").write_bytes(b"" if case == "empty" else b"x" * (1024 * 1024 + 1))
    elif case == "large_manifest":
        path.write_bytes(path.read_bytes().ljust(256 * 1024 + 1))
    elif case == "duplicate":
        path.write_text(json.dumps(manifest).replace('"gecko": {', '"gecko": {"id":"other",'), encoding="utf-8")
    else:
        target, key = {"id": (gecko, "id"), "version": (manifest, "version"),
                       "minimum": (gecko, "strict_min_version"), "maximum": (gecko, "strict_max_version"),
                       "background": (manifest["background"], "scripts"), "schema": (api, "schema"),
                       "script": (api["parent"], "script")}[case]
        target[key] = None if case == "maximum" else "unexpected"
        path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(SystemExit, match="Bridge inventory incomplete"):
        tool.main()
    assert "ACCOUNT_RUNTIME_INVENTORY" not in capsys.readouterr().out


@pytest.mark.parametrize("case", ["version", "same_size", "source_only"])
def test_bridge_requires_build_source_before_prepare(bridge_cli, capsys, case):
    tool, folder = bridge_cli
    source = Path(tool.__file__).resolve().parents[1] / "app/thunderbird"
    if case == "version":
        path = folder / "manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8-sig"))
        prefix, patch = manifest["version"].rsplit(".", 1)
        manifest["version"] = f"{prefix}.{int(patch) + 1}"
        path.write_text(json.dumps(manifest), encoding="utf-8")
    else:
        path = (source if case == "source_only" else folder) / "api.js"
        data = bytearray(path.read_bytes())
        data[-1] ^= 1
        path.write_bytes(data)
    with pytest.raises(SystemExit, match="Bridge inventory differs from build source"):
        tool.main()
    assert "ACCOUNT_RUNTIME_INVENTORY" not in capsys.readouterr().out


@pytest.mark.parametrize("case", ["current", "next", "changed"])
def test_bridge_report(bridge_cli, monkeypatch, capsys, case):
    tool, folder = bridge_cli
    path = folder / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8-sig"))
    if case == "next":
        prefix, patch = manifest["version"].rsplit(".", 1)
        manifest["version"] = f"{prefix}.{int(patch) + 1}"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        source = Path(tool.__file__).resolve().parents[1] / "app/thunderbird"
        (source / path.name).write_bytes(path.read_bytes())

    def prepare(*args):
        if case == "changed":
            (folder / "api.js").write_bytes(b"changed")
        return {"existing": True}

    monkeypatch.setattr(tool, "prepare", prepare)
    if case == "changed":
        with pytest.raises(SystemExit, match="Bridge inventory changed"):
            tool.main()
        assert "ACCOUNT_RUNTIME_INVENTORY" not in capsys.readouterr().out
        return
    tool.main()
    parts = {p.name: {"size": p.stat().st_size, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
             for p in folder.iterdir()}
    bridge = {"id": "magnolie-bridge@magnolie-organizer.org", "version": manifest["version"],
              "strict_min_version": "140.0", "strict_max_version": None, "parts": parts}
    expected = json.dumps({"existing": True, "bridge": bridge}, sort_keys=True)
    assert capsys.readouterr().out == "ACCOUNT_RUNTIME_INVENTORY " + expected + "\n"
