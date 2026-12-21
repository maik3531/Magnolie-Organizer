// One private channel per search. Only the trusted bootstrap supplies code.
const MiB = 1024 * 1024;
const usedWorkers = new WeakSet();
const publicErrors = new Set(["QUERY", "INVALID_PLACE", "AMBIGUOUS_PLACE", "MISSING_PLACE",
  "INVALID_POSITION", "UNSUPPORTED_REGION", "CATALOG", "BUDGET", "FOOTER", "RANGE",
  "METADATA", "INCOMPLETE", "CONFLICT", "INDEX", "DECODE_LIMIT", "DECODE_RANGE"]);
function failure(code) {
  const name = code === "ABORT" ? "AbortError" : code === "TIMEOUT" ? "TimeoutError" : "Error";
  return Object.assign(new Error(code), { code, name });
}
function check(ok, code = "PROTOCOL") {
  if (!ok) throw failure(code);
}
const integer = Number.isSafeInteger;
const text = (s, max) => typeof s === "string" && s.length <= max;
function fields(obj, keys, prototype = Object.prototype) {
  return obj && typeof obj === "object" && Object.getPrototypeOf(obj) === prototype &&
    Reflect.ownKeys(obj).every(k => keys.includes(k) && Object.hasOwn(Object.getOwnPropertyDescriptor(obj, k), "value"));
}
function list(a, max) {
  return Array.isArray(a) && a.length <= max && Object.keys(a).length === a.length &&
    Array.from({ length: a.length }, (_, i) => Object.hasOwn(a, i)).every(Boolean);
}
export function portPlaceWorkerQuery(q, prototype) {
  check(fields(q, ["kategorie", "suchbegriff", "ort", "ortExplizit", "erweitert", "radiusKm", "position"], prototype) &&
    text(q.kategorie, 64) && text(q.suchbegriff, 300) && text(q.ort, 200) && typeof q.ortExplizit === "boolean" &&
    (q.erweitert === undefined || typeof q.erweitert === "boolean") &&
    (q.radiusKm === undefined || integer(q.radiusKm)), "QUERY");
  if (q.position !== undefined) {
    // structuredClone drops non-enumerable properties. Never let a position
    // disappear in transit and silently select the sender's locality.
    const visible = (obj, key) => Object.getOwnPropertyDescriptor(obj, key)?.enumerable;
    check(fields(q.position, ["lat", "lon"], prototype) &&
      ["position", "ort", "ortExplizit", "erweitert", "radiusKm"].every(k => visible(q, k)) &&
      visible(q.position, "lat") && visible(q.position, "lon") &&
      Number.isFinite(q.position.lat) && Number.isFinite(q.position.lon), "QUERY");
    check(q.erweitert === true && [1, 5, 10, 25, 50, 100].includes(q.radiusKm) &&
      q.ort === "" && q.ortExplizit === false, "QUERY");
    check(Math.abs(q.position.lat) <= 90 && Math.abs(q.position.lon) <= 180, "INVALID_POSITION");
  }
  return structuredClone(q);
}

// Only called with a validated query. A configured default still needs its table.
function positionOnly(query, standardOrt) {
  return query.position !== undefined && standardOrt === "";
}
// Shared contact policy. Source parity is checked by tests/place-contact.cjs.
function ortsKontaktziel(wert, art) {
  if (typeof wert !== "string" || !wert || wert.length > 500 || /[^\x21-\x7e]/.test(wert)) return "";
  const mail = art === "email";
  const teile = mail ? /^([a-z0-9_+-]+(?:\.[a-z0-9_+-]+)*)@([a-z0-9.-]+)$/i.exec(wert)
    : /^https:\/\/([a-z0-9.-]+)((?:\/[a-z0-9_~.-]+)*\/?)$/i.exec(wert);
  if (!teile) return "";
  const host = teile[mail ? 2 : 1].toLowerCase();
  const labels = host.split(".");
  if (host.length > 253 || labels.length < 2 || !/^[a-z]{2,63}$/.test(labels.at(-1)) ||
      labels.some(s => !/^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(s) || s.startsWith("xn--")) ||
      /(?:^|\.)(?:localhost|localdomain|local|lan|home|internal|intranet|corp|private|test|invalid|example|onion|arpa|alt|fritz\.box|localtest\.me|lvh\.me|nip\.io|sslip\.io|xip\.io)$/.test(host) ||
      /(?:^|[.-])\d{1,3}(?:[.-]\d{1,3}){3}(?:[.-]|$)/.test(host)) return "";
  if (mail) return wert.length <= 254 && teile[1].length <= 64 && /^[a-z0-9]/i.test(wert) ? teile[1] + "@" + host : "";
  if (teile[2].split("/").some(s => s === "." || s === "..")) return "";
  return "https://" + host + teile[2];
}

