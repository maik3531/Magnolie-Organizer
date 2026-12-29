/* GPL-3.0-or-later. Thunderbird performs all account authentication itself. */
"use strict";

var { ExtensionCommon } = ChromeUtils.importESModule("resource://gre/modules/ExtensionCommon.sys.mjs");
var { XPCOMUtils } = ChromeUtils.importESModule("resource://gre/modules/XPCOMUtils.sys.mjs");
XPCOMUtils.defineLazyGlobalGetters(this, ["URL", "TextEncoder"]);
var { MailServices } = ChromeUtils.importESModule("resource:///modules/MailServices.sys.mjs");
var { CardDAVDirectory } = ChromeUtils.importESModule("resource:///modules/CardDAVDirectory.sys.mjs");
var { cal } = ChromeUtils.importESModule("resource:///modules/calendar/calUtils.sys.mjs");
var { CalDavGenericRequest } = ChromeUtils.importESModule("resource:///modules/caldav/CalDavRequest.sys.mjs");

const D = "DAV:", A = "urn:ietf:params:xml:ns:carddav";
const limit = 16 * 1024 * 1024;
const managed = () => Services.prefs.getBoolPref("extensions.magnolie.managed", false);
let googleLogin = { pending: false, error: false };
function googleAccounts() {
  const result = new Map();
  const account = email => {
    if (!result.has(email)) result.set(email, { email, books: [], calendars: [] });
    return result.get(email);
  };
  for (const book of MailServices.ab.directories) {
    if (book.dirType === Ci.nsIAbManager.CARDDAV_DIRECTORY_TYPE &&
        book.getStringValue("carddav.url", "").startsWith("https://www.googleapis.com/")) {
      const email = book.getStringValue("carddav.username", "");
      if (email) account(email).books.push(book);
    }
  }
  for (const calendar of cal.manager.getCalendars()) {
    if (calendar.type !== "caldav" || !calendar.uri?.spec.startsWith("https://apidata.googleusercontent.com/")) continue;
    const email = calendar.getProperty("username");
    if (email) account(String(email)).calendars.push(calendar);
  }
  return result;
}
const googleNamePref = email => "extensions.magnolie.googleName." + encodeURIComponent(email);
// Only unregister local resources. Native observers may change either registry
// synchronously; a call already in progress cannot be made atomic here.
function removeGoogleAccount(account) {
  const { email } = account;
  const pref = googleNamePref(email);
  function requireMatch(ok) {
    if (!ok) throw new Error("Google removal selection changed");
  }
  function snapshot(item, book) {
    const kind = book ? item.dirType : item.type;
    const id = book ? item.URI : item.id;
    const dav = kind === (book ? Ci.nsIAbManager.CARDDAV_DIRECTORY_TYPE : "caldav");
    const raw = book ? (dav ? item.getStringValue("carddav.url", "") : "") : item.uri?.spec;
    const origin = book ? "https://www.googleapis.com" : "https://apidata.googleusercontent.com";
    let url;
    try {
      const parsed = new URL(raw);
      if (parsed.origin === origin) url = parsed.href;
    } catch (_) { /* Other local sources need not have a DAV URL. */ }
    const google = dav && typeof raw === "string" && raw.startsWith(origin + "/");
    const owner = google && (book ? item.getStringValue("carddav.username", "") : item.getProperty("username"));
    const selected = google && owner && String(owner) === email;
    // Explicit account removal includes its disabled collections, but never
    // silently accepts a change of state while processing the selection.
    const disabled = selected && (book ? !!item.disabled : !!item.getProperty("disabled"));
    return { item, book, kind, id, raw, url, owner, selected, disabled };
  }
  const plan = [...account.calendars.map(item => snapshot(item, false)),
    ...account.books.map(item => snapshot(item, true))];
  for (const entry of plan) {
    requireMatch(entry.selected && entry.owner === email && entry.url && !entry.url.includes("#") &&
      typeof entry.id === "string" && entry.id.trim() &&
      (!entry.book || /^jscarddav:\/\/[\w.-]+$/.test(entry.id)));
  }

  function verify(done) {
    const live = [...Array.from(cal.manager.getCalendars(), item => snapshot(item, false)),
      ...Array.from(MailServices.ab.directories, item => snapshot(item, true))];
    requireMatch(live.filter(row => row.selected).length === plan.length - done);
    const books = new Map(), calendars = new Map(), objects = new Map();
    function indexKey(map, key, row) {
      map.set(key, map.has(key) ? null : row);
    }
    for (const row of live) {
      indexKey(objects, row.item, row);
      const keys = row.book ? books : calendars;
      indexKey(keys, "id:" + row.id, row);
      if (row.url) indexKey(keys, "url:" + row.url, row);
    }
    for (const [index, target] of plan.entries()) {
      const { item, book, id, url } = target;
      const keys = book ? books : calendars;
      const row = objects.get(item);
      const removed = index < done;
      if (removed) requireMatch(!objects.has(item) && !keys.has("id:" + id) && !keys.has("url:" + url));
      else {
        requireMatch(row && keys.get("id:" + id) === row && keys.get("url:" + url) === row &&
          row.id === id && row.kind === target.kind &&
          row.raw === target.raw && row.owner === email && row.disabled === target.disabled);
      }
      // Check the manager's actual key as well as the object's reported key.
      let registered;
      if (!book) registered = cal.manager.getCalendarById(id);
      else {
        try { registered = MailServices.ab.getDirectory(id); }
        catch (error) {
          // AddrBookManager throws for an absent top-level CardDAV URI.
          if (!removed || error.result !== Components.results.NS_ERROR_FAILURE) throw error;
        }
      }
      requireMatch(removed ? registered == null : registered === item);
    }
  }

  verify(0);
  for (const [index, target] of plan.entries()) {
    if (target.book) MailServices.ab.deleteAddressBook(target.id);
    else cal.manager.unregisterCalendar(target.item);
    verify(index + 1);
  }
  Services.prefs.clearUserPref(pref);
  verify(plan.length);
  Services.prefs.savePrefFile(null);
  verify(plan.length);
  return { ok: true };
}

