// Trusted bootstrap only. Nothing is installed by importing this module.
import { portPlaceWorkerCatalog, portPlaceWorkerHost, portPlaceWorkerQuery } from "./place-worker.mjs";

const block = 192 * 1024;
const radii = [1, 5, 10, 25, 50, 100];
const integer = Number.isSafeInteger;
const hex = (s, n) => typeof s === "string" && s.length === n && /^[0-9a-f]+$/.test(s);
function failure(code) {
  const name = code === "ABORT" ? "AbortError" : code === "TIMEOUT" ? "TimeoutError" : "Error";
  return Object.assign(new Error(code), { code, name });
}
function check(test, code = "PROTOCOL") {
  if (!test) throw failure(code);
}
function exact(value, ...keys) {
  check(value && typeof value === "object" && !Array.isArray(value) &&
    Reflect.ownKeys(value).length === keys.length &&
    keys.every(k => Object.hasOwn(Object.getOwnPropertyDescriptor(value, k) || {}, "value")));
}
function state(value) {
  exact(value, "revision", "enabled", "radiusKm");
  check(hex(value.revision, 96) && typeof value.enabled === "boolean" && radii.includes(value.radiusKm));
  return { ...value };
}

function rangeHeaders(headers, start, end, size) {
  check(Array.isArray(headers) && headers.length === 2);
  const expected = new Map([["content-length", String(end - start)],
    ["content-range", `bytes ${start}-${end - 1}/${size}`]]);
  return Array.from(headers, pair => {
    check(Array.isArray(pair) && pair.length === 2 && typeof pair[0] === "string" && pair[0].length <= 16);
    const key = pair[0].toLowerCase();
    check(expected.has(key) && expected.get(key) === pair[1]);
    expected.delete(key);
    return [key, pair[1]];
  });
}

function chunk(p, msg, job, post) {
  const range = p.op === "range";
  const grouped = p.op === "ranges";
  const first = !p.bytes;
  exact(msg, "token", "seq", "ok", "job", "index", "length", "last", "data", "receipt",
    ...((range || grouped) && first ? ["status", "headers"] : []));
  const { index, length, last, data, receipt } = msg;
  check(msg.job === job && hex(receipt, 32) && !p.receipts.has(receipt) && index === p.receipts.size &&
    integer(length) && length > 0 && length <= (range ? 4 : 8) * 1024 ** 2 &&
    (!range || length === p.args.end - p.args.start));
  if (first) {
    if (grouped) {
      const { ranges } = p.args;
      check(msg.status === 206 && Array.isArray(msg.headers) && msg.headers.length === ranges.length &&
        length === ranges.reduce((n, [a, b]) => n + b - a, 0));
      p.headers = ranges.map(([a, b], i) => rangeHeaders(msg.headers[i], a, b, p.size));
    } else if (range) {
      check(msg.status === 206);
      p.headers = rangeHeaders(msg.headers, p.args.start, p.args.end, p.size);
    }
    p.bytes = new Uint8Array(length);
  }
  const offset = index * block, count = Math.min(block, length - offset);
  check(length === p.bytes.length && count > 0 && last === (offset + count === length) &&
    typeof data === "string" && data.length === 4 * Math.ceil(count / 3));
  const raw = atob(data);
  check(raw.length === count && btoa(raw) === data);
  for (let i = 0; i < count; i++) p.bytes[offset + i] = raw.charCodeAt(i);
  p.receipts.add(receipt);
  let value;
  if (last && grouped) {
    let at = 0;
    value = p.args.ranges.map(([a, b], i) => {
      const body = p.bytes.subarray(at, at + (b - a));
      at += b - a;
      return { status: 206, headers: p.headers[i], body };
    });
    check(at === length);
  } else if (last) value = range ? { status: 206, headers: p.headers, body: p.bytes } :
    new TextDecoder("utf-8", { fatal: true }).decode(p.bytes);
  post("ack", p.seq, { job, index, receipt });
  return value;
}

