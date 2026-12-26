"""Read-only Notes package/source prerequisites for the native #994 check.

Reuse the canonical release tooling: no Gradle build, signing, installation,
device access or feature-flag changes. A successful result binds an APK to the
corrected source and its executed regression cases; it is NOT native acceptance.
"""

from contextlib import contextmanager
import hashlib
import importlib
import lzma
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import threading
import xml.etree.ElementTree as ET
import zipfile


_TOOL_MODULES = (
    "source_selection", "release_sources", "organizer_release_version", "release_gate", "runtime_pruefen",
    "package_preflight", "notes_candidate",
)
_IMPORT_LOCK = threading.RLock()
_PACKAGE = "io.gitlab.maik3531.magnolienotes.telefon"
TEST_CLASS = _PACKAGE + ".PhoneWebcamWerkDispatchTest"
REQUIRED_CASES = (
    "mediaDiscoveryRequiresFreshWrittenControlsAndRetiresWithoutReplay",
    "changedGrantRetiresMediaEvenWhileItsAckOutputIsWaiting",
)
_JAVA = "java/" + _PACKAGE.replace(".", "/")
_WERK = f"app/src/main/{_JAVA}/TelefonWerk.kt"
_TEST = f"app/src/test/{_JAVA}/PhoneWebcamWerkDispatchTest.kt"
_TOKEN = re.compile(
    r'//[^\n]*|/\*[\s\S]*?\*/|"""[\s\S]*?"""|"(?:\\.|[^"\\])*"'
    r"|'(?:\\.|[^'\\])*'|[A-Za-z_]\w*|[^\s]"
)


def _require(condition, message):
    if not condition:
        raise ValueError(message)


@contextmanager
def _canonical_tools(root):
    """Keep cached tools from another checkout out of this source binding.

    The release modules use absolute sibling imports. Their only added search
    path is this checkout's tooling directory; restore imports and path even on
    failure, and do not write bytecode into the inspected source tree.
    """
    directory = root / "magnolie-organizer/werkzeuge"
    for name in _TOOL_MODULES:
        path = directory / (name + ".py")
        if not path.is_file() or any(p.is_symlink() for p in (path, *path.parents)):
            raise RuntimeError(f"Canonical Notes release tool missing or linked: {name}")
    with _IMPORT_LOCK:
        previous = {name: sys.modules.get(name) for name in _TOOL_MODULES}
        search_path, no_bytecode = sys.path[:], sys.dont_write_bytecode
        for name in _TOOL_MODULES:
            sys.modules.pop(name, None)
        sys.path.insert(0, str(directory))
        sys.dont_write_bytecode = True
        try:
            candidate = importlib.import_module("notes_candidate")
            gate = importlib.import_module("release_gate")
            for name in _TOOL_MODULES:
                module = sys.modules.get(name)
                if module is None or Path(module.__file__).absolute() != directory / (name + ".py"):
                    raise RuntimeError(f"Noncanonical Notes release tool loaded: {name}")
            yield candidate, gate
        finally:
            sys.path[:] = search_path
            sys.dont_write_bytecode = no_bytecode
            for name in _TOOL_MODULES:
                if previous[name] is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = previous[name]


def _tokens(source):
    return [token for token in _TOKEN.findall(source)
            if not token.startswith(("//", "/*"))]


def _contains(tokens, fragment):
    wanted = _tokens(fragment)
    return any(tokens[index:index + len(wanted)] == wanted
               for index in range(len(tokens) - len(wanted) + 1))


def _function(tokens, name):
    starts = [index for index in range(len(tokens) - 2)
              if tokens[index:index + 3] == ["fun", name, "("]]
    _require(len(starts) == 1, f"#994 source prerequisite missing or ambiguous: {name}")
    start = next((index for index in range(starts[0], len(tokens)) if tokens[index] == "{"), None)
    _require(start is not None, f"#994 source prerequisite has no body: {name}")
    depth = 1
    for index in range(start + 1, len(tokens)):
        depth += (tokens[index] == "{") - (tokens[index] == "}")
        if depth == 0:
            return tokens[start + 1:index]
    raise ValueError(f"#994 source prerequisite has an incomplete body: {name}")


