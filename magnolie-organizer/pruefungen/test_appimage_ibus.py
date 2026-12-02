import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "werkzeuge"))
from appimage_runtime import configure_ibus


@pytest.mark.parametrize("custom", [True, False])
def test_relaunch_after_previous_mount_closes(tmp_path, custom):
    prefix = tmp_path / "prefix"
    source = prefix / "lib/gtk-3.0/3.0.0/immodules.cache"
    source.parent.mkdir(parents=True)
    original = b'"/host/im-ibus.so"\n"ibus" "IBus" "" "" "ja:ko:zh:*"\n'
    source.write_bytes(original)
    env = {"GTK_EXE_PREFIX": str(prefix), "GTK_IM_MODULE": "xim:ibus"}
    if custom:
        source = source.rename(tmp_path / "custom.cache")
        env["GTK_IM_MODULE_FILE"] = str(source)

    for index in range(2):
        mount = tmp_path / f'AppDir "{index}"'
        module = mount / "usr/lib/im-ibus.so"
        module.parent.mkdir(parents=True)
        module.touch()
        runtime = tmp_path / f"run{index}"
        runtime.mkdir()
        configure_ibus(mount, runtime, env)
        cache = Path(env["GTK_IM_MODULE_FILE"])
        assert cache.parent == runtime
        assert cache.read_bytes() == original.replace(b"/host", bytes(runtime))
        assert (runtime / "im-ibus.so").resolve(strict=True) == module
        assert env["GTK_IM_MODULE"] == "xim:ibus"
        shutil.rmtree(runtime)
        shutil.rmtree(mount)
    assert source.read_bytes() == original


@pytest.mark.parametrize("contents", [None, b"", b'"/host/im-fcitx.so"\n"fcitx" "Fcitx" "" "" "*"\n'])
def test_explicit_registry_without_ibus_is_preserved(tmp_path, contents):
    source = tmp_path / "custom.cache"
    if contents is not None:
        source.write_bytes(contents)
    env = {"GTK_IM_MODULE_FILE": str(source), "GTK_IM_MODULE": "fcitx"}
    previous = env.copy()
    configure_ibus(tmp_path, tmp_path, env)
    assert env == previous


def test_absent_host_registry_keeps_ibus_opt_in(tmp_path):
    env = {"GTK_EXE_PREFIX": str(tmp_path)}
    configure_ibus(tmp_path, tmp_path, env)
    cache = Path(env["GTK_IM_MODULE_FILE"]).read_bytes()
    assert b'"ibus" "IBus" "ibus" "" ""' in cache
    assert b"*" not in cache
    assert "GTK_IM_MODULE" not in env
