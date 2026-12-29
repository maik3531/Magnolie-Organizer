#!/usr/bin/env python3
"""Read-only canonical sources -> disposable macOS Beta projection, never a hand-maintained UI fork."""
import argparse
import hashlib
from html import escape
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile

BETA = Path(__file__).resolve().parents[1]
REPO = BETA.parent
LINUX = REPO / "magnolie-organizer"
FREEZE = BETA / "SourceFreeze.json"
GENERATED = BETA / "Generated"
CALENDAR_NOTICE = "magnolie-organizer-windows/app/web/calendar-data-NOTICE.txt"
MANUAL_LANGUAGES = "magnolie-handbuch/po/LINGUAS"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inputs():
    # Standalone adapter oracles load this file without the tools search path.
    # Only a full source capture/build needs the separate import-codec recipe.
    import project_import_helper
    roots = [LINUX / "web", LINUX / "symbole", REPO / "contracts", REPO / "port-adapters", BETA / "Projection", BETA / "Sources", BETA / "Resources", BETA / "Receiver", REPO / "magnolie-handbuch/web"]
    files = []
    for root in roots:
        if root.is_symlink():
            raise ValueError("Symlinked source root refused: " + str(root))
        for file in sorted(root.rglob("*")):
            if root == BETA / "Receiver" and any(part in {".build", "build", "CMakeFiles", "__pycache__"}
                                                  for part in file.relative_to(root).parts):
                continue
            if file.is_symlink():
                raise ValueError("Symlinked source refused: " + str(file))
            if file.is_file():
                files.append(file)
    files += [LINUX / "bin/magnolie-organizer", REPO / ("LICENSE.md" if (REPO / "LICENSE.md").is_file() else "LICENSING.md"), REPO / "PROTECTED-ASSETS-LICENSE.txt",
              REPO / "magnolie-organizer-windows/LICENSE", REPO / CALENDAR_NOTICE,
              REPO / "magnolie-organizer-windows/BridgeDispatcherContract.cs",
              REPO / "magnolie-organizer-windows/EncryptionService.cs",
               REPO / "magnolie-handbuch/web/mobile-downloads.json", REPO / MANUAL_LANGUAGES,
              BETA / "Package.swift", BETA / "tools/build_dev.py", BETA / "tools/airplay_bundle.py",
              BETA / "tools/import_python_bundle.py", Path(__file__).resolve()]
    snapshot = {str(file.relative_to(REPO)): file.read_bytes() for file in sorted(set(files))}
    imports = project_import_helper.input_snapshot(REPO)
    if any(snapshot[name] != data for name, data in imports.items() if name in snapshot):
        raise ValueError("Canonical sources changed while capturing the import helper")
    snapshot.update(imports)
    return snapshot


def inventory(snapshot):
    return {name: digest(data) for name, data in snapshot.items()}


def timezone_assets(snapshot):
    prefix = "port-adapters/timezones/"
    data = snapshot[prefix + "tzdb-2026egtz.json"]
    manifest = json.loads(snapshot[prefix + "provenance.json"])
    if (manifest.get("schema") != 2 or manifest.get("tzdbVersion") != "2026egtz" or manifest.get("payloadBytes") != 428473 or
            manifest.get("payloadSHA256") != "2e6b1c9da8c9b2a98d8b9c9c6addb4b93b6de37a19e76120361eff245cc87e9c" or
            digest(data) != manifest["payloadSHA256"] or digest(snapshot[prefix + "LICENSE-tzdb.txt"]) != manifest.get("licenseSHA256")):
        raise ValueError("Normative timezone source/identity/license mismatch")
    bootstrap = snapshot[prefix + "bootstrap.template.js"].decode()
    for marker, value in [("/*NORMATIVE_TZDB_TEXT*/null", json.dumps(data.decode())),
                          ("/*NORMATIVE_TZDB_MANIFEST*/null", snapshot[prefix + "provenance.json"].decode().strip())]:
        if bootstrap.count(marker) != 1:
            raise ValueError("Normative timezone bootstrap anchor changed")
        bootstrap = bootstrap.replace(marker, value, 1)
    result = {"normative-timezones.js": snapshot[prefix + "resolver.js"] + b"\n" + snapshot[prefix + "port-runtime.js"] + b"\n" + bootstrap.encode()}
    for name in ["tzdb-2026egtz.json", "provenance.json", "LICENSE-tzdb.txt"]:
        result["timezones/" + name] = snapshot[prefix + name]
    return result


def strip_canonical_timezone_bootstrap(html):
    tag = '<script src="normative-timezones.js"></script>'
    app = '<script src="anwendung.js"></script>'
    if "normative-timezones.js" not in html:
        return html
    if (html.count("normative-timezones.js") != 1 or html.count(tag) != 1 or
            html.count(app) != 1 or html.index(tag) > html.index(app)):
        raise ValueError("Timezone bootstrap script changed")
    return html.replace(tag, "", 1)


def apply_timezone_patches(source, snapshot):
    prefix = "port-adapters/timezones/"
    patches = json.loads(snapshot[prefix + "projection-patches.json"])
    hooks = snapshot[prefix + "app-hooks.snippets"].decode()
    def replacement(patch):
        if not patch.get("hook"):
            return patch["replacement"]
        begin = "/*TZ_HOOK:" + patch["hook"] + "*/\n"
        finish = "/*TZ_HOOK_END:" + patch["hook"] + "*/"
        if hooks.count(begin) != 1 or hooks.count(finish) != 1:
            raise ValueError("Timezone hook changed: " + patch["id"])
        return hooks.split(begin)[1].split(finish)[0]

    if "/*TZ_PORT:" in source:
        if source.count("/*TZ_PORT:") != len(patches) * 2:
            raise ValueError("Timezone projection match changed: marker inventory")
        for patch in patches:
            begin = "/*TZ_PORT:" + patch["id"] + ":BEGIN*/"
            end = "/*TZ_PORT:" + patch["id"] + ":END*/"
            if source.count(begin) != 1 or source.count(end) != 1 or source.count(begin + replacement(patch) + end) != 1:
                raise ValueError("Timezone projection match changed: " + patch["id"])
        return source
    canonical = source
    for patch in patches:
        if canonical.count(patch["start"]) != 1:
            raise ValueError("Timezone start anchor changed: " + patch["id"])
        start = canonical.index(patch["start"])
        end = start + len(patch["start"])
        if patch["end"]:
            end = canonical.index(patch["end"], end)
            if patch["includeEnd"]:
                end += len(patch["end"])
        before = canonical[start:end]
        allowed = [patch["sha256"]] + [variant["sha256"] for variant in patch.get("reviewedVariants", [])]
        if digest(before.encode()) not in allowed:
            raise ValueError("Timezone canonical block changed: " + patch["id"])
        after = replacement(patch)
        if source.count(before) != 1:
            raise ValueError("Timezone projection match changed: " + patch["id"])
        source = source.replace(before, "/*TZ_PORT:" + patch["id"] + ":BEGIN*/" + after + "/*TZ_PORT:" + patch["id"] + ":END*/", 1)
    return source



def apply_occurrence_identity(source, snapshot):
    patch = json.loads(snapshot["port-adapters/occurrence-identity-patch.json"])
    marker = "/*PORT_OCCURRENCE_HELPER*/"
    if (patch.get("schema") != 1 or digest(patch["before"].encode()) != patch["sha256"] or
            digest(patch["mainBefore"].encode()) != patch["mainSHA256"] or
            patch["after"].count(marker) != 1 or patch["mainAfter"].count(marker) != 1):
        raise ValueError("Occurrence identity patch manifest changed")
    after = patch["after"].replace(marker, snapshot["port-adapters/occurrence-identity.js"].decode())
    if patch["mainBefore"] in source:
        main_after = patch["mainAfter"].replace(marker, snapshot["port-adapters/occurrence-identity.js"].decode())
        return replace_once(source, patch["mainBefore"], main_after + "/*PORT_OCCURRENCE_MAIN_SOURCE*/\n")
    return replace_once(source, patch["before"], after)


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError("Canonical UI anchor changed; review the projection: " + old[:100])
    return text.replace(old, new, 1)


def project_contact_copy_birthdays(text):
    """#776: shared canonical contact-only semantics; no Mac-only rewriting.

    Keep strict source guards for the reviewed normalizer, editor, mutator,
    print/export and MCP paths so a future drift cannot silently weaken the
    native-copy contract. Both desktop sources implement the same behavior.
    """
    anchors = [
        '''  // #776: only the explicit public-field copy contract separates a contact
  // birthday from annual calendar entries. Provenance grants no sync rights.
  function kontaktGeburtstagNurAmKontakt(kontakt) {
    const meta = kontakt?.nativeContactImport;
    return meta?.version === 1 && meta.copyKind === "public-fields" && meta.birthdayPolicy === "contact-only";
  }
  function kontaktGeburtstagsEditor(kontakt) {
    if (!kontaktGeburtstagNurAmKontakt(kontakt)) return null;
    const field = eingabe("date", kontakt.geburtstag || "", {
      jahrOptional: true, jahrUnbekannt: !!kontakt.geburtstagJahrUnbekannt });
    field.id = "kontakt-geburtstag";
    const element = formZeile(_("Birthday"), field);
    element.append(el("p", "einst-hinweis", _("Birthday stored with this contact; no calendar entry.")));
    return { field, element };
  }

''',
        '''      const geburtstag = kontaktGeburtstagNurAmKontakt(k)
        ? kanonischesJahresdatum(S(k.geburtstag), k.geburtstagJahrUnbekannt)
        : kanonischesGeburtsdatum(S(k.geburtstag), k.geburtstagJahrUnbekannt);''',
        '''    const kontakteNachName = new Map();
    for (const k of d.kontakte) {
      if (kontaktGeburtstagNurAmKontakt(k)) continue;
      const namen = new Set([''',
        '''    for (const j of d.jahrestage) {
      if (!istGeburtstagTyp(j.typ)) continue;
      if (!ersterGeburtstagProKontakt.has(j.kontaktId)) ersterGeburtstagProKontakt.set(j.kontaktId, j);''',
        '''    for (const k of d.kontakte) {
      if (kontaktGeburtstagNurAmKontakt(k)) continue;
      const verknuepft = ersterGeburtstagProKontakt.get(k.id);''',
        '''    const fNotiz = eingabe("textarea", k ? k.notiz : "");
    const contactBirthday = !eigenesProfil && kontaktGeburtstagsEditor(k);
    fNach.id = "kontakt-nachname";''',
        '''    form.append(formZeile(_("Note"), fNotiz));
    if (contactBirthday) form.append(contactBirthday.element);''',
        '''      notiz: fNotiz.value, foto: fotoWert, fotoManuell: fotoManuell,
      ...(contactBirthday ? { geburtstag: datumswert(contactBirthday.field), geburtstagText: contactBirthday.field.value } : {}),
      telefone: kopie(telefone), anschriften: kopie(anschriften),''',
        '''    const speichernFn = () => {
      if (contactBirthday && contactBirthday.field.value.trim() && !gueltigesJahresdatum(datumswert(contactBirthday.field))) {
        contactBirthday.field.focus(); zettel(_("Please enter a valid birth date.")); return false;
      }
      if ([...kontaktpersonFotos].some(p => kontaktpersonen.includes(p)))''',
        '''        firma: fFirma.value.trim(),
        ...(contactBirthday ? { geburtstag: datumswert(contactBirthday.field),
          geburtstagJahrUnbekannt: gueltigesTeildatum(datumswert(contactBirthday.field)) } : {}),
        email: emails[0] || "", emails: emails, emailEintraege: saubereEmails,''',
        '''      if (!kontaktGeburtstagNurAmKontakt(ziel)) {
        const birthday = DATEN.jahrestage.find(item => item.kontaktId === ziel.id && istGeburtstagTyp(item.typ));
        ziel.geburtstag = birthday?.datum || "";
        ziel.geburtstagJahrUnbekannt = !!birthday && gueltigesTeildatum(birthday.datum);
      }''',
        '''  function verknuepfeKontaktGeburtstag(kontakt) {
    if (kontaktGeburtstagNurAmKontakt(kontakt)) return;
    if (!kontakt || !gueltigesJahresdatum(kontakt.geburtstag)) return;''',
        '''    if (kontaktGeburtstagNurAmKontakt(k)) fuege(_("Birthday"), datumAnzeige(k.geburtstag));
    telefonListe(k).forEach((telefon) => fuege(telefonBezeichnung(telefon), telefon.wert));''',
        '''      const jahrestag = k.geburtstag ? { datum: k.geburtstag,
        jahrUnbekannt: !!k.geburtstagJahrUnbekannt } : kontaktGeburtstagNurAmKontakt(k) ? null :''',
        '''    if (kontaktGeburtstagNurAmKontakt(base) && args.birth_date !== undefined) {
      if (args.birth_date && !gueltigesJahresdatum(args.birth_date)) throw new MagnolieMcp.ToolError("invalid_date", "Contact birth date is invalid");
      values.geburtstag = args.birth_date;
      values.geburtstagJahrUnbekannt = gueltigesTeildatum(args.birth_date);
    }
    if (args.anniversaries !== undefined || args.birth_date !== undefined && !kontaktGeburtstagNurAmKontakt(base)) {
      details.ereignisse =''',
        '''      if (args.birth_date !== undefined && !kontaktGeburtstagNurAmKontakt(base)) {
        if (args.birth_date && !gueltigesJahresdatum(args.birth_date))''',
        '''      const importGeburtstag = kontaktGeburtstagNurAmKontakt(k)
        ? kanonischesJahresdatum(String(k.geburtstag || ""), k.geburtstagJahrUnbekannt)
        : kanonischesGeburtsdatum(String(k.geburtstag || ""), k.geburtstagJahrUnbekannt);''',
    ]
    for anchor in anchors:
        if text.count(anchor) != 1:
            raise ValueError("Canonical contact-only birthday anchor changed: " + anchor[:100])
    return text


