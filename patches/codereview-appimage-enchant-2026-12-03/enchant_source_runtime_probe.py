#!/usr/bin/env python3
"""Refs #897: relocated source-built broker, actual loader and PyEnchant.

The caller supplies a DESTDIR with /usr/lib/enchant-2 and the matching broker.
No manual prefix setter and no Python library override are allowed.
"""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from enchant_relocation_probe import worker

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def loaded(root):
    paths = set()
    for line in Path("/proc/self/maps").read_text().splitlines():
        p = line.split(maxsplit=5)
        if len(p) != 6 or not p[5].startswith("/"):
            continue
        name = Path(p[5]).name
        if name.startswith(("libenchant-2.so", "enchant_")) and ".so" in name:
            paths.add(Path(p[5]).resolve(strict=True))
    brokers = {p for p in paths if p.name.startswith("libenchant-2.so")}
    modules = paths - brokers
    assert brokers == {(root / "lib/libenchant-2.so.2").resolve(strict=True)}, paths
    assert all(p.is_relative_to(root / "lib/enchant-2") for p in modules), paths
    return sorted(map(str, paths))

def child(root, mode, binding):
    expected = mode != "empty"
    if binding == "native":
        result = worker(root / "lib/libenchant-2.so.2", None)
        assert result["prefixAfter"] == str(root), result
        providers = result["providers"]
        assert {p["name"] for p in providers} == ({"aspell", "hspell", "hunspell"} if expected else set()), result
        assert all(Path(p["file"]).resolve().is_relative_to(root / "lib/enchant-2") for p in providers), result
        assert result["words"] == ([0, 1] if expected else None), result
        # The previous worker frees its broker before returning, so mappings
        # are checked in the independent Python lane while its broker is alive.
    else:
        import enchant
        assert Path(enchant.__file__).resolve().is_relative_to(root / "lib/python3/dist-packages"), enchant.__file__
        broker = enchant.Broker()
        providers = broker.describe()
        assert {p.name for p in providers} == ({"aspell", "hspell", "hunspell"} if expected else set()), providers
        assert all(Path(p.file).resolve().is_relative_to(root / "lib/enchant-2") for p in providers), providers
        assert broker.dict_exists("en_US") == expected
        result = {"providers": [{"name": p.name, "file": p.file} for p in providers]}
        if expected:
            broker.set_ordering("en_US", "hunspell")
            dictionary = broker.request_dict("en_US")
            assert dictionary.check("dictionary") and not dictionary.check("dictionarry")
            suggestions = dictionary.suggest("dictionarry")
            assert "dictionary" in suggestions, suggestions
            result["suggestions"] = suggestions
        result["mapped"] = loaded(root)
    print(json.dumps({"mode": mode, "binding": binding, **result}, ensure_ascii=False))

def main(stage):
    stage = stage.resolve(strict=True)
    libdir = stage / "usr/lib"
    modules = libdir / "enchant-2"
    assert (libdir / "libenchant-2.so.2").is_file()
    providers = sorted(modules.glob("*.so"))
    assert any(p.name == "enchant_hunspell.so" for p in providers), providers
    for p in [libdir / "libenchant-2.so.2", *providers]:
        env = dict(os.environ, LD_LIBRARY_PATH=str(libdir))
        info = subprocess.run(["ldd", str(p)], env=env, text=True, capture_output=True, check=True)
        assert "not found" not in info.stdout + info.stderr, info.stdout + info.stderr
        print(json.dumps({"elf": p.name, "sha256": digest(p), "ldd": info.stdout}), flush=True)
    with tempfile.TemporaryDirectory(prefix="magnolie-enchant-build-") as directory:
        for mode in ("first", "moved", "empty"):
            root = Path(directory) / mode / "usr"
            shutil.copytree(stage / "usr", root, symlinks=True)
            if mode == "empty":
                for p in (root / "lib/enchant-2").glob("*.so"):
                    p.unlink()
            home = root.parent / "home"
            home.mkdir()
            env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home),
                       ENCHANT_CONFIG_DIR=str(home), LD_LIBRARY_PATH=str(root / "lib"),
                       PYTHONPATH=str(root / "lib/python3/dist-packages"), PYTHONNOUSERSITE="1")
            for key in ("LD_PRELOAD", "LD_AUDIT", "PYENCHANT_LIBRARY_PATH"):
                env.pop(key, None)
            for binding in ("native", "python"):
                result = subprocess.run([sys.executable, "-B", __file__, "--child", str(root), mode, binding],
                                        env=env, text=True, capture_output=True, timeout=30)
                print(result.stdout, end="", flush=True)
                if result.stderr:
                    print(result.stderr, file=sys.stderr, end="")
                result.check_returncode()
                assert "undefined symbol" not in result.stderr.lower(), result.stderr
    print("PASS 6/6 source-built Enchant relocation / Python binding cases")

if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--child":
        child(Path(sys.argv[2]), sys.argv[3], sys.argv[4])
    elif len(sys.argv) == 2:
        main(Path(sys.argv[1]))
    else:
        sys.exit("Usage: enchant_source_runtime_probe.py DESTDIR")