function ortsAmtsziel(name, kategorie) {
  if (["arbeitsagentur", "jobcenter", "arbeit_soziales", "einwohnermeldeamt", "sozialamt",
    "buergerbuero", "rathaus"].includes(kategorie)) return true;
  const text = (name || "").normalize("NFKC").toLowerCase().replace(/ü/g, "ue").replace(/ö/g, "oe").replace(/ä/g, "ae")
    .replace(/[^\p{L}\d]+/gu, " ");
  return /(?:^| )(?:\p{L}*(?:amt|aemter|behoerden?|ministerium|verwaltung|gericht)|(?:bundes)?agentur fuer arbeit|arbeitsagentur|job ?center|buerger ?(?:buero|service)|rathaus|landkreis|stadt|gemeinde|polizei|city hall|town hall|government)(?: |$)/u.test(text);
}

function resultData(rows, query) {
  check(list(rows, 30));
  const office = ortsAmtsziel(query.suchbegriff, query.kategorie);
  for (const row of rows) {
    check(fields(row, ["lat", "lon", "entfernungMeter", "name", "telefon", "besucheranschrift", "website", "email"]) &&
      Number.isFinite(row.lat) && Math.abs(row.lat) <= 90 && Number.isFinite(row.lon) && Math.abs(row.lon) <= 180 &&
      Number.isFinite(row.entfernungMeter) && row.entfernungMeter >= 0 && row.entfernungMeter <= 100000 &&
      (row.name === undefined || text(row.name, 160)) &&
      (row.telefon === undefined || (text(row.telefon, 16) && /^\+49[1-9]\d{5,12}$/.test(row.telefon))));
    const blocked = office || ortsAmtsziel(row.name);
    if (blocked) delete row.telefon;
    for (const field of ["website", "email"]) {
      if (!Object.hasOwn(row, field)) continue;
      const target = !blocked && ortsKontaktziel(row[field], field);
      if (target) row[field] = target;
      else delete row[field];
    }
    const a = row.besucheranschrift;
    if (a !== undefined) check(fields(a, ["strasse", "ort", "plz"]) &&
      Object.entries(a).every(([k, v]) => text(v, { strasse: 160, ort: 100, plz: 5 }[k])));
  }
  return rows;
}

// Browser Workers and node:worker_threads have different event APIs.
function listen(port, receive, failed) {
  if (typeof port.on === "function") {
    port.on("message", receive);
    port.on("messageerror", failed);
    port.on("error", failed);
    port.on("exit", failed);
    return () => {
      port.off("message", receive);
      port.off("messageerror", failed);
      port.off("error", failed);
      port.off("exit", failed);
    };
  } else {
    port.onmessage = event => receive(event.data);
    port.onmessageerror = port.onerror = event => { event.preventDefault?.(); failed(); };
    return () => { port.onmessage = port.onmessageerror = port.onerror = null; };
  }
}

// Called once inside the fixed worker entry point, never by the renderer.
export function portPlaceWorker(port, { portPlaceReader, portPlaceProvider, portGermanLocalityResolver, decoder }) {
  check(typeof document === "undefined");
  let started = false, finished = false, pending = null, seq = 0;
  const controller = new AbortController();
  function fail(error) {
    if (finished) return;
    finished = true;
    controller.abort();
    port.postMessage({ type: "error", code: publicErrors.has(error?.code) ? error.code : "WORKER" });
  }
  function request(type, payload) {
    check(!pending && !finished);
    return new Promise(resolve => {
      pending = resolve;
      port.postMessage({ type, seq: ++seq, ...payload });
    });
  }
  async function run({ catalog, table, standardOrt, query, limits, grouped }) {
    query = portPlaceWorkerQuery(query);
    const direct = positionOnly(query, standardOrt);
    check(direct || text(table, 8 * MiB), "INVALID_PLACE");
    // Keep the provider's required callback fail-closed even if it ever tries a fallback.
    const resolve = direct ? () => { throw failure("INVALID_PLACE"); } : portGermanLocalityResolver(table);
    const openRegion = portPlaceReader({ catalog, decoder, limits,
      transport: ({ release, id, start, end }) => request("range", { release, id, start, end }),
      transportRanges: grouped === true
        ? ({ release, id, ranges }) => request("ranges", { release, id, ranges }) : undefined,
      verifyFooter: ({ release, id, footer }) => request("footer", { release, id, footer }) });
    const provider = portPlaceProvider({ resolve, standardOrt, openRegion });
    const rows = await provider.search(query, { signal: controller.signal });
    check(!pending && !finished);
    port.postMessage({ type: "result", rows });
    finished = true;
  }
  listen(port, msg => {
    if (finished) return;
    if (!started && msg?.type === "search") {
      started = true;
      run(msg).catch(fail);
    } else if (pending && msg?.type === "reply" && msg.seq === seq) {
      const resolve = pending;
      pending = null;
      resolve(msg.value);
    } else fail();
  }, () => fail());
}