def commands(snapshot):
    source = snapshot[str((BETA / "Sources/BetaCore/Contract.swift").relative_to(REPO))].decode()
    block = source.split("public enum Command: String, CaseIterable {", 1)[1].split("\n}", 1)[0]
    return [name.strip().strip("`") for line in block.splitlines() if line.strip().startswith("case ")
             for name in line.strip()[5:].split(",")]


def shared_catalogs(snapshot):
    prefix = str(LINUX.relative_to(REPO)) + "/web/i18n/"
    result = {}
    for name, data in snapshot.items():
        if not name.startswith(prefix) or not name.endswith(".js"):
            continue
        match = re.fullmatch(r'window\.MagnolieI18n\.registerCatalog\("([^"]+)", (.*)\);\s*', data.decode(), re.S)
        if not match:
            raise ValueError("Canonical gettext catalog wrapper changed: " + name)
        locale, payload = match.groups()
        result[locale.replace("_", "-").lower()] = {key: value for key, value in json.loads(payload)["messages"].items() if isinstance(value, str) and value}
    return result


def project(snapshot, target):
    """Also used by host tests in a temporary directory, without creating a source freeze."""
    import project_import_helper
    if target.exists():
        raise ValueError("Projection destination must not exist.")
    prefix = str(LINUX.relative_to(REPO)) + "/"
    manual_prefix = "magnolie-handbuch/web/"
    manual_version = json.loads(snapshot[manual_prefix + "version.json"])["version"]
    identity = json.loads(snapshot[str((BETA / "Resources/BetaIdentity.json").relative_to(REPO))])
    version_line = r'^const FASSUNG = "([0-9]+\.[0-9]+\.[0-9]+)";$'
    desktop_versions = re.findall(version_line, snapshot[prefix + "web/anwendung.js"].decode(), flags=re.M)
    if desktop_versions != [manual_version]:
        raise ValueError("Bundled manual must match the selected desktop version.")
    if identity["version"] != manual_version or identity["bundleShortVersion"] != manual_version:
        raise ValueError("macOS must use the common Organizer version.")
    manual_languages = ["en", *snapshot[MANUAL_LANGUAGES].decode().split()]
    if (len(manual_languages) != 20 or len(set(manual_languages)) != 20
            or any(not re.fullmatch(r"[A-Za-z_]+", language) for language in manual_languages)):
        raise ValueError("The handbook requires exactly 20 distinct catalogs before macOS projection.")
    catalog_paths = {f"i18n/{language}.js" for language in manual_languages}
    scripts = re.findall(r'<script src="(i18n/[^"]*)"></script>',
                         snapshot[manual_prefix + "index.html"].decode())
    if sorted(scripts) != sorted(catalog_paths):
        raise ValueError("Handbook relative catalog scripts must match the reviewed language list.")
    missing_catalogs = [language for language in manual_languages
                        if not snapshot.get(manual_prefix + f"i18n/{language}.js", b"").strip()]
    if missing_catalogs:
        raise ValueError("Missing or empty handbook catalogs: " + ", ".join(missing_catalogs) +
                         ". Run magnolie-handbuch/werkzeuge/kataloge_bauen.py before freezing the projection.")
    bundled_catalogs = {name.removeprefix(manual_prefix) for name in snapshot
                        if name.startswith(manual_prefix + "i18n/")}
    if bundled_catalogs != catalog_paths:
        raise ValueError("Unexpected handbook catalog files in the macOS projection source.")
    for language in manual_languages:
        filename = f"{language}.js"
        script = snapshot[manual_prefix + "i18n/" + filename].rstrip()
        registration = f'window.MagnolieI18n.registerCatalog("{language}", '.encode()
        if not script.startswith(registration) or not script.endswith(b");"):
            raise ValueError(f"Handbook catalog does not register its own language: {filename}")
        try:
            catalog = json.loads(script[len(registration):-2])
        except (json.JSONDecodeError, UnicodeError) as error:
            raise ValueError(f"Handbook catalog contains invalid JSON: {filename}") from error
        messages = catalog.get("messages") if isinstance(catalog, dict) else None
        if not isinstance(messages, dict) or not messages:
            raise ValueError(f"Handbook catalog has no translated messages: {filename}")
    target.mkdir(parents=True)
    project_import_helper.project_snapshot(snapshot, target / "ImportHelper")
    for name, data in snapshot.items():
        if name.startswith(prefix + "web/") or name.startswith(prefix + "symbole/"):
            path = target / name.removeprefix(prefix)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    # Finalized strokes use the same renderer as Undo/Redo, reopen and export.
    # The shared patch is frozen input; canonical Linux/Windows sources stay intact.
    drawing = target / "web/zeichenblatt.js"
    drawing_source = drawing.read_text()
    drawing_patch = json.loads(snapshot["port-adapters/drawing-finish-patch.json"])
    drawing_base = drawing_source.replace(drawing_patch["releaseAfter"], drawing_patch["releaseBefore"])
    if drawing_patch.get("schema") != 1 or digest(drawing_base.encode()) != drawing_patch["canonicalSHA256"]:
        raise ValueError("Canonical drawing source changed; review the finish projection")
    drawing_projected = replace_once(drawing_base, drawing_patch["before"], drawing_patch["after"])
    drawing_projected = replace_once(drawing_projected, drawing_patch["releaseBefore"], drawing_patch["releaseAfter"])
    drawing_projected = replace_once(drawing_projected, '''    canvas.width = Math.max(1, Math.round(width * scale)); canvas.height = Math.max(1, Math.round(height * scale));
    const context = canvas.getContext("2d");''', '''    const bitmapWidth = Math.max(1, Math.round(width * scale)), bitmapHeight = Math.max(1, Math.round(height * scale));
    // Force a real size change so WebKit resets the bitmap before replay at the same dimensions.
    if (canvas.width === bitmapWidth && canvas.height === bitmapHeight) {
      canvas.width = bitmapWidth === 1 && bitmapHeight === 1 ? 2 : 1;
      canvas.height = 1;
    }
    canvas.width = bitmapWidth; canvas.height = bitmapHeight;
    const context = canvas.getContext("2d");''')
    drawing.write_text(drawing_projected)
    app = target / "web/anwendung.js"
    text = app.read_text()
    text = apply_timezone_patches(text, snapshot)
    text = apply_occurrence_identity(text, snapshot)
    alarm_helper = snapshot["port-adapters/display-alarm-roundtrip.js"].decode()
    alarm_anchor = "  function spiegeleTerminInIcs(termin, vorher = null) {"
    alarm_before = '''    for (const alarm of saubereAlarme(termin.alarme).filter((a) => a.bearbeitbar && a.aktiviert)) {
      const trigger = alarm.offsetMinuten ? "-PT" + alarm.offsetMinuten + "M" : "-PT0M";
      neu.push("BEGIN:VALARM", "TRIGGER;RELATED=" + alarm.related + ":" + trigger,
        "ACTION:DISPLAY", "DESCRIPTION:" + icsSicher(termin.titel || "Termin"), "END:VALARM");
    }'''
    if alarm_before in text:
        text = replace_once(text, alarm_anchor,
                            "/*PORT_DISPLAY_ALARM_HELPER_BEGIN*/\n" + alarm_helper +
                            "/*PORT_DISPLAY_ALARM_HELPER_END*/\n" + alarm_anchor)
        text = replace_once(text, alarm_before, "    neu.push(...portDisplayAlarmLines(termin, vorher, alt));")
    else:
        accepted = json.loads(snapshot["port-adapters/display-alarm-source.json"])
        begin = text.find("  function erhalteDisplayAlarme(termin, vorher, alt) {")
        end = text.find(alarm_anchor, begin)
        if (accepted.get("schema") != 1 or begin < 0 or end < begin or
                digest(text[begin:end].encode()) != accepted["mainHelperSHA256"] or
                text.count("    neu.push(...erhalteDisplayAlarme(termin, vorher, alt));") != 1):
            raise ValueError("Canonical DISPLAY alarm anchor changed")
    text = replace_once(text, 'const SPEICHER_SCHLUESSEL = "magnolie-organizer-daten";',
                        'const SPEICHER_SCHLUESSEL = "magnolie-organizer-macOSBeta-daten";')
    # Desktop release notes advertise native services which this port does not have.
    # Generate Beta metadata using the same translated labels as the working controls.
    notes = {locale: [identity["name"] + " " + identity["version"]] +
             [messages.get(key, key) for key in ["Create backup", "Restore backup", "Language"]]
             for locale, messages in {"en": {}, **shared_catalogs(snapshot)}.items()}
    text, count = re.subn(r'const NEU_IN_DIESER_FASSUNG_FASSUNG = "[^"]+";\nconst NEU_IN_DIESER_FASSUNG = \{[\s\S]*?\n\};',
                         lambda _: 'const NEU_IN_DIESER_FASSUNG_FASSUNG = ' + json.dumps(identity["version"]) + ';\nconst NEU_IN_DIESER_FASSUNG = ' + json.dumps(notes) + ';', text)
    if count != 1:
        raise ValueError("Canonical release note binding changed.")
    # Linux may pass typed GTK save messages; macOS keeps its own command and save gates.
    # Keep the canonical Places reset. Desktop requestId restore jobs have no
    # Swift transport; the native backup path below uses the original packet.
    text = replace_once(text, '''        const handler = window.webkit.messageHandlers[this.name];
        const post = handler.postMessage;
        const text = alsWerte ? obj : JSON.stringify(obj);
        if (restore) {
          if (typeof post !== "function" || restore.phase !== "prepare" || !restoreBuchAktuell(restore) ||
              restore.signal?.aborted || (restore.wahl && restore.wahl !== sicherungWahl)) return false;
          const stand = JSON.stringify(DATEN);
          if (!restoreBuchAktuell(restore) || restore.signal?.aborted) return false;
          restore.stand = stand;
          restore.phase = "sent"; // postMessage can deliver synchronously or throw after delivery.
        }
        post.call(handler, text);
        return true;''', '''        if (restore) return false;
        return window.MacBeta.send(obj, this.name);''')
    text = replace_once(text, "  function normalisiere(roh) {",
                        "  function normalisiere(roh) { return window.MacBeta.preserve(roh, normalisiereDesktop(roh)); }\n"
                        "  function normalisiereDesktop(roh) {")
    # #1408: only a legacy book without a list inherits its primary calendar.
    # Keep an explicit list authoritative on init and reopen, including [].
    text = replace_once(text,
                        '      d.einstellungen.sync.kalenderUids.unshift(d.einstellungen.sync.kalenderUid);',
                        '''      if (Array.isArray(sy.kalenderUids)) d.einstellungen.sync.kalenderUid = "";
      else d.einstellungen.sync.kalenderUids.unshift(d.einstellungen.sync.kalenderUid);''')
    text = project_contact_copy_birthdays(text)
    # #770: an imported EventKit copy carries no native alarm mapping. Preserve
    # its explicit opt-out on reload instead of canonical legacy defaults
    # silently enabling the Organizer's standard reminder for the new copy.
    reminder_default = '''        standardErinnerung: ![1, 2, 3, 4, 5, 6, 7]
          .includes(Number(t.individuelleErinnerungTage)) ||
          t.standardErinnerung === undefined ? true : !!t.standardErinnerung,'''
    text = replace_once(text, reminder_default,
                        '''        standardErinnerung: t.nativeCalendarImport?.version === 1 && t.standardErinnerung === false
          ? false : ![1, 2, 3, 4, 5, 6, 7].includes(Number(t.individuelleErinnerungTage)) ||
            t.standardErinnerung === undefined ? true : !!t.standardErinnerung,''')
    # Preserve that opt-out through ordinary local edits as well. The existing
    # checkbox remains visible for native copies even with no custom-day offset,
    # so enabling an Organizer reminder is an intentional user choice.
    text = replace_once(text, '''      standardZeile.style.display = hatIndividuelle ? "" : "none";
      if (!hatIndividuelle) standardHak.checked = true;''',
                        '''      const nativeCalendarCopy = !neu && termin.nativeCalendarImport?.version === 1;
      standardZeile.style.display = hatIndividuelle || nativeCalendarCopy ? "" : "none";
      if (!hatIndividuelle && !nativeCalendarCopy) standardHak.checked = true;''')
    text = replace_once(text, '''        standardErinnerung: erinnerungsTageAusText(individuellFeld.value)
          ? standardHak.checked : true,''',
                        '''        standardErinnerung: erinnerungsTageAusText(individuellFeld.value) || (!neu && termin.nativeCalendarImport?.version === 1)
          ? standardHak.checked : true,''')
    text = replace_once(text, "  function baueSeiteSync(wurzel) {", '''  function baueSeiteSync(wurzel) {
    const systemSources = el("section", "einst-abschnitt macos-system-accounts"); wurzel.append(systemSources);
    window.MacBetaSystemAccounts.render(systemSources, { tr: _, id: uid,
      settings: () => DATEN.einstellungen.sync,
      change: values => { wendeSyncEinstellungenDatenAn(values); planeSpeichern(); },
      send: message => Bruecke.sende(message) });
    baueNextcloudKonto(wurzel); return;''')
    text = replace_once(text, "  function starteSync(stumm, start = null) {", '''  function starteSync(stumm, start = null) {
    if (start !== null) return;
    macOSBetaStartSelectedSystemSync(stumm); return;''')
    # #784: the Mac device page offers only existing local import paths. Keep
    # desktop phone/Notes/KDE services out of this page until a real Mac adapter
    # exists; the external KDE Connect application remains a file-transfer route.
    device_page = snapshot[str((BETA / "Projection/device-import-page.js").relative_to(REPO))].decode()
    text = replace_once(text, "  function baueSeiteBaum(wurzel) {",
                        device_page + "\n  function baueSeiteBaum(wurzel) {\n"
                        "    macOSBetaDeviceImportPage(wurzel); return;")
    # #785: only implemented Mac import entry points, not the desktop discovery bridge.
    # Keep complete archive replacement separate from additive file imports.
    # BEGIN MAC_IMPORT_ENTRY_785
    text = replace_once(text, '''  function baueSeiteImport(wurzel) {
    const imp = abschnitt(_("Import once"),
      _("One-time imports are additive. They do not keep a source linked and do not delete contacts."));
    const impReihe = el("div", "knopfreihe");
    const archivImport = knopf(_("Magnolie complete archive (.magnolie) …"), "", () => {
      if (!Bruecke.vorhanden) { zettel(_("Complete archive import is available only in the installed application.")); return; }
      Bruecke.sende({ cmd: "gesamtarchiv_waehlen" });
    });
    archivImport.id = "gesamtarchiv-import";
    impReihe.append(
      archivImport,
      knopf(_("Calendar file (.ics/.vcs/.lcs) …"), "", () => starteImport("ics")),
      knopf(_("School holiday calendar file (.ics/.vcs/.lcs) …"), "", starteSchulferienImport),
      knopf("Lotus Organizer (.or6 / .csv) …", "", () => starteImport("lotus")));
    if (registerAktiv("adressen")) impReihe.append(
      knopf("Evolution", "", () => starteImport("lokal", false, "evolution")),
      knopf("Thunderbird", "", () => starteImport("lokal", false, "thunderbird")),
      knopf(_("Claws Mail XML (.xml) …"), "", () => starteImport("claws")),
      knopf(_("vCard (.vcf), including iPhone/iCloud export …"), "", () => starteImport("vcf")),
      knopf(_("LDIF address book (.ldif) …"), "", () => starteImport("ldif")),
      knopf(_("Magnolie Notes / Android: check for pending import"), "", () =>
        Bruecke.sende({ cmd: "baum_stand" })));
    imp.append(impReihe);
    imp.append(el("p", "einst-hinweis",
      _("Evolution and Thunderbird are selected explicitly. iPhone contacts require a vCard export from the iPhone or iCloud. KDE Connect, Bluetooth and PBAP are not contact sources.")));
    wurzel.append(imp);
  }''',
                        '''  function baueSeiteImport(wurzel) {
    const imp = abschnitt(_("Import once"),
      _("One-time imports are additive. They do not keep a source linked and do not delete contacts."));
    const impReihe = el("div", "knopfreihe");
    const archivImport = macOSBetaImportButton("gesamtarchiv-import", "Magnolie complete archive (.magnolie) …",
      () => Bruecke.sende({ cmd: "macos_gesamtarchiv_importieren" }), true);
    impReihe.append(
      archivImport,
      knopf(_("Calendar file (.ics/.vcs/.lcs) …"), "", () => starteImport("ics")),
      knopf(_("School holiday calendar file (.ics/.vcs/.lcs) …"), "", starteSchulferienImport),
      knopf("Thunderbird – " + _("Calendar") + " (local.sqlite) …", "", () => starteImport("thunderbird_calendar")),
      knopf("Lotus Organizer (.or6 / .csv) …", "", () => starteImport("lotus")));
    if (registerAktiv("adressen")) impReihe.append(
      knopf(_("Claws Mail XML (.xml) …"), "", () => starteImport("claws")),
      knopf(_("vCard (.vcf), including iPhone/iCloud export …"), "", () => starteImport("vcf")),
      knopf(_("LDIF address book (.ldif) …"), "", () => starteImport("ldif")),
      knopf("Thunderbird – " + _("Address book") + " (.sqlite) …", "", () => starteImport("thunderbird_contacts")));
    imp.append(impReihe);
    wurzel.append(imp, macOSBetaLocalCopySection("macos-import"));
  }''')
    # END MAC_IMPORT_ENTRY_785
    # #785: use real Mac import and explicit system-account setup paths.
    # BEGIN MAC_CONTACT_WIZARD_785
    text = replace_once(text, '''  function zeigeKontaktAssistent() {
    if (!kontaktAssistentAusstehend || kontaktAssistentSchleier ||
        handbuchHinweisAusstehend) return false;
    const schleier = el("div", "eingabe-schleier kontakt-assistent-schleier");
    const dialog = el("section", "eingabe-dialog kontakt-assistent");
    dialog.setAttribute("role", "dialog");
    dialog.setAttribute("aria-modal", "true");
    dialog.setAttribute("aria-labelledby", "kontakt-assistent-titel");
    dialog.setAttribute("aria-describedby", "kontakt-assistent-frage kontakt-assistent-hinweis");
    const titel = el("h2", null, _("Set up contacts"));
    titel.id = "kontakt-assistent-titel";
    const frageText = el("p", "kontakt-assistent-frage", _("Where are your contacts now?"));
    frageText.id = "kontakt-assistent-frage";
    const hinweis = el("p", "einst-hinweis", _("You can also do this later in Settings."));
    hinweis.id = "kontakt-assistent-hinweis";
    const auswahl = el("div", "kontakt-assistent-auswahl");
    const fuss = el("div", "kontakt-assistent-fuss");
    dialog.append(titel, frageText, hinweis, auswahl, fuss);
    schleier.append(dialog);
    document.body.append(schleier);
    kontaktAssistentSchleier = schleier;

    const beenden = (aktion) => kontaktAssistentAbschliessen(aktion);
    const zeigeAdressbuecher = (fokusSetzen = true) => {
      kontaktAssistentQuellenSeite = () => zeigeAdressbuecher(false);
      frageText.textContent = _("Address book");
      auswahl.textContent = "";
      fuss.textContent = "";
      const status = letzterEdsStatus || {};
      const buecher = (status.alleAdressbuecher || status.adressbuecher || [])
        .filter((buch) => buch.art !== "lokal");
      for (const buch of buecher) {
        const anbieter = buch.art === "graph" ? "Microsoft 365" :
          buch.art === "generic-carddav" ? "CardDAV" :
          (buch.art === "nextcloud-carddav" || String(buch.uid || "").startsWith("nextcloud-"))
            ? "Nextcloud" : String(buch.uid || "").startsWith("akonadi-")
              ? "KDE/Akonadi" : _("System internet accounts");
        auswahl.append(knopf((buch.name || _("Address book")) + " — " + anbieter,
          "kontakt-assistent-knopf", () => {
          DATEN.einstellungen.sync.adressbuchUid = buch.uid;
          DATEN.einstellungen.sync.beimStart = true;
          beenden(() => starteSync(false));
          }));
      }
      if (!buecher.length) {
        const quellenStatus = el("p", "einst-hinweis",
          letzterEdsStatus ? _("No address books found.") : _("Checking online accounts …"));
        quellenStatus.setAttribute("role", "status");
        quellenStatus.setAttribute("aria-live", "polite");
        auswahl.append(quellenStatus);
      }
      auswahl.append(knopf(_("Synchronization"), "kontakt-assistent-knopf", () =>
        beenden(() => { einstSeite = "sync"; oeffneEinstellungen(); })));
      fuss.append(knopf(_("Cancel"), "", zeigeStart),
        knopf(_("Not now"), "", () => beenden(null)));
      if (fokusSetzen) auswahl.querySelector("button")?.focus();
    };
    const zeigeStart = () => {
      kontaktAssistentQuellenSeite = null;
      frageText.textContent = _("Where are your contacts now?");
      auswahl.textContent = "";
      fuss.textContent = "";
      const einmal = el("section", "kontakt-quellen-gruppe einmalig");
      einmal.append(el("h3", null, _("Import once")),
        el("p", "einst-hinweis", _("A one-time import adds contacts only after your selection.")),
        knopf("Evolution", "kontakt-assistent-knopf", () =>
          beenden(() => starteImport("lokal", true, "evolution"))),
        knopf("Thunderbird", "kontakt-assistent-knopf", () =>
          beenden(() => starteImport("lokal", true, "thunderbird"))),
        knopf(_("vCard file (.vcf), including iPhone/iCloud export …"),
          "kontakt-assistent-knopf", () => beenden(() => starteImport("vcf"))));
      const dauerhaft = el("section", "kontakt-quellen-gruppe dauerhaft");
      dauerhaft.append(el("h3", null, _("Synchronize permanently")),
        el("p", "einst-hinweis", _("Permanent sources remain linked and are handled on the Synchronization page.")),
        knopf(_("Online address book"), "kontakt-assistent-knopf", zeigeAdressbuecher));
      auswahl.append(einmal, dauerhaft);
      fuss.append(knopf(_("Not now"), "", () => beenden(null)));
      auswahl.querySelector("button")?.focus();
    };
    zeigeStart();
    registriereModal(schleier, dialog, {
      anfang: auswahl.querySelector("button"),
      schliessen: () => beenden(null)
    });
    if (Bruecke.vorhanden) Bruecke.sende({ cmd: "eds_status" });
    return true;
  }''',
                        '''  function zeigeKontaktAssistent() {
    if (gesperrt || !$("#buch").classList.contains("offen") ||
        !kontaktAssistentAusstehend || kontaktAssistentSchleier ||
        handbuchHinweisAusstehend) return false;
    const schleier = el("div", "eingabe-schleier kontakt-assistent-schleier");
    const dialog = el("section", "eingabe-dialog kontakt-assistent");
    dialog.setAttribute("role", "dialog");
    dialog.setAttribute("aria-modal", "true");
    dialog.setAttribute("aria-labelledby", "kontakt-assistent-titel");
    dialog.setAttribute("aria-describedby", "kontakt-assistent-frage kontakt-assistent-hinweis");
    const titel = el("h2", null, _("Set up contacts"));
    titel.id = "kontakt-assistent-titel";
    const frageText = el("p", "kontakt-assistent-frage", _("Where are your contacts now?"));
    frageText.id = "kontakt-assistent-frage";
    const hinweis = el("p", "einst-hinweis", _("You can also do this later in Settings."));
    hinweis.id = "kontakt-assistent-hinweis";
    const auswahl = el("div", "kontakt-assistent-auswahl");
    const fuss = el("div", "kontakt-assistent-fuss");
    dialog.append(titel, frageText, hinweis, auswahl, fuss);
    schleier.append(dialog);
    document.body.append(schleier);
    kontaktAssistentSchleier = schleier;

    const beenden = (aktion) => kontaktAssistentAbschliessen(aktion);
    const zeigeStart = () => {
      kontaktAssistentQuellenSeite = null;
      frageText.textContent = _("Where are your contacts now?");
      auswahl.textContent = "";
      fuss.textContent = "";
      const einmal = el("section", "kontakt-quellen-gruppe einmalig");
      einmal.append(el("h3", null, _("Import once")),
        el("p", "einst-hinweis", _("A one-time import adds contacts only after your selection.")),
        knopf(window.MacBeta.text("Copy macOS contacts"), "kontakt-assistent-knopf", () =>
          beenden(macOSBetaStartContactImport)),
        knopf(_("vCard file (.vcf), including iPhone/iCloud export …"),
          "kontakt-assistent-knopf", () => beenden(() => starteImport("vcf"))));
      const dauerhaft = el("section", "kontakt-quellen-gruppe dauerhaft");
      dauerhaft.append(el("h3", null, _("Synchronize permanently")),
        el("p", "einst-hinweis", _("Permanent sources remain linked and are handled on the Synchronization page.")),
        knopf(_("Synchronization"), "kontakt-assistent-knopf", () =>
          beenden(() => { einstSeite = "sync"; oeffneEinstellungen(); })));
      auswahl.append(einmal, dauerhaft);
      fuss.append(knopf(_("Not now"), "", () => beenden(null)));
      auswahl.querySelector("button")?.focus();
    };
    zeigeStart();
    registriereModal(schleier, dialog, {
      anfang: auswahl.querySelector("button"),
      schliessen: () => beenden(null)
    });
    return true;
  }''')
    # END MAC_CONTACT_WIZARD_785
    # Desktop uses a separate native first-run assistant and always marks this
    # web step complete. Mac gets its fresh-profile state from its own Host.
    text = replace_once(text, '''      DATEN.einstellungen.allgemein.kontaktErsteinrichtungVersion = 1;
      kontaktAssistentAusstehend = false;''',
                        '''      kontaktAssistentAusstehend = nutzlast.echterErststart === true ||
        nutzlast.daten?.einstellungen?.allgemein?.kontaktErsteinrichtungVersion === 0;
      DATEN.einstellungen.allgemein.kontaktErsteinrichtungVersion = kontaktAssistentAusstehend ? 0 : 1;''')
    text = replace_once(text, '''      notesOriginalGeladenText = null;
      window.MagnolieAppearance?.update({ today: "", developer: false, locked: true });''',
                        '''      notesOriginalGeladenText = null;
      if (kontaktAssistentSchleier) {
        beendeModal(kontaktAssistentSchleier);
        kontaktAssistentSchleier.remove();
        kontaktAssistentSchleier = null;
        kontaktAssistentQuellenSeite = null;
      }
      kontaktAssistentAusstehend = false;
      window.MagnolieAppearance?.update({ today: "", developer: false, locked: true });''')
    text = replace_once(text, '''    }, 450);
  }

  /* ---------------------------------------------------------------------- */
  /* Willkommensseite bei leerem Organizer''',
                        '''    }, 450);
    else if (kontaktAssistentAusstehend) setTimeout(zeigeKontaktAssistent, 0);
  }

  /* ---------------------------------------------------------------------- */
  /* Willkommensseite bei leerem Organizer''')
    text = replace_once(text, '        (einstSeite === s.id ? " aktiv" : ""), _(s.name));',
                        '        (einstSeite === s.id ? " aktiv" : ""), s.id === "baum" ? window.MacBeta.text("Devices and imports") : _(s.name));')
    for function in ["baueSicherungsdateien"]:
        anchor = "  function " + function + "(wurzel) {"
        text = replace_once(text, anchor, anchor + '''
    window.MacBeta.backupControls(wurzel, () => $("#knopf-sicherung").click(),
      () => Bruecke.sende({ cmd: "sicherung_waehlen" })); return;''')
    text = replace_once(text, "  function baueSeiteSicherungen(wurzel) {", '''  function baueSeiteSicherungen(wurzel) {
    window.MacBeta.platformNotice(wurzel, _("Recovery snapshots") + ": Recovery-macOS-Beta/*.json"); return;''')
    text = replace_once(text, '''          const pfad = DATEN.einstellungen.allgemein.sicherungsordner || "";
          if (pfad) zeigeSicherungsanlage(pfad);
          else Bruecke.sende({ cmd: "sicherung", pfad: "", kennwort: "" });''',
                        '''          Bruecke.sende({ cmd: "sicherung", pfad: "", kennwort: "" });''')
    text = replace_once(text, '        kennwortLoeschen: !!kennwortLoeschen });',
                        '        kennwortLoeschen: !!kennwortLoeschen, expectedRevision: briefkastenStand.revision });')
    text = replace_once(text, 'Bruecke.sende({ cmd: "baum_briefkasten_pruefen" })',
                        'Bruecke.sende({ cmd: "baum_briefkasten_pruefen", expectedRevision: briefkastenStand.revision })')
    text = replace_once(text, '  function baueNextcloudKonto(wurzel) {',
                        '  function baueNextcloudKonto(wurzel) {\n'
                        '    baueNextcloudKontoDesktop(wurzel);\n'
                         '    window.MacBeta.accountControls(briefkastenStand, () => Bruecke.sende({ cmd: "baum_briefkasten_status" }), request => Bruecke.sende(request));\n'
                        '  }\n  function baueNextcloudKontoDesktop(wurzel) {')
    # Native time-zone management/refresh is not implemented by the Beta.
    # Keep imported preferences intact without sending unsupported MCP requests.
    text = replace_once(text, "  function oeffneZeitzonenManagement() {",
                        '  function oeffneZeitzonenManagement() {\n'
                        '    zettel("macOS: native time zone management is unavailable. Use Language and regional display for the local time zone."); return;')
    text = replace_once(text, "  async function aktualisiereAutomatischeZeitzone() {",
                        "  async function aktualisiereAutomatischeZeitzone() { return;")
    # The current desktop form uses revision-bound native MCP calls. The Beta
    # has no such native API: bind only this form to its existing validated
    # whole-document handler, retaining the save-ACK fence, not fake MCP success.
    regional_save = '''    const speichern = knopf(_("Save"), "", async () => {
      if (!Bruecke.vorhanden) return;
      speichern.disabled = true;
      try {
        const signal = new AbortController().signal, tools = mcpRegionaleEinstellungenWerkzeuge();
        const before = await tools[0].call({}, signal);
        await mitGeschlossenenEinstellungen(() => tools[1].call({ expected_revision: before.revision,
          language: sprache.value, format_locale: format.value.trim(), hour_cycle: stunden.value,
          first_day_of_week: wochenanfang.value, temperature_unit: temperatur.value,
          time_zone: zone.value.trim(), home_country: isoLand(heimatland.value, "DE") }, signal));
        zettel(_("Regional settings saved. Restart the Organizer to apply them completely."));
      } catch (_) { zettel(_("The regional settings could not be saved.")); }
      finally { speichern.disabled = false; }
    });'''
    # Optional catch bindings are equivalent; every other part of the reviewed
    # regional transaction remains an exact, single-match projection anchor.
    regional_candidates = [regional_save, regional_save.replace("} catch (_) {", "} catch {")]
    matching = [value for value in regional_candidates if value in text]
    if len(matching) != 1:
        raise ValueError("Canonical UI anchor changed; review the regional projection.")
    # Reserve the regional operation across modal rebuilds and the native ACK.
    text = replace_once(text, "  function baueSeiteRegional(wurzel) {", '''  let macRegionalPending = null;
  function macRegionalWaitForReply(beenden = false, saveRequested = false) {
    const operation = macRegionalPending;
    if (!operation?.sent) return false;
    operation.resumeSave ||= saveRequested || beenden || beendenGewuenscht ||
      wartenderSpeicherText !== null || wartendeSpeicherAktionen.length > 0 || speicherTimer !== null;
    if (beenden) beendenGewuenscht = true;
    clearTimeout(speicherTimer); speicherTimer = null;
    setzeSpeicherStatus(_("Saving …"), false);
    return true;
  }
  function macRegionalRelease(operation) {
    if (macRegionalPending !== operation) return;
    macRegionalPending = null;
    const button = document.getElementById("regional-speichern");
    if (button) button.disabled = !Bruecke.vorhanden || gesperrt;
  }
  function baueSeiteRegional(wurzel) {
    if (macRegionalPending && !macRegionalPending.sent &&
        (macRegionalPending.book !== DATEN || gesperrt)) macRegionalRelease(macRegionalPending);''')
    # A missing regional receipt also fences ordinary saves and close-ready:
    # Swift may already have committed a zone the renderer has not learned yet.
    # Keep edits in the current model, then serialize them again after the reply.
    text = replace_once(text, "  function speichereJetzt(beenden = false) {", '''  function speichereJetzt(beenden = false) {
    if (macRegionalWaitForReply(beenden, true)) {
      if (initialisiert && antwortErhalten && !gesperrt && DATEN === macRegionalPending.book) {
        try { sichereNotizSnapshot(); }
        catch (error) { speicherFehlgeschlagen(String(error || "")); }
        clearTimeout(speicherTimer); speicherTimer = null;
      }
      return;
    }''')
    text = replace_once(text, "  function pumpeSpeichern() {", '''  function pumpeSpeichern() {
    if (macRegionalWaitForReply()) return;''')
    text = replace_once(text, '''        if (laufenderSpeicher || wartenderSpeicherText !== null || speicherTimer !== null) {
          wartendeSpeicherAktionen.unshift(...aktionen.slice(index));''',
                        '''        if (macRegionalPending?.sent || laufenderSpeicher || wartenderSpeicherText !== null || speicherTimer !== null) {
          wartendeSpeicherAktionen.unshift(...aktionen.slice(index));''')
    text = replace_once(text, '''    if (beendenGewuenscht && Bruecke.vorhanden && !laufenderSpeicher && wartenderSpeicherText === null) {
      Bruecke.sende({ cmd: "beenden_bereit" });''',
                        '''    if (macRegionalWaitForReply()) return;
    if (beendenGewuenscht && Bruecke.vorhanden && !laufenderSpeicher && wartenderSpeicherText === null) {
      Bruecke.sende({ cmd: "beenden_bereit" });''')
    text = replace_once(text, matching[0], '''    const speichern = knopf(_("Save"), "", async () => {
      if (!Bruecke.vorhanden || speichern.disabled || macRegionalPending || gesperrt) return;
      const regional = { language: sprache.value, formatLocale: format.value.trim(),
        hourCycle: stunden.value, firstDayOfWeek: wochenanfang.value, weekRule: "iso",
        temperatureUnit: temperatur.value, timeZone: zone.value.trim(),
        homeCountry: isoLand(heimatland.value, "DE") };
      const operation = { book: DATEN, sent: false, requestId: crypto.randomUUID(), regional };
      macRegionalPending = operation;
      speichern.disabled = true;
      const failure = () => {
        if (macRegionalPending !== operation || operation.sent) return;
        macRegionalRelease(operation);
        zettel(_("The regional settings could not be saved."));
      };
      const dispatch = () => {
        if (macRegionalPending !== operation) return;
        if (DATEN !== operation.book || gesperrt) {
          macRegionalRelease(operation);
          return;
        }
        operation.sent = true;
        try {
          if (!Bruecke.sende({ cmd: "regional_einstellungen", requestId: operation.requestId, regional })) {
            operation.sent = false;
            failure();
          }
        } catch {
          operation.sent = false;
          failure();
        }
      };
      if (regional.timeZone !== DATEN.einstellungen.regional.timeZone) {
        try {
          await mitGeschlossenenEinstellungen(async () => {
            await sichereZeitzonenVerankerung(new AbortController().signal);
            dispatch();
          });
        } catch { failure(); }
        return;
      }
      nachDauerhaftemSpeichern(dispatch, failure);
    });''')
    text = replace_once(text, '''    speichern.id = "regional-speichern";
    if (!Bruecke.vorhanden) speichern.disabled = true;''',
                        '''    speichern.id = "regional-speichern";
    if (!Bruecke.vorhanden || macRegionalPending || gesperrt) speichern.disabled = true;''')
    text = replace_once(text, '''    regionalErgebnis(nutzlast) {
      if (nutzlast?.requestId) { mcpNativeAntwort(nutzlast, "regionalErgebnis"); return; }
      nutzlast = nutzlast || {};
      if (!nutzlast.ok) { zettel(nutzlast.fehler || _("The regional settings could not be saved.")); return; }
      wendeRegionaleEinstellungenDatenAn(nutzlast.regional || {});
      planeSpeichern();
      zeichneAlles();
      if (einstSeite === "regional") baueEinstellungen();
      zettel(_("Regional settings saved. Restart the Organizer to apply them completely."));
    },''', '''    regionalErgebnis(nutzlast) {
      const operation = macRegionalPending;
      if (!operation || !operation.sent || !nutzlast ||
          nutzlast.requestId !== operation.requestId ||
          (nutzlast.ok !== true && nutzlast.ok !== false) ||
          (nutzlast.cmd !== undefined && nutzlast.cmd !== "regional_einstellungen")) return false;
      // Success must confirm the complete requested value set. An incomplete,
      // stale or malformed answer cannot release an unconfirmed native write.
      if (nutzlast.ok === true) {
        const values = nutzlast.regional;
        if (!values || typeof values !== "object" || Array.isArray(values) ||
            Object.keys(values).length !== Object.keys(operation.regional).length ||
            Object.entries(operation.regional).some(([key, value]) =>
              !Object.prototype.hasOwnProperty.call(values, key) || values[key] !== value)) return false;
      }
      macRegionalRelease(operation);
      if (DATEN !== operation.book || gesperrt) return false;
      if (nutzlast.ok === false) {
        zettel(nutzlast.fehler || _("The regional settings could not be saved."));
        if (operation.resumeSave) speichereJetzt();
        return true;
      }
      sichereNotizSnapshot();
      wendeRegionaleEinstellungenDatenAn(nutzlast.regional);
      if (operation.resumeSave) speichereJetzt(); else planeSpeichern();
      zeichneAlles();
      if (einstSeite === "regional") baueEinstellungen();
      zettel(_("Regional settings saved. Restart the Organizer to apply them completely."));
      return true;
    },''')
    text = replace_once(text, '    { id: "ort", name: msgid("Country & holidays") },',
                        '    { id: "regional", name: msgid("Language and regional display") },\n'
                        '    { id: "ort", name: msgid("Country & holidays") },')
    system_sync = snapshot[str((BETA / "Projection/system-account-sync.js").relative_to(REPO))].decode()
    text = replace_once(text, "  const App = {", system_sync + "\n  const App = {\n"
                        "    macOSBetaStartSystemSync, macOSBetaSystemSyncBusy, macOSBetaAdmitSystemSync,\n"
                        "    macOSBetaPrepareSystemSync, macOSBetaCommitSystemSync, macOSBetaSystemSyncFinished,")
    note_import = snapshot[str((BETA / "Projection/note-file-import.js").relative_to(REPO))].decode()
    text = replace_once(text, "  const App = {", note_import + "\n  const App = {\n    macOSBetaStartNoteImport, macOSBetaImportNoteFiles,")
    legacy_alias = snapshot[str((BETA / "Projection/calendar-legacy-alias.js").relative_to(REPO))].decode()
    text = replace_once(text, "  const App = {", legacy_alias + "\n  const App = {\n    macOSBetaNativeCalendarResult,")
    text = replace_once(text, "  async function bereiteAlteAndroidTerminAliase(nutzlast) {",
                        "  async function bereiteAlteAndroidTerminAliase(nutzlast) {\n"
                        "    const nativeAliases = macOSBetaNativeCalendarAliases(nutzlast);")
    legacy_digest = '''      const text = personalSyncKanonisch([id.params, id.wert]).replace(/\\//g, "\\\\/");
      const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
      if (DATEN !== bestand || gesperrt || JSON.stringify(DATEN.termine) !== vorher) throw alterAndroidTerminKonflikt();
      const alt = id.serie + "-magnolie-instanz-" + Array.from(new Uint8Array(digest), x => x.toString(16).padStart(2, "0")).join("").slice(0, 16);'''
    text = replace_once(text, legacy_digest, '''      let alt;
      if (nativeAliases) {
        alt = nativeAliases.get(JSON.stringify([id.key, t.uid]));
        if (!alt) throw alterAndroidTerminKonflikt();
      } else {
''' + "\n".join("  " + line for line in legacy_digest.replace("const alt =", "alt =").splitlines()) + '''
      }''')
    text = replace_once(text,
                        "  function wendeDateiImportDatenAn(nutzlast, termineNormalisiert = false, kontaktPruefung = null, leise = false, notizbuchId = null) {",
                        "  function wendeDateiImportDatenAn(nutzlast, termineNormalisiert = false, kontaktPruefung = null, leise = false, notizbuchId = null) {\n"
                        "    macOSBetaNativeCalendarAliases(nutzlast); // Validate before mutating any collection.")
    text = replace_once(text, "          weiter({ ...nutzlast, termine: termine }, true);",
                        "          const continuation = weiter({ ...nutzlast, termine: termine }, true);\n"
                        "          if (!job) return continuation;")
    file_import = snapshot[str((BETA / "Projection/file-import.js").relative_to(REPO))].decode()
    text = replace_once(text, "  const App = {", file_import + "\n  const App = {\n"
                        "    macOSBetaPrepareFileImport, macOSBetaCommitFileImport, macOSBetaCancelFileImport,")
    # Keep MCP and local GUI dispatch ahead of the Mac file failure hook.
    signature = "    importErgebnis(nutzlast, termineNormalisiert = false, kontaktPruefung = null, job = null) {"
    continuation = '''      const aktuell = () => !job || (guiImportAktuell(job) && job.phase === "preview" && !mcpRestoreAktiv);
      const weiter = (daten, normalisiert = false, pruefung = null) =>
        App.importErgebnis(daten, normalisiert, pruefung, job);'''
    if text.count(signature) != 1 or text.index(signature) >= text.index(continuation):
        raise ValueError("Canonical file import callback changed.")
    text = replace_once(text, continuation, continuation + "\n      if (!job) macOSBetaFileImportFailure(nutzlast);")
    text = replace_once(text, "          return new Promise(resolve => guiImportSnapshot(job, () => {",
                        "          return new Promise((resolve, reject) => guiImportSnapshot(job, () => {")
    text = replace_once(text, "            weiter(eingang, termineNormalisiert, pruefung); resolve();",
                        "            if (job) { weiter(eingang, termineNormalisiert, pruefung); resolve(); return; }\n"
                        "            try { resolve(weiter(eingang, termineNormalisiert, pruefung)); }\n"
                        "            catch (error) { reject(error); }")
    text = replace_once(text, '''          }, () => {
            if (job) guiImportVerwerfen(job);
            else { schulferienImportAnfragen.delete(nutzlast.schulferienToken); setupImportBeenden(); }
            resolve();
          }));''', '''          }, error => {
            if (job) guiImportVerwerfen(job);
            else {
              schulferienImportAnfragen.delete(nutzlast.schulferienToken);
              setupImportBeenden();
              if (macOSBetaFileImport?.committing) { reject(error); return; }
            }
            resolve();
          }));''')
    apply_file = "      let ergebnis;\n      if (ferienRegeln) {"
    if apply_file not in text:
        apply_file = "      const { teile, doppelt, counts, changed } = wendeDateiImportDatenAn(nutzlast, termineNormalisiert, kontaktPruefung);"
    text = replace_once(text, apply_file, "      if (!job) macOSBetaFileImportWillApply();\n" + apply_file)
    school_draft = '''        ergebnis = mitBaumKontaktEntwurf(entwurf,
          () => wendeDateiImportDatenAn(nutzlast, termineNormalisiert, kontaktPruefung));'''
    text = replace_once(text, school_draft, '''        ergebnis = macOSBetaCalendarImportDraft(entwurf, nutzlast,
          () => wendeDateiImportDatenAn(nutzlast, termineNormalisiert, kontaktPruefung));''')
    # Both reviewed callback sequences retain the same file-import handoff.
    notice = "      zettel(text);\n      setupImportBeenden();\n    },\n"
    printer = "    printErgebnis(nutzlast) {"
    medicine = '''    medikamentSuchErgebnis(nutzlast) {
      if (nutzlast?.requestId) mcpNativeAntwort(nutzlast, "medikamentSuchErgebnis");
    },
'''
    variants = [notice + printer, notice + medicine + printer]
    anchors = [value for value in variants if value in text]
    if len(anchors) != 1:
        raise ValueError("Canonical file import callback sequence changed.")
    text = replace_once(text, anchors[0], anchors[0].replace("zettel(text);", "if (job) zettel(text); else macOSBetaFileImportNotice(text);"))
    calendar_import = snapshot[str((BETA / "Projection/system-calendar-import.js").relative_to(REPO))].decode()
    text = replace_once(text, "  const App = {", calendar_import + "\n  const App = {\n"
                        "    macOSBetaStartCalendarImport, macOSBetaPrepareCalendarImport,\n"
                        "    macOSBetaCommitCalendarImport, macOSBetaCancelCalendarImport,")
    apple_notes_import = snapshot[str((BETA / "Projection/apple-notes-import.js").relative_to(REPO))].decode()
    text = replace_once(text, "  const App = {", apple_notes_import + "\n  const App = {\n"
                        "    macOSBetaStartAppleNotesImport, macOSBetaPrepareAppleNotesImport,\n"
                        "    macOSBetaCommitAppleNotesImport, macOSBetaCancelAppleNotesImport,")
    contact_import = snapshot[str((BETA / "Projection/system-contact-import.js").relative_to(REPO))].decode()
    text = replace_once(text, "  const App = {", contact_import + "\n  const App = {\n"
                        "    macOSBetaStartContactImport, macOSBetaPrepareContactImport,\n"
                        "    macOSBetaCommitContactImport, macOSBetaCancelContactImport,")
    reminder_import = snapshot[str((BETA / "Projection/system-reminder-import.js").relative_to(REPO))].decode()
    text = replace_once(text, "  const App = {", reminder_import + "\n  const App = {\n"
                        "    macOSBetaStartReminderImport, macOSBetaPrepareReminderImport,\n"
                        "    macOSBetaCommitReminderImport, macOSBetaCancelReminderImport,")
    # Swift pins the selected file and allocates its own operationID after
    # admission. Never add a desktop requestId or wait on a desktop reply.
    text = replace_once(text, '''    guiRestore({ cmd: "sicherung_wiederherstellen", pfad: sicherungWahl.pfad, kennwort,
      sicherungsordner: DATEN.einstellungen.allgemein.sicherungsordner || ""
    }, "sicherungWiederhergestellt", sicherungsBuch, sicherungWahl);''', '''    const wahl = sicherungWahl, buch = sicherungsBuch;
    const button = $("#sicherung-bestaetigen");
    const current = () => wahl === sicherungWahl && buch === restoreBuchKennung() &&
      initialisiert && antwortErhalten && !gesperrt && !macOSBetaSystemSyncBusy() &&
      !window.MacBeta.systemSyncBlocked() && !mcpRestoreAktiv && !mcpSchreiber && !mcpSchreibAntworten;
    if (button.disabled || !current()) { restoreMelden({ wahl }, _("Not sent.")); return; }
    button.disabled = true;
    const packet = { cmd: "sicherung_wiederherstellen", pfad: wahl.pfad, kennwort,
      sicherungsordner: DATEN.einstellungen.allgemein.sicherungsordner || "" };
    const failed = text => {
      if (wahl === sicherungWahl) button.disabled = false;
      restoreMelden({ wahl }, text);
    };
    let pending = true;
    const saveFailed = () => {
      if (!pending) return;
      pending = false;
      failed(_("Warning: The data could not be saved."));
    };
    try {
      nachDauerhaftemSpeichern(() => {
        if (!pending) return;
        pending = false;
        if (!current()) { failed(_("Not sent.")); return; }
        if (!Bruecke.sende(packet)) {
          if (window.MacBeta.systemSyncBlocked()) restoreUnklar({ wahl });
          else failed(_("Not sent."));
        }
      }, saveFailed);
    } catch (error) {
      if (!pending) throw error;
      saveFailed();
    }''')
    text = replace_once(text, "  const App = {", '''  let macOSBetaPreparedRestore = null, macOSBetaApplyingRestore = null;
  function macOSBetaRestoreCurrent(job) {
    return job === macOSBetaApplyingRestore && !job.cancelled && job.book === restoreBuchKennung() &&
      window.MacBeta.nativeRestoreCurrent(job.operationID) && initialisiert && antwortErhalten &&
      !gesperrt && !macOSBetaSystemSyncBusy() && !mcpRestoreAktiv;
  }
  function macOSBetaRestoreReply(value, apply) {
    if (!value || value.requestId != null || value.operationID != null) return;
    if (value.ok === false) return apply(value, null); // MacBeta.failure: native error UI only.
    const job = macOSBetaApplyingRestore;
    if (!job || job.payload !== value || job.claimed || value.ok !== true) return;
    job.claimed = true;
    if (!macOSBetaRestoreCurrent(job)) throw new Error("Stale native restore operation.");
    apply(value, job);
    job.applied = true;
  }
  const App = {
    macOSBetaDiscardNativeRestore(operationID) {
      if (typeof operationID !== "string") return;
      if (macOSBetaPreparedRestore?.operationID === operationID) macOSBetaPreparedRestore = null;
      if (macOSBetaApplyingRestore?.operationID === operationID) macOSBetaApplyingRestore.cancelled = true;
    },
    macOSBetaPrepareNativeRestore(text, operationID) {
      if (macOSBetaPreparedRestore || macOSBetaApplyingRestore) throw new Error("A native restore model is already prepared.");
      if (typeof operationID !== "string" || !/^[a-f0-9-]{36}$/.test(operationID)) throw new Error("Invalid native restore operation.");
      const model = normalisiere(JSON.parse(text));
      const snapshot = JSON.stringify(model);
      if (JSON.stringify(normalisiere(JSON.parse(snapshot))) !== snapshot) throw new Error("Restore normalization is not a fixed point.");
      macOSBetaPreparedRestore = { operationID, snapshot, book: restoreBuchKennung() };
      return { operationID, snapshot };
    },
    macOSBetaApplyNativeRestore(operationID, encrypted) {
      const prepared = macOSBetaPreparedRestore;
      if (!prepared || prepared.operationID !== operationID) throw new Error("Stale native restore operation.");
      macOSBetaPreparedRestore = null;
      // Only this exact, one-use payload can enter the real callback. An
      // unchanged model alone does not prove that the callback ran.
      const job = { operationID, book: prepared.book, wahl: sicherungWahl,
        payload: { ok: true, daten: JSON.parse(prepared.snapshot), kennwort: encrypted === true } };
      macOSBetaApplyingRestore = job;
      try {
        App.sicherungWiederhergestellt(job.payload);
        const snapshot = JSON.stringify(DATEN);
        if (!job.applied || job.cancelled || snapshot !== prepared.snapshot || letzterSpeicherText !== snapshot)
          throw new Error("Actual restore callback did not retain its validated model.");
        return { operationID, snapshot };
      } finally { macOSBetaApplyingRestore = null; }
    },
    macOSBetaValidateRestore(text) {
      normalisiere(JSON.parse(text));
      return true;
    },''')
    start = text.index("    sicherungWiederhergestellt(nutzlast) {")
    end = text.index("    baumStand(nutzlast) {", start)
    callback = text[start:end]
    callback = replace_once(callback, '''      restoreAntwort("sicherungWiederhergestellt", nutzlast, (nutzlast, job) => {
        if (nutzlast?.requestId) { mcpArchivImportAntwort(nutzlast, "sicherungWiederhergestellt"); return; }''',
                            '''      macOSBetaRestoreReply(nutzlast, (nutzlast, job) => {''')
    checks = '''        if (!restoreBuchAktuell(job)) throw new Error("source_changed");
        if (job.wahl && job.wahl === sicherungWahl) schliesseSicherungsdialog();
        if (!restoreBuchAktuell(job)) throw new Error("source_changed");'''
    callback = replace_once(callback, checks, checks.replace("restoreBuchAktuell(job)", "macOSBetaRestoreCurrent(job)"))
    callback = replace_once(callback, "        raeumeTombstonesAuf();\n        raeumePapierkorbAuf();\n", "")
    callback = replace_once(callback, "        planeSpeichern();", '''        letzterSpeicherText = JSON.stringify(DATEN);
        setzeSpeicherStatus(_("Saved"), true);''')
    text = text[:start] + callback + text[end:]
    # Bind the platform modifier to the canonical handlers (no duplicate editor implementation).
    text = replace_once(text, 'if (ev.ctrlKey && !ev.altKey && ev.key >= "1" && ev.key <= "8")',
                        '''if (ev.metaKey && !ev.ctrlKey && !ev.altKey && !ev.shiftKey && !modalStapel.length &&
          (ev.key === "," || String(ev.key).toLowerCase() === "p")) {
        ev.preventDefault();
        if (ev.key === ",") oeffneEinstellungen();
        else $("#knopf-drucken").click();
        return;
      }
      if (ev.metaKey && !ev.ctrlKey && !ev.altKey && !ev.shiftKey && ev.key >= "1" && ev.key <= "8")''')
    text = replace_once(text, 'if (ev.ctrlKey && ev.altKey && !ev.metaKey &&',
                        'if (ev.metaKey && ev.shiftKey && !ev.altKey && !ev.ctrlKey &&')
    text = replace_once(text, 'if (!ev.ctrlKey || ev.altKey || ev.metaKey) return;',
                        'if (!ev.metaKey || ev.ctrlKey || ev.altKey || ev.shiftKey || ev.isComposing) return;')
    text = replace_once(text, 'if ((ev.ctrlKey || ev.metaKey) && !ev.altKey &&\n          String(ev.key).toLowerCase() === "f")',
                        'if (ev.metaKey && !ev.ctrlKey && !ev.altKey && !ev.shiftKey &&\n          String(ev.key).toLowerCase() === "f")')
    text = replace_once(text, '''const historie = (ev.ctrlKey || ev.metaKey) && !ev.altKey &&
        (taste === "z" || taste === "y")
        ? (taste === "y" || ev.shiftKey ? "redo" : "undo") : "";''',
                        '''const historie = ev.metaKey && !ev.ctrlKey && !ev.altKey && taste === "z"
        ? (ev.shiftKey ? "redo" : "undo") : "";''')
    text = replace_once(text, 'if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "z")',
                        'if (event.metaKey && !event.ctrlKey && !event.altKey && event.key.toLowerCase() === "z")')
    text = replace_once(text, 'b.title = uebersetzt("%(format)s (Ctrl+%(key)s)",\n        { format: _(a.name), key: a.taste.toUpperCase() });',
                        'b.title = `${_(a.name)} (⌘${a.taste.toUpperCase()})`;')
    for start, end in [
        ('_("Accessibility: The helper frame', '"or off.")'),
        ('_("The helper frame marks the control', 'at any time.")'),
        ('_("When writing a note, a small toolbar', '"Ctrl+I, Ctrl+U and Ctrl+D.")'),
        ('_("Tab: insert a tab stop.', 'Ctrl+Tab: next field.")'),
    ]:
        begin = text.index(start)
        finish = text.index(end, begin) + len(end)
        hint = text[begin:finish]
        text = replace_once(text, hint, f'window.MacBeta.shortcutHelp({hint})')
    password_binding = "neu: neuFeld.value, sicherungen: true,"
    if text.count(password_binding) != 2:
        raise ValueError("Canonical password binding changed; review Beta's current-file-only encryption scope.")
    text = text.replace(password_binding, "neu: neuFeld.value, sicherungen: false,")
    text, password_calls = re.subn(r'Bruecke\.sende\(\{ cmd: "kennwort_setzen", alt: "",[\s\S]*?\}\);',
                                  lambda match: "nachDauerhaftemSpeichern(() => " + match[0][:-1] + ");", text)
    if password_calls != 2:
        raise ValueError("Canonical password command changed; review save-before-encryption binding.")
    text = replace_once(text, "    ab.append(trayGruppe);", "")
    text = replace_once(text, "    felder.append(weckOption);", "")
    text = replace_once(text, '''      _("The organizer notifies you before an appointment begins, even when the " +
        "application is not open if you wish."));''',
                        '      window.MacBeta.text("The Organizer can notify you of appointments while it is open and unlocked."));')
    text = replace_once(text, "  function baueSeiteSicherheit(wurzel) {\n    baueHintergrunddienst(wurzel);",
                         "  function baueSeiteSicherheit(wurzel) {\n"
                         '    window.MacBeta.platformNotice(wurzel, "macOS: encryption can be enabled for the current profile only. Password changes/removal, backup rekeying and closed-app reminders are unavailable. Recovery files retain their original encryption state.");')
    text = replace_once(text, "  function fuelleEdsAuswahl(nutzlast) {",
                        '  function fuelleEdsAuswahl(nutzlast) {\n'
                        '    window.MacBetaSystemAccounts.update(nutzlast); return;')
    # Preserve the existing timer and due-item calculation, not a new recurrence implementation.
    text = replace_once(text, "if (!Bruecke.vorhanden) {\n        setInterval(() => pruefeErinnerungen(false), 30000);",
                         "if (window.MacBeta) {\n        setInterval(() => pruefeErinnerungen(false), 30000);")
    text = replace_once(text, '      speicherTextV1 = nutzlast.speicherTextV1 === true;',
                         '''      macCalendarDurableReceipts = nutzlast.calendarDurableReceipts === true;
      if (macCalendarDurableReceipts && /^[0-9a-f]{64}$/.test(nutzlast.calendarSavedRevision || ""))
        letzterSpeicherSha256 = nutzlast.calendarSavedRevision;
      speicherTextV1 = nutzlast.speicherTextV1 === true;''')
    reminder_signature = "  function meldeErinnerung(kopf, rumpf) {"
    reminder_fields = 'stil: unterWayland ? "system" : e.stil, kopf: kopf, rumpf: rumpf'
    canonical_fields = reminder_fields
    desktop_signature = "  function meldeErinnerung(kopf, rumpf, autoAusblenden) {"
    if desktop_signature in text:
        # A desktop dismissal preference is independent of the Mac calendar receipt.
        reminder_signature = desktop_signature
        canonical_fields += ',\n      ...(autoAusblenden === false ? { autoAusblenden: false } : {})'
    text = replace_once(text, reminder_signature,
                         "  function meldeErinnerung(kopf, rumpf, _desktopAutoDismiss, calendarReceipt) {")
    text = replace_once(text, canonical_fields + " });",
                         reminder_fields + ',\n          ...(calendarReceipt ? { calendarReceipt } : {}) });')
    text = replace_once(text, "  const App = {", r'''  let macCalendarDurableReceipts = false;
  function macCalendarReceiptEligible(t) {
    const identity = alteAndroidTerminIdentitaet(t);
    if (!identity || typeof t.id !== "string" || t.id.startsWith("custom:")) return false;
    const allowed = (value, limit = 2048) => new TextEncoder().encode(value).length <= limit && !/[\x00-\x1f\x7f]/.test(value);
    if (!t.id || !allowed(t.id) || !allowed(t.icsQuelleId) || !allowed(t.icsSerienUid)) return false;
    let depth = 0;
    for (const line of t.icsRoundtrip) {
      if (typeof line !== "string") return false;
      if (/^BEGIN:/i.test(line)) depth++;
      else if (/^END:/i.test(line)) {
        if (--depth < 0) return false;
      } else if (/^RECURRENCE-ID[;:]/i.test(line) && (depth || !allowed(line, 8192))) return false;
    }
    if (depth) return false;
    const wire = t.icsRoundtrip.filter(line => typeof line === "string" && /^UID[;:]/i.test(line));
    return wire.length === 0 || (wire.length === 1 &&
      wire[0].slice(0, 4).toUpperCase() === "UID:" && wire[0].slice(4) === t.icsSerienUid);
  }
  function macCalendarReminderDue(proof) {
    if (!macCalendarDurableReceipts || !initialisiert || gesperrt ||
        !DATEN.einstellungen.erinnerung.an || !/^[0-9a-f]{64}$/.test(proof?.revision || "") ||
        proof.revision !== letzterSpeicherSha256 || laufenderSpeicher ||
        JSON.stringify(DATEN) !== letzterSpeicherText) return false;
    const matches = DATEN.termine.filter(t => t.id === proof.id);
    const t = matches[0], now = Date.now();
    if (matches.length !== 1 || !macCalendarReceiptEligible(t) ||
        schulferienQuellenPruefer()(t) || !Number.isSafeInteger(proof.at) || now < proof.at) return false;
    if (proof.mode === "absolute") return now <= proof.at + 5 * 60000 &&
        festeKalenderAlarme(t, false).some(alarm => alarm.at === proof.at);
    return icsAusnahmeErinnerungen(t, Number(DATEN.einstellungen.erinnerung.vorlauf) || 0)
      .some(alarm => alarm.mode === proof.mode && alarm.at === proof.at && now <= alarm.until + 5 * 60000);
  }
  const App = {
    macCalendarReminderDue,''')
    reminder_start = text.index("  function pruefeErinnerungen(nurAufraeumen) {")
    reminder_end = text.index("\n  function ", reminder_start + 1)
    reminder = text[reminder_start:reminder_end]
    reminder = replace_once(reminder, "if (Bruecke.vorhanden) return;",
                            "if (!initialisiert || gesperrt) return;")
    reminder = replace_once(reminder, "    const jetztWert = new Date();",
                            '''    const jetztWert = new Date();
    for (const periode of schulferienPerioden(DATEN, +jetztWert - 3 * 86400000, +jetztWert + 2 * 86400000)) {
      if (periode.vertraulich && DATEN.einstellungen.sicherheit?.vertraulicheErinnerungen !== true) continue;
      const beginn = terminZeitpunkt({ datum: periode.von, zeit: "" });
      const at = +beginn - Math.max(0, Math.min(120, Number(e.vorlauf) || 0)) * 60000;
      if (!beginn || !Number.isFinite(at) || +jetztWert < at ||
          +jetztWert > +beginn + (e.verpasste === false ? 5 * 60000 : 72 * 3600000)) continue;
      const book = DATEN;
      nachDauerhaftemSpeichern(() => {
        // A late save acknowledgement must not resurrect a revoked period or a prior book.
        if (DATEN !== book || gesperrt || DATEN.einstellungen.erinnerung.an !== true ||
            !schulferienPerioden(DATEN, +jetztWert - 3 * 86400000, +jetztWert + 2 * 86400000)
              .some(current => current.key === periode.key && current.von === periode.von && current.bis === periode.bis &&
                (!current.vertraulich || DATEN.einstellungen.sicherheit?.vertraulicheErinnerungen === true))) return;
        Bruecke.sende({ cmd: "erinnerung_zeigen", kopf: _("Appointment reminder"), rumpf: periode.name,
          art: e.art, stil: "system", einmalSchluessel: periode.key,
          einmalBuch: typeof DATEN.syncEpoch === "string" ? DATEN.syncEpoch : "" });
      });
    }
    let ausnahmekopien = null;
    const ausnahmekopieIds = (eintrag) => {
      const inhalt = icsAusnahmekopieInhalt(eintrag);
      if (inhalt === null) return [eintrag.id];
      if (ausnahmekopien === null) {
        ausnahmekopien = new Map();
        for (const original of DATEN.termine) {
          if (schulferienAusgeschlossen(original)) continue;
          const schluessel = icsAusnahmekopieInhalt(original);
          if (schluessel === null) continue;
          if (!ausnahmekopien.has(schluessel)) ausnahmekopien.set(schluessel, []);
          ausnahmekopien.get(schluessel).push(original.id);
        }
      }
      return ausnahmekopien.get(inhalt) || [eintrag.id];
    };
     const ausnahmekopieMarken = (eintrag, at, modus) => {
       const quelle = eintrag.icsQuelleId || eintrag.syncKalenderUid || eintrag.kalenderQuelle?.id || "";
       const ausnahme = alteAndroidTerminIdentitaet(eintrag);
       return ausnahmekopieIds(eintrag).map(id => JSON.stringify([false, quelle, id, at, ausnahme?.key, modus]));
     };
     const meldeZeitpunkt = (eintrag, aufgabe, at, modus = "absolute") => {
       const quelle = eintrag.icsQuelleId || eintrag.syncKalenderUid || eintrag.kalenderQuelle?.id || "";
       if (!aufgabe && hatIcsAusnahme(eintrag) && !eintrag.id.startsWith("custom:")) {
         // Keep the existing per-ID key for every copy while the organizer is open.
         const marken = ausnahmekopieMarken(eintrag, at, modus);
        const gemeldet = marken.some(marke => gemeldeteTermine.has(marke));
        for (const marke of marken) gemeldeteTermine.add(marke);
        return !gemeldet;
      }
      const kopie = aufgabe ? null : kalenderKopieErinnerungsschluessel(eintrag, at);
      const id = kopie === null ? JSON.stringify([aufgabe, quelle, eintrag.id, at])
        : JSON.stringify(["kalenderkopie", kopie]);
      const alt = kopie === null ? null : kalenderKopieErinnerungsschluessel(eintrag, at, false);
      const altId = alt === null || alt === kopie ? null : JSON.stringify(["kalenderkopie", alt]);
      const gemeldet = gemeldeteTermine.has(id) || (altId !== null && gemeldeteTermine.has(altId));
      gemeldeteTermine.add(id);
       if (altId !== null) gemeldeteTermine.add(altId);
       return !gemeldet;
     };
     const meldeAusnahme = (eintrag, at, mode, titel) => {
       const kopf = _("Appointment reminder");
       if (!macCalendarDurableReceipts || !macCalendarReceiptEligible(eintrag)) {
         meldeErinnerung(kopf, titel);
         return;
       }
       const book = DATEN, marken = ausnahmekopieMarken(eintrag, at, mode);
       const verwerfen = () => {
         if (DATEN === book) for (const marke of marken) gemeldeteTermine.delete(marke);
       };
       nachDauerhaftemSpeichern(() => {
         if (DATEN !== book) return;
         const proof = { revision: letzterSpeicherSha256, id: eintrag.id, at, mode };
          if (macCalendarReminderDue(proof)) meldeErinnerung(kopf, titel, undefined, proof);
         else verwerfen();
       }, verwerfen);
     };
     const absoluteMeldungen = (eintrag, aufgabe) => {
       for (const { at, titel } of festeKalenderAlarme(eintrag, aufgabe)) {
         if (+jetztWert < at || +jetztWert > at + 5 * 60000 || !meldeZeitpunkt(eintrag, aufgabe, at)) continue;
         if (aufgabe) meldeErinnerung(_("Task reminder"), titel);
         else meldeAusnahme(eintrag, at, "absolute", titel);
      }
    };''')
    reminder = replace_once(reminder, "      if (schulferienAusgeschlossen(t)) continue;\n      const zeitpunkt = terminZeitpunkt(t);",
                            "      if (schulferienAusgeschlossen(t)) continue;\n"
                            '''      absoluteMeldungen(t, false);
      if (!t.id.startsWith("custom:") && alteAndroidTerminIdentitaet(t)) {
        for (const { mode, at, until } of icsAusnahmeErinnerungen(t, Number(e.vorlauf) || 0)) {
          if (+jetztWert < at || +jetztWert > until + 5 * 60000 || !meldeZeitpunkt(t, false, at, mode)) continue;
           meldeAusnahme(t, at, mode, t.titel || _("Untitled"));
        }
        continue;
      }
      const zeitpunkt = terminZeitpunkt(t);''')
    reminder = replace_once(reminder, "      if (!tage || t.standardErinnerung !== false) {",
                            "      if (t.nativeCalendarImport?.version === 1 ? t.standardErinnerung !== false : !tage || t.standardErinnerung !== false) {")
    reminder = replace_once(reminder, '''        if (gemeldeteTermine.has(meldung.id) || jetztWert < meldung.ab) continue;
        if (jetztWert > new Date(meldung.ende.getTime() + 5 * 60000)) continue;
        gemeldeteTermine.add(meldung.id);''', '''        if (jetztWert < meldung.ab || jetztWert > new Date(meldung.ende.getTime() + 5 * 60000) ||
            !meldeZeitpunkt(t, false, +meldung.ab)) continue;''')
    task_start = reminder.index("    for (const aufgabe of DATEN.aufgaben.concat(customAufgabenFuerErinnerung())) {")
    task_end = reminder.index("\n    }\n  }", task_start) + len("\n    }")
    reminder = reminder[:task_start] + '''    for (const aufgabe of DATEN.aufgaben.concat(customAufgabenFuerErinnerung())) {
      absoluteMeldungen(aufgabe, true);
      let alarms;
      try { alarms = window.MacBeta.taskAlarms(aufgabe, organizerZeitzone()); }
      catch (_) { window.MacBeta.reminderError(); continue; }
      for (const alarm of alarms) {
        if (+jetztWert < alarm.at || +jetztWert > alarm.at + 5 * 60000 ||
            !meldeZeitpunkt(aufgabe, true, alarm.at)) continue;
        const dueDate = new Date(alarm.dueAt), dueParts = organizerDatumzeitTeile(dueDate);
        const wann = alarm.days ? uebersetztMehrzahl("in %(count)s day", "in %(count)s days", alarm.days)
          : (aufgabe.faelligZeit ? uebersetzt("at %(time)s", {
            time: zeitText(isoHeute(dueDate), pad2(dueParts.stunde) + ":" + pad2(dueParts.minute)) }) : _("today"));
        meldeErinnerung(alarm.days ? _("Task reminder") : _("Task is due"),
          uebersetzt("%(title)s - %(when)s", { title: aufgabe.titel, when: wann }));
      }
    }''' + reminder[task_end:]
    text = text[:reminder_start] + reminder + text[reminder_end:]
    # The desktop creates its first welcome note after normalizing the book.
    # Normalize that newly generated record before its first native save so a
    # reopen adds no delayed metadata defaults to an otherwise untouched profile.
    welcome_before = "        DATEN.notizen.push(willkommensNotiz());"
    welcome_after = "        DATEN.notizen.push(normalisiere({ notizen: [willkommensNotiz()] }).notizen[0]);"
    if welcome_before in text:
        text = replace_once(text, welcome_before, welcome_after)
    elif text.count(welcome_after) != 1:
        raise ValueError("Canonical welcome normalization anchor changed")
    # No automatic deletion of tombstones/trash in a port without a recovery journal.
    text = replace_once(text, "      raeumeTombstonesAuf();\n      const papierkorbBereinigt = raeumePapierkorbAuf();",
                        "      const papierkorbBereinigt = false;")
    school_merge = '      const { teile, doppelt, counts, changed } = ergebnis;\n      if (changed || ferienRegeln) {'
    if school_merge in text:
        before_rules = '      let ergebnis;\n      if (ferienRegeln) {'
        text = replace_once(text, before_rules,
                            '      const calendarMetadata = window.MacBeta.calendarMetadata(DATEN, nutzlast, false);\n' + before_rules)
        text = replace_once(text, school_merge,
                            '      const { teile, doppelt, counts, changed } = ergebnis;\n'
                            '      if (calendarMetadata) window.MacBeta.calendarMetadata(DATEN, nutzlast, true);\n'
                            '      if (changed || ferienRegeln || calendarMetadata) {')
    else:
        merge_calls = [
            '      const { teile, doppelt, changed } = wendeDateiImportDatenAn(nutzlast, termineNormalisiert, kontaktPruefung);',
            '      const { teile, doppelt, counts, changed } = wendeDateiImportDatenAn(nutzlast, termineNormalisiert, kontaktPruefung);']
        merge_call = next((call for call in merge_calls if call + '\n      if (changed) {' in text), None)
        if merge_call is None:
            raise ValueError("Canonical calendar merge anchor changed")
        text = replace_once(text, merge_call + '\n      if (changed) {',
                            '      const calendarMetadata = window.MacBeta.calendarMetadata(DATEN, nutzlast, false);\n' +
                            merge_call + '\n' +
                            '      if (calendarMetadata) window.MacBeta.calendarMetadata(DATEN, nutzlast, true);\n'
                            '      if (changed || calendarMetadata) {')
    # Reuse canonical offline phone metadata; never guess native country prefixes.
    text = replace_once(text, '  function oeffneSozial(eintrag) {\n    if (!Bruecke.vorhanden) return nurImProgramm();',
                        '  function oeffneSozial(eintrag) {\n    if (!Bruecke.vorhanden) return nurImProgramm();\n'
                        '    const nummer = telefonSchluessel(eintrag.wert, telefonHeimatland()).split("x", 1)[0];')
    text = replace_once(text, '      aktionArt: eintrag.aktionArt || "", aktionZiel: eintrag.aktionZiel || "",\n      land: telefonHeimatland() });',
                        '      aktionArt: eintrag.aktionArt || "", aktionZiel: eintrag.aktionZiel || "",\n      land: telefonHeimatland(), nummer: /^\\+[1-9][0-9]{5,14}$/.test(nummer) ? nummer : "" });')
    # Keep portable provider IDs so old books and other editions can still read them.
    text = replace_once(text, '["auto", _("GNOME Maps, otherwise OpenStreetMap")]',
                        '["auto", _("Default") + " — Apple Maps"]')
    text = replace_once(text, '["gnome-maps", _("GNOME Maps only")]',
                        '["gnome-maps", _("Apple Maps")]')
    # Keep portable settings in the document while removing entry points that
    # only exist for the Linux/Windows office and device bridges.
    address_begin = text.index('    const briefHak = document.createElement("input");')
    address_end = text.index('    const karteHak = document.createElement("input");', address_begin)
    text = replace_once(text, text[address_begin:address_end], "")
    office_begin = text.index('    const holReihe = el("div", "knopfreihe");')
    office_end = text.index("    ab.append(holReihe);", office_begin) + len("    ab.append(holReihe);\n")
    text = replace_once(text, text[office_begin:office_end], "")
    text = replace_once(text, "brief: briefHak.checked, briefLayout: briefLayout.value,\n        ", "")
    text = replace_once(text, "briefHak, briefLayout, ", "")
    for start, end in [
        ("    if (!eigenesProfil && ea.brief && anschriften.length)", "    if (ea.karte"),
        ("    const mobilnummern = smsNummern(k);", "    if (eigenesProfil) wege.append("),
    ]:
        begin = text.index(start, text.index('    const wege = el("div", "k-wege");'))
        finish = text.index(end, begin)
        text = replace_once(text, text[begin:finish], "")
    text = replace_once(text, '    if (eigenesProfil) wege.append(bildknopf("post", _("Send"), eigenesProfilSenden));\n', "")
    profile_begin = text.index("    const exportCard = () => {")
    profile_end = text.index("    registriereFormEditor(form, store,", profile_begin)
    text = replace_once(text, text[profile_begin:profile_end], '''    const buttons = el("div", "knopfreihe");
    buttons.append(knopf(_("Save"), "haupt", store));
    form.append(buttons);
''')
    text = replace_once(text, 'for (const url of kontaktWebseiten(k)) {',
                        'for (const url of kontaktWebseiten(k).filter(url => url.startsWith("https://"))) {')
    text = replace_once(text, 'web.href = url; web.title = url;',
                        '''web.href = url; web.title = url;
      web.addEventListener("click", event => {
        event.preventDefault();
        oeffneSozial({ dienst: "custom", wert: url });
      });''')
    text = replace_once(text, "    ziel.append(werkzeuge, tablet, zeichenflaeche, status, tabletHilfe);",
                        '    status.textContent = ""; ziel.append(werkzeuge, zeichenflaeche, status);')
    text = replace_once(text, '    document.addEventListener("contextmenu", beiRechtsklick);', "")
    text = replace_once(text, '    if (an) feld.setAttribute("lang", rechtschreibSprache());', "")
    app.write_text(text)
    adapter = snapshot[str((BETA / "Projection/macos-beta.js").relative_to(REPO))].decode()
    adapter = replace_once(adapter, "/*GENERATED_COMMANDS*/[]", json.dumps(commands(snapshot)))
    adapter = replace_once(adapter, '    prepareNativeRestore(text, operationID) {', '''    nativeRestoreCurrent(operationID) {
      return ready && restorePending && nativeRestoreLocked && !nativeRestoreRestartRequired &&
        !systemSyncActive && nativeRestoreOperation === operationID && nativeRestoreApplied === null;
    },
    prepareNativeRestore(text, operationID) {''')
    # A rejected desktop packet cannot settle an unrelated ID-less Mac restore.
    adapter = replace_once(adapter, '    receive(method, payload) {', '''    receive(method, payload) {
      if (method === "sicherungWiederhergestellt" && (payload?.ok !== false || payload.requestId != null)) return;
      if (method === "failure" && payload.requestId != null &&
          ["sicherung_wiederherstellen", "macos_gesamtarchiv_importieren"].includes(payload.cmd) &&
          !payload.restartRequired && !payload.restoreInProgress) { show(payload.fehler || unsupported); return; }''')
    # Retire a prepared model on actual abort or restart, never on a busy
    # response. Leave lock ownership and the final verified release in MacBeta.
    adapter = replace_once(adapter, '    nativeRestoreOperation = null; nativeRestoreApplied = null;',
                           '''    if (nativeRestoreOperation) window.App.macOSBetaDiscardNativeRestore(nativeRestoreOperation);
    nativeRestoreOperation = null; nativeRestoreApplied = null;''')
    adapter = replace_once(adapter, '          nativeRestoreRestartRequired = true;',
                           '''          nativeRestoreRestartRequired = true;
          if (nativeRestoreOperation) window.App.macOSBetaDiscardNativeRestore(nativeRestoreOperation);''')
    adapter = replace_once(adapter, "/*GENERATED_IDENTITY*/{}", json.dumps(identity))
    adapter = replace_once(adapter, "/*GENERATED_NATIVE_TEXT*/{}",
                           json.dumps(json.loads(snapshot[str((BETA / "Resources/native-extra-i18n.json").relative_to(REPO))]), ensure_ascii=False))
    (target / "web/macos-beta.js").write_text(adapter)
    (target / "web/system-accounts.js").write_bytes(snapshot[str((BETA / "Projection/system-accounts.js").relative_to(REPO))])
    (target / "web/macos-beta.css").write_bytes(snapshot[str((BETA / "Projection/macos-beta.css").relative_to(REPO))] +
                                              b"\n" + snapshot["port-adapters/legacy-display.css"])
    index = target / "web/index.html"
    html = replace_once(strip_canonical_timezone_bootstrap(index.read_text()), "<title>Magnolie Organizer</title>",
                        f'<title>{escape(identity["name"])}</title>\n<link rel="stylesheet" href="macos-beta.css">')
    # All existing catalogs are copied and registered; locale selection still belongs to the canonical UI.
    catalogs = sorted((target / "web/i18n").glob("*.js"))
    html = replace_once(html, '<script src="i18n-active.js"></script>',
                        "\n".join('<script src="i18n/' + file.name + '"></script>' for file in catalogs))
    html = replace_once(html, '<script src="anwendung.js"></script>',
                        '<script src="macos-beta.js"></script>\n<script src="system-accounts.js"></script>\n<script src="anwendung.js"></script>')
    html = replace_once(html, '<script src="macos-beta.js"></script>',
                        '<script src="normative-timezones.js"></script>\n<script src="macos-beta.js"></script>')
    for name, data in timezone_assets(snapshot).items():
        destination = target / "web" / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
    index.write_text(html)
    # Reuse the shared gettext-generated catalogs for native standard controls.
    native = shared_catalogs(snapshot)
    extras = json.loads(snapshot[str((BETA / "Resources/native-extra-i18n.json").relative_to(REPO))])
    for locale in native:
        native[locale].update(extras.get(locale, {}))
    (target / "native-i18n.json").write_text(json.dumps(native, ensure_ascii=False, sort_keys=True) + "\n")
    (target / "BetaIdentity.json").write_text(json.dumps(identity, sort_keys=True) + "\n")
    # Bundle the canonical manual unchanged. Every asset participates in the
    # input freeze and generated tree hashes; no second manual content fork.
    for name, data in snapshot.items():
        if name.startswith(manual_prefix):
            destination = target / "manual" / name[len(manual_prefix):]
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
    mobile = snapshot["magnolie-handbuch/web/mobile-downloads.json"]
    notes = json.loads(mobile)["notes"]
    if notes["filename"] != "Magnolie-Notes.apk" or not notes["url"].endswith("/Magnolie-Notes.apk"):
        raise ValueError("Canonical Notes download must use the version-independent MobileAlias.")
    (target / "web/mobile-downloads.json").write_bytes(mobile)
    licenses = target / "Licenses"
    licenses.mkdir()
    # Keep the payload name stable and support the pinned pre-rename desktop tree.
    notice = "LICENSE.md" if "LICENSE.md" in snapshot else "LICENSING.md"
    for source, name in [(notice, "LICENSE.md"), ("PROTECTED-ASSETS-LICENSE.txt", "PROTECTED-ASSETS-LICENSE.txt"),
                         ("magnolie-organizer-windows/LICENSE", "GPL-3.0.txt"),
                         ("magnolie-organizer/web/places-NOTICE.txt", "places-NOTICE.txt"),
                         (CALENDAR_NOTICE, Path(CALENDAR_NOTICE).name)]:
        (licenses / name).write_bytes(snapshot[source])


