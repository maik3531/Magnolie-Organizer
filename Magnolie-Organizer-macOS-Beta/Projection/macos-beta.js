"use strict";

// Adapter only. Organizer models, views, styles and translations remain generated desktop code.
(() => {
  const allowed = new Set(/*GENERATED_COMMANDS*/[]);
  const identity = /*GENERATED_IDENTITY*/{};
  const nativeText = /*GENERATED_NATIVE_TEXT*/{};
  const methods = new Set(["adressWeg", "handbuchGeoeffnet", "init", "gespeichert", "kennwortStand", "ablage", "sicherungFertig",
    "printErgebnis", "exportErgebnis", "importErgebnis", "notizAnhangDateiErgebnis", "erinnerungStand", "vorBeenden", "mutationsSnapshot",
    "sicherungAusgewaehlt", "sicherungWiederhergestellt", "regionalErgebnis", "feiertageErgebnis", "edsStatus", "baumBriefkastenStatus",
    "baumBriefkastenGespeichert", "baumBriefkastenPruefung", "baumDavPruefung", "macOSBetaSystemSyncFinished"]);
  const unsupported = "Not implemented in Magnolie Organizer macOS Beta. Nothing was changed.";
  const notice = "macOS Beta: local editing/deletion with pre-change recovery files; encrypted JSON backup and full JSON restore; calendar, task and anniversary ICS; " +
    "attachment Save; clipboard; reminders only while open; explicitly enabled macOS system-account field synchronization. No general DAV/phone sync, background " +
    "wake, auto-update, password change/removal or office export. Printing uses the system print dialog, including Save as PDF. Native feature acceptance remains incomplete.";
  let ready = false, restorePending = false, nativeRestoreLocked = false, systemSyncActive = false;
  let nativeRestoreOperation = null, nativeRestoreApplied = null, nativeRestoreRestartRequired = false;
  function lockNativeRestore() {
    nativeRestoreLocked = true;
    document.body.inert = true;
    document.body.setAttribute("aria-busy", "true");
  }
  function unlockNativeRestore() {
    if (nativeRestoreRestartRequired) return;
    nativeRestoreLocked = false; restorePending = false;
    nativeRestoreOperation = null; nativeRestoreApplied = null;
    document.body.inert = systemSyncActive;
    if (systemSyncActive) document.body.setAttribute("aria-busy", "true");
    else document.body.removeAttribute("aria-busy");
  }
  // Mac-specific controls share the native supplementary translations without
  // replacing the canonical frontend catalogs or their plural rules.
  const tr = text => {
    const locale = window.MagnolieI18n.locale?.() || "en";
    const translated = nativeText[locale]?.[text] ?? nativeText[locale.split("-")[0]]?.[text];
    return typeof translated === "string" && translated ? translated : window.MagnolieI18n.gettext(text);
  };

  function show(text) {
    const target = document.getElementById("macos-beta-status");
    if (target) target.textContent = text;
    const panel = document.getElementById("macos-beta-capabilities");
    if (panel) panel.open = true;
  }
  function failure(payload) {
    const app = window.App;
    const command = payload.cmd;
    if (command === "regional_einstellungen") {
      const button = document.getElementById("regional-speichern");
      if (button) button.disabled = false;
    }
    show((command ? command + ": " : "") + payload.fehler);
    if (!app) return;
    const callbacks = {
      speichern: "gespeichert", entsperren: "entsperrtFehler",
      kennwort_setzen: "kennwortStand", kennwort_entfernen: "kennwortStand",
      mutations_snapshot: "mutationsSnapshot", sicherung: "sicherungFertig",
      mail: "adressWeg", karte: "adressWeg", sozial: "adressWeg",
      drucken: "printErgebnis", feiertage: "feiertageErgebnis", export: "exportErgebnis", import: "importErgebnis", import_lokal: "importErgebnis",
      erinnerung_einrichten: "erinnerungStand", erinnerung_zeigen: "erinnerungStand",
      notiz_anhang_datei: "notizAnhangDateiErgebnis", sicherung_waehlen: "sicherungAusgewaehlt",
      sicherung_wiederherstellen: "sicherungWiederhergestellt",
      regional_einstellungen: "regionalErgebnis", eds_status: "edsStatus", macos_systemzugriff: "edsStatus",
      macos_system_sync: "macOSBetaSystemSyncFinished",
      gesamtarchiv_exportieren: "gesamtarchivExportiert", gesamtarchiv_importieren: "gesamtarchivImportiert"
    };
    if (command === "sync") app.syncFehler(payload.fehler);
    else if (callbacks[command]) app[callbacks[command]](payload);
    // Do not fabricate status datasets: several desktop callbacks mutate settings on an empty reply.
  }
  function preserve(old, next, depth = 0) {
    if (depth >= 64) throw new Error("macOS Beta: JSON nesting limit exceeded.");
    if (old === null || typeof old !== "object") return next;
    if (Array.isArray(old)) {
      if (!Array.isArray(next) || next.length < old.length) {
        throw new Error("macOS Beta refused lossy normalization of existing records.");
      }
      const keyed = old.length > 0 && old.every(item => item && typeof item.id === "string");
      const ids = new Map();
      if (keyed) for (const item of next) {
        if (!item || typeof item.id !== "string" || ids.has(item.id)) throw new Error("Ambiguous record IDs.");
        ids.set(item.id, item);
      }
      old.forEach((item, index) => {
        const value = keyed ? ids.get(item.id) : next[index];
        if (keyed && !value) throw new Error("macOS Beta refused dropped record identity.");
        preserve(item, value, depth + 1);
      });
    } else {
      if (!next || typeof next !== "object" || Array.isArray(next)) {
        throw new Error("macOS Beta refused a dropped object.");
      }
      for (const [key, value] of Object.entries(old)) {
        if (!Object.hasOwn(next, key) || next[key] === undefined) {
          Object.defineProperty(next, key, { value: structuredClone(value), writable: true, enumerable: true, configurable: true });
        } else preserve(value, next[key], depth + 1);
      }
    }
    return next;
  }
  window.MacBeta = Object.freeze({
    preserve,
    text: tr,
    accountControls(account, refresh) {
      const form = document.getElementById("nextcloud-konto");
      if (!form || !account || (typeof account.revision === "string" && /^[a-f0-9]{64}$/.test(account.revision))) return;
      for (const control of form.querySelectorAll("input,button,select")) control.disabled = true;
      const button = document.createElement("button"); button.type = "button";
      button.id = "macos-dav-refresh"; button.textContent = tr("Refresh");
      button.addEventListener("click", () => { button.disabled = true; refresh(); });
      form.append(button);
    },
    systemSyncBlocked() { return !ready || restorePending || nativeRestoreLocked || nativeRestoreRestartRequired; },
    systemSyncLock(value, quiet = false) {
      systemSyncActive = value === true;
      if (systemSyncActive && !quiet) show(tr("Synchronizing …"));
      if (systemSyncActive || nativeRestoreLocked || nativeRestoreRestartRequired) {
        document.body.inert = true; document.body.setAttribute("aria-busy", "true");
      } else { document.body.inert = false; document.body.removeAttribute("aria-busy"); }
    },
    systemSyncNotice(text) { show(String(text)); },
    noteImportBlocked() { return !ready || restorePending || systemSyncActive; },
    calendarImportBlocked() { return !ready || restorePending || nativeRestoreLocked || nativeRestoreRestartRequired || systemSyncActive; },
    appleNotesImportBlocked() { return !ready || restorePending || nativeRestoreLocked || nativeRestoreRestartRequired || systemSyncActive; },
    contactImportBlocked() { return !ready || restorePending || nativeRestoreLocked || nativeRestoreRestartRequired || systemSyncActive; },
    reminderImportBlocked() { return !ready || restorePending || nativeRestoreLocked || nativeRestoreRestartRequired || systemSyncActive; },
    calendarMetadata(data, payload, commit) {
      const metadata = payload.icsImportMetadata;
      if (!metadata) return false;
      const hash = metadata.sourceSHA256, old = data.icsImportSources;
      if (metadata.version !== 1 || typeof hash !== "string" || !/^[a-f0-9]{64}$/.test(hash) ||
          !Array.isArray(metadata.calendarProperties) || metadata.calendarProperties.some(line => typeof line !== "string") ||
          (old !== undefined && (!old || typeof old !== "object" || Array.isArray(old)))) {
        throw new Error("Calendar source metadata is invalid; import was not applied.");
      }
      if (old && Object.hasOwn(old, hash)) {
        // A saved book and a fresh parser response can order object keys differently.
        // Calendar properties are ordered lines and must still match exactly.
        const ordered = (_, value) => value && typeof value === "object" && !Array.isArray(value)
          ? Object.fromEntries(Object.keys(value).sort().map(key => [key, value[key]]))
          : value;
        if (JSON.stringify(old[hash], ordered) !== JSON.stringify(metadata, ordered)) {
          throw new Error("Conflicting calendar source metadata.");
        }
        return false;
      }
      if (commit) {
        if (old === undefined) data.icsImportSources = {};
        data.icsImportSources[hash] = structuredClone(metadata);
      }
      return true;
    },
    prepareNativeRestore(text, operationID) {
      if (!ready || !restorePending) throw new Error("No validated native restore is pending.");
      const expected = window.App.macOSBetaPrepareNativeRestore(text, operationID);
      nativeRestoreOperation = operationID; lockNativeRestore();
      return expected;
    },
    applyNativeRestore(operationID, encrypted) {
      if (!ready || !restorePending) throw new Error("No validated native restore is pending.");
      if (nativeRestoreOperation !== operationID) throw new Error("Stale native restore operation.");
      const receipt = window.App.macOSBetaApplyNativeRestore(operationID, encrypted);
      nativeRestoreApplied = operationID;
      return receipt;
    },
    finishNativeRestore(operationID) {
      if (nativeRestoreRestartRequired || !nativeRestoreLocked || nativeRestoreOperation !== operationID || nativeRestoreApplied !== operationID) throw new Error("Native restore completion is stale.");
      unlockNativeRestore();
      return { operationID, released: true };
    },
    validateRestore(text) {
      if (!ready || restorePending) throw new Error("Storage is not ready.");
      window.App.macOSBetaValidateRestore(text);
      restorePending = true;
      return true;
    },
    backupControls(root, backup, restore) {
      const heading = document.createElement("h3"); heading.textContent = tr("Backups and recovery");
      const description = document.createElement("p");
      description.textContent = tr("Choose a backup file. Before restoring it, the organizer automatically creates a copy of the current data. An encrypted backup requires its password.");
      const controls = document.createElement("div"); controls.className = "knopfreihe";
      for (const [label, action] of [["Create backup", backup], ["Restore backup …", restore]]) {
        const button = document.createElement("button"); button.type = "button"; button.textContent = tr(label);
        button.addEventListener("click", action); controls.append(button);
      }
      root.append(heading, description, controls);
    },
    taskAlarms(task, organizerZone) {
      if (task.erledigt || !task.faellig || !(task.id || task.uid)) return [];
      const raw = task.icsRoundtrip || [];
      if (!Array.isArray(raw) || raw.some(line => typeof line !== "string" || /^(RRULE|RDATE|EXDATE|EXRULE|RECURRENCE-ID|DURATION)[;:]|^BEGIN:VALARM$/i.test(line)) ||
          (task.wiederholung?.art && task.wiederholung.art !== "none") ||
          ["icsRangeOverrides", "icsAusnahmeTermine", "icsAusnahmen", "icsZusatzDaten", "icsZusatzTermine", "icsTimezones"].some(key => task[key]?.length)) return [];
      const days = Number(task.individuelleErinnerungTage) || 0;
      if (task.erinnern !== true && !(Number.isInteger(days) && days >= 1 && days <= 7)) return [];
      const displayZone = task.icsAnzeigeZeitzone || organizerZone || MagnolieTime.systemIdentifier();
      const wall = (day, time) => {
        if (!/^\d{4}-\d{2}-\d{2}$/.test(day) || !/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(time)) throw new Error("Invalid task date/time.");
        const value = Date.parse(day + "T" + time + ":00Z");
        if (!Number.isFinite(value) || new Date(value).toISOString().slice(0, 16) !== day + "T" + time) throw new Error("Invalid task date/time.");
        return value;
      };
      const resolve = (local, zone, preferred = null) => {
        // Exact normative candidates: gaps are omitted, earlier folds remain
        // deterministic, and a raw UTC occurrence can select the later fold.
        const candidates = MagnolieTime.candidates(zone, local);
        return candidates.includes(preferred) ? preferred : candidates.length ? candidates[0] : null;
      };
      let sourceWall = wall(task.faellig, task.faelligZeit || "08:00"), sourceZone = displayZone;
      const displayWall = sourceWall;
      let structured = resolve(sourceWall, displayZone);
      if (structured === null) return [];
      const dueLines = raw.filter(line => /^DUE[;:]/i.test(line));
      if (dueLines.length > 1) throw new Error("Conflicting task due properties.");
      if (dueLines.length) {
        const match = /^DUE(?:(;VALUE=DATE)|;TZID=([A-Za-z0-9_+./-]+))?:(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})00(Z)?)?$/.exec(dueLines[0]);
        if (!match || (!!match[1] === !!match[6]) || (match[2] && match[8])) throw new Error("Unsupported task due property.");
        sourceWall = wall(`${match[3]}-${match[4]}-${match[5]}`, match[6] ? `${match[6]}:${match[7]}` : "08:00");
        sourceZone = match[8] ? "UTC" : match[2] || displayZone;
        const sourceDue = resolve(sourceWall, sourceZone);
        if (sourceDue === null || resolve(displayWall, displayZone, sourceDue) !== sourceDue) throw new Error("Raw task due time contradicts its display fields.");
        structured = sourceDue;
      }
      const result = [];
      for (const lead of [0, days]) {
        if (lead === 0 ? task.erinnern !== true || result.some(a => a.days === 0)
          : !Number.isInteger(lead) || lead < 1 || lead > 7) continue;
        // Calendar days in the source zone, not fixed 24-hour durations across DST.
        const at = resolve(sourceWall - lead * 86400000, sourceZone);
        if (at !== null) result.push({ at, dueAt: structured, days: lead,
          id: JSON.stringify(["macOS-Beta-task", task.id || task.uid, structured, lead, at]) });
      }
      return result;
    },
    reminderError() { show("macOS Beta: a task notification has unsupported or contradictory date/time data; it was not sent."); },
    platformNotice(root, text) {
      const paragraph = document.createElement("p");
      paragraph.className = "einst-hinweis"; paragraph.textContent = text;
      root.append(paragraph);
    },
    send(request, bridge) {
      if (!request || !allowed.has(request.cmd)) {
        const result = { cmd: request?.cmd, token: request?.token, ok: false, fehler: unsupported };
        queueMicrotask(() => failure(result));
        return true; // Request handled with a negative result, never a successful mutation ACK.
      }
      if (request.cmd === "sicherung_wiederherstellen") lockNativeRestore();
      if (request.cmd === "speichern" && (!ready || restorePending || nativeRestoreLocked)) {
        queueMicrotask(() => failure({ cmd: "speichern", id: request.id, ok: false, fehler: "Storage initialization has not succeeded." }));
        return true;
      }
      window.webkit.messageHandlers[bridge].postMessage(JSON.stringify(request));
      return true;
    },
    receive(method, payload) {
      if (method === "failure" && payload.cmd === "sicherung_wiederherstellen") {
        if (payload.restartRequired === true) {
          nativeRestoreRestartRequired = true;
          restorePending = true; lockNativeRestore();
          show(payload.fehler || "Restart is required before further editing.");
        } else if (payload.restoreInProgress === true) { lockNativeRestore(); }
        else { unlockNativeRestore(); }
      } else if (method === "sicherungWiederhergestellt" && !nativeRestoreLocked) restorePending = false;
      if (method === "failure") { failure(payload); return; }
      if (!methods.has(method)) throw new Error("Invalid native callback.");
      if (method === "init") {
        ready = false;
        window.MacBetaSystemAccounts?.reset();
        window.App.init(payload);
        ready = payload.gesperrt !== true;
      } else {
        if (method === "sicherungAusgewaehlt" && payload.abgebrochen) return;
        if (method === "importErgebnis") return window.App.macOSBetaNativeCalendarResult(payload);
        window.App[method](payload);
      }
    }
  });
  document.addEventListener("DOMContentLoaded", () => {
    const details = document.createElement("details");
    details.id = "macos-beta-capabilities";
    const summary = document.createElement("summary"); summary.textContent = identity.name + " " + identity.version;
    const info = document.createElement("p"); info.textContent = notice;
    const status = document.createElement("p"); status.id = "macos-beta-status";
    status.setAttribute("role", "status"); status.textContent = "Waiting for native storage.";
    const noteImport = document.createElement("button"); noteImport.type = "button";
    noteImport.id = "macos-note-file-import"; noteImport.textContent = "Import note files…";
    noteImport.addEventListener("click", () => window.App.macOSBetaStartNoteImport());
    details.append(noteImport);
    details.append(summary, info, status); document.body.prepend(details);
  }, { once: true });
})();
