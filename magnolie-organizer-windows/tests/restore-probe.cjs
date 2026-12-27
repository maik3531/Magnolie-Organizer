"use strict";

// Inject only in the isolated jsdom copy. These cases simulate publication
// while the previous book still has outstanding work. GUI admission would
// reject that race or drain the very save whose invalidation we must observe.
function restoreFromNative(callback, result) {
  const packets = {
    journalWiederhergestellt: { cmd: "journal_wiederherstellen", bereiche: ["all"], modus: "replace",
      snapshotId: "00000000-0000-4000-8000-000000001394" },
    sicherungWiederhergestellt: { cmd: "sicherung_wiederherstellen", pfad: "test.json", kennwort: "" },
    gesamtarchivImportiert: { cmd: "gesamtarchiv_importieren", pfad: "test.magnolie", kennwort: "",
      modus: "vollstaendig-ersetzen" }
  };
  if (!Object.hasOwn(packets, callback) || result.ok !== true || "requestId" in result ||
      "committed" in result || mcpRestoreAktiv) throw new Error("Invalid synthetic restore");
  const original = DATEN, requestId = "gui-restore:" + crypto.randomUUID();
  const job = restoreReservieren(null);
  job.callback = callback;
  job.id = requestId;
  job.pfad = packets[callback].pfad;
  if (!Bruecke.sende({ ...packets[callback], requestId }, false, job) || job.phase !== "sent")
    throw new Error("Restore did not reach the simulated native bridge");
  App[callback]({ ...result, requestId, committed: true });
  if (job.phase !== "done" || mcpRestoreAktiv || DATEN === original)
    throw new Error("Restore callback did not replace the book: " + callback);
}

module.exports = function instrumentRestore(source) {
  const anchor = "window.OrganizerTest = {";
  if (source.split(anchor).length !== 2) throw new Error("Organizer test anchor changed");
  return source.replace(anchor, () => anchor + " restoreFromNative: " + restoreFromNative.toString() + ",");
};
