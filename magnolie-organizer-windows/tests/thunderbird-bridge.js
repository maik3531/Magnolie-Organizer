"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { JSDOM } = require("jsdom");

async function googleOwnerCases() {
  const source = fs.readFileSync(path.join(__dirname, "../app/thunderbird/api.js"), "utf8");
  const user = "fixture@example.invalid", other = "neighbour@example.invalid";
  const bookURL = "https://www.googleapis.com/carddav/v1/principals/shared/lists/default/";
  const calendarURL = "https://apidata.googleusercontent.com/caldav/v2/shared/events/";
  const msg = { version: 1, id: "a".repeat(32) };
  // Expected counts are actual mutations, including a simulated silent no-op.
  const cases = [
    // case, error, create, register
    ["both", false, 1, 1], ["duplicate", false, 1, 1], ["multiple", false, 2, 2],
    ["empty", true, 0, 0], ["bookOnly", true, 1, 0], ["calendarOnly", true, 0, 1],
    ["existingEmpty", false, 0, 0], ["existingListed", false, 0, 0],
    ["existingBook", false, 0, 1], ["existingCalendar", false, 1, 0],
    ["missingBooks", true, 0, 0], ["missingCalendars", true, 0, 0],
    ["collisionBook", true, 0, 1], ["collisionCalendar", true, 1, 0],
    ["collisionBoth", true, 0, 0], ["ambiguous", true, 0, 0],
    ["unrelated", false, 1, 1], ["disabledExisting", true, 1, 0],
    ["disabledFound", true, 1, 0], ["wrongOwner", true, 1, 0],
    ["conflictingDuplicate", true, 1, 0], ["reverseConflict", true, 1, 0],
    ["bookFailure", true, 0, 0], ["calendarFailure", true, 1, 0],
    ["bookNoop", true, 1, 1], ["calendarNoop", true, 1, 1],
    ["wrongCreatedOwner", true, 1, 1], ["wrongRegisteredOwner", true, 1, 1],
    ["partialURLs", true, 2, 2], ["lateCollision", true, 1, 0],
    ["lostBook", true, 1, 1], ["idCollision", true, 1, 0],
    ["lookalike", true, 0, 0], ["saveFailure", true, 1, 1],
    ["disabledOnly", true, 0, 0], ["bookOwnerMismatch", true, 0, 1],
    ["partialCalendars", true, 2, 2], ["noOwner", true, 0, 0],
    ["registerFailure", true, 1, 1], ["changedCalendar", true, 1, 1],
  ];
  for (const [name, error, creates, registrations] of cases) {
    const books = [], calendars = [], alarms = [], created = [], registered = [];
    let b = 0, c = 0, saves = 0;
    const book = (owner, url = bookURL) => Object.freeze({ dirType: 4,
      getStringValue(key) { return key === "carddav.url" ? url : owner; } });
    const calendar = (owner, disabled = false, spec = calendarURL, id = spec) => Object.freeze({
      type: "caldav", id, uri: Object.freeze({ spec }),
      getProperty(key) { return key === "username" ? owner : key === "disabled" && disabled; },
      setProperty(key, value) { alarms.push([this, key, value]); },
    });
    const edit = ["existingEmpty", "existingListed", "missingBooks", "missingCalendars", "ambiguous"].includes(name);
    if (edit || name === "existingBook") books.push(book(user));
    if (edit || name === "existingCalendar") calendars.push(calendar(user));
    if (["collisionBook", "collisionBoth", "ambiguous"].includes(name)) books.push(book(other));
    if (["collisionCalendar", "collisionBoth", "ambiguous"].includes(name)) calendars.push(calendar(other));
    if (["disabledExisting", "disabledOnly"].includes(name)) calendars.push(calendar(user, true));
    if (name === "noOwner") { books.push(book("")); calendars.push(calendar("")); }
    if (name === "disabledOnly") books.push(book(user));
    if (name === "unrelated") books.push(book(other, bookURL + "other/"));
    if (name === "idCollision") calendars.push(calendar(other, false, calendarURL + "other/", calendarURL));
    const originalBooks = books.slice(), originalCalendars = calendars.slice();
    const candidate = url => ({ url: new URL(url), create() {
      created.push(this.url.href);
      if (name !== "bookNoop" && !(name === "partialURLs" && created.length === 2)) {
        books.push(book(name === "wrongCreatedOwner" ? other : user, this.url.href));
      }
    } });
    const CardDAVUtils = { async detectAddressBooks(email) {
      b++;
      assert.equal(email, user);
      if (name === "bookFailure") throw new Error("fixture");
      if (name === "missingBooks") return undefined;
      if (["empty", "calendarOnly", "existingEmpty", "existingBook", "disabledOnly"].includes(name)) return [];
      if (name === "bookOwnerMismatch") return [{ ...candidate(bookURL), username: other }];
      if (name === "lookalike") return [candidate("https://www.googleapis.com.invalid/carddav/")];
      if (name === "duplicate") return [candidate(bookURL), candidate(bookURL)];
      if (["multiple", "partialURLs", "partialCalendars"].includes(name)) return [candidate(bookURL), candidate(bookURL + "two/")];
      return [candidate(bookURL)];
    } };
    const cal = { manager: { getCalendars: () => calendars, registerCalendar(item) {
      registered.push(item);
      if (name === "registerFailure") throw new Error("fixture");
      if (name === "partialCalendars" && registered.length === 2) return;
      if (name === "changedCalendar") { calendars.push(calendar(user, true)); return; }
      if (name !== "calendarNoop") calendars.push(name === "wrongRegisteredOwner" ? calendar(other) : item);
    } }, provider: { caldav: { async detectCalendars(email) {
      c++;
      assert.equal(email, user);
      if (name === "calendarFailure") throw new Error("fixture");
      if (name === "missingCalendars") return null;
      if (["empty", "bookOnly", "existingEmpty", "existingCalendar", "disabledOnly"].includes(name)) return [];
      if (name === "lateCollision") calendars.push(calendar(other));
      if (name === "lostBook") books.pop();
      if (name === "disabledFound") return [calendar(user, true)];
      if (name === "wrongOwner") return [calendar(other)];
      if (name === "lookalike") return [calendar(user, false, "https://apidata.googleusercontent.com.invalid/caldav/")];
      if (name === "duplicate") return [calendar(user), calendar(user)];
      if (name === "conflictingDuplicate") return [calendar(user), calendar(other)];
      if (name === "reverseConflict") return [calendar(user, true), calendar(user)];
      if (["multiple", "partialURLs", "partialCalendars"].includes(name)) return [calendar(user), calendar(user, false, calendarURL + "two/")];
      return [calendar(user)];
    } } } };
    const context = vm.createContext({ URL, TextEncoder,
      ChromeUtils: { importESModule: () => ({ ExtensionCommon: { ExtensionAPI: class {} },
        XPCOMUtils: { defineLazyGlobalGetters() {} }, MailServices: { ab: { directories: books } }, cal, CardDAVUtils }) },
      Ci: { nsIAbManager: { CARDDAV_DIRECTORY_TYPE: 4 } }, PathUtils: { profileDir: "fixture" },
      Services: { prefs: { getBoolPref: () => true, getStringPref: (_, fallback) => fallback,
        savePrefFile() { saves++; if (name === "saveFailure") throw new Error("fixture"); } },
        env: { get: () => "" }, io: { offline: false }, startup: { enterLastWindowClosingSurvivalArea() {} } } });
    vm.runInContext(source, context);
    const api = new context.magnolie().getAPI().magnolie;
    const status = async () => JSON.parse(JSON.stringify((await api.request({ ...msg, op: "status" })).google));
    await status();
    assert.deepEqual([b, c, saves], [0, 0, 0], name);
    if (edit) assert.equal((await api.request({ ...msg, op: "manage-account", provider: "google",
      accountId: user, action: "edit" })).ok, true, name);
    else assert.equal((await api.request({ ...msg, op: "login-google", email: user })).opened, true, name);
    await new Promise(resolve => setImmediate(resolve));
    const result = await status();
    const saved = saves;
    assert.deepEqual(await status(), result, name);
    assert.equal(saves, saved, name);
    assert.deepEqual([result.pending, result.error], [false, error], name);
    assert.deepEqual([b, c], [1, ["bookFailure", "missingBooks"].includes(name) ? 0 : 1], name);
    assert.deepEqual([created.length, registered.length, alarms.length], [creates, registrations, registrations], name);
    assert.equal(new Set(created).size, creates, name);
    assert.equal(new Set(registered.map(item => item.uri.spec)).size, registrations, name);
    registered.forEach((item, i) => {
      assert.equal(alarms[i][0], item, name);
      assert.deepEqual(alarms[i].slice(1), ["suppressAlarms", true], name);
      assert.equal(item.getProperty("username"), user, name);
      assert.equal(item.getProperty("disabled"), false, name);
    });
    originalBooks.forEach((item, i) => assert.equal(books[i], item, name));
    originalCalendars.forEach((item, i) => assert.equal(calendars[i], item, name));
    if (["calendarFailure", "registerFailure", "saveFailure", "bookOnly", "partialURLs"].includes(name)) {
      assert.equal(books[0].getStringValue("carddav.username"), user, name);
      assert.equal(result.details.find(row => row.id === user)?.enabled, true, name);
    }
    if (name === "calendarOnly") assert.equal(result.details.find(row => row.id === user)?.enabled, true);
    if (name === "collisionBoth") assert.deepEqual(result.accounts, [other]);
  }
  console.log(`275 GOOGLE-OWNER cases=${cases.length} localRegistrationOnly=true`);
  await googleObserverCases(source);
  await googleRemovalCases(source);
}