def _corrected_source(werk, test):
    """Recognize the scoped #993 source prerequisite, not arbitrary v24 text.

    Both regression names existed before the fix. Require the actual helper,
    its use in the comparison and the new start/stop/replay assertions as well.
    A future refactor must update this narrow prerequisite after review; this
    structural check does not claim to execute Kotlin or inspect APK behavior.
    """
    observe = _function(_tokens(werk), "observeMediaSupportControl")
    helper = _function(observe, "mediaControlBody")
    fragments = (
        'val fields = value - "revision"',
        'if (kind != "capabilities.update") return fields',
        'val items = value.getValue("items").jsonObject',
        'val status = items.getValue("device_status").jsonObject',
        'val webcam = JsonPrimitive(PhoneWebcamControl.DISCOVERY_VERSION)',
        'val versions = status.getValue("versions").jsonArray.filterNot { it == webcam }',
        'val mediaStatus = JsonObject(status + ("versions" to JsonArray(versions)))',
        'return fields + ("items" to JsonObject(items + ("device_status" to mediaStatus)))',
    )
    _require(all(_contains(helper, fragment) for fragment in fragments)
             and _contains(observe, "mediaControlBody(previousBody) == mediaControlBody(body)"),
             "#994 requires the scoped #993 Webcam/media source correction")
    tests = _tokens(test)
    refresh = _function(tests, "verifyMediaDiscoveryRefresh")
    retain = _function(refresh, "retainMedia")
    _require(_contains(retain, "controlWithWaitingAck(update)")
             and _contains(retain, "assertSame(originalIntent, lane.incomingIntentFor(GalleryMediaType.IMAGES))")
             and _contains(refresh, "retainMedia(webcamStart)")
             and _contains(refresh, "retainMedia(capabilityRevision(9))")
             and _contains(refresh, 'TelefonNachrichten.ack(webcamStart.string("message_id"), "duplicate", "none")'),
             "#994 requires the post-#993 start/stop/replay regression source")
    for name, flag in zip(REQUIRED_CASES, ("false", "true")):
        _require(_contains(_function(tests, name), f"verifyMediaDiscoveryRefresh(withdrawGrants = {flag})"),
                 f"#994 regression source is not connected: {name}")


def _required_reports(record):
    reports = record.get("reports")
    _require(isinstance(reports, dict), "#994 bound release test reports missing")
    text = reports.get("TEST-" + TEST_CLASS + ".xml")
    _require(isinstance(text, str), "#994 bound Webcam release test report missing")
    suite = ET.fromstring(text)
    cases = suite.findall("testcase")
    _require(suite.tag == "testsuite" and cases
             and int(suite.get("tests", "-1")) == len(cases)
             and all(int(suite.get(key, "-1")) == 0 for key in ("failures", "errors", "skipped")),
             "#994 Webcam release report is empty, failed or skipped")
    for name in REQUIRED_CASES:
        matches = [case for case in cases if case.get("name") == name and case.get("classname") == TEST_CLASS]
        _require(len(matches) == 1 and all(child.tag in {"system-out", "system-err"} for child in matches[0]),
                 f"#994 required release case missing, duplicated, failed or skipped: {name}")


def verify_notes(root: Path, notes_dir: Path, certificate: str,
                 aapt: str | None = None, signer: str | None = None) -> dict:
    """Verify the bound Notes APK without building or contacting a device.

    The caller supplies the independent production certificate pin. Missing
    artifacts, tooling or evidence raise ValueError/RuntimeError. The returned
    identities never authorize installation or establish native #994 acceptance.
    """
    _require(isinstance(certificate, str) and re.fullmatch(r"[0-9a-fA-F]{64}", certificate) is not None,
             "#994 expected production certificate SHA-256 is required")
    root, notes_dir = Path(root).absolute(), Path(notes_dir).absolute()
    try:
        with _canonical_tools(root) as (candidate, gate):
            _, version = gate.release_versions(root)
            record_path = notes_dir / f"Magnolie-Notes-{version}-provenance.json"
            record, provenance = gate.json_read(record_path, with_digest=True)
            _require(isinstance(record, dict), "#994 Notes build record must be an object")
            source = root / "magnolie-notes"
            source_bytes = {name: gate.input_bytes(source / name) for name in (_WERK, _TEST)}
            _corrected_source(source_bytes[_WERK].decode("utf-8"), source_bytes[_TEST].decode("utf-8"))
            _required_reports(record)
            # This includes the APK signer/manifest audit, complete archive
            # projection and exact current source binding. No build is invoked.
            candidate.binding(root, notes_dir, version, aapt, signer, certificate)
            gate.json_read(record_path, expected=provenance)
            for name, data in source_bytes.items():
                expected = record["sources"][name]["sha256"]
                _require(hashlib.sha256(data).hexdigest() == expected
                         and hashlib.sha256(gate.input_bytes(source / name)).hexdigest() == expected,
                         "#994 corrected source changed or differs from the bound build")
            apk = gate.regular(notes_dir / f"Magnolie-Notes-{version}.apk")
            _require(candidate.digest(apk) == record["apkSha256"], "#994 APK changed after binding verification")
            return {
                "apk_sha256": record["apkSha256"],
                "source_sha256": record["sourceSha256"],
                "version": version,
                "certificate_sha256": certificate.lower(),
                "provenance_sha256": provenance,
                "regression_cases": list(REQUIRED_CASES),
                "native_acceptance": False,
            }
    except (OSError, ImportError, subprocess.SubprocessError) as error:
        raise RuntimeError(f"#994 Notes package audit could not complete: {error}") from error
    except (AttributeError, KeyError, TypeError, ET.ParseError, UnicodeError,
            tarfile.TarError, zipfile.BadZipFile, EOFError, lzma.LZMAError) as error:
        raise ValueError(f"#994 invalid Notes package/source evidence: {error}") from error
