#!/usr/bin/env python3
"""#566: Windows-2022, Python 3.12+ (-I -B), .NET 8, trusted fresh checkout.

Run from GITHUB_WORKSPACE; the driver can live outside it. No path arguments.
  python -I -B DRIVER prepare
  $p = "$env:RUNNER_TEMP/lotus-native-1412/NativeImportProbe.csproj"
  $src = "$env:GITHUB_WORKSPACE/magnolie-organizer-windows"
  dotnet restore $p "-p:SourceRoot=$src"
  dotnet build $p -c Release --no-restore "-p:SourceRoot=$src"
  python -I -B DRIVER imports
  python -I -B DRIVER persist

prepare requires an unused staging directory and prints {"prepared":true}.
imports prints {"fixtures":[{"name":..., "sha256":..., "python":payload,
"csharp":payload}, ...]} in known-values, contact-context order. Both payloads
include a synthetic kontaktQuelle for the same virtual source. No GUI, source
approval or actual source file. Only kontakte is compared across platforms.
persist takes one synthetic book JSON object on UTF-8 stdin (<= 4 MiB), prints
the reloaded object itself after exact JSON comparison. Each call starts empty.
Never pipe real data here. All stdout is ASCII-escaped JSON; failure exits 1.
"""

import ast
import base64
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import zipfile


CASES = (
    ("fixtures", "known-values.or6", 155648,
     "1c12517b17c213b1c9a2c73e6168eadb00c2feebafb1ab2bd35d5a5a6b968a0e"),
    ("extensions", "contact-context-222.or6", 163840,
     "f4e9f0362c1b1e06bca248fe9873df721b4afa830d27c6ca006b29201c783b39"),
)
LIMIT = 4 * 1024 * 1024


class ProbeError(Exception):
    """Fixed diagnostic safe for CI logs."""


def require(ok, message):
    if not ok:
        raise ProbeError(message)


def checked(path, directory=False):
    require(path.is_absolute() and len(path.drive) == 2 and ".." not in path.parts,
            "expected local absolute path")
    for part in (*reversed(path.parents), path):
        require(not (part.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT),
                "reparse point rejected")
    require(path.is_dir() if directory else path.is_file(), "wrong path type")
    return path


def encode(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True,
                      separators=(",", ":")).encode("ascii")


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON key")
    return obj


def decode(data):
    return json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique)


def prepare(root, stage):
    src = root / "magnolie-organizer-windows/tests/native-import"
    project = "NativeImportProbe.csproj"
    program = "Program.cs.txt"
    text = checked(src / program).read_text(encoding="utf-8-sig")
    anchor = '    "parse" =>'
    original = 'var path = request["file"]!.ToString();'
    require(text.count(anchor) == text.count(original) == 1, "probe layout changed")
    # No caller-selected file for Persist, even if the staged DLL is invoked directly.
    text = text.replace(original, '''var path = Path.Combine(Environment.CurrentDirectory, "book.json");
    if (Directory.EnumerateFileSystemEntries(Environment.CurrentDirectory).Any())
        throw new IOException();''')
    text = text.replace(anchor, '    "or6" => ParseOr6(request),\n' + anchor)
    text += r'''
static JsonObject ParseOr6(JsonObject request) {
    var name = request["name"]!.GetValue<string>();
    var expected = name switch {
__CASES__
        _ => throw new ArgumentException()
    };
    var bytes = Convert.FromBase64String(request["base64"]!.GetValue<string>());
    if (Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(bytes)) != expected)
        throw new InvalidDataException();
    return ExchangeCodec.ParseImport(bytes, "lotus", name).ToPayload("lotus", name);
}
'''.replace("__CASES__", "\n".join(
        f'        "{name}" => "{digest.upper()}",' for _, name, _, digest in CASES))
    stage.mkdir()
    (stage / project).write_bytes(checked(src / project).read_bytes())
    (stage / program).write_text(text, encoding="utf-8")
    return {"prepared": True}


