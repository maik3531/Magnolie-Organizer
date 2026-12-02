"""Inspect Enchant 2 in the current Linux process. Run under the target runtime."""
import ctypes as C
from pathlib import Path
import runpy
import sys


PTR, STR = C.c_void_p, C.c_char_p
PROVIDER = C.CFUNCTYPE(None, STR, STR, STR, PTR)
DICTIONARY = C.CFUNCTYPE(None, STR, STR, STR, STR, PTR)


def load_enchant():
    # Let the *running* loader resolve the SONAME, just as WebKit does.
    lib = C.CDLL("libenchant-2.so.2")
    signatures = {
        "enchant_get_version": (STR, []),
        "enchant_broker_init": (PTR, []),
        "enchant_broker_free": (None, [PTR]),
        "enchant_broker_describe": (None, [PTR, PROVIDER, PTR]),
        "enchant_broker_list_dicts": (None, [PTR, DICTIONARY, PTR]),
        "enchant_broker_request_dict": (PTR, [PTR, STR]),
        "enchant_broker_get_error": (STR, [PTR]),
        "enchant_broker_free_dict": (None, [PTR, PTR]),
        "enchant_dict_describe": (None, [PTR, DICTIONARY, PTR]),
        "enchant_dict_check": (C.c_int, [PTR, STR, C.c_ssize_t]),
        "enchant_dict_get_error": (STR, [PTR]),
    }
    for name, (restype, argtypes) in signatures.items():
        function = getattr(lib, name)
        function.restype, function.argtypes = restype, argtypes
    return lib


def decode(value):
    return value.decode("utf-8", errors="replace") if value is not None else None


def descriptions(function, handle, callback_type, keys):
    rows = []

    @callback_type
    def collect(*values):
        rows.append(dict(zip(keys, (decode(value) for value in values[:-1]))))

    function(handle, collect, None)
    return rows


PROVIDER_KEYS = ("provider", "description", "module")
DICT_KEYS = ("tag", *PROVIDER_KEYS)


def loaded_libraries():
    paths = set()
    for line in Path("/proc/self/maps").read_bytes().splitlines():
        columns = line.split(None, 5)
        if len(columns) == 6:
            path = decode(columns[5])
            name = Path(path).name
            if name.startswith(("libenchant-2.so.", "enchant_")) and ".so" in name:
                paths.add(path)
    return sorted(paths)


def same_tag(actual, requested):
    return bool(actual) and actual.replace("-", "_").casefold() == requested.replace("-", "_").casefold()


def check_dictionary(lib, broker, tag, correct, typo):
    handle = lib.enchant_broker_request_dict(broker, tag.encode())
    if not handle:
        return {"requested": tag, "status": "dictionary_unavailable",
                "error": decode(lib.enchant_broker_get_error(broker))}
    try:
        selected = descriptions(lib.enchant_dict_describe, handle, DICTIONARY, DICT_KEYS)
        checks = []
        for word, expected in ((correct, "correct"), (typo, "misspelled")):
            encoded = word.encode()
            code = lib.enchant_dict_check(handle, encoded, len(encoded))
            actual = "error" if code < 0 else ("correct" if code == 0 else "misspelled")
            result = {"word": word, "expected": expected, "actual": actual, "code": code}
            if code < 0:
                result["error"] = decode(lib.enchant_dict_get_error(handle))
            checks.append(result)
        ok = (len(selected) == 1 and selected[0]["provider"] and selected[0]["module"]
              and all(check["actual"] == check["expected"] for check in checks))
        status = "failed"
        if ok:
            status = "ok" if same_tag(selected[0]["tag"], tag) else "fallback"
        return {"requested": tag, "selected": selected, "words": checks, "status": status}
    finally:
        lib.enchant_broker_free_dict(broker, handle)


def probe(pairs):
    report = {"status": "unavailable"}
    try:
        lib = load_enchant()
        report["version"] = decode(lib.enchant_get_version())
        broker = lib.enchant_broker_init()
        if not broker:
            report["error"] = "enchant_broker_init returned NULL"
            return report
        try:
            report["providers"] = descriptions(lib.enchant_broker_describe, broker, PROVIDER, PROVIDER_KEYS)
            report["available_dictionaries"] = descriptions(lib.enchant_broker_list_dicts, broker, DICTIONARY, DICT_KEYS)
            checks = [check_dictionary(lib, broker, *case) for case in pairs]
            report["checks"] = checks
            report["loaded_libraries"] = loaded_libraries()
            report["status"] = "ok" if checks and all(c["status"] == "ok" for c in checks) else "failed"
        finally:
            lib.enchant_broker_free(broker)
    except (AttributeError, OSError) as error:
        report["error"] = str(error)
    return report


def probe_organizer(entrypoint, locale, correct_word, misspelling):
    """Run one language case. The caller supplies the AppImage interpreter and profile."""
    # The entry point recognizes some command-line actions even when imported.
    original_argv = sys.argv
    try:
        sys.argv = [str(entrypoint)]
        organizer = runpy.run_path(str(entrypoint), run_name="magnolie_enchant_check")
    finally:
        sys.argv = original_argv

    candidates = organizer["rechtschreib_sprachen"](locale)
    dictionary = organizer["woerterbuch_laden"](locale)
    provider = getattr(dictionary, "provider", None)
    tag = getattr(dictionary, "tag", None)
    checks = []
    for word, expected in ((correct_word, True), (misspelling, False)):
        # Identical entry point and language argument to _vorschlaege_arbeit.
        result = organizer["rechtschreib_pruefen"](word, sprache=locale)
        checks.append(dict(result, expected=expected,
                           ok=result["richtig"] is expected and result["fehler"] == ""))

    return {
        "locale": locale, "candidates": candidates, "selected_tag": tag,
        "exact_tag": same_tag(tag, locale),
        "provider": getattr(provider, "name", None),
        "provider_file": getattr(provider, "file", None),
        "binding_file": getattr(sys.modules.get("enchant"), "__file__", None),
        "checks": checks,
        "ok": dictionary is not None and all(check["ok"] for check in checks),
    }