def tree_hashes(root):
    result = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError("Symlink in generated output.")
        if path.is_file() and path.name != "ProjectionManifest.json":
            result[str(path.relative_to(root))] = digest(path.read_bytes())
    return result


def frozen(snapshot):
    freeze = json.loads(FREEZE.read_text())
    if freeze.get("inputs") != inventory(snapshot):
        raise ValueError("Desktop or adapter changed since the explicit freeze. Refusing stale UI; freeze again after desktop work finishes.")
    return freeze


def verify():
    from project_import_helper import canonical_temporary_root
    snapshot = inputs()
    freeze = frozen(snapshot)
    manifest = json.loads((GENERATED / "ProjectionManifest.json").read_text())
    if manifest.get("inputs") != freeze["inputs"] or manifest.get("outputs") != tree_hashes(GENERATED):
        raise ValueError("Generated payload differs from its frozen input/output manifest.")
    # A manifest is not authority for hand-edited payloads; reproduce the projection and compare.
    with tempfile.TemporaryDirectory(prefix="macOS-Beta-check-") as temp:
        expected = canonical_temporary_root(temp) / "UI"
        project(snapshot, expected)
        if tree_hashes(expected) != tree_hashes(GENERATED):
            raise ValueError("Generated UI is not the reproducible canonical projection.")
    if inventory(inputs()) != inventory(snapshot):
        raise ValueError("Sources changed during verification.")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["audit", "freeze", "generate", "check"])
    parser.add_argument("--confirm-desktop-frozen", action="store_true")
    args = parser.parse_args()
    snapshot = inputs()
    if args.action == "audit":
        print(json.dumps({"inputFiles": len(snapshot), "commands": commands(snapshot),
                          "freezeExists": FREEZE.exists(), "generatedExists": GENERATED.exists()}, indent=2))
    elif args.action == "freeze":
        if not args.confirm_desktop_frozen:
            raise ValueError("Explicit --confirm-desktop-frozen required; do not freeze ongoing desktop edits.")
        if inventory(inputs()) != inventory(snapshot):
            raise ValueError("Sources changed during freeze.")
        FREEZE.write_text(json.dumps({"format": 1, "inputs": inventory(snapshot)}, indent=2) + "\n")
        print("Recorded explicit macOS source freeze; no UI or app built.")
    elif args.action == "generate":
        freeze = frozen(snapshot)
        with tempfile.TemporaryDirectory(prefix=".macOS-Beta-projection-", dir=BETA) as temp:
            stage = Path(temp) / "UI"
            project(snapshot, stage)
            if inventory(inputs()) != inventory(snapshot):
                raise ValueError("Sources changed during generation.")
            manifest = {"format": 1, "name": "Magnolie Organizer macOS", "inputs": freeze["inputs"],
                        "outputs": tree_hashes(stage), "nativeValidated": False}
            (stage / "ProjectionManifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
            if GENERATED.is_symlink():
                raise ValueError("Symlinked output refused.")
            if GENERATED.exists():
                if not (GENERATED / "ProjectionManifest.json").is_file():
                    raise ValueError("Existing unowned output refused.")
                previous = json.loads((GENERATED / "ProjectionManifest.json").read_text())
                if (previous.get("name") not in {"Magnolie Organizer macOS", "Magnolie Organizer macOS Beta"}
                        or previous.get("outputs") != tree_hashes(GENERATED)):
                    raise ValueError("Existing output was modified; retaining it instead of overwriting.")
                shutil.rmtree(GENERATED)
            stage.rename(GENERATED)
        print("Generated frozen macOS UI. Native build/testing still required.")
    else:
        verify()
        print("Frozen macOS projection verified; this is not native validation.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        print("macOS Beta projection blocked: " + str(error), file=sys.stderr)
        sys.exit(1)
