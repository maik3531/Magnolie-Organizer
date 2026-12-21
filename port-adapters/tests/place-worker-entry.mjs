// Fixed test entry. Modes are chosen by the test harness, never by a query.
import { parentPort, workerData } from "node:worker_threads";
import { portPlaceWorker } from "../place-worker.mjs";
import portPlaceReader from "../place-reader.js";
import portPlaceProvider from "../place-provider.js";
import portGermanLocalityResolver from "../german-locality.js";
import fixture from "./place-fixture.cjs";

const decoder = {
  compressors: { ZSTD() { throw Error(); } },
  parquetMetadata(buffer) {
    const index = new Uint8Array(buffer)[0];
    const data = fixture.metadata(index, workerData === "contact" ? ["websites", "emails"] : []);
    if (workerData === "multi-chunk") {
      for (const [i, group] of data.row_groups.entries()) {
        for (const [j, { meta_data: c }] of group.columns.entries()) {
          const offset = 4 + i * 300000 + (j ? 160000 + (j - 1) * 8 : 0);
          c.dictionary_page_offset = offset;
          c.data_page_offset = offset + 2;
          if (j === 0 || j === group.columns.length - 1) c.total_compressed_size = 100000;
        }
      }
    }
    const geo = JSON.parse(data.key_value_metadata[0].value);
    geo.columns.geometry.bbox = index ? [10, 49, 20, 59] : [0, 49, 10, 59];
    data.key_value_metadata[0].value = JSON.stringify(geo);
    for (const group of data.row_groups) for (const { meta_data: c } of group.columns) {
      if (c.path_in_schema[0] !== "bbox") continue;
      const shift = c.path_in_schema[1].startsWith("x") ? 10 : 49;
      c.statistics.min_value += shift;
      c.statistics.max_value += shift;
    }
    return data;
  },
  parquetReadObjects({ file, columns }) {
    const index = new Uint8Array(file.slice(4, 12))[0];
    if (workerData === "multi-chunk" && new Uint8Array(file.slice(160004, 160005))[0] !== index + 1) throw Error();
    if (workerData === "hang") for (;;) {} // synchronous, cannot process cancellation messages
    if (workerData === "decode-error" && index) throw Error("private decoder detail");
    const x = 10 + (index ? 0.001 : -0.001);
    const contact = columns.includes("websites") && columns.includes("emails");
    return [{ id: String(index), names: { primary: `Testmuseum ${index}` },
      ...(contact ? { websites: ["https://museum.de/info"], emails: ["Post@Museum.de"] } : {}),
      bbox: { xmin: x, xmax: x, ymin: 50, ymax: 50 }, taxonomy: { primary: "museum" },
      operating_status: "open", phones: null, addresses: null }];
  }
};

if (workerData === "exit") process.exit(0);
if (workerData === "throw") throw Error("private bootstrap detail");
if (workerData?.startsWith("protocol:")) {
  // Deliberately broken peer for host-side checks, bypassing the real reader.
  parentPort.once("message", ({ catalog }) => {
    const base = { type: "range", release: catalog.release, id: "00000", seq: 1, start: 39992, end: 40000 };
    const send = msg => parentPort.postMessage({ ...base, ...msg });
    const mode = workerData.slice("protocol:".length);
    if (mode.startsWith("group-")) {
      const group = { type: "ranges", release: base.release, id: base.id, seq: 4, ranges: [[4, 7], [7, 10]] };
      if (mode === "group-early") return parentPort.postMessage({ ...group, seq: 1 });
      send({});
      parentPort.once("message", () => {
        send({ seq: 2, start: 39988, end: 39992 });
        parentPort.once("message", () => {
          parentPort.postMessage({ type: "footer", seq: 3, release: base.release, id: base.id,
            footer: Uint8Array.of(0, 0, 0, 0, ...fixture.tail) });
          parentPort.once("message", () => parentPort.postMessage({ ...group, ...{
            "group-overlap": { ranges: [[4, 9], [8, 10]] }, "group-footer": { ranges: [[4, 7], [39987, 39989]] },
            "group-file": { id: "00001" }, "group-replay": { seq: 3 }, "group-release": { release: "other" },
            "group-count": { ranges: Array.from({ length: 5 }, (_, i) => [4 + i, 5 + i]) }
          }[mode] }));
        });
      });
      return;
    }
    if (mode === "early") return parentPort.postMessage({ type: "result", rows: [] });
    if (mode === "parallel") { send({}); return send({ seq: 2 }); }
    if (mode === "footer" || mode === "replay") {
      send({});
      parentPort.once("message", () => {
        send({ seq: mode === "replay" ? 1 : 2, start: 39988, end: 39992 });
        parentPort.once("message", () => parentPort.postMessage({ type: "footer", seq: 3,
          release: base.release, id: base.id, footer: Uint8Array.of(1, 0, 0, 0, ...fixture.tail) }));
      });
      return;
    }
    send({ budget: {}, url: { url: "untrusted" }, release: { release: "other" }, id: { id: "00001" },
      bounds: { end: 40001 }, fractional: { start: 39992.5 }, data: { start: 4, end: 12 },
      verify: { type: "footer", footer: fixture.tail } }[mode]);
  });
} else {
  portPlaceWorker(parentPort, { portPlaceReader, decoder,
    portGermanLocalityResolver: workerData === "no-resolver" ? undefined : portGermanLocalityResolver,
    portPlaceProvider(options) {
      const provider = portPlaceProvider(options);
      if (workerData !== "bad-contact") return provider;
      return { async search(...args) {
        const rows = await provider.search(...args);
        Object.assign(rows[0], { website: "https://127.0.0.1/", email: "post@museum.de?bcc=a@b.de" });
        Object.assign(rows[1], { name: "Rathaus", website: "https://museum.de", email: "post@museum.de" });
        return rows;
      } };
    } });
}