function session({ scope, send, createWorker, timeoutMs, getDefaultPlace }, ready) {
  const { token } = ready;
  const events = new scope.EventTarget();
  const plain = obj => obj && Object.getPrototypeOf(obj) === Object.prototype ? Object.prototype : scope.Object?.prototype;
  let online = ready.online, status = ready.status, seq = 0, pending, action, barrier;
  let closed = false, broken = false, saved, rejectedDefault = false;

  function defaultPlace() {
    if (closed || broken || !saved?.enabled || rejectedDefault || scope.MagnoliePlaces !== provider) return "";
    let place;
    try { place = getDefaultPlace(); } catch { return ""; }
    return typeof place === "string" && place.length < 120 &&
      /^(?!00000)\d{5} \p{L}[\p{L}\p{M} .’'()/-]*$/u.test(place) ? place : "";
  }

  function post(op, number, args) {
    check(number <= 0x7fffffff && send({ cmd: "places", token, seq: number, op, ...args }) === true,
      "UNAVAILABLE");
  }
  function settle(p, error, value) {
    if (pending !== p) return;
    clearTimeout(p.timer);
    pending = null;
    if (error) p.reject(error);
    else p.resolve(value);
  }
  function rpc(op, args = {}, size) {
    check(!pending, "BUSY");
    const ms = op === "enable" ? 65000 : ["stop", "abort"].includes(op) ? 5000 : 15000;
    return new Promise((resolve, reject) => {
      const p = pending = { op, seq: ++seq, args, size, resolve, reject, receipts: new Set() };
      p.arm = delay => {
        clearTimeout(p.timer);
        p.timer = setTimeout(() => {
          if (pending !== p) return;
          if (op === "stop" || op === "abort" || op === "revoke") {
            broken = true;
            settle(p, failure("TIMEOUT"));
          } else interrupt("TIMEOUT");
        }, delay);
      };
      p.arm(ms);
      try { post(op, p.seq, args); }
      catch {
        broken = true;
        settle(p, failure("UNAVAILABLE"));
      }
    });
  }

  // GTK consumes one sequence at a time. A revoke takes priority even over
  // cleanup. Defer ordinary signal cancellation until the end of this turn
  // because the contacts checkbox aborts its old signal just before revoke().
  function cleanup(op, args) {
    const gate = { op, args };
    barrier = gate;
    gate.done = Promise.resolve().then(async () => {
      if (barrier !== gate) return;
      try {
        gate.sent = true;
        const value = await rpc(op, args);
        check(op === "stop" ? value === null : value === true);
      } catch {
        if (barrier === gate) broken = true;
      } finally {
        if (barrier === gate) barrier = null;
      }
    });
    return gate.done;
  }
  function interrupt(code, superseded = false) {
    const task = action;
    if (!task || task.kind === "revoke") return;
    action = null;
    task.error = failure(code);
    const p = pending;
    if (!barrier) {
      if (p) settle(p, task.error);
      if (!superseded) {
        if (task.job) cleanup("stop", { job: task.job });
        else if (p) cleanup("abort", { target: p.seq });
      }
    }
    task.controller.abort();
  }
  function live(t) {
    if (t.error) throw t.error;
    check(!closed && action === t && scope.MagnoliePlaces === provider, "ABORT");
    check(!broken || t.kind === "revoke", "UNAVAILABLE");
    if (t.data) check(online, "OFFLINE");
    if (t.standardOrt) check(t.standardOrt === defaultPlace(), "MISSING_PLACE");
  }
  async function run(kind, signal, operation) {
    check(!closed && scope.MagnoliePlaces === provider, "ABORT");
    check(!broken || kind === "revoke", "UNAVAILABLE");
    check(signal === undefined || signal instanceof (scope.AbortSignal || AbortSignal), "SIGNAL");
    check(!signal?.aborted, "ABORT");
    if (kind === "revoke" && action?.kind !== "revoke") {
      saved = undefined;
      interrupt("ABORT", true);
      barrier = null;
      if (pending) settle(pending, failure("ABORT"));
    }
    check(!action, "BUSY");
    const data = kind === "search" || kind === "locate";
    if (data) check(saved?.enabled, "DISABLED");
    const t = action = { kind, data, controller: new AbortController() };
    const cancel = () => { if (action === t) interrupt("ABORT"); };
    signal?.addEventListener("abort", cancel, { once: true });
    try {
      if (barrier) await barrier.done;
      live(t);
      const result = await operation(t);
      live(t);
      return result;
    } catch (error) {
      throw t.error || error;
    } finally {
      signal?.removeEventListener("abort", cancel);
      if (action === t) action = null;
    }
  }
  function connectivity(available) {
    online = available;
    if (!online) {
      if (barrier?.op === "stop" && !barrier.sent) barrier = null;
      if (action?.data) interrupt("OFFLINE", true); // GTK already stopped it.
    }
    events.dispatchEvent(new scope.Event("connectivitychange"));
  }
  function receive(msg) {
    if (closed || msg?.token !== token || scope.MagnoliePlaces !== provider) return;
    if (msg.seq === 0) {
      if (msg.event !== "connectivity" || !integer(msg.status) || msg.status <= status ||
          typeof msg.online !== "boolean") return;
      exact(msg, "event", "seq", "status", "token", "online");
      status = msg.status;
      connectivity(msg.online);
      return;
    }
    const p = pending;
    if (!p || msg.seq !== p.seq) return;
    try {
      if (msg.ok === false) {
        exact(msg, "token", "seq", "ok", "code");
        check(["OFFLINE", "TIMEOUT", "UNAVAILABLE"].includes(msg.code));
        if (action?.job) action.job = null; // native _fail already dropped the job
        settle(p, failure(msg.code));
        if (msg.code === "OFFLINE") connectivity(false);
        return;
      }
      check(msg.ok === true);
      if (p.op === "range" || p.op === "ranges" || p.op === "table") {
        const value = chunk(p, msg, action.job, post);
        if (value === undefined) p.arm(5000);
        else settle(p, null, value);
        return;
      }
      const bound = p.op === "start" || p.op === "footer";
      if (p.op === "start" && hex(msg.job, 32)) action.job = msg.job;
      exact(msg, "token", "seq", "ok", "value", ...(bound ? ["job"] : []));
      if (bound) check(hex(msg.job, 32) && msg.job === action.job);
      settle(p, null, msg.value);
    } catch {
      settle(p, failure("PROTOCOL"));
    }
  }

  function preference(kind, args, signal) {
    return run(kind, signal, async t => {
      const previous = saved;
      saved = undefined;
      const value = await rpc(kind, args);
      live(t);
      if (value === null && ["read", "enable"].includes(kind)) {
        saved = kind === "read" ? null : previous;
        return null;
      }
      const next = state(value);
      if (kind !== "read") check(next.revision !== previous?.revision);
      if (kind === "enable") check(next.enabled && next.radiusKm === (previous?.radiusKm ?? 10));
      if (kind === "setRadius") check(next.radiusKm === args.radiusKm && (!next.enabled || previous?.enabled));
      if (kind === "revoke") check(!next.enabled);
      saved = next;
      return { ...next };
    });
  }
  const provider = Object.freeze({
    get hasDefaultPlace() { return !!defaultPlace(); },
    get online() { return online && !closed; },
    addEventListener: events.addEventListener.bind(events),
    removeEventListener: events.removeEventListener.bind(events),
    preferences: Object.freeze({
      read({ signal } = {}) { return preference("read", {}, signal); },
      async enable(revision, { signal } = {}) {
        check(revision === null || hex(revision, 96));
        return preference("enable", { revision }, signal);
      },
      async setRadius(revision, radiusKm, { signal } = {}) {
        check(hex(revision, 96) && radii.includes(radiusKm));
        return preference("setRadius", { revision, radiusKm }, signal);
      },
      revoke() { return preference("revoke", {}); }
    }),
    locate({ signal } = {}) {
      return run("locate", signal, async () => {
        const fix = await rpc("locate");
        exact(fix, "lat", "lon");
        check(Number.isFinite(fix.lat) && Math.abs(fix.lat) <= 90 &&
          Number.isFinite(fix.lon) && Math.abs(fix.lon) <= 180);
        return { lat: fix.lat, lon: fix.lon };
      });
    },
    search(query, { signal } = {}) {
      return run("search", signal, async t => {
        const input = portPlaceWorkerQuery(query, plain(query));
        if (input.erweitert) check(radii.includes(input.radiusKm), "QUERY");
        else if (input.radiusKm === undefined && input.position === undefined && saved.radiusKm !== 10) {
          // Keep the folded parser's place and text; only the worker needs
          // the expanded form to apply a non-default device radius.
          input.erweitert = true;
          input.radiusKm = saved.radiusKm;
        }
        if (input.ort === "" && input.ortExplizit === false && input.position === undefined) {
          t.standardOrt = defaultPlace();
          check(t.standardOrt, "MISSING_PLACE");
        }
        const deadline = performance.now() + timeoutMs;
        const timer = setTimeout(() => { if (action === t) interrupt("TIMEOUT"); }, timeoutMs);
        try {
          const value = await rpc("start");
          live(t);
          const catalog = portPlaceWorkerCatalog(value, plain(value));
          check(/^\d{4}-\d\d-\d\d\.\d+$/.test(catalog.release) && catalog.pinnedIds.length <= 4);
          const job = t.job;
          const table = input.position === undefined ? await rpc("table", { job }) : undefined;
          live(t);
          const remaining = Math.floor(deadline - performance.now());
          check(remaining > 0, "TIMEOUT");
          const verified = new Map();
          let requests = 256, bytes = 64 * 1024 ** 2;
          function charge(release, id, ranges, grouped) {
            live(t);
            check(release === catalog.release && catalog.pinnedIds.includes(id));
            const size = catalog.parts[Number(id)].size;
            const boundary = grouped ? verified.get(id) : size;
            check(!grouped || (ranges.length >= 2 && ranges.length <= 4 && integer(boundary)));
            let previous = 4;
            for (const [a, b] of ranges) {
              check(integer(a) && integer(b) && previous <= a && a < b && b <= boundary &&
                b - a <= (grouped ? 2 : 4) * 1024 ** 2);
              previous = b;
              check(--requests >= 0 && (bytes -= b - a) >= 0, "BUDGET");
            }
            return size;
          }
          const worker = portPlaceWorkerHost({ createWorker, catalog, table, timeoutMs: remaining,
            standardOrt: t.standardOrt ?? "",
            transport({ release, id, start, end }) {
              return rpc("range", { job, release, id, start, end }, charge(release, id, [[start, end]], false));
            },
            transportRanges({ release, id, ranges }) {
              return rpc("ranges", { job, release, id, ranges }, charge(release, id, ranges, true));
            },
            async verifyFooter({ release, id, footer }) {
              live(t);
              const ok = await rpc("footer", { job, release, id });
              live(t);
              if (ok === true) verified.set(id, catalog.parts[Number(id)].size - footer.length);
              return ok;
            }
          });
          try {
            return await worker.search(input, { signal: t.controller.signal });
          } catch (error) {
            if (action === t && t.standardOrt && error.code === "MISSING_PLACE" &&
                t.standardOrt === defaultPlace()) {
              rejectedDefault = true;
              t.standardOrt = "";
            }
            throw error;
          }
        } finally {
          clearTimeout(timer);
          if (action === t && t.job) {
            if (pending) settle(pending, failure("ABORT"));
            await cleanup("stop", { job: t.job });
            live(t);
          }
        }
      });
    }
  });
  return { provider, receive, defaultChanged() {
    rejectedDefault = false;
    if (action?.standardOrt) interrupt("ABORT");
  }, close() {
    if (closed) return;
    closed = true;
    const job = action?.job, p = pending, gate = barrier;
    const abort = p && !["abort", "stop", "revoke"].includes(p.op);
    interrupt("ABORT", true);
    barrier = null;
    if (pending) settle(pending, failure("ABORT"));
    try {
      if (gate && !gate.sent) post(gate.op, ++seq, gate.args);
      else if (!gate && (job || abort)) post(job ? "stop" : "abort", ++seq, job ? { job } : { target: p.seq });
    } catch { /* Disposal is final, even if the native channel already closed. */ }
  } };
}

export function portPlaceClient({ scope = window, send, changed, createWorker, timeoutMs = 60000,
  getDefaultPlace = () => "" }) {
  check([send, changed, createWorker, getDefaultPlace].every(fn => typeof fn === "function") &&
    integer(timeoutMs) && timeoutMs > 0 && timeoutMs <= 60000 &&
    !scope.MagnoliePlacesReply && !scope.MagnoliePlaces, "CONFIG");
  let active, unlocked = false, disposed = false;
  const seen = new Set();
  function reply(msg) {
    if (!unlocked || disposed) return;
    try {
      if (active) return active.receive(msg);
      exact(msg, "event", "token", "seq", "status", "online");
      check(msg.event === "ready" && msg.seq === 0 && hex(msg.token, 48) &&
        integer(msg.status) && msg.status >= 0 && typeof msg.online === "boolean" &&
        !seen.has(msg.token) && seen.size < 1024 && !scope.MagnoliePlaces);
      seen.add(msg.token);
      active = session({ scope, send, createWorker, timeoutMs, getDefaultPlace }, msg);
      scope.MagnoliePlaces = active.provider;
      changed();
    } catch { /* No native data or exception text is logged. */ }
  }
  function reset() {
    unlocked = false;
    if (!active) return;
    active.close();
    if (scope.MagnoliePlaces === active.provider) delete scope.MagnoliePlaces;
    active = null;
    changed();
  }
  function dispose() {
    disposed = true;
    reset();
    if (scope.MagnoliePlacesReply === reply) delete scope.MagnoliePlacesReply;
    scope.removeEventListener("pagehide", dispose);
  }
  scope.MagnoliePlacesReply = reply;
  scope.addEventListener("pagehide", dispose, { once: true });
  return { unlock() { if (!disposed) unlocked = true; }, reset, dispose,
    defaultChanged() { active?.defaultChanged(); } };
}
