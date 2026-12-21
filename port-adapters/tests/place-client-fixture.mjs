import assert from "node:assert/strict";
import { Worker } from "node:worker_threads";
import fixture from "./place-fixture.cjs";

const block = 192 * 1024;
const entry = new URL("./place-worker-entry.mjs", import.meta.url);
const catalog = { ...fixture.catalog, pinnedIds: ["00000", "00001"],
  parts: fixture.catalog.parts.map((p, i) => ({ ...p, bbox: i ? [10, 49, 20, 59] : [0, 49, 10, 59] })) };
const table = Buffer.from("DE\t12345\tTestort\tLand\tXX\t\t00\tKreis\t12345\t50\t10\t4\n".repeat(4200));
const hex = (n, length) => n.toString(16).padStart(length, "0");
const fields = { read: [], enable: ["revision"], setRadius: ["revision", "radiusKm"], revoke: [],
  start: [], table: ["job"], range: ["job", "release", "id", "start", "end"],
  ranges: ["job", "release", "id", "ranges"],
  footer: ["job", "release", "id"], stop: ["job"], locate: [], abort: ["target"],
  ack: ["job", "index", "receipt"] };

export function peer(scope, options = {}) {
  const size = options.mode === "multi-chunk" ? 600000 : 40000;
  const messages = [], workers = [];
  let token, seq, job, stream, rev = 1, n = 0, events = 0, online = true;
  let saved = options.first ? null : { enabled: options.enabled ?? true, revision: hex(rev, 96),
    radiusKm: options.radiusKm ?? 10 };
  const reply = msg => scope.MagnoliePlacesReply(msg);
  const sendReply = (op, msg) => {
    const result = options.edit ? options.edit(op, msg) : msg;
    const deliver = scope.MagnoliePlacesReply;
    if (result) queueMicrotask(() => deliver(result));
  };
  function part() {
    const { bytes, index, request, headers } = stream;
    const data = bytes.subarray(index * block, (index + 1) * block).toString("base64");
    const receipt = stream.receipt = hex(++n, 32);
    sendReply(request.op, { token, seq, ok: true, job, receipt, length: bytes.length, index, data,
      last: (index + 1) * block >= bytes.length, ...(index === 0 && headers ? { headers, status: 206 } : {}) });
  }
  function send(msg) {
    messages.push(msg);
    const { op } = msg;
    assert.equal(msg.cmd, "places");
    assert.equal(msg.token, token);
    assert.deepEqual(Object.keys(msg).sort(), ["cmd", "token", "seq", "op", ...fields[op]].sort());
    assert.ok(JSON.stringify(msg).length <= 1024);
    if ("job" in msg) assert.equal(msg.job, job);
    if (op === "ack") {
      assert.equal(msg.seq, seq);
      assert.equal(msg.index, stream.index);
      assert.equal(msg.receipt, stream.receipt);
      if (++stream.index * block >= stream.bytes.length) stream = null;
      else part();
      return true;
    }
    assert.equal(msg.seq, ++seq);
    if (stream) assert.ok(["stop", "revoke", "abort"].includes(op));
    let response = { token, seq, ok: true };
    switch (op) {
      case "read": response.value = saved; break;
      case "revoke":
      case "enable":
      case "setRadius":
        if (op !== "revoke") assert.equal(msg.revision, saved?.revision ?? null);
        else job = stream = null;
        saved = { revision: hex(++rev, 96), enabled: op === "enable" || (op === "setRadius" && saved.enabled),
          radiusKm: msg.radiusKm ?? saved?.radiusKm ?? 10 };
        response.value = saved;
        break;
      case "locate": response.value = { lat: 50, lon: 10 }; break;
      case "start":
        assert.ok(!job && online && saved.enabled);
        job = response.job = hex(++n, 32);
        response.value = { ...catalog, parts: catalog.parts.map(p => ({ ...p, size })) };
        break;
      case "table":
        if (options.tableUnavailable) {
          job = stream = null;
          sendReply(op, { token, seq, ok: false, code: "UNAVAILABLE" });
          return true;
        }
        stream = { bytes: options.table ?? table, index: 0, request: msg };
        part();
        return true;
      case "ranges":
      case "range": {
        assert.equal(msg.release, catalog.release);
        assert.ok(catalog.pinnedIds.includes(msg.id));
        const spans = msg.ranges ?? [[msg.start, msg.end]];
        if (op === "ranges") assert.ok(spans.length === 2 && spans.every(([, b]) => b <= size - 12));
        const bytes = Buffer.concat(spans.map(([a, b], i) => b === size ? Buffer.from(fixture.tail)
          : Buffer.alloc(b - a, +msg.id + i)));
        const headers = spans.map(([a, b]) => [["Content-Length", String(b - a)],
          ["Content-Range", `bytes ${a}-${b - 1}/${size}`]]);
        stream = { bytes, index: 0, request: msg, headers: msg.ranges ? headers : headers[0] };
        part();
        return true;
      }
      case "footer": response.job = job; response.value = true; break;
      case "abort":
        assert.equal(msg.target, seq - 1);
        job = stream = null;
        response.value = true;
        break;
      case "stop":
        job = stream = null;
        response.value = null;
        break;
      default: assert.fail(op);
    }
    sendReply(op, response);
    return true;
  }
  return {
    messages, workers, send, reply,
    ready(id = 1, connected = true) {
      seq = events = 0;
      stream = job = null;
      token = hex(id, 48);
      online = connected;
      const msg = { token, seq, event: "ready", status: events, online };
      reply(msg);
      return msg;
    },
    network(connected) {
      online = connected;
      if (!online) stream = job = null;
      reply({ token, seq: 0, event: "connectivity", status: ++events, online });
    },
    createWorker(...args) {
      assert.deepEqual(args, []);
      const worker = new Worker(entry, { workerData: options.mode, stdout: true, stderr: true });
      workers.push(worker);
      return worker;
    }
  };
}