// A discovered CardDAV book has no stored username until create(). Always
// check the actual registries, including collisions outside this account.
function googleCollections(email, books) {
  const origin = books ? "https://www.googleapis.com" : "https://apidata.googleusercontent.com";
  function key(raw) {
    try {
      const url = new URL(raw);
      if (url.protocol === "https:" && url.origin === origin && !url.username && !url.password &&
          !url.href.includes("#")) return url.href;
    } catch (_) { /* Unrelated or malformed local URI. */ }
    return null;
  }
  const address = item => books ? item.getStringValue("carddav.url", "") : item.uri?.spec;
  const usable = item => books
    ? item.getStringValue("carddav.username", "") === email && !item.disabled
    : item.type === "caldav" && item.getProperty("username") === email && !item.getProperty("disabled");

  // An observer can remove or reassign a conflicting entry before our turn.
  // Never reuse a URL or calendar ID seen occupied during this operation.
  const occupied = new Set(), blocked = new Set(), ids = new Set();
  const registered = new Map();
  function inventory() {
    const entries = new Map();
    for (const item of books ? MailServices.ab.directories : cal.manager.getCalendars()) {
      if (books && item.dirType !== Ci.nsIAbManager.CARDDAV_DIRECTORY_TYPE) continue;
      if (!books && item.id) ids.add(item.id);
      const raw = address(item);
      const url = key(raw);
      if (!url) continue;
      occupied.add(url);
      if (entries.has(url) || !raw.startsWith(origin + "/") || !usable(item)) blocked.add(url);
      entries.set(url, blocked.has(url) ? null : item);
    }
    return entries;
  }

  // CardDAV discovery normally supplies only url, name and create(). Keep
  // absent metadata distinct from metadata added by an intervening observer.
  function candidate(item) {
    const raw = books ? item?.url : item?.uri?.spec;
    const url = key(raw);
    if (!url || !String(raw).startsWith(origin + "/")) return null;
    if (books) {
      if (item.disabled || ("username" in item && item.username !== email) ||
          ("owner" in item && item.owner !== email) ||
          ("type" in item && item.type !== "carddav") ||
          ("dirType" in item && item.dirType !== Ci.nsIAbManager.CARDDAV_DIRECTORY_TYPE)) return null;
      return { item, url, raw: String(raw), username: item.username, owner: item.owner,
        type: item.type, dirType: item.dirType };
    }
    const id = item.id;
    if (!usable(item) || typeof id !== "string" || !id.trim()) return null;
    return { item, url, raw, id };
  }
  function unchanged(plan) {
    const live = candidate(plan.item);
    return live && live.url === plan.url && live.raw === plan.raw && live.id === plan.id &&
      live.username === plan.username && live.owner === plan.owner &&
      live.type === plan.type && live.dirType === plan.dirType;
  }
  function matches(entries, url) {
    const current = entries.get(url);
    return !!current && (!registered.has(url) || current.id === registered.get(url));
  }

  const before = inventory();
  const required = new Set();
  for (const [url, owned] of before) if (owned) required.add(url);
  let complete = true;
  return {
    observe: inventory,
    apply(found, observeCalendars) {
      if (!Array.isArray(found)) throw new Error("Missing Google discovery result");
      const unique = new Map(), plannedIds = new Map();
      inventory();
      // Bind the entire list before any create(), setProperty() or registration.
      for (const item of found) {
        const url = key(books ? item?.url : item?.uri?.spec);
        if (!url) { complete = false; continue; }
        required.add(url);
        const plan = candidate(item);
        if (!plan || plan.url !== url) { unique.set(url, null); continue; }
        if (!books) {
          const previous = plannedIds.get(plan.id);
          if (previous && previous !== url) {
            unique.set(previous, null);
            unique.set(url, null);
          }
          plannedIds.set(plan.id, url);
        }
        if (!unique.has(url)) unique.set(url, plan);
      }
      for (const [url, plan] of unique) {
        const now = inventory();
        if (!plan || !unchanged(plan)) { complete = false; continue; }
        if (occupied.has(url)) {
          if (!matches(now, url)) complete = false;
          continue;
        }
        const { item, id } = plan;
        if (books) {
          item.create();
          observeCalendars();
        } else {
          if (ids.has(id)) { complete = false; continue; }
          item.setProperty("suppressAlarms", true);
          // Property observers run synchronously, including on an unregistered candidate.
          inventory();
          if (occupied.has(url) || ids.has(id) || !unchanged(plan)) { complete = false; continue; }
          cal.manager.registerCalendar(item);
          registered.set(url, id);
        }
        if (!matches(inventory(), url)) complete = false;
      }
    },
    verified() {
      const after = inventory();
      return complete && required.size > 0 && Array.from(required).every(url => matches(after, url));
    },
  };
}

