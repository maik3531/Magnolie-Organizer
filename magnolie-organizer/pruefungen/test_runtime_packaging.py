"""Real source bytes in isolated install/source fixtures; never build a product."""

import base64
import gzip
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tarfile

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "werkzeuge"))
from release_sources import audit_binary, source_files, sync_contracts
from runtime_pruefen import composition_policy
from phone_features import stage

MANDATORY = ["test_recurrence.py", "test_recurrence_oracle.py",
             "test_recurrence_integration.py", "test_recurrence_timezones.py", "test_places.py",
             "test_places_process.py", "test_place_preferences.py", "test_place_host.py", "test_place_bridge.py"]
CONTRACTS = ["recurrence-integration.json", "recurrence-timezones.json"]


def install_modules(kind):
    if kind == "deb":
        text = (ROOT / "debian/install").read_text()
        return set(re.findall(r"^bin/(magnolie_[\w]+\.py)\s+usr/bin$", text, re.M))
    if kind == "rpm":
        text = (ROOT / "rpm/magnolie-organizer.spec").read_text()
        return set(re.findall(r"^install -Dpm 0644 bin/(magnolie_[\w]+\.py) %\{buildroot\}%\{_bindir\}/\1$", text, re.M))
    if kind == "appimage":
        text = (ROOT / "werkzeuge/appimage_bauen.sh").read_text()
        return set(re.findall(r'^install -m 0644 "\$WURZEL/bin/(magnolie_[\w]+\.py)" "\$APPDIR/usr/bin/\1"$', text, re.M))
    manifest = json.loads((ROOT / "flatpak/io.gitlab.maik3531.MagnolieOrganizer.json").read_text())
    commands = [value for value in manifest["modules"][-1]["build-commands"]
                if value.startswith("install -m 0644 bin/") and value.endswith(" /app/bin/")]
    return set(re.findall(r"bin/(magnolie_[\w]+\.py)", "\n".join(commands)))


