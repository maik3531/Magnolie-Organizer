/* SPDX-License-Identifier: MPL-2.0
 * Magnolie's explicitly scoped control adapter for the bundled TbSync host.
 * Account credentials remain in the host/provider; public replies are projected.
 */
import * as accounts from "./accounts.mjs";
import { serialize } from "../vendor/tbsync/storage-queue.mjs";
import * as folders from "./folders.mjs";
import * as ui from "./messaging-ui.mjs";
import { isProviderConnected } from "./router.mjs";

const caller = "magnolie-bridge@magnolie-organizer.org";
// TbSync indexes providers by their announced shortName, not their add-on ID.
const provider = "eas";
let login = { pending: false, error: false, cancelled: false };
const sourceTickets = new Map();
const sourceTicketLifetime = 25000;
let sourceClock = { last: 0 };
function sourceTime() {
  let now;
  try { now = globalThis.performance.now(); } catch { /* Inspect must still work. */ }
  if (!Number.isFinite(now) || now < sourceClock.last) {
    sourceTickets.clear();
    // Replace the clock identity too: an enable in preflight already took
    // its ticket out of the map and must not survive a clock discontinuity.
    sourceClock = { last: 0 };
    return null;
  }
  sourceClock.last = now;
  return now;
}
function sourceTicketValid(ticket, now) {
  return now !== null && ticket?.clock === sourceClock && now - ticket.issued < sourceTicketLifetime;
}
let sourceBusy = false;
let changingAccount = false;
const accountBusy = () => changingAccount || login.pending;
const sourceText = (value, maximum = 256) => typeof value === "string" && value.length > 0 && value.length <= maximum &&
  value === value.trim().normalize("NFC") && !/[\x00-\x1f\x7f-\x9f\uD800-\uDFFF]/u.test(value);