async function signInGoogle(email) {
  const { CardDAVUtils } = ChromeUtils.importESModule("resource:///modules/CardDAVUtils.sys.mjs");
  const books = googleCollections(email, true);
  const calendars = googleCollections(email, false);
  books.apply(await CardDAVUtils.detectAddressBooks(email, "", "https://www.googleapis.com/.well-known/carddav", false, false), calendars.observe);
  calendars.apply(await cal.provider.caldav.detectCalendars(email, "", "https://apidata.googleusercontent.com", false));
  Services.prefs.savePrefFile(null);
  // Local coverage only. Neither registration waits for the initial sync.
  const haveBooks = books.verified();
  const haveCalendars = calendars.verified();
  if (!haveBooks || !haveCalendars) throw new Error("Incomplete local Google registration");
}
function bounded(text) {
  if (typeof text !== "string" || new TextEncoder().encode(text).length > limit) throw new Error("size");
  return text;
}
function xmlEscape(text) {
  return text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");
}
function child(node, ns, name) {
  return Array.from(node.children).find(item => item.namespaceURI === ns && item.localName === name);
}
function scope(base, target) {
  const root = new URL(base), url = new URL(target, base);
  if (url.protocol !== "https:" || root.origin !== url.origin || url.username || url.password || url.search || url.hash ||
      (url.pathname.replace(/\/$/, "") !== root.pathname.replace(/\/$/, "") &&
       !url.pathname.startsWith(root.pathname.replace(/\/$/, "") + "/"))) throw new Error("scope");
  return url.href;
}
function properties(response) {
  const direct = child(response, D, "status");
  if (direct && !/^HTTP\/\S+ 2\d\d(?: |$)/.test(direct.textContent)) throw new Error("response-status");
  const props = [];
  for (const stat of Array.from(response.children).filter(item => item.namespaceURI === D && item.localName === "propstat")) {
    const status = child(stat, D, "status")?.textContent || "";
    if (!/^HTTP\/\S+ 2\d\d(?: |$)/.test(status)) throw new Error("property-status");
    const prop = child(stat, D, "prop");
    if (!prop) throw new Error("properties");
    props.push(...prop.children);
  }
  if (!props.length) throw new Error("properties");
  return props;
}
function multiStatus(response) {
  if (response.status !== 207) throw new Error("status");
  bounded(response.text);
  if (/<!DOCTYPE/i.test(response.text)) throw new Error("doctype");
  const document = response.dom;
  if (document?.documentElement?.namespaceURI !== D || document.documentElement.localName !== "multistatus") throw new Error("xml");
  return Array.from(document.documentElement.children).filter(item => item.namespaceURI === D && item.localName === "response");
}