async function googleObserverCases(source) {
  const user = "fixture@example.invalid", other = "neighbour@example.invalid";
  const bookURL = "https://www.googleapis.com/carddav/v1/principals/test/lists/";
  const calURL = "https://apidata.googleusercontent.com/caldav/v2/test/events/";
  const afterProperty = ["owner", "disabled", "address", "type", "idChange", "lateURL", "lateId"];
  const laterCalendar = ["nextCal", "nextDisabled", "nextURI", "nextType", "nextId", "nextOccupied", "nextIdTaken"];
  const laterBook = ["nextBook", "bookOwner", "bookDisabled", "bookType", "bookOccupied"];
  const beforeProperty = ["missingId", "sharedId", "releasedId", "releasedURL", "transferredURL"];
  const scenarios = ["normal", ...afterProperty, ...laterCalendar, ...laterBook, ...beforeProperty];
  for (const name of scenarios) {
    const books = [], calendars = [], effects = [];
    let b = 0, c = 0;
    const directory = (url, owner) => ({ dirType: 4, owner,
      getStringValue(key) { return key === "carddav.url" ? url : this.owner; } });
    const book = key => ({ url: new URL(bookURL + key), create() {
      effects.push("create:" + key);
      books.push(directory(this.url.href, user));
      if (name === "nextBook") secondBook.url.pathname += "-changed";
      if (name === "bookOwner") secondBook.username = other;
      if (name === "bookDisabled") secondBook.disabled = true;
      if (name === "bookType") secondBook.dirType = 1;
      if (name === "bookOccupied") books.push(directory(secondBook.url.href, other));
      if (name === "releasedId" || name === "releasedURL") calendars.pop();
      if (name === "transferredURL") neighbour.owner = user;
    } });
    const calendar = key => ({ id: key, type: "caldav", uri: { spec: calURL + key }, owner: user, disabled: false,
      getProperty(prop) { return prop === "username" ? this.owner : prop === "disabled" && this.disabled; },
      setProperty(prop, value) {
        effects.push(`${prop}:${value}:${key}`);
        if (name === "owner") this.owner = other;
        if (name === "disabled") this.disabled = true;
        if (name === "address") this.uri.spec += "-changed";
        if (name === "type") this.type = "ics";
        if (name === "idChange") this.id = "changed";
        if (name === "lateURL") occupy(this, false);
        if (name === "lateId") occupy(this, true);
      } });
    const first = calendar("1"), second = calendar("2"), neighbour = calendar("other");
    const secondBook = book("2");
    neighbour.owner = other;
    function occupy(target, byId) {
      if (byId) neighbour.id = target.id;
      else neighbour.uri.spec = target.uri.spec;
      calendars.push(neighbour);
    }
    if (name === "releasedId") occupy(first, true);
    if (name === "releasedURL" || name === "transferredURL") occupy(first, false);
    if (name === "missingId") first.id = "";
    if (name === "sharedId") second.id = first.id;
    const CardDAVUtils = { async detectAddressBooks() {
      b++;
      return laterBook.includes(name) ? [book("1"), secondBook] : [book("1")];
    } };
    const cal = { manager: { getCalendars: () => calendars, registerCalendar(item) {
      effects.push("register:" + item.id);
      calendars.push(item);
      if (name === "nextCal") second.owner = other;
      if (name === "nextDisabled") second.disabled = true;
      if (name === "nextURI") second.uri.spec += "-changed";
      if (name === "nextType") second.type = "ics";
      if (name === "nextId") second.id = "changed";
      if (name === "nextOccupied") occupy(second, false);
      if (name === "nextIdTaken") occupy(second, true);
    } }, provider: { caldav: { async detectCalendars() {
      c++;
      return laterCalendar.includes(name) || name === "sharedId" ? [first, second] : [first];
    } } } };
    const context = vm.createContext({ URL, TextEncoder,
      ChromeUtils: { importESModule: () => ({ ExtensionCommon: { ExtensionAPI: class {} },
        XPCOMUtils: { defineLazyGlobalGetters() {} }, MailServices: { ab: { directories: books } }, cal, CardDAVUtils }) },
      Ci: { nsIAbManager: { CARDDAV_DIRECTORY_TYPE: 4 } }, PathUtils: { profileDir: "fixture" },
      Services: { prefs: { getBoolPref: () => true, getStringPref: (_, fallback) => fallback, savePrefFile() {} },
        env: { get: () => "" }, io: { offline: false }, startup: { enterLastWindowClosingSurvivalArea() {} } } });
    vm.runInContext(source, context);
    const api = new context.magnolie().getAPI().magnolie;
    const send = msg => api.request({ version: 1, id: "a".repeat(32), ...msg });
    assert.equal((await send({ op: "login-google", email: user })).opened, true, name);
    await new Promise(resolve => setImmediate(resolve));
    const { pending, error } = (await send({ op: "status" })).google;
    const expected = ["create:1"];
    if (!beforeProperty.includes(name)) expected.push("suppressAlarms:true:1");
    if (name === "normal" || laterCalendar.includes(name) || laterBook.includes(name)) expected.push("register:1");
    assert.deepEqual(effects, expected, name);
    assert.deepEqual([b, c, pending, error], [1, 1, false, name !== "normal"], name);
    assert.equal(books[0].owner, user, name);
    assert.equal(books[0].getStringValue("carddav.url"), bookURL + "1", name);
    if (expected.includes("register:1")) assert.equal(calendars[0], first, name);
    if (calendars.includes(neighbour)) assert.equal(neighbour.owner, name === "transferredURL" ? user : other, name);
  }
  console.log(`275 GOOGLE-RECHECK cases=${scenarios.length} synchronousObservers=true`);
}