async function sourceDigest(value) {
  const bytes = new TextEncoder().encode(JSON.stringify(value));
  return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)), byte => byte.toString(16).padStart(2, "0")).join("");
}
function sourceAccount(accountId, account) {
  if (!sourceText(accountId) || account?.accountId !== accountId || account.provider !== provider ||
      account.enabled !== true || account.error) throw new Error("source_folder_unavailable");
  const { servertype, server, user } = account.custom || {};
  if (![user, server, servertype].every(value => sourceText(value, 2048)))
    throw new Error("source_folder_identity_unavailable");
  return [provider, accountId, servertype, server, user];
}
function sourceSnapshot(owner, row) {
  // Capture primitive values before hashing. Neither the host row nor this
  // internal snapshot may be spread into a public reply.
  const { accountId, folderId, targetType, sessionId, readOnly, downloadOnly, selected, targetID } = row;
  if (accountId !== owner[1] || !sourceText(folderId) || !["contacts", "calendars"].includes(targetType) ||
      typeof sessionId !== "string" || sessionId.length !== 36 ||
      !/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(sessionId) ||
      ![selected, readOnly, downloadOnly].every(value => typeof value === "boolean"))
    throw new Error("source_folder_unavailable");
  if (targetID != null && targetID !== "" && !sourceText(targetID, 1024)) throw new Error("source_folder_unavailable");
  const serverID = row.custom?.serverID ?? null, target = targetID || null;
  if (serverID !== null && !sourceText(serverID, 2048)) throw new Error("source_folder_identity_unavailable");
  if (!selected && target !== null) throw new Error("source_folder_unavailable");
  return { identity: [...owner, folderId, targetType, serverID], selected, target,
    sessionId, readOnly, downloadOnly };
}
// Both host getters read directly. Queue one pass with TbSync writes;
// hashing and provider calls must stay outside the storage queue.
async function captureSourceFolder(accountId, folderId) {
  const owner = sourceAccount(accountId, await accounts.get(accountId));
  const rows = await folders.listForAccount(accountId);
  if (!isProviderConnected(provider)) throw new Error("source_folder_unavailable");
  const matches = rows.filter(row => row.folderId === folderId);
  if (matches.length !== 1) throw new Error("source_folder_unavailable");
  return sourceSnapshot(owner, matches[0]);
}
async function sourceFolder(accountId, folderId, ticket = null) {
  if (!sourceText(accountId) || !sourceText(folderId) || !isProviderConnected(provider)) throw new Error("source_folder_unavailable");
  const capture = () => captureSourceFolder(accountId, folderId);
  const snapshot = await serialize(capture);
  const { selected, target, sessionId, readOnly, downloadOnly } = snapshot;
  const identity = await sourceDigest(snapshot.identity);
  const revision = await sourceDigest([identity, selected, target, sessionId, readOnly, downloadOnly]);
  if (ticket && (!sourceTicketValid(ticket, sourceTime()) || revision !== ticket.current.revision))
    throw new Error("source_folder_preparation_changed");

  // Both digests yield. Re-read through the host even if the old objects
  // still look unchanged. Keep comparison and RPC admission in this turn.
  const fresh = await serialize(capture);
  if (!isProviderConnected(provider) || JSON.stringify(fresh) !== JSON.stringify(snapshot))
    throw new Error("source_folder_unavailable");
  if (ticket) {
    if (!sourceBusy || accountBusy()) throw new Error("source_folder_busy");
    if (!sourceTicketValid(ticket, sourceTime())) throw new Error("source_folder_preparation_changed");
    // Never recreate an already selected target. Keep the normal provider guards.
    if (!selected) await ui.invokeRpc("setFolderSelected", { accountId, folderId, selected: true });
  }
  const current = { protocol: 1, version: 1, account_id: accountId, folder_id: folderId, kind: snapshot.identity[6],
    source_identity: identity, revision, selected, target_id: target,
    // This API confirms folder setup only. A materialized cache or empty queue
    // is NOT a successful EAS data synchronization or remote write receipt.
    provider_sync_confirmed: false };
  return { current, sessionId, readOnly, downloadOnly };
}
async function sourceControl(message) {
  const apply = message.op === "source-folder-enable";
  // The trusted caller spends a ticket on the attempt, even if the request
  // is malformed or another mutation already owns the provider.
  const ticket = apply ? sourceTickets.get(message.token) : undefined;
  if (apply) sourceTickets.delete(message.token);
  const expected = ["protocol", "op", "accountId", "folderId", ...(apply ? ["token", "revision"] : [])];
  if (Object.keys(message).length !== expected.length || Object.keys(message).some(key => !expected.includes(key))) throw new Error("invalid_source_folder_request");
  if (accountBusy() || sourceBusy && message.op !== "source-folder-inspect") throw new Error("source_folder_busy");
  const now = sourceTime();
  for (const [token, pending] of sourceTickets) if (!sourceTicketValid(pending, now)) sourceTickets.delete(token);
  if (message.op === "source-folder-inspect") return { ...(await sourceFolder(message.accountId, message.folderId)).current, state: "current" };
  if (!apply) {
    if (now === null) throw new Error("source_folder_preparation_changed");
    const clock = sourceClock;
    if (sourceTickets.size >= 16) throw new Error("source_folder_busy");
    const { current } = await sourceFolder(message.accountId, message.folderId), token = crypto.randomUUID();
    if (sourceTickets.size >= 16 || sourceBusy || accountBusy()) throw new Error("source_folder_busy");
    const issued = sourceTime();
    if (issued === null || clock !== sourceClock) throw new Error("source_folder_preparation_changed");
    sourceTickets.set(token, { current, issued, clock });
    return { ...current, state: "prepared", token };
  }
  if (!sourceTicketValid(ticket, now) || ticket.current.account_id !== message.accountId || ticket.current.folder_id !== message.folderId ||
      ticket.current.revision !== message.revision) throw new Error("source_folder_preparation_changed");
  sourceBusy = true;
  try {
    const before = await sourceFolder(message.accountId, message.folderId, ticket);
    const { current } = before;
    const after = await sourceFolder(message.accountId, message.folderId);
    const saved = after.current;
    if (before.sessionId !== after.sessionId || before.readOnly !== after.readOnly ||
        before.downloadOnly !== after.downloadOnly ||
        saved.source_identity !== current.source_identity || !saved.selected || !saved.target_id ||
        current.selected && current.target_id !== saved.target_id) throw new Error("source_folder_setup_unconfirmed");
    return { ...saved, state: "selected" };
  } finally { sourceBusy = false; }
}
function requireCatalogAvailable() {
  if (!isProviderConnected(provider) || accountBusy() || sourceBusy) throw new Error("source_folder_unavailable");
}

// Run one read pass on the same queue as TbSync's account and folder writes.
// The three host reads do not enqueue. Never hash or dispatch an RPC here.
async function captureCatalog() {
  requireCatalogAvailable();
  const owned = (await accounts.list()).filter(account => account.provider === provider && account.enabled === true);
  if (owned.length > 32) throw new Error("source_folder_limit");
  const owners = owned.map(account => sourceAccount(account.accountId, account));
  if (new Set(owners.map(owner => owner[1])).size !== owners.length) throw new Error("source_folder_unavailable");
  const catalog = [];
  let total = 0;
  for (const owner of owners) {
    requireCatalogAvailable();
    const accountId = owner[1], rows = await folders.listForAccount(accountId);
    if (rows.length > 256) throw new Error("source_folder_limit");
    const ids = new Set(), entries = [];
    for (const row of rows) {
      // Even a hidden task can make a supported folder ID ambiguous.
      if (row.accountId !== accountId || !sourceText(row.folderId) || ids.has(row.folderId))
        throw new Error("source_folder_unavailable");
      ids.add(row.folderId);
      if (!["contacts", "calendars"].includes(row.targetType)) continue;
      if (++total > 256 || !sourceText(row.displayName, 256)) throw new Error("source_folder_limit");
      entries.push({ name: row.displayName, snapshot: sourceSnapshot(owner, row) });
    }
    catalog.push({ owner, count: rows.length, entries });
    const current = sourceAccount(accountId, await accounts.get(accountId));
    if (JSON.stringify(current) !== JSON.stringify(owner)) throw new Error("source_folder_unavailable");
  }
  requireCatalogAvailable();
  return catalog;
}