function sourceProfile() {
  const pref = "extensions.magnolie.profileId";
  let profile = Services.prefs.getStringPref(pref, "");
  if (!profile) {
    profile = Services.uuid.generateUUID().toString().replace(/[{}]/g, "");
    Services.prefs.setStringPref(pref, profile);
    Services.prefs.savePrefFile(null);
  }
  return profile;
}
function sourceDisplayName(name, url, username, kind) {
  const parsed = new URL(url);
  const google = parsed.protocol === "https:" && !parsed.username && !parsed.password &&
    (kind === "calendar" ? parsed.origin === "https://apidata.googleusercontent.com" && parsed.pathname.startsWith("/caldav/") :
      parsed.origin === "https://www.googleapis.com" && parsed.pathname.startsWith("/carddav/"));
  if (!google) return name;
  // Project the actual provider/account beside the provider's freely named
  // collection. Never rename it, derive identity from its label, or change UID.
  const account = typeof username === "string" && username.length <= 254 &&
    username === username.trim() && !/[\x00-\x1f\x7f]/.test(username) ? username : "";
  return ["Google", account, name].filter(Boolean).join(" · ");
}
function sources() {
  const profile = sourceProfile(), owner = managed() ? "managed:" + profile : profile;
  const result = [];
  for (const directory of MailServices.ab.directories) {
    if (directory.dirType !== Ci.nsIAbManager.CARDDAV_DIRECTORY_TYPE || directory.readOnly) continue;
    const book = CardDAVDirectory.forFile(directory.fileName);
    if (!book || !book._serverURL?.startsWith("https://")) continue;
    result.push({ uid: `thunderbird-addressbook:${owner}:${directory.UID}`, kind: "addressbook",
      name: sourceDisplayName(directory.dirName, book._serverURL, directory.getStringValue?.("carddav.username", ""), "addressbook"),
      url: book._serverURL, tasks: false, book });
  }
  for (const calendar of cal.manager.getCalendars()) {
    if (calendar.type !== "caldav" || calendar.getProperty("disabled")) continue;
    const object = calendar.wrappedJSObject;
    const provider = object?.mUncachedCalendar?.wrappedJSObject || object;
    if (!provider?.session || !calendar.uri?.spec.startsWith("https://")) continue;
    result.push({ uid: `thunderbird-calendar:${owner}:${calendar.id}`, kind: "calendar",
      name: sourceDisplayName(calendar.name, calendar.uri.spec, calendar.getProperty("username"), "calendar"),
      url: calendar.uri.spec, tasks: !calendar.readOnly && calendar.getProperty("capabilities.tasks.supported") !== false,
      ...(calendar.readOnly ? { readOnly: true } : {}),
      calendar: provider });
  }
  return result;
}

async function cardMultiget(source, hrefs) {
  const result = [];
  // Keep individual DAV requests small; the native response is checked as a whole.
  for (let offset = 0; offset < hrefs.length; offset += 200) {
    const response = await source.book._makeRequest(source.url, {
      method: "REPORT", headers: { Depth: "1" }, contentType: "application/xml",
      body: `<a:addressbook-multiget xmlns:d="DAV:" xmlns:a="${A}"><d:prop><d:getetag/><a:address-data/></d:prop>` +
        hrefs.slice(offset, offset + 200).map(href => `<d:href>${xmlEscape(new URL(scope(source.url, href)).pathname)}</d:href>`).join("") +
        "</a:addressbook-multiget>"
    });
    const rows = multiStatus(response);
    if (rows.length !== Math.min(200, hrefs.length - offset)) throw new Error("incomplete");
    for (const row of rows) {
      const href = scope(source.url, child(row, D, "href")?.textContent || "");
      const props = properties(row);
      const etag = props.find(item => item.namespaceURI === D && item.localName === "getetag")?.textContent;
      const text = props.find(item => item.namespaceURI === A && item.localName === "address-data")?.textContent;
      if (!etag || !text) throw new Error("incomplete-card");
      result.push({ href, etag, text: text.replace(/\r?\n/g, "\r\n") });
    }
  }
  if (new Set(result.map(item => item.href)).size !== hrefs.length) throw new Error("duplicate-card");
  return result;
}

