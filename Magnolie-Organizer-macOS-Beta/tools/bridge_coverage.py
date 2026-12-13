#!/usr/bin/env python3
"""Inventory static current frontend/Windows contract commands; presence is not parity."""
import argparse
import re
from project_ui import BETA, REPO, LINUX, inputs, commands, digest

SCOPES = {
    "mail": "partial: bounded single-recipient mailto to resolved system app; open acceptance only; native handler unverified",
    "karte": "partial: Apple Maps adaptation or selected OSM/Google HTTPS location/route; native handler unverified",
    "sozial": "partial: bounded HTTPS web services/templates; explicit no custom process/tel/SMS; native handler unverified",
    "notiz_dateien_importieren": "source: additive selected TXT/literal Markdown/PDF/image notes; explicit preview + recovery + save ACK; native picker unverified",
    "macos_kalender_importieren": "source: explicit EventKit calendar/date picker, reviewed additive local copies + recovery + save ACK; no sync; native execution unverified (#770)",
    "macos_apple_notizen_importieren": "source: explicit Apple Notes folder/note selection, reviewed additive plaintext copies + re-read + recovery + save ACK; no source writes or sync; native execution unverified (#772)",
    "macos_kontakte_importieren": "source: explicit Contacts container/contact selection, reviewed additive public-field copies + re-read + recovery + save ACK; no source writes or sync; native execution unverified (#775)",
    "macos_erinnerungen_importieren": "source: explicit EventKit reminder list/item selection, reviewed standalone local task copies + re-read + recovery + save ACK; hierarchy unavailable, no source writes or sync; native execution unverified (#777)",
    "macos_gesamtarchiv_importieren": "source: native checked archive selection, explicit replacement, local recovery and operation-bound restore handoff; installed acceptance pending (#785)",
    "macos_system_sync": "source: explicit native source/book/window grant; additive first linking and bounded two-way field updates; encrypted intent/readback journal + actual saved-disk baseline commit; no create/delete/automatic schedule; Apple API execution unverified (#786)",
    "drucken": "source: isolated JS-free print renderer and AppKit system print/PDF dialog; native acceptance pending",
    "handbuch_oeffnen": "source: bundled canonical 2.0.30 manual; isolated local WKWebView/search; native validation pending",
    "bereit": "source: load/new/locked document; native local startup verified",
    "entsperren": "partial: v1/v2 Apple crypto fixtures verified; full password lifecycle pending",
    "speichern": "source: durable document commit; destructive save requires checkpoint",
    "kennwort_setzen": "partial: enable for current profile only; no change/rekey",
    "beenden": "source: AppKit quit/save/reopen handshake verified for fresh local profiles",
    "beenden_bereit": "source: correlated pending quit only",
    "beenden_abgebrochen": "source: cancel pending quit",
    "ablage_kopieren": "source: text clipboard; native pasteboard untested",
    "ablage_holen": "source: text clipboard; native pasteboard untested",
    "contributor_pruefen": "source: local cosmetic branding check with a package-provided digest; installed acceptance pending",
    "sicherung": "partial: encrypted whole JSON, native picker; no Gesamtarchiv",
    "sicherung_waehlen": "source: native JSON picker pins selected path/bytes",
    "sicherung_wiederherstellen": "partial: full JSON replacement + checkpoint + UI preflight; no additive/section restore",
    "mutations_snapshot": "partial: durable exact file checkpoint; no desktop journal index/retention",
    "regional_einstellungen": "source: validated durable preferences; native locale handling untested",
    "import": "source: selected ICS/VCS/LCS, OR6/CSV, vCard/CSV, Claws/LDIF, ZIP and waste files through current private parser; canonical merge/Save-ACK; local discovery open; native runtime untested",
    "export": "partial: source-preserving appointment/task/anniversary ICS; eight native extended roundtrips passed",
    "baum_briefkasten_status": "partial: native DAV configuration and Keychain availability; no sync",
    "baum_briefkasten_speichern": "partial: revision-bound config/credential transaction; Nextcloud mailbox unsupported",
    "baum_briefkasten_pruefen": "partial: explicit bounded DAV collection discovery; no data synchronization",
    "baum_dav_pruefen": "partial: correlated read-only DAV connection discovery; no data synchronization",
    "dav_originale_freigaben_status": "source: read four current file WebDAV grants from Keychain without creating rights",
    "dav_originale_freigabe": "source: confirm server folder, choose one local directory with AppKit, or revoke its typed grant; installed dialog and transfer acceptance pending",
    "eds_status": "partial: passive native EventKit/Contacts discovery and field-sync capabilities; discovery itself grants no write authority",
    "macos_systemzugriff": "partial: explicit OS access prompt and refreshed source status; separate native field-sync grant required",
    "feiertage": "source: bounded HTTPS public/school holiday retrieval with regional scope; native service tests/live public retrieval passed; full UI acceptance pending",
    "erinnerung_zeigen": "partial: open/unlocked/consented session only; delivery untested",
    "erinnerung_einrichten": "LIMITATION RESPONSE ONLY: no native scheduler is configured",
    "notiz_anhang_datei": "partial: selected data-URL attachment Save only; no Open"
}


def report(snapshot):
    frontend_path = str(LINUX.relative_to(REPO)) + "/web/anwendung.js"
    windows_path = "magnolie-organizer-windows/BridgeDispatcherContract.cs"
    frontend = set(re.findall(r'\bcmd\s*:\s*["\']([a-z][a-z0-9_]+)["\']', snapshot[frontend_path].decode()))
    windows = set(re.findall(r'\["([a-z][a-z0-9_]+)"\]\s*=\s*S\(', snapshot[windows_path].decode()))
    native = set(commands(snapshot))
    if native != set(SCOPES):
        raise ValueError("Update the explicit scope for every native command; do not infer full support from its name.")
    rows = ["# macOS Beta Bridge Coverage", "", "Generated by `python3 tools/bridge_coverage.py --write` from current source.",
            "This is a command inventory, **not a passed-feature count or a native validation result**.",
            "Static literal calls are compared with the Windows typed contract. Computed command names",
            "and native-only menu actions need the separate feature matrix; absence here is not support.", "",
            f"Frontend SHA-256: `{digest(snapshot[frontend_path])}`", f"Windows contract SHA-256: `{digest(snapshot[windows_path])}`", "",
            "| Command | Shared frontend literal | Windows contract | macOS Beta scope |",
            "| --- | --- | --- | --- |"]
    for name in sorted(frontend | windows | native):
        rows.append(f"| `{name}` | {'yes' if name in frontend else '—'} | {'yes' if name in windows else '—'} | {SCOPES.get(name, 'UNSUPPORTED: negative Beta response')} |")
    return "\n".join(rows) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    text = report(inputs())
    if args.write:
        (BETA / "BRIDGE-COVERAGE.md").write_text(text)
        print("Wrote macOS Beta static command inventory; no parity or native pass claim.")
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