def python_reader(root):
    # Extract the real dispatcher without starting the Linux desktop application.
    folder = root / "magnolie-organizer/bin"
    checked(folder / "magnolie_or6.py")
    sys.path.insert(0, str(folder))
    source = checked(folder / "magnolie-organizer").read_text(encoding="utf-8-sig")
    functions = [node for node in ast.parse(source).body
                 if isinstance(node, ast.FunctionDef) and node.name == "import_rohdaten_lesen"]
    require(len(functions) == 1, "Python dispatcher changed")
    scope = dict(os=os, io=io, zipfile=zipfile, _=lambda message: message)
    exec(compile(ast.Module(body=functions, type_ignores=[]), "dispatcher", "exec"), scope)
    return scope["import_rohdaten_lesen"]


def imports(root, native):
    read = python_reader(root)
    results = []
    for contract, name, size, digest in CASES:
        path = checked(root / "contracts" / f"or6-native-{contract}.json")
        spec = decode(path.read_bytes())
        item = spec["files"][name]
        require(item["bytes"] == size and item["sha256"] == digest, "contract changed")
        compressed = base64.b64decode(item["gzip_base64"], validate=True)
        with gzip.GzipFile(fileobj=io.BytesIO(compressed), mode="rb") as stream:
            raw = stream.read(size + 1)
        require(len(raw) == size and hashlib.sha256(raw).hexdigest() == digest,
                "fixture digest mismatch")
        py = read("lotus", raw, name)
        py.update(art="lotus", abgebrochen=False, datei=name)
        cs = native(dict(operation="or6", name=name,
                         base64=base64.b64encode(raw).decode("ascii")))
        for payload in (py, cs):
            require(payload["art"] == "lotus" and payload["abgebrochen"] is False
                    and payload["datei"] == name, "invalid import envelope")
            virtual = "C:\\synthetic-566\\" + name
            payload["kontaktQuelle"] = "datei:" + hashlib.sha256(virtual.encode()).hexdigest()
        contacts = py["kontakte"]
        require(isinstance(contacts, list) and contacts
                and encode(contacts) == encode(cs["kontakte"]), name + ": contact mismatch")
        expected = spec["expected"]["contact"]
        fields = ("vorname", "nachname", "firma", "email")
        require(any(all(c.get(k) == expected[k] for k in fields) for c in contacts),
                name + ": expected contact missing")
        results.append(dict(name=name, sha256=digest, python=py, csharp=cs))
    return {"fixtures": results}


def main():
    require(os.name == "nt" and sys.version_info >= (3, 12), "requires Windows Python 3.12+")
    require(sys.argv[1:] in (["prepare"], ["imports"], ["persist"]), "invalid command")
    root = checked(Path(os.environ["GITHUB_WORKSPACE"]), True)
    temp = checked(Path(os.environ["RUNNER_TEMP"]), True)
    require(Path.cwd() == root and not temp.is_relative_to(root), "unexpected CI layout")
    stage = temp / "lotus-native-1412"
    if sys.argv[1] == "prepare":
        return prepare(root, stage)
    dll = checked(stage / "bin/Release/net8.0/NativeImportProbe.dll")
    dotnet = checked(Path(os.environ["DOTNET_ROOT"]) / "dotnet.exe")

    def native(request):
        with tempfile.TemporaryDirectory(dir=temp, prefix="lotus-book-566-") as work:
            directory = checked(Path(work), True)
            run = subprocess.run([str(dotnet), str(dll)], cwd=directory, input=encode(request),
                                 capture_output=True, timeout=30, check=True)
            if request["operation"] == "persist":
                checked(directory / "book.json")
            return decode(run.stdout)

    if sys.argv[1] == "imports":
        return imports(root, native)
    data = sys.stdin.buffer.read(LIMIT + 1)
    require(len(data) <= LIMIT, "book too large")
    book = decode(data)
    require(isinstance(book, dict), "expected book object")
    result = native(dict(operation="persist", data=book))
    require(encode(book) == encode(result), "AtomicStore round trip mismatch")
    return result


if __name__ == "__main__":
    try:
        sys.stdout.buffer.write(encode(main()) + b"\n")
    except Exception as error:
        # Do not echo runner paths, subprocess output or user-supplied JSON.
        message = str(error) if isinstance(error, ProbeError) else type(error).__name__
        print("lotus-native-1412:", message, file=sys.stderr)
        sys.exit(1)