async function cardRequest(source, message, url, headers) {
  // Google supports multiget, but not the generic addressbook-query used by
  // many other servers. Enumerate complete resources, then fetch their cards.
  if (message.method === "REPORT") {
    const response = await source.book._makeRequest(source.url, { method: "PROPFIND",
      headers: { Depth: "1" }, contentType: "application/xml",
      body: '<d:propfind xmlns:d="DAV:"><d:prop><d:resourcetype/><d:getetag/></d:prop></d:propfind>' });
    const hrefs = [];
    for (const row of multiStatus(response)) {
      const href = scope(source.url, child(row, D, "href")?.textContent || "");
      if (href.replace(/\/$/, "") === source.url.replace(/\/$/, "")) continue;
      const props = properties(row);
      if (!props.some(item => item.namespaceURI === D && item.localName === "getetag" && item.textContent)) throw new Error("etag");
      hrefs.push(href);
    }
    const cards = await cardMultiget(source, hrefs);
    return { status: 207, body: bounded(`<d:multistatus xmlns:d="DAV:" xmlns:a="${A}">` + cards.map(card =>
      `<d:response><d:href>${xmlEscape(card.href)}</d:href><d:propstat><d:prop><d:getetag>${xmlEscape(card.etag)}</d:getetag>` +
      `<a:address-data>${xmlEscape(card.text)}</a:address-data></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>`).join("") + "</d:multistatus>") };
  }
  if (message.method === "GET") {
    const [card] = await cardMultiget(source, [url]);
    return { status: 200, body: card.text, etag: card.etag, location: card.href };
  }
  const response = await source.book._makeRequest(url, { method: message.method, headers,
    body: message.method === "PUT" ? message.body : null, contentType: message.contentType });
  const result = { status: response.status, body: bounded(response.text || "") };
  if (message.method === "PUT" && response.status >= 200 && response.status < 300) {
    const [card] = await cardMultiget(source, [url]);
    result.etag = card.etag;
    result.body = card.text;
    result.location = card.href;
  }
  return result;
}