// Never pass an arbitrary backing store or extra native packet properties to the worker.
function packetData(packet, start, end, size) {
  check(packet, "RANGE");
  const { status, body, headers } = packet;
  check(status === 206 && body instanceof Uint8Array && body.byteLength === end - start && list(headers, 64), "RANGE");
  const expected = new Map([["content-length", String(end - start)], ["content-range", `bytes ${start}-${end-1}/${size}`]]);
  let bytes = 0;
  const pairs = headers.map(pair => {
    check(list(pair, 2) && pair.length === 2 && pair.every(s => typeof s === "string") &&
      (bytes += pair[0].length + pair[1].length + 4) <= 8192, "RANGE");
    const key = pair[0].toLowerCase();
    check(key !== "transfer-encoding" && key !== "content-encoding", "RANGE");
    if (key === "content-length" || key === "content-range") {
      check(expected.get(key) === pair[1], "RANGE");
      expected.delete(key);
    }
    return [pair[0], pair[1]];
  });
  check(!expected.size, "RANGE");
  return { status, headers: pairs, body: new Uint8Array(body) };
}

function operations(catalog, limits, signal, transport, transportRanges, verifyFooter) {
  const sizes = new Map(catalog.parts.map(p => [p.id, p.size]));
  const verified = new Map();
  let current = null, requests = limits.requests, bytes = limits.bytes;
  async function handle(msg) {
    const { release, id, start, end } = msg;
    const size = sizes.get(id);
    check(release === catalog.release && catalog.pinnedIds.includes(id) && integer(size));
    if (msg.type === "footer") {
      const f = msg.footer;
      check(fields(msg, ["type", "seq", "release", "id", "footer"]) && current?.id === id && current.metadata &&
        f instanceof Uint8Array && f.buffer instanceof ArrayBuffer && f.buffer.byteLength === f.length &&
        f.length === current.length + 8 && current.tail.every((b, i) => b === f[current.length + i]) &&
        current.metadata.every((b, i) => b === f[i]), "FOOTER");
      check(await verifyFooter({ release, id, footer: f, signal }) === true, "FOOTER");
      verified.set(id, size - f.length);
      current = null;
      return true;
    }
    if (msg.type === "ranges") {
      check(transportRanges && !current && verified.has(id) && fields(msg, ["type", "seq", "release", "id", "ranges"]) &&
        list(msg.ranges, 4) && msg.ranges.length >= 2, "RANGE");
      let previous = 4;
      const ranges = msg.ranges.map(pair => {
        check(list(pair, 2) && pair.length === 2, "RANGE");
        const [a, b] = pair;
        check(integer(a) && integer(b) && previous <= a && a < b && b <= verified.get(id) && b - a <= 2 * MiB, "RANGE");
        previous = b;
        check(--requests >= 0 && (bytes -= b - a) >= 0, "BUDGET");
        return [a, b];
      });
      const packets = await transportRanges({ release, id, ranges: structuredClone(ranges), signal });
      check(list(packets, ranges.length) && packets.length === ranges.length, "RANGE");
      return ranges.map(([a, b], i) => packetData(packets[i], a, b, size));
    }
    check(msg.type === "range" && fields(msg, ["type", "seq", "release", "id", "start", "end"]) &&
      integer(start) && integer(end) && start >= 4 && start < end && end <= size && end - start <= 4 * MiB, "RANGE");
    check(--requests >= 0 && (bytes -= end - start) >= 0, "BUDGET");
    const data = verified.has(id);
    if (data) check(!current && end <= verified.get(id), "RANGE");
    else if (current) check(current.id === id && !current.metadata &&
      end === size - 8 && start === end - current.length, "FOOTER");
    else check(verified.size < limits.files && start === size - 8 && end === size, "FOOTER");
    const packet = packetData(await transport({ release, id, start, end, signal }), start, end, size);
    if (!data && !current) {
      const tail = packet.body, length = new DataView(tail.buffer).getUint32(0, true);
      check(length > 0 && length <= Math.min(size - 12, 4 * MiB - 8) &&
        tail[4] === 80 && tail[5] === 65 && tail[6] === 82 && tail[7] === 49, "FOOTER");
      current = { id, tail, length };
    } else if (!data) current.metadata = packet.body;
    return packet;
  }
  return { handle, complete: () => !current && verified.size > 0 };
}

