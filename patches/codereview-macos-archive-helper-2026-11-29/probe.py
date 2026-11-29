"""Host probe of the complete helper.py process; classic parsers are doubles."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
MODE = sys.argv[1]
HELPER = Path(sys.argv[2]).read_bytes()
FORMATS = ["ics", "lotus", "vcf", "claws", "ldif", "muell"]

def digest(data):
    return hashlib.sha256(data).hexdigest()

def encode(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode("ascii")

def archive(data=None, **updates):
    data = data if data is not None else {"termine": [], "notizen": [{"text": "private marker"}]}
    root = dict(magnolie="magnolie-gesamtarchiv", fassung=1, datenschema=3, plattform="linux",
                appversion="2.0.30", erstellt="2026-11-29T12:00:00Z",
                sha256=digest(json.dumps(data, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode("ascii")), daten=data)
    root.update(updates)
    return encode(root)

def invoke(raw, *, format="archive_payload", capability=1, header_changes=None, trailer=b"", corrupt_bundle=False, omit_parser=False):
    with tempfile.TemporaryDirectory() as td:
        folder = Path(td)
        files = {"helper.py": HELPER, "archive_payload.py": (HERE / "archive_payload.py").read_bytes(),
                 "desktop_archive.py": (HERE / "desktop_archive.py").read_bytes(),
                 "catalogs.json": b"{}",
                 "import_context.py": b'def configure(bundle, header, catalogs, registry):\n    if header["timeZone"] not in registry: raise ValueError()\ndef translate(message): return message\n',
                 "desktop_imports.py": b'def import_rohdaten_lesen(art, data, name): return {"art":art,"name":name}\ndef muell_import_lesen(data,name): return {"art":"muell","name":name}\n',
                 "calendar_evidence.py": b'def with_calendar_evidence(result,data,source,imports): return dict(result, evidence=source)\n'}
        if omit_parser:
            files.pop("archive_payload.py")
        manifest = {"schema":1,"protocol":1,"kind":"magnolie-macos-import-helper", "maximumInputBytes":32*1024*1024,
                    "maximumOutputBytes":96*1024*1024,"formats":FORMATS,"homeCountries":["DE"],"timezones":["UTC"],
                    "generated":{name:{"bytes":len(content),"sha256":digest(content)} for name,content in files.items()}}
        if capability is not None:
            manifest["archivePayloadProtocol"] = capability
        for name, content in files.items():
            (folder / name).write_bytes(content)
        manifest_bytes = encode(manifest)
        (folder / "manifest.json").write_bytes(manifest_bytes)
        if corrupt_bundle:
            (folder / "desktop_archive.py").write_bytes(b"# changed")
        header = dict(schema=1,format=format,name="Test.magnolie",language="de",timeZone="UTC",homeCountry="DE",byteLength=len(raw),sha256=digest(raw))
        header.update(header_changes or {})
        p = subprocess.run([sys.executable,"-I","-S","-B",str(folder/"helper.py")],input=encode(header)+b"\n"+raw+trailer,capture_output=True,timeout=10)
        assert p.returncode == 0 and not p.stderr and p.stdout.endswith(b"\n"), (p.returncode,p.stderr)
        result = json.loads(p.stdout)
        assert result["parserManifestSHA256"] == (None if corrupt_bundle else digest(manifest_bytes)), result
        return result

def success(raw):
    result=invoke(raw)
    assert set(result)=={"schema","ok","format","name","sourceSHA256","parserManifestSHA256","archive"},result
    root=json.loads(raw)
    assert result["ok"] is True and result["format"]=="archive_payload" and result["sourceSHA256"]==digest(raw) and result["name"]=="Test.magnolie"
    assert result["archive"]=={k:root[k] for k in ("fassung","datenschema","sha256")}

def rejection(raw, code, **options):
    result=invoke(raw,**options)
    assert result["ok"] is False and result["error"]["code"]==code,result
    assert "private marker" not in json.dumps(result) and "archive" not in result and "result" not in result,result

def classic(format, art):
    result=invoke(b"fixture",format=format,capability=None)
    assert result["ok"] is True and result["result"]["art"]==art and "archive" not in result,result
    if format=="ics": assert result["result"]["evidence"]==digest(b"fixture")

raw=archive()
cases=[("ordinary Linux",lambda:success(raw)),
       ("ordinary Windows",lambda:success(archive({"a":1},plattform="windows"))),
       ("tampered archive digest",lambda:rejection(archive(sha256="0"*64),"archive_invalid")),
       ("exactBook refused",lambda:rejection(archive(exactBook=True),"archive_invalid")),
       ("tokens refused",lambda:rejection(archive({"accessToken":"private marker"}),"archive_invalid")),
       ("invalid timestamp not echoed",lambda:rejection(archive(erstellt="private marker"),"archive_invalid")),
       ("wrong schema",lambda:rejection(archive(datenschema=99),"archive_invalid")),
       ("unknown marker",lambda:rejection(archive(magnolie="magnolie"),"archive_invalid")),
       ("invalid UTF8",lambda:rejection(b"\xff","archive_invalid")),
       ("duplicate property",lambda:rejection(raw.replace(b'"fassung":1',b'"fassung":1,"fassung":1'),"archive_invalid")),
       ("missing capability",lambda:rejection(raw,"unsupported_format",capability=None)),
       ("boolean capability rejected",lambda:rejection(raw,"unsupported_format",capability=True)),
       ("wrong capability",lambda:rejection(raw,"unsupported_format",capability=2)),
       ("missing parser",lambda:rejection(raw,"unsupported_format",omit_parser=True)),
       ("wrong transport hash",lambda:rejection(raw,"input_identity",header_changes={"sha256":"0"*64})),
       ("trailing bytes",lambda:rejection(raw,"input_length",trailer=b"x")),
       ("too large declared length",lambda:rejection(raw,"input_too_large",header_changes={"byteLength":32*1024*1024+1})),
       ("path name refused",lambda:rejection(raw,"invalid_header",header_changes={"name":"../file"})),
       ("country not in manifest",lambda:rejection(raw,"invalid_header",header_changes={"homeCountry":"XX"})),
       ("timezone not in manifest",lambda:rejection(raw,"invalid_timezone",header_changes={"timeZone":"Nowhere"})),
       ("tampered helper bundle",lambda:rejection(raw,"bundle_invalid",corrupt_bundle=True))]
cases.extend(("classic "+f,lambda f=f,a=a:classic(f,a)) for f,a in [("ics","ics"),("lotus","lotus"),("vcf","vcf"),("claws","claws"),("ldif","claws"),("muell","muell")])
# Compare the same expectations on both sources. Existing helper rejects every archive operation at format gate.
passed=0
for name, check in cases:
    try:
        check(); passed+=1; print("PASS",name)
    except AssertionError as error:
        print("FAIL",name,str(error)[:200])
print(f"{MODE}: {passed}/{len(cases)}")
sys.exit(0 if passed==len(cases) else 1)