var magnolie = class extends ExtensionCommon.ExtensionAPI {
  managedSurvival = false;

  quitIdle() {
    return !this.unloaded && Services.startup.shuttingDown === false && Services.startup.attemptingQuit === false;
  }

  canResume(attempt) {
    return attempt && attempt === this.quitAttempt && attempt.refused &&
      this.managedSurvival && managed() && this.quitIdle();
  }

  traceLifecycle(phase) {
    if (!managed() || Services.env.get("MAGNOLIE_ACCOUNT_PROBE_TRACE") !== PathUtils.profileDir) return;
    const path = PathUtils.join(PathUtils.profileDir, "browser-lifecycle.log");
    void (async () => {
      await IOUtils.writeUTF8(path, phase + "\n", { mode: await IOUtils.exists(path) ? "append" : "create" });
    })().catch(() => {});
  }

  retainManagedSurvival() {
    if (!this.unloaded && !this.shutdownAccepted && managed() && !this.managedSurvival) {
      Services.startup.enterLastWindowClosingSurvivalArea();
      this.managedSurvival = true;
    }
  }

  startManagedProviderBackgrounds(resume = false) {
    if (!managed()) return;
    const { ExtensionParent } = ChromeUtils.importESModule("resource://gre/modules/ExtensionParent.sys.mjs");
    for (const id of ["tbsync@jobisoft.de", "eas4tbsync@jobisoft.de"]) {
      const provider = ExtensionParent.GlobalManager.getExtension(id);
      if (!provider || provider.hasShutdown || ["running", "starting"].includes(provider.backgroundState)) continue;
      const start = () => {
        if ((this.shutdownAccepted && !resume) || this.unloaded || provider.hasShutdown || (this.quitAttempt && !this.quitIdle())) return;
        void Promise.resolve(provider.emit("start-background-script")).catch(() => {});
      };
      if (typeof provider.promiseBackgroundStarted === "function") start();
      else {
        this.providerStartupWaiting ||= new WeakSet();
        const waiting = this.providerStartupWaiting;
        if (!waiting.has(provider)) {
          waiting.add(provider);
          provider.once("ready", () => { if (this.providerStartupWaiting === waiting) start(); });
        }
      }
    }
  }

  releaseManagedSurvival() {
    if (this.managedSurvival) {
      this.managedSurvival = false;
      Services.startup.exitLastWindowClosingSurvivalArea();
    }
  }

  // On a previously used profile, the background page may start after Mozilla
  // decides that its silent process has no windows. Retain at extension startup,
  // before that decision, rather than waiting for the first API call.
  onStartup() {
    this.retainManagedSurvival(); this.traceLifecycle("startup");
    if (managed() && Services.env.get("MAGNOLIE_ACCOUNT_PROBE_TRACE") === PathUtils.profileDir) {
      this.probeConsole = { observe: message => this.traceLifecycle("console:" + String(message.message).slice(0, 2000)) };
      Services.console.registerListener(this.probeConsole);
    }
    if (managed()) this.extension.once("ready", () => {
      // APP_STARTUP defers persistent backgrounds until the first browser window.
      // This owned service intentionally has none; wake its native bridge once
      // manifest initialization has installed the background context owner.
      // wakeupBackground() still waits for browserPaintedPromise. Use the
      // registered background builder's start event for this owned headless
      // extension only; do not fake a global browser/window startup event.
      if (this.shutdownAccepted || this.quitAttempt) return;
      this.traceLifecycle("start-background");
      void Promise.resolve(this.extension.emit("start-background-script")).then(() =>
        this.traceLifecycle("background-state:" + this.extension.backgroundState)).catch(error => this.traceLifecycle("background-error:" + String(error)));
      this.startManagedProviderBackgrounds();
    });
  }
  onShutdown() {
    this.unloaded = true;
    if (this.probeConsole) { Services.console.unregisterListener(this.probeConsole); this.probeConsole = null; }
    this.traceLifecycle("shutdown"); this.releaseManagedSurvival();
  }

  getAPI() {
    // -silent suppresses the default mail window. The managed account service
    // must then own its lifetime explicitly, including on Mozilla versions
    // where the CLI flag does not set startup.wasSilentlyStarted.
    this.retainManagedSurvival();
    this.traceLifecycle("get-api");
    return { magnolie: { request: async message => {
      if (message.version !== 1 || !/^[a-f0-9]{32}$/.test(message.id || "")) throw new Error("protocol");
      if (message.op === "probe-phase" && managed() && Services.env.get("MAGNOLIE_ACCOUNT_PROBE_TRACE") === PathUtils.profileDir) {
        if (!["received", "native-api-done", "tb-status-start", "tb-status-done", "reply-sent"].includes(message.phase)) throw new Error("phase");
        const path = PathUtils.join(PathUtils.profileDir, "browser-transport.log");
        await IOUtils.writeUTF8(path, message.phase + "\n", { mode: await IOUtils.exists(path) ? "append" : "create" });
        return {};
      }
      if (message.op === "shutdown-result" && managed()) {
        const attempt = this.quitAttempt;
        if (!attempt || message.id !== attempt.id) throw new Error("attempt");
        await attempt.done;
        return { refused: this.canResume(attempt) === true, managed: true,
          probe: Services.env.get("MAGNOLIE_ACCOUNT_PROBE_TRACE") === PathUtils.profileDir };
      }
      if (this.quitAttempt && !this.quitIdle()) throw new Error("closing");
      const resume = message.op === "environment" && message.purpose === "resume-read";
      if (resume || message.op === "verify-refusal") {
        const attempt = this.quitAttempt;
        if (!this.canResume(attempt) || typeof message.id !== "string" ||
            message.id === "0".repeat(32) || message.id === attempt.id || message.id === attempt.ticket ||
            message.previousTicket !== attempt.ticket || message.expectedPid !== Services.appinfo.processID ||
            message.profile !== PathUtils.profileDir) throw new Error("refusal");
        if (!resume) {
          if (attempt.readId !== message.id) throw new Error("read");
          this.shutdownAccepted = false;
          return { refused: true, refusedTicket: attempt.ticket };
        }
        if (attempt.readId === message.id) throw new Error("stale read");
        attempt.readId = message.id;
      }
      if (this.shutdownAccepted) {
        const stopOnly = (message.op === "environment" && message.purpose === "shutdown") ||
          (message.op === "shutdown-owned" && this.shutdownTicket && message.ticket === this.shutdownTicket);
        if ((!resume && !stopOnly) ||
            message.id === "0".repeat(32) ||
            !this.canResume(this.quitAttempt) || message.id === this.quitAttempt.id ||
            message.id === this.quitAttempt.ticket) throw new Error("closing");
        // Neither a new stop ticket nor preparing a read reopens ordinary operations.
      }
      if (message.op === "managed-source-scope" && managed()) return { profile_id: sourceProfile() };
      if (message.op === "probe-loaded") {
        if (typeof message.id !== "string" || Object.keys(message).length !== 5 ||
            !["version", "id", "op", "purpose", "expectedPid"].every(key => Object.hasOwn(message, key)) ||
            message.purpose !== "isolated-probe" || !Number.isSafeInteger(message.expectedPid) ||
            message.expectedPid <= 0 || !managed() || !PathUtils.profileDir ||
            Services.env.get("MAGNOLIE_ACCOUNT_PROBE_TRACE") !== PathUtils.profileDir ||
            message.expectedPid !== Services.appinfo.processID) throw new Error("probe");
        const { ExtensionParent } = ChromeUtils.importESModule("resource://gre/modules/ExtensionParent.sys.mjs");
        const version = value => {
          if (typeof value !== "string" || !/^[0-9]{1,10}(?:\.[0-9]{1,10}){1,3}(?:esr|[ab][0-9]{1,5})?$/.test(value))
            throw new Error("version");
          return value;
        };
        const inspect = (id, bridge = false) => {
          const ext = ExtensionParent.GlobalManager.getExtension(id);
          if (!ext || ext.id !== id || (bridge && ext !== this.extension) ||
              typeof ext.hasShutdown !== "boolean") throw new Error("extension");
          const result = { id: ext.id, version: version(ext.version), hasShutdown: ext.hasShutdown };
          if (!bridge) {
            const state = ext.backgroundState;
            if (!["starting", "running", "suspending", "stopped"].includes(state)) throw new Error("state");
            result.backgroundState = state;
          }
          return result;
        };
        const build = Services.appinfo.appBuildID;
        if (typeof build !== "string" || !/^[0-9]{14}$/.test(build)) throw new Error("build");
        return { loaded: { appVersion: version(Services.appinfo.version), appBuildID: build,
          bridge: inspect("magnolie-bridge@magnolie-organizer.org", true),
          sync: inspect("tbsync@jobisoft.de"), eas: inspect("eas4tbsync@jobisoft.de") } };
      }
      if (message.op === "environment") {
        const stopping = message.purpose === "shutdown";
        const owned = managed();
        if (!stopping) this.startManagedProviderBackgrounds(resume);
        if (owned && stopping) this.shutdownTicket = message.id;
        return { managed: owned, profile: PathUtils.profileDir, pid: Services.appinfo.processID,
          ...(owned ? { launch: Services.env.get("MAGNOLIE_ACCOUNT_LAUNCH") } : {}),
          ...(owned && stopping ? { shutdownTicket: message.id } : {}),
          mailWindows: owned && !stopping ? Array.from(Services.wm.getEnumerator("mail:3pane"))
            .map(window => window.docShell.treeOwner.QueryInterface(Ci.nsIBaseWindow).nativeHandle)
            .filter(handle => handle !== null && handle !== undefined && handle !== "" &&
              !(typeof handle === "string" && /^(?:0x)?0+$/i.test(handle))) : [],
          probe: Services.env.get("MAGNOLIE_ACCOUNT_PROBE_TRACE") === PathUtils.profileDir };
      }
      if (message.op === "status") {
        const accounts = googleAccounts();
        const names = Array.from(accounts.keys());
        // Snapshot only. Failure to read the mode must not lose the account list.
        let thunderbirdOffline = false;
        try { thunderbirdOffline = managed() && Services.io.offline === true; }
        catch (_) { /* Mode unknown. */ }
        return { ...(thunderbirdOffline ? { thunderbirdOffline: true } : {}), google: { ...googleLogin, tasks: { available: false, transport: "google-tasks" }, accounts: names, details: names.map(email => ({ id: email,
          name: Services.prefs.getStringPref(googleNamePref(email), email),
          enabled: accounts.get(email).books.length > 0 || accounts.get(email).calendars.some(calendar =>
            calendar.getProperty("disabled") !== true) })) } };
      }
      if (message.op === "manage-account" && managed()) {
        if (message.provider !== "google" || googleLogin.pending) throw new Error("provider or busy");
        const account = googleAccounts().get(message.accountId);
        if (!account) throw new Error("unknown account");
        if (message.action === "rename") {
          if (typeof message.name !== "string" || !message.name.trim() || message.name.length > 254 || /[\r\n]/.test(message.name)) throw new Error("name");
          Services.prefs.setStringPref(googleNamePref(account.email), message.name.trim());
        } else if (message.action === "remove") {
          return removeGoogleAccount(account);
        } else if (message.action === "edit") {
          googleLogin = { pending: true, error: false };
          signInGoogle(account.email).catch(() => { googleLogin.error = true; })
            .finally(() => { googleLogin.pending = false; });
        } else throw new Error("action");
        Services.prefs.savePrefFile(null);
        return { ok: true };
      }
      if ((message.op === "shutdown" || message.op === "shutdown-owned") && managed()) {
        if (message.op === "shutdown-owned") {
          if (!this.shutdownTicket || message.ticket !== this.shutdownTicket ||
              message.expectedPid !== Services.appinfo.processID || message.profile !== PathUtils.profileDir)
            throw new Error("owner");
        }
        const { setTimeout } = ChromeUtils.importESModule("resource://gre/modules/Timer.sys.mjs");
        if (message.op === "shutdown-owned") {
          let finish;
          const attempt = { id: message.id, ticket: message.ticket, refused: false,
            done: new Promise(resolve => { finish = resolve; }) };
          setTimeout(() => {
            try {
              if (this.unloaded || this.quitAttempt !== attempt) return;
              const startup = Services.startup;
              if (startup.shuttingDown === true || startup.attemptingQuit === true) return;
              // Keep survival: releasing it can itself trigger eConsiderQuit.
              if (startup.quit(Ci.nsIAppStartup.eAttemptQuit) === undefined)
                attempt.refused = this.quitIdle();
            } catch (_) { /* A thrown quit or unavailable flags cannot prove refusal. */ }
            finally { finish(); }
          }, 200);
          this.quitAttempt = attempt;
          this.providerStartupWaiting = null;
        } else {
          setTimeout(() => {
            this.releaseManagedSurvival();
            Services.startup.quit(Ci.nsIAppStartup.eAttemptQuit);
          }, 200);
        }
        // A failed timer registration must leave the ticket usable.
        if (message.op !== "shutdown-owned") this.quitAttempt = null;
        this.shutdownAccepted = true;
        this.shutdownTicket = null;
        return {};
      }
      if (message.op === "login-google" && managed()) {
        if (typeof message.email !== "string" || message.email.length > 254 || !message.email.includes("@") || /[\r\n]/.test(message.email)) throw new Error("email");
        if (!googleLogin.pending) {
          googleLogin = { pending: true, error: false };
          signInGoogle(message.email).catch(() => { googleLogin.error = true; }).finally(() => { googleLogin.pending = false; });
        }
        return { opened: true };
      }
      const available = sources();
      if (message.op === "sources") return { sources: available.map(({ book, calendar, ...publicFields }) => publicFields) };
      if (message.op !== "http") throw new Error("operation");
      const source = available.find(item => item.uid === message.source);
      if (!source) throw new Error("missing-source");
      const url = scope(source.url, message.url);
      if (!["GET", "PUT", "DELETE", "REPORT"].includes(message.method)) throw new Error("method");
      bounded(message.body || "");
      const headers = {};
      for (const [key, value] of Object.entries(message.headers || {})) {
        if (!["Depth", "If-Match", "If-None-Match"].includes(key) || typeof value !== "string" || /[\r\n]/.test(value)) throw new Error("header");
        headers[key] = value;
      }
      if (message.method === "DELETE" || message.method === "PUT") {
        if (source.readOnly) throw new Error("read-only");
        if (url.replace(/\/$/, "") === source.url.replace(/\/$/, "")) throw new Error("collection-write");
        if (!headers["If-Match"] && !(message.method === "PUT" && headers["If-None-Match"] === "*")) throw new Error("unconditional-write");
      }
      if (source.kind === "addressbook") return cardRequest(source, message, url, headers);
      const request = new CalDavGenericRequest(source.calendar.session, source.calendar, message.method,
        Services.io.newURI(url), headers, message.body || null, message.contentType);
      const response = await request.commit();
      return { status: response.status, body: bounded(response.text || ""), etag: response.getHeader("ETag") || "" };
    } } };
  }
};