export function portPlaceWorkerCatalog(catalog, prototype) {
  check(fields(catalog, ["release", "fileCount", "rowCount", "parts", "pinnedIds"], prototype) &&
    text(catalog.release, 32) && integer(catalog.rowCount) && list(catalog.parts, 64) &&
    catalog.parts.length === catalog.fileCount && list(catalog.pinnedIds, 64) && catalog.pinnedIds.length &&
    catalog.parts.every((p, i) => fields(p, ["id", "size", "groups", "rows", "bbox"], prototype) &&
      p.id === String(i).padStart(5, "0") && integer(p.size) && p.size > 12 && p.size <= 8192 * MiB &&
      integer(p.groups) && integer(p.rows) && list(p.bbox, 4) && p.bbox.length === 4 && p.bbox.every(Number.isFinite)) &&
    catalog.pinnedIds.every(id => catalog.parts.some(p => p.id === id)) &&
    new Set(catalog.pinnedIds).size === catalog.pinnedIds.length, "CATALOG");
  return structuredClone(catalog);
}

export function portPlaceWorkerHost({ createWorker, catalog, table, standardOrt = "", transport, transportRanges, verifyFooter,
  timeoutMs = 60000, limits = {} }) {
  check([createWorker, transport, verifyFooter].every(f => typeof f === "function") &&
    (transportRanges === undefined || typeof transportRanges === "function") &&
    integer(timeoutMs) && timeoutMs > 0 && timeoutMs <= 60000 &&
    (text(table, 8 * MiB) || (table === undefined && standardOrt === "")) && text(standardOrt, 200), "CONFIG");
  const caps = { files: 4, requests: 256, bytes: 64 * MiB };
  for (const [k, n] of Object.entries(limits)) {
    check(Object.hasOwn(caps, k) && integer(n) && n > 0 && n <= caps[k], "LIMIT");
    caps[k] = n;
  }
  catalog = portPlaceWorkerCatalog(catalog);
  let active = null;
  async function search(query, { signal } = {}) {
    check(!active, "BUSY");
    check(signal instanceof AbortSignal, "SIGNAL");
    if (signal.aborted) throw failure("ABORT");
    const input = portPlaceWorkerQuery(query);
    const direct = positionOnly(input, standardOrt);
    check(direct || table !== undefined, "INVALID_PLACE");
    return new Promise((resolve, reject) => {
      const controller = new AbortController();
      const ops = operations(catalog, caps, controller.signal, transport, transportRanges, verifyFooter);
      const deadline = performance.now() + timeoutMs;
      let worker, detach, done = false, busy = false, seq = 0;
      const abort = () => finish("ABORT");
      const timer = setTimeout(() => finish("TIMEOUT"), timeoutMs);
      // The factory can synchronously trigger revocation. Terminate its returned
      // worker before resolving the cancellation, without posting any inputs.
      let revoked = false;
      active = () => { revoked = true; };
      async function finish(code, rows) {
        if (done) return;
        done = true;
        clearTimeout(timer);
        signal.removeEventListener("abort", abort);
        controller.abort();
        try { await worker?.terminate(); } catch { code = "WORKER"; }
        detach?.();
        active = null;
        if (code) reject(failure(code));
        else resolve(rows);
      }
      function live() {
        if (!done && performance.now() >= deadline) finish("TIMEOUT");
        return !done;
      }
      async function receive(msg) {
        if (!live()) return;
        try {
          check(!busy);
          if (msg?.type === "error") return finish(publicErrors.has(msg.code) ? msg.code : "WORKER");
          if (msg?.type === "result") {
            check(ops.complete() && fields(msg, ["type", "rows"]));
            return finish(null, resultData(msg.rows, input));
          }
          check(msg?.seq === ++seq);
          busy = true;
          const value = await ops.handle(msg);
          if (!live()) return;
          busy = false;
          worker.postMessage({ type: "reply", seq, value });
        } catch (error) {
          finish(publicErrors.has(error?.code) ? error.code : "PROTOCOL");
        }
      }
      try {
        const fresh = createWorker();
        check(!usedWorkers.has(fresh));
        usedWorkers.add(fresh);
        worker = fresh;
        detach = listen(worker, receive, () => finish("WORKER"));
        active = abort;
        if (revoked || signal.aborted) return abort();
        signal.addEventListener("abort", abort, { once: true });
        if (live()) worker.postMessage({ type: "search", catalog, ...(direct ? {} : { table }),
          standardOrt, query: input, limits: caps, grouped: !!transportRanges });
      } catch { finish("WORKER"); }
    });
  }
  return { search, stop() { active?.(); } };
}