async function googleRemovalCases(source) {
  const user = "fixture@example.invalid", other = "neighbour@example.invalid";
  const pref = "extensions.magnolie.googleName." + encodeURIComponent(user);
  const scenarios = [
    // Success: the selected account may be disabled or have just one kind.
    ["normal", "abxyCS", true], ["calendarOnly", "abCS", true], ["bookOnly", "xyCS", true],
    ["disabled", "abxyCS", true], ["unrelatedEdit", "abxyCS", true],
    ["missingId", ""], ["missingURI", ""], ["listURI", ""], ["localURI", ""], ["duplicateId", ""], ["duplicateURI", ""],
    ["duplicateCalendarURL", ""], ["duplicateBookURL", ""], ["wrongCalendarKey", ""], ["wrongBookKey", ""],
    // Even a changed book must stop the second calendar call.
    ...["calendarOwner", "calendarId", "calendarURI", "calendarReplacement", "calendarType",
      "calendarDisabled", "bookOwner", "bookURI", "bookURL", "bookReplacement", "bookType",
      "bookDisabled", "newCalendar", "newBook", "lostBook", "calendarReused", "calendarURLReused",
      "bookCollision", "calendarCollision", "calendarNoop"].map(name => [name, "a"]),
    ["secondBookOwner", "abx"], ["secondBookReplacement", "abx"], ["bookReused", "abx"],
    ["lastNoop", "abxy"], ["lastReplacement", "abxy"], ["lastNewCalendar", "abxy"],
    ["duringClear", "abxyC"], ["duringSave", "abxyCS"]
  ];
  for (const [name, expected, success] of scenarios) {
    let effects = "", uidReads = 0;
    const calendar = (id, owner = user) => ({ id, owner, type: "caldav", disabled: false,
      uri: { spec: "https://apidata.googleusercontent.com/caldav/v2/" + id },
      getProperty(key) { return key === "username" ? this.owner : key === "disabled" && this.disabled; } });
    const book = (id, owner = user) => ({ URI: `jscarddav://${id}.sqlite`, owner, dirType: 4,
      url: "https://www.googleapis.com/carddav/v1/principals/test/lists/" + id,
      get UID() { uidReads++; throw new Error("UID generation"); },
      getStringValue(key) { return key === "carddav.url" ? this.url : this.owner; } });
    const a = calendar("a"), b = calendar("b"), c = calendar("c", other);
    const x = book("x"), y = book("y"), z = book("z", other);
    const localCal = { type: "storage", id: "local", uri: { spec: "moz-storage-calendar://" } };
    const localBook = { dirType: 101, URI: "jsaddrbook://abook.sqlite" };
    c.disabled = z.disabled = true;
    const calendars = new Map((name === "bookOnly" ? [c, localCal] : [a, b, c, localCal]).map(i => [i.id, i]));
    const books = new Map((name === "calendarOnly" ? [z, localBook] : [x, y, z, localBook]).map(i => [i.URI, i]));
    if (name === "disabled") b.disabled = y.disabled = true;
    if (name === "missingId") b.id = "";
    if (name === "listURI") y.URI = "jscarddav://list.sqlite/child";
    if (name === "localURI") y.URI = "jsaddrbook://local.sqlite";
    if (name === "missingURI") y.URI = "";
    if (name === "duplicateId") localCal.id = b.id;
    if (name === "duplicateURI") localBook.URI = y.URI;
    if (name === "duplicateCalendarURL") c.uri.spec = b.uri.spec;
    if (name === "duplicateBookURL") z.url = x.url.replace("/x", "/./x");
    const manager = {
      getCalendars: () => [...calendars.values()],
      getCalendarById: id => name === "wrongCalendarKey" && id === "b" ? c : calendars.get(id) || null,
      unregisterCalendar(item) {
        effects += item.id;
        if (name !== "calendarNoop") calendars.delete(item.id);
        if (item !== a) return;
        if (name === "unrelatedEdit") c.label = "changed";
        if (name === "calendarOwner") b.owner = other;
        if (name === "calendarId") b.id = c.id;
        if (name === "calendarURI") b.uri.spec += "/changed";
        if (name === "calendarReplacement") calendars.set(b.id, calendar("b"));
        if (name === "calendarType") b.type = "ics";
        if (name === "calendarDisabled") b.disabled = true;
        if (name === "bookOwner") x.owner = other;
        if (name === "bookURI") x.URI = z.URI;
        if (name === "bookURL") x.url += "/changed";
        if (name === "bookReplacement") books.set(x.URI, book("x"));
        if (name === "bookType") x.dirType = 101;
        if (name === "bookDisabled") x.disabled = true;
        if (name === "newCalendar") calendars.set("new", calendar("new"));
        if (name === "newBook") books.set(book("new").URI, book("new"));
        if (name === "lostBook") books.delete(y.URI);
        if (name === "calendarReused") calendars.set(a.id, calendar("a", other));
        if (name === "calendarURLReused") c.uri.spec = a.uri.spec;
        if (name === "bookCollision") z.url = y.url;
        if (name === "calendarCollision") c.id = b.id;
      }
    };
    const ab = {
      get directories() { return [...books.values()]; },
      getDirectory(uri) {
        if (name === "listURI" || name === "localURI") effects += "?";
        if (name === "wrongBookKey" && uri === x.URI) return z;
        if (!books.has(uri)) throw Object.assign(new Error("No directory"), { result: 42 });
        return books.get(uri);
      },
      deleteAddressBook(uri) {
        effects += uri === x.URI ? "x" : uri === y.URI ? "y" : "?";
        if (name !== "lastNoop" || uri !== y.URI) books.delete(uri);
        if (uri === x.URI) {
          if (name === "secondBookOwner") y.owner = other;
          if (name === "secondBookReplacement") books.set(y.URI, book("y"));
          if (name === "bookReused") books.set(uri, book("x", other));
        } else {
          if (name === "lastReplacement") books.set(uri, book("y", other));
          if (name === "lastNewCalendar") calendars.set("new", calendar("new"));
        }
      }
    };
    const prefs = { getBoolPref: () => true, getStringPref: (_, fallback) => fallback,
      clearUserPref(key) {
        effects += key === pref ? "C" : "?";
        if (name === "duringClear") calendars.set("a", calendar("a", other));
      },
      savePrefFile() {
        effects += "S";
        if (name === "duringSave") books.set(y.URI, book("y", other));
      } };
    const context = vm.createContext({ URL, Components: { results: { NS_ERROR_FAILURE: 42 } },
      ChromeUtils: { importESModule: () => ({ ExtensionCommon: { ExtensionAPI: class {} },
        XPCOMUtils: { defineLazyGlobalGetters() {} }, MailServices: { ab }, cal: { manager } }) },
      Ci: { nsIAbManager: { CARDDAV_DIRECTORY_TYPE: 4 } }, PathUtils: { profileDir: "fixture" },
      Services: { prefs, env: { get: () => "" }, io: { offline: false },
        startup: { enterLastWindowClosingSurvivalArea() {} } } });
    vm.runInContext(source, context);
    const request = new context.magnolie().getAPI().magnolie.request({ version: 1, id: "a".repeat(32),
      op: "manage-account", provider: "google", accountId: user, action: "remove" });
    if (success) assert.equal((await request).ok, true, name);
    else await assert.rejects(request, /Google removal selection changed/, name);
    assert.equal(effects, expected, name);
    assert.equal(uidReads, 0, name);
    assert.equal(calendars.get("c"), c, name);
    assert.equal(books.get(z.URI), z, name);
    assert.equal(calendars.get("local"), localCal, name);
    assert.equal(books.get("jsaddrbook://abook.sqlite"), localBook, name);
  }
  console.log(`275 GOOGLE-REMOVE cases=${scenarios.length} localRegistriesOnly=true`);
}