async function sourceList(message) {
  if (Object.keys(message).length !== 2 || message.protocol !== 1 || message.op !== "source-folder-list") throw new Error("invalid_source_folder_request");
  requireCatalogAvailable();
  const catalog = await serialize(captureCatalog);
  const result = [];
  for (const { entries } of catalog) {
    for (const { name, snapshot } of entries) {
      const { selected, target, sessionId, readOnly, downloadOnly } = snapshot;
      const identity = await sourceDigest(snapshot.identity);
      const revision = await sourceDigest([identity, selected, target, sessionId, readOnly, downloadOnly]);
      result.push({ protocol: 1, version: 1, account_id: snapshot.identity[1], folder_id: snapshot.identity[5],
        kind: snapshot.identity[6], source_identity: identity, revision, selected, target_id: target,
        provider_sync_confirmed: false, name });
    }
  }
  requireCatalogAvailable();
  const fresh = await serialize(captureCatalog);
  requireCatalogAvailable();
  if (JSON.stringify(fresh) !== JSON.stringify(catalog)) throw new Error("source_folder_unavailable");
  return { protocol: 1, version: 1, complete: true, folders: result };
}

function startLogin(op, args) {
  // Set pending synchronously, including during a reentrant provider call.
  const current = { pending: true, error: false, cancelled: false, attempt: crypto.randomUUID() };
  login = current;
  const failed = error => {
    current.cancelled = error?.code === "E:CANCELLED";
    current.error = !current.cancelled;
  };
  try {
    ui.invokeRpc(op, args).then(async result => {
      if (op !== "addAccount" || !result?.accountId) return;
      await ui.invokeRpc("setAccountEnabled", { accountId: result.accountId, enabled: true });
      await ui.invokeRpc("setAutoSyncInterval", { accountId: result.accountId, minutes: 10 });
    }, failed).catch(() => {
      // Creation already succeeded. Enabling or scheduling failed.
      current.error = true;
    }).finally(() => { current.pending = false; });
    return current.attempt;
  } catch (error) {
    // No accepted start receipt: preserve the synchronous failure path.
    failed(error);
    current.pending = false;
    throw error;
  }
}

async function status() {
  const observed = login;
  const visible = [];
  for (const account of await accounts.list()) {
    if (account.provider !== provider) continue;
    const rows = await folders.listForAccount(account.accountId);
    visible.push({ id: account.accountId, name: account.accountName,
      enabled: account.enabled === true, error: !!account.error,
      lastSync: account.lastSyncTime || 0,
      folders: rows.map(row => ({ id: row.folderId, name: row.displayName,
        type: row.targetType, selected: row.selected === true,
        target: row.targetID || "", error: !!row.error, lastSync: row.lastSyncTime || 0 })) });
  }
  // EAS folders may exist in TbSync, but this control adapter does not expose
  // their task data to Magnolie's CalDAV transport.
  return { protocol: 1, ready: isProviderConnected(provider), login: {
    ...login, cancelled: observed === login && !login.pending && login.cancelled
  },
    tasks: { available: false, transport: "eas" }, accounts: visible };
}

browser.runtime.onMessageExternal.addListener((message, sender) => {
  if (sender.id !== caller || message?.protocol !== 1) return;
  if (message.op === "source-folder-list") return sourceList(message);
  if (["source-folder-inspect", "source-folder-prepare", "source-folder-enable"].includes(message.op)) return sourceControl(message);
  if (message.op === "ping") return Promise.resolve({ protocol: 1, ready: isProviderConnected(provider) });
  if (message.op === "status") return status();
  if (["rename", "remove", "edit"].includes(message.op)) return (async () => {
    if (accountBusy() || sourceBusy) throw new Error("busy");
    changingAccount = true;
    try {
      const account = await accounts.get(message.accountId);
      if (!account || account.provider !== provider) throw new Error("unknown account");
      if (message.op === "rename") {
        if (typeof message.name !== "string" || !message.name.trim() || message.name.length > 254 || /[\r\n]/.test(message.name)) throw new Error("name");
        await accounts.update(account.accountId, { accountName: message.name.trim() });
        ui.broadcast({ type: "accounts-changed" });
      } else if (message.op === "remove") {
        await ui.invokeRpc("deleteAccount", { accountId: account.accountId });
      } else {
        return { ok: true, attempt: startLogin("editAccount", { accountId: account.accountId }) };
      }
      return { ok: true };
    } finally {
      // For edit, login.pending already owns the rest of the operation.
      changingAccount = false;
    }
  })();
  if (message.op !== "login") return;
  if (sourceBusy) return Promise.reject(new Error("source_folder_busy"));
  if (accountBusy()) return Promise.reject(new Error("busy"));
  // The provider owns its sign-in popup and credentials.
  try {
    const attempt = startLogin("addAccount", { providerId: provider });
    return Promise.resolve({ opened: true, attempt });
  } catch (error) {
    return Promise.reject(error);
  }
});