def environment(tmp_path):
    result = os.environ.copy()
    for name in ("HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
        path = tmp_path / name.lower()
        path.mkdir(parents=True, exist_ok=True)
        result[name] = str(path)
    result.update(TMPDIR=str(tmp_path), DISPLAY="", WAYLAND_DISPLAY="",
                  DBUS_SESSION_BUS_ADDRESS="unix:path=" + str(tmp_path / "no-session-bus"),
                  PYTHONDONTWRITEBYTECODE="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    return result


def install_web_files(kind):
    if kind == 'deb':
        names = re.findall(r'^web/([^/\s]+)\s+usr/share/magnolie-organizer/web$', (ROOT / 'debian/install').read_text(), re.M)
        return {ROOT / 'web' / name for name in names}
    if kind == 'rpm':
        text = (ROOT / 'rpm/magnolie-organizer.spec').read_text().replace('\\\n', ' ')
        files = set()
        for line in text.splitlines():
            if line.startswith('install -pm 0644 ') and line.rstrip().endswith('%{buildroot}%{_datadir}/%{name}/web/'):
                for token in shlex.split(line)[3:-1]:
                    if token.startswith('web/'):
                        files.update(ROOT.glob(token))
        return files
    if kind == 'flatpak':
        manifest = json.loads((ROOT / 'flatpak/io.gitlab.maik3531.MagnolieOrganizer.json').read_text())
        assert 'cp -a web/. /app/share/magnolie-organizer/web/' in manifest['modules'][-1]['build-commands']
    else:
        assert 'cp -a "$WURZEL/web/." "$APPDIR/usr/share/magnolie-organizer/web/"' in (ROOT / 'werkzeuge/appimage_bauen.sh').read_text()
    return {path for path in (ROOT / 'web').iterdir() if path.is_file()}


@pytest.mark.parametrize('kind,prefix', [('deb', 'usr'), ('rpm', 'usr'), ('flatpak', 'app'), ('appimage', 'AppDir/usr')])
def test_installed_flags_and_or6_work_from_the_declared_payload(kind, prefix, tmp_path):
    bindir = tmp_path / prefix / 'bin'
    webdir = tmp_path / prefix / 'share/magnolie-organizer/web'
    bindir.mkdir(parents=True); webdir.mkdir(parents=True)
    for name in install_modules(kind):
        shutil.copyfile(ROOT / 'bin' / name, bindir / name)
    shutil.copyfile(ROOT / 'bin/magnolie-organizer', bindir / 'magnolie-organizer')
    webfiles = install_web_files(kind)
    for name in ('country-flags.png', 'country-flags-LICENSE.txt', 'qr-decoder.js', 'qr-decoder-LICENSE.txt', 'qr-dialog.js', 'qr-dialog.css'):
        source = ROOT / 'web' / name
        assert source in webfiles, (kind, name)
        shutil.copyfile(source, webdir / name)
    stage(bindir, webdir.parent)
    runtime = webdir.parent / 'python'
    shared_contract = ROOT.parent / 'contracts/or6-native-fixtures.json'
    contract_path = shared_contract if shared_contract.is_file() else ROOT / 'contracts/or6-native-fixtures.json'
    contract = json.loads(contract_path.read_text())
    fixture = tmp_path / 'owned-known-values.or6'
    fixture.write_bytes(gzip.decompress(base64.b64decode(contract['files']['known-values.or6']['gzip_base64'], validate=True)))
    script = '''
import pathlib, sys
bindir, webdir, fixture = map(pathlib.Path, sys.argv[1:])
sys.path.insert(0, str(bindir))
import magnolie_country_flags as flags
import magnolie_or6 as or6
assert pathlib.Path(flags.__file__) == bindir / 'magnolie_country_flags.py'
assert pathlib.Path(or6.__file__) == bindir / 'magnolie_or6.py'
assert pathlib.Path(flags.atlas_path(str(bindir))) == webdir / 'country-flags.png'
flag = flags.flag_pixbuf('DE', str(bindir))
assert flag is not None and (flag.get_width(), flag.get_height()) == (28, 21)
assert flags.flag_pixbuf('ZZ', str(bindir)) is None
data = or6.read_or6(fixture.read_bytes())
assert all(len(data[key]) == 1 for key in ('termine', 'aufgaben', 'kontakte', 'notizen'))
print('Installed native flag and OR6 readers passed without source-tree fallback')
'''
    env = environment(tmp_path)
    env.pop('MAGNOLIE_ORGANIZER_WEB', None)
    env['PYTHONPATH'] = str(ROOT / 'bin')
    result = subprocess.run([sys.executable, '-I', '-B', '-c', script, str(runtime), str(webdir), str(fixture)],
                            cwd=tmp_path, env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("kind,prefix", [("deb", "usr"), ("rpm", "usr"),
                                        ("flatpak", "app"), ("appimage", "AppDir/usr")])
def test_installed_imports_use_only_the_actual_package_file_list(kind, prefix, tmp_path):
    modules = install_modules(kind)
    assert "magnolie_places.py" in modules
    assert "magnolie_place_preferences.py" in modules
    assert "magnolie_place_host.py" in modules
    assert "magnolie_place_bridge.py" in modules
    policy = composition_policy(ROOT)
    assert modules == policy.selected_modules({path.name for path in (ROOT / "bin").glob("magnolie_*.py")}, policy.composition({}))
    bindir = tmp_path / prefix / "bin"
    bindir.mkdir(parents=True)
    for name in sorted(modules | {"magnolie-organizer"}):
        shutil.copyfile(ROOT / "bin" / name, bindir / name)
    data = tmp_path / prefix / 'share/magnolie-organizer'; data.mkdir(parents=True)
    stage(bindir, data)
    runtime = data / 'python'
    audit_binary(tmp_path / prefix)
    env = environment(tmp_path)
    # Deliberately offer the canonical tree as an accidental fallback: -I and
    # the origin assertions must still reject a missing installed helper.
    env["PYTHONPATH"] = str(ROOT / "bin")
    command = [sys.executable, "-I", "-B", str(ROOT / "werkzeuge/runtime_pruefen.py"), str(bindir)]
    if kind == "appimage":
        zoneinfo = tmp_path / prefix / "share/zoneinfo"
        for name in ("UTC", "Europe/Berlin", "America/New_York", "Australia/Lord_Howe",
                     "Pacific/Apia", "Africa/Casablanca", "America/Santiago"):
            target = zoneinfo / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(Path("/usr/share/zoneinfo") / name, target)
        command += ["--tzpath", str(zoneinfo)]
    result = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    imports = '''
import importlib, pathlib, sys
bindir = pathlib.Path(sys.argv[1])
sys.path.insert(0, str(bindir))
for name in sys.argv[2:]:
    module = importlib.import_module(pathlib.Path(name).stem)
    assert pathlib.Path(module.__file__) == bindir / name
from magnolie_telefon import PhoneService
assert PhoneService._actor_mixed_ready is False, 'Installing helpers must not enable the historical/mixed actor runtime'
from magnolie_places import PlaceProcess
worker = PlaceProcess(lambda: True)
try:
    assert worker.catalog().result(5)["pinnedIds"] == ["00007", "00009", "00010", "00011"]
finally:
    worker.stop().result(3)
'''
    result = subprocess.run([sys.executable, "-I", "-B", "-c", imports, str(runtime), *sorted(modules)],
                            cwd=tmp_path, env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    (runtime / "magnolie_recurrence.py").unlink()
    missing = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=30)
    assert missing.returncode != 0 and "magnolie_recurrence" in missing.stderr


def test_public_source_archive_replays_mandatory_suite_without_dateutil_or_siblings(tmp_path):
    projection = tmp_path / "projection"
    command = [sys.executable, "-B", str(ROOT / "werkzeuge/release_sources.py")]
    env = environment(tmp_path)
    subprocess.run(command + ["copy", str(ROOT), str(projection)], check=True, env=env)
    shared = ROOT.parent / "contracts"
    if shared.is_dir():
        subprocess.run(command + ["copy", str(shared), str(tmp_path / "contracts")], check=True, env=env)
    sync_contracts(projection)
    archive = tmp_path / "synthetic-source.tar"
    with tarfile.open(archive, "w") as output:
        for relative, path in source_files(projection):
            output.add(path, arcname="standalone/" + relative.as_posix(), recursive=False)
    extracted = tmp_path / "public"
    extracted.mkdir()
    with tarfile.open(archive) as source:
        # This archive was just constructed from checked regular source files.
        # Validate every member explicitly also on Python versions before the
        # tarfile extraction-filter API (supported runtime starts at 3.9).
        assert all(member.isfile() and Path(member.name).parts[0] == "standalone"
                   and ".." not in Path(member.name).parts for member in source.getmembers())
        source.extractall(extracted, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
    standalone = extracted / "standalone"
    assert not (standalone.parent / "contracts").exists()
    for name in CONTRACTS:
        assert (standalone / "contracts" / name).is_file()
    for name in ("baum-1-receipt-v1-vectors.json", "baum-1-receipt-v1.md",
                 "phone-bluetooth-first-pair.md", "phone-setup-daemon-lifecycle.md", "phone-wlan-invitation.md"):
        assert (standalone / "contracts" / name).is_file()
    assert (standalone / "pruefungen/fixtures/recurrence-rfc-oracle.json").is_file()
    assert (standalone / "bin/magnolie_recurrence.py").is_file()
    assert (standalone / "bin/magnolie_places.py").is_file()
    assert (standalone / "bin/magnolie_place_preferences.py").is_file()
    assert (standalone / "bin/magnolie_place_host.py").is_file()
    assert (standalone / "bin/magnolie_place_bridge.py").is_file()
    driver = '''
import importlib.abc, sys
from pathlib import Path
class NoDateutil(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "dateutil" or fullname.startswith("dateutil."):
            raise ImportError("dateutil deliberately unavailable in public source replay")
sys.meta_path.insert(0, NoDateutil())
import pytest
class NoSkips:
    def pytest_sessionfinish(self, session, exitstatus):
        terminal = session.config.pluginmanager.getplugin("terminalreporter")
        if terminal.stats.get("skipped"):
            session.exitstatus = 1
sys.path.insert(0, str(Path("pruefungen").resolve()))
raise SystemExit(pytest.main(["-q", "-p", "no:cacheprovider", *sys.argv[1:]], plugins=[NoSkips()]))
'''
    result = subprocess.run([sys.executable, "-I", "-B", "-c", driver,
                             *("pruefungen/" + name for name in MANDATORY + ["test_baum_receipts.py", "test_letter_layout.py"])],
                            cwd=standalone, env=env, capture_output=True, text=True, timeout=180)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "skipped" not in result.stdout


@pytest.mark.parametrize("explicit_installation", [False, True])
@pytest.mark.parametrize("composition_profile", ['default', 'prepared', 'explicit'])
def test_flatpak_builder_sees_explicit_installation_read_only(tmp_path, explicit_installation, composition_profile):
    source = tmp_path / "source"
    for directory in ("werkzeuge", "debian", "flatpak", "bin"):
        (source / directory).mkdir(parents=True)
    shutil.copyfile(ROOT / "werkzeuge/flatpak_bauen.sh", source / "werkzeuge/flatpak_bauen.sh")
    shutil.copyfile(ROOT / "debian/changelog", source / "debian/changelog")
    shutil.copyfile(ROOT / 'bin/magnolie_optional_phone.py', source / 'bin/magnolie_optional_phone.py')
    (source / "flatpak/io.gitlab.maik3531.MagnolieOrganizer.json").write_text(
        json.dumps({"modules": [{"build-commands": ['python3 -I -B werkzeuge/phone_features.py /app/bin /app/share/magnolie-organizer',
            'python3 -I -B werkzeuge/runtime_pruefen.py /app/bin']}]}))
    tools = tmp_path / "tools"
    tools.mkdir()
    runtime = tmp_path / "runtime/files/bin/xgettext"
    runtime.parent.mkdir(parents=True)
    runtime.write_text("synthetic dependency")
    runtime.chmod(0o755)
    flatpak = tools / "flatpak"
    flatpak.write_text(f"#!{sys.executable}\n" + '''
import json, os, pathlib, shlex, sys
args = sys.argv[1:]
with open(os.environ["SYNTHETIC_CALLS"], "a") as log:
    log.write(json.dumps(args) + "\\n")
if args[0] == "info" and "--show-location" in args:
    print(os.environ["SYNTHETIC_RUNTIME"])
elif args[0] == "run":
    if '--run' not in args:
        commands = json.loads(pathlib.Path(args[-1]).read_text())['modules'][-1]['build-commands']
        configs = [index for index, command in enumerate(commands) if 'build-config.json' in command]
        profile = os.environ['SYNTHETIC_COMPOSITION']
        if profile == 'default': assert not configs
        else:
            assert len(configs) == 1
            config = json.loads(shlex.split(commands[configs[0]])[2])
            if profile == 'prepared': assert config == {'contributorHash': 'a'*64}
            else: assert config == {'phoneFeatures': {'photo_sync': True, 'phone_camera': False}}
            assert configs[0] < next(index for index, command in enumerate(commands) if 'phone_features.py' in command)
        assert next(index for index, command in enumerate(commands) if 'phone_features.py' in command) < next(index for index, command in enumerate(commands) if 'runtime_pruefen.py' in command)
    if os.environ.get("FLATPAK_USER_DIR"):
        assert "--filesystem=" + os.environ["FLATPAK_USER_DIR"] + ":ro" in args
    if "--run" in args:
        print("Usage: synthetic test fixture")
elif args[0] == "build-bundle":
    pathlib.Path(args[-3]).write_text("synthetic bundle, not a product")
''')
    flatpak.chmod(0o755)
    calls = tmp_path / "calls.jsonl"
    env = environment(tmp_path)
    env.update(PATH=str(tools) + os.pathsep + env["PATH"],
               SYNTHETIC_CALLS=str(calls), SYNTHETIC_RUNTIME=str(runtime.parents[2]), SYNTHETIC_COMPOSITION=composition_profile)
    env.pop("MAGNOLIE_CONTRIBUTOR_HASH", None)
    env.pop("MAGNOLIE_PHONE_FEATURES", None)
    if composition_profile == 'prepared': env['MAGNOLIE_CONTRIBUTOR_HASH'] = 'a' * 64
    elif composition_profile == 'explicit': env['MAGNOLIE_PHONE_FEATURES'] = json.dumps(dict(photo_sync=True, phone_camera=False))
    env.pop("FLATPAK_USER_DIR", None)
    if explicit_installation:
        env["FLATPAK_USER_DIR"] = str(tmp_path / "external installation")
    result = subprocess.run(["sh", str(source / "werkzeuge/flatpak_bauen.sh"), str(tmp_path / "fixture.flatpak")],
                            env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    runs = [args for args in map(json.loads, calls.read_text().splitlines()) if args[0] == "run"]
    assert len(runs) == 2
    assert all("--filesystem=" + str(source) in args for args in runs)
    assert all(sum(arg.startswith("--filesystem=") for arg in args) == 1 + explicit_installation for args in runs)


def test_all_build_gates_include_recurrence_and_runtime_locatability():
    for relative in ("debian/rules", "rpm/magnolie-organizer.spec", "werkzeuge/release_bauen.sh"):
        script = (ROOT / relative).read_text()
        for name in MANDATORY:
            assert "pruefungen/" + name in script, (relative, name)
        assert "runtime_pruefen.py" in script
    for relative in ("debian/rules", "rpm/magnolie-organizer.spec"):
        assert "bin/magnolie_recurrence.py" in (ROOT / relative).read_text()
    for name in MANDATORY:
        text = (ROOT / "pruefungen" / name).read_text()
        assert "importorskip" not in text
    requirements = (ROOT / "pruefungen/requirements-recurrence-oracle.txt").read_text()
    assert "python-dateutil==2.9.0.post0" in requirements