async function main() {
  await googleOwnerCases();
  const dom = new JSDOM("");
  const requests = [];
  const calendarFixtures = [];
  let calendarStatus = 207;
  const base = "https://dav.example/book/";
  let incomplete = false;
  const response = text => ({ status: 207, text, dom: new dom.window.DOMParser().parseFromString(text, "text/xml") });
  const multi = inner => `<d:multistatus xmlns:d="DAV:" xmlns:a="urn:ietf:params:xml:ns:carddav">${inner}</d:multistatus>`;
  const row = (href, props) => `<d:response><d:href>${href}</d:href><d:propstat><d:prop>${props}</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>`;
  const book = { _serverURL: base, async _makeRequest(url, details) {
    requests.push({ url, ...details });
    if (details.method === "PROPFIND") return response(multi(row(base + "a.vcf", '<d:resourcetype/><d:getetag>"v1"</d:getetag>')));
    if (details.method === "REPORT") return response(multi(incomplete ? "" : row(base + "a.vcf",
      '<d:getetag>"v1"</d:getetag><a:address-data>BEGIN:VCARD\nVERSION:3.0\nUID:a\nFN:Example\nEND:VCARD\n</a:address-data>')));
    return { status: details.method === "DELETE" ? 204 : 201, text: "" };
  } };
  const modules = {
    "XPCOMUtils.sys.mjs": { XPCOMUtils: { defineLazyGlobalGetters() {} } },
    "ExtensionCommon.sys.mjs": { ExtensionCommon: { ExtensionAPI: class {} } },
    "MailServices.sys.mjs": { MailServices: { ab: { directories: [{ dirType: 102, readOnly: false, fileName: "test.sqlite", UID: "book", dirName: "Test" }] } } },
    "CardDAVDirectory.sys.mjs": { CardDAVDirectory: { forFile: () => book } },
    "calUtils.sys.mjs": { cal: { manager: { getCalendars: () => calendarFixtures } } },
    "CalDavRequest.sys.mjs": { CalDavGenericRequest: class {
      constructor(session, calendar, method, uri, headers, body, contentType) {
        assert.equal(session, calendar.session);
        this.request = { url: uri.spec, method, headers, body, contentType };
      }
      async commit() {
        requests.push(this.request);
        return { status: calendarStatus, text: "synthetic provider response", getHeader: () => '"calendar-v1"' };
      }
    } }
  };
  const context = vm.createContext({ URL, TextEncoder, Services: { io: { newURI: spec => ({ spec }) }, prefs: { getStringPref: () => "profile-one", getBoolPref: () => false } },
    Ci: { nsIAbManager: { CARDDAV_DIRECTORY_TYPE: 102 } }, ChromeUtils: {
      importESModule: uri => modules[uri.split("/").at(-1)], importGlobalProperties() {}
    } });
  vm.runInContext(fs.readFileSync(path.join(__dirname, "../app/thunderbird/api.js"), "utf8"), context);
  const api = new context.magnolie().getAPI().magnolie;
  const id = "a".repeat(32);
  const sources = (await api.request({ version: 1, id, op: "sources" })).sources;
  assert.equal(sources[0].uid, "thunderbird-addressbook:profile-one:book");
  assert.deepEqual(Object.keys(sources[0]).sort(), ["kind", "name", "tasks", "uid", "url"]);
  const request = { version: 1, id, op: "http", source: sources[0].uid, url: base, method: "REPORT", body: "", headers: {} };
  const result = await api.request(request);
  assert.equal(result.status, 207);
  assert.match(result.body, /BEGIN:VCARD/);
  assert.deepEqual(requests.map(item => item.method), ["PROPFIND", "REPORT"]);
  assert.match(requests[1].body, /addressbook-multiget/);
  assert.ok(requests.every(item => !item.headers.Authorization));
  incomplete = true;
  await assert.rejects(api.request(request), /incomplete/);
  incomplete = false;
  const count = requests.length;
  for (const invalid of [
    { url: "https://foreign.example/a.vcf" }, { url: "https://dav.example/other/a.vcf" },
    { url: "http://dav.example/book/a.vcf" }, { source: "thunderbird-addressbook:other-profile:book" },
    { method: "DELETE", url: base + "a.vcf" }, { method: "PUT", url: base + "a.vcf" },
    { method: "DELETE", headers: { "If-Match": '"v1"' } },
    { headers: { Authorization: "secret" } }, { headers: { Depth: "1\r\nInjected: x" } },
    { op: "read-token" }, { version: 2 }
  ]) await assert.rejects(api.request({ ...request, ...invalid }));
  assert.equal(requests.length, count, "invalid bridge input reached a provider");
  await api.request({ ...request, method: "DELETE", url: base + "a.vcf", headers: { "If-Match": '"v1"' } });
  assert.equal(requests.at(-1).headers["If-Match"], '"v1"');
  const calendarBase = "https://dav.example/calendar/";
  const calendarFixture = { id: "calendar", type: "caldav", name: "Synthetic calendar", readOnly: false,
    uri: { spec: calendarBase }, disabled: false, wrappedJSObject: { session: {} },
    getProperty(key) { return key === "disabled" ? this.disabled : true; } };
  calendarFixtures.push(calendarFixture);
  const calendarSource = (await api.request({ version: 1, id, op: "sources" })).sources.find(item => item.kind === "calendar");
  assert.equal(calendarSource.uid, "thunderbird-calendar:profile-one:calendar");
  const calendarRequest = { version: 1, id, op: "http", source: calendarSource.uid,
    method: "REPORT", url: calendarBase, headers: { Depth: "1" }, body: "<calendar-query/>" };
  assert.equal((await api.request(calendarRequest)).body, "synthetic provider response");
  calendarStatus = 204;
  const deletion = { ...calendarRequest, method: "DELETE", url: calendarBase + "duplicate.ics", body: "", headers: { "If-Match": '"calendar-v1"' } };
  assert.equal((await api.request(deletion)).status, 204);
  assert.equal(requests.at(-1).headers["If-Match"], '"calendar-v1"');
  const calendarCalls = requests.length;
  for (const invalid of [{ source: "thunderbird-calendar:other-profile:calendar" },
    { url: "https://dav.example/other/duplicate.ics" }, { url: calendarBase }, { headers: {} }])
    await assert.rejects(api.request({ ...deletion, ...invalid }));
  calendarFixture.disabled = true;
  await assert.rejects(api.request(deletion), /missing-source/);
  calendarFixture.disabled = false;
  calendarFixture.readOnly = true;
  const readOnlySource = (await api.request({ version: 1, id, op: "sources" })).sources.find(item => item.uid === calendarSource.uid);
  assert.ok(readOnlySource, "An existing read-only provider calendar disappeared from the source list");
  assert.equal(readOnlySource.readOnly, true);
  assert.equal(readOnlySource.tasks, false, "Read-only calendar was offered to the writable task pipeline");
  assert.equal((await api.request(calendarRequest)).body, "synthetic provider response");
  const readonlyCalls = requests.length;
  await assert.rejects(api.request(deletion), /read-only/);
  await assert.rejects(api.request({ ...deletion, method: "PUT", body: "BEGIN:VCALENDAR\r\nEND:VCALENDAR" }), /read-only/);
  assert.equal(requests.length, readonlyCalls, "A read-only calendar mutation reached the provider");
  calendarFixture.readOnly = false;
  assert.equal(requests.length, calendarCalls + 1);
  calendarStatus = 412;
  assert.equal((await api.request(deletion)).status, 412, "revision conflict must reach the organizer unchanged");
  calendarStatus = 503;
  assert.equal((await api.request(calendarRequest)).status, 503, "failed REPORT is not an empty calendar");
  const googleCalendar = { ...calendarFixture, id: "google-primary", name: "Microsoft account label",
    uri: { spec: "https://apidata.googleusercontent.com/caldav/v2/google@example.invalid/events/" },
    getProperty(key) { return key === "username" ? "google@example.invalid" : key === "disabled" ? false : true; } };
  calendarFixtures.push(googleCalendar);
  const labelled = (await api.request({ version: 1, id, op: "sources" })).sources;
  const labelledGoogle = labelled.find(item => item.uid.endsWith(":google-primary"));
  assert.equal(labelledGoogle.name, "Google · google@example.invalid · Microsoft account label",
    "A Google calendar was exposed under another provider's account label without its real identity");
  assert.equal(labelledGoogle.url, googleCalendar.uri.spec);
  assert.equal(googleCalendar.name, "Microsoft account label", "Source projection renamed the provider calendar");
  assert.equal(labelled.find(item => item.uid === calendarSource.uid).name, calendarFixture.name);
  googleCalendar.uri = { spec: "https://apidata.googleusercontent.com.evil.invalid/caldav/v2/account/events/" };
  assert.equal((await api.request({ version: 1, id, op: "sources" })).sources.find(item => item.uid.endsWith(":google-primary")).name,
    googleCalendar.name, "A hostname lookalike was labelled as Google");
  googleCalendar.uri = { spec: labelledGoogle.url };
  googleCalendar.readOnly = true;
  const readOnlyGoogle = (await api.request({ version: 1, id, op: "sources" })).sources.find(item => item.uid.endsWith(":google-primary"));
  assert.equal(readOnlyGoogle?.readOnly, true, "Provider labelling lost the calendar's native read-only state");
  const beforeReadOnlyGoogleWrite = requests.length;
  await assert.rejects(api.request({ version: 1, id, op: "http", source: readOnlyGoogle.uid,
    method: "PUT", url: readOnlyGoogle.url + "item.ics", body: "x", headers: { "If-None-Match": "*" } }), /read-only/);
  assert.equal(requests.length, beforeReadOnlyGoogleWrite);
  const originalBookUrl = book._serverURL;
  book._serverURL = "https://www.googleapis.com/carddav/v1/principals/google@example.invalid/lists/default/";
  const directory = modules["MailServices.sys.mjs"].MailServices.ab.directories[0];
  directory.getStringValue = key => key === "carddav.username" ? "google@example.invalid" : "";
  const labelledBook = (await api.request({ version: 1, id, op: "sources" })).sources[0];
  assert.equal(labelledBook.name, "Google · google@example.invalid · Test");
  assert.equal(labelledBook.uid, sources[0].uid);
  assert.equal(directory.dirName, "Test");
  const invalidOrigins = ["https://www.googleapis.com.evil.invalid/carddav/", "https://www.googleapis.com:8443/carddav/",
    "https://www.googleapis.com/not-carddav/"];
  for (const url of invalidOrigins) {
    book._serverURL = url;
    assert.equal((await api.request({ version: 1, id, op: "sources" })).sources[0].name, "Test");
  }
  book._serverURL = originalBookUrl;
  const prefs=new Map();
  const makeBook=email=>({dirType:102,URI:"jscarddav://"+email.split("@")[0]+".sqlite",
    getStringValue:key=>key==="carddav.username"?email:"https://www.googleapis.com/carddav/v1/principals/"+email});
  const makeCalendar=email=>({id:"calendar-"+email,type:"caldav",uri:{spec:"https://apidata.googleusercontent.com/caldav/v2/"+email},
    disabled:false,getProperty(key){return key==="disabled"?this.disabled:email;}});
  const books=[makeBook("one@example.invalid"),makeBook("two@example.invalid")];
  const calendars=[makeCalendar("one@example.invalid"),makeCalendar("two@example.invalid"),makeCalendar("calendar-only@example.invalid")];
  const ab=modules["MailServices.sys.mjs"].MailServices.ab;
  ab.directories=books;ab.deleteAddressBook=uri=>books.splice(books.findIndex(b=>b.URI===uri),1);
  const manager=modules["calUtils.sys.mjs"].cal.manager;
  manager.getCalendars=()=>calendars;
  manager.getCalendarById=id=>calendars.find(item=>item.id===id);
  ab.getDirectory=uri=>books.find(item=>item.URI===uri);
  manager.unregisterCalendar=calendar=>calendars.splice(calendars.indexOf(calendar),1);
  context.Services.prefs={getBoolPref:()=>true,getStringPref:(key,fallback)=>prefs.get(key)||fallback,
    setStringPref:(key,value)=>prefs.set(key,value),clearUserPref:key=>prefs.delete(key),savePrefFile(){}};
  const manage={version:1,id,op:"manage-account",provider:"google",accountId:"one@example.invalid"};
  await api.request({...manage,action:"rename",name:"Renamed Google"});
  const renamed=await api.request({version:1,id,op:"status"});
  assert.equal(renamed.google.details.find(a=>a.id===manage.accountId).name,"Renamed Google");
  assert.ok(renamed.google.accounts.includes("calendar-only@example.invalid"),"calendar-only account must survive restart discovery");
  assert.ok(renamed.google.details.every(account=>account.enabled===true));
  assert.equal(renamed.google.tasks.available,false,"Google Tasks is not the CalDAV calendar bridge");
  calendars[2].disabled=true;
  const disabled=await api.request({version:1,id,op:"status"});
  assert.equal(disabled.google.details.find(account=>account.id==="calendar-only@example.invalid").enabled,false);
  calendars[2].disabled=false;
  await assert.rejects(api.request({...manage,accountId:"missing",action:"remove"}));
  await api.request({...manage,action:"remove"});
  assert.equal(books.length,1);assert.equal(books[0].URI,"jscarddav://two.sqlite");
  assert.equal(calendars.length,2);assert.ok(!calendars.some(c=>c.getProperty()===manage.accountId));
  assert.ok(!(await api.request({version:1,id,op:"status"})).google.accounts.includes(manage.accountId));
  dom.window.close();
  console.log("Thunderbird bridge: source binding, complete snapshots, multiget, conditional writes and credential isolation passed.");
}
main().catch(error => { console.error(error); process.exitCode = 1; });
