"use strict";
const assert = require("node:assert/strict");
const { zstdCompressSync, zstdDecompressSync, constants } = require("node:zlib");
const reader = require("../place-reader.js");
const provider = require("../place-provider.js");
const { catalog, metadata, paths, tail } = require("./place-fixture.cjs");
function fixture({ change = () => {}, edit = () => {}, limits, verify = () => true, decode, onRead, extra,
  reference = catalog } = {}) {
  const calls = [], decoded = [], controller = new AbortController();
  const decoder = {
    parquetMetadata(buffer) {
      const i = new Uint8Array(buffer)[0];
      const m = metadata(i, extra);
      change(m, i);
      return m;
    },
    compressors: { ZSTD: (_, n) => new Uint8Array(n) },
    async parquetReadObjects(opts) {
      decoded.push(opts.rowStart);
      if (decode) return decode(opts);
      const { file, columns, compressors, rowStart, rowEnd } = opts;
      assert.equal(rowEnd, rowStart + 1);
      assert.equal(file.byteLength, 40000);
      assert.deepEqual(columns, ["id", "bbox", "taxonomy", "operating_status", "addresses", "phones", "names", ...(extra ?? [])]);
      const offset = 4 + rowStart * 15000;
      const i = new Uint8Array(await file.slice(offset, offset + 8))[0];
      const data = await file.slice(offset + 9008, offset + 9000 + paths.length * 8);
      assert.equal(compressors.ZSTD(new Uint8Array(data), 16).length, 16);
      const x = (i ? 1 : -1) * (rowStart ? 5 : 0.001);
      return [{ id: `${i}:${rowStart}`, bbox: { xmin: x, xmax: x, ymin: 1, ymax: 1 }, names: { primary: `M${i}` },
        taxonomy: { primary: "museum" }, operating_status: "open", phones: null, addresses: null }];
    }
  };
  const openRegion = reader({ catalog: reference, limits, decoder, verifyFooter: verify, transport(request) {
    assert.deepEqual(Object.keys(request).sort(), ["end", "id", "release", "signal", "start"]);
    const { id, start, end, release, signal } = request;
    assert.equal(release, catalog.release);
    assert.equal(signal, controller.signal);
    assert.ok(reference.parts[+id].id === id && start >= 4 && end <= 40000 && start < end);
    calls.push([id, start, end]);
    if (onRead) return onRead(controller);
    const response = { status: 206, headers: [["Content-Length", `${end - start}`],
      ["Content-Range", `bytes ${start}-${end - 1}/40000`]],
      body: end === 40000 ? tail.slice() : new Uint8Array(end - start).fill(+id) };
    edit(response, calls.length);
    return response;
  } });
  const { signal } = controller;
  const open = (lon = 0, lat = 1) => openRegion({ lat, lon, radiusKm: 1, signal });
  const p = provider({ resolve: () => ({ status: "ambiguous" }), openRegion });
  const query = { kategorie: "museum", suchbegriff: "Museum", erweitert: true, radiusKm: 1,
    position: { lat: 1, lon: 0 }, ort: "", ortExplizit: false };
  const search = (q = query) => p.search(q, { signal });
  return { calls, decoded, open, signal, search, query, controller, decoder };
}

// Synthetic large chunks. Each group has the same layout; only requested
// bytes are allocated. Mark the start of every logical span separately.
function large({ sizes = [60000, 60000], gaps = [12000], groups = 1, limits, providerBytes,
  inspect, edit, batch } = {}) {
  const size = 32 * 1024 * 1024, calls = [], decoded = [], starts = [];
  const controller = new AbortController(), { signal } = controller;
  const m = metadata(0);
  m.num_rows = groups;
  m.row_groups = Array.from({ length: groups }, () => structuredClone(m.row_groups[0]));
  let at = 4;
  for (const group of m.row_groups) {
    const offsets = [];
    starts.push(offsets);
    for (const [j, { meta_data: c }] of group.columns.entries()) {
      if (j < sizes.length) {
        at += gaps[j - 1] ?? 0;
        offsets.push(at);
      }
      const length = j < sizes.length - 1 ? sizes[j] : j === sizes.length - 1
        ? sizes[j] - 8 * (paths.length - sizes.length) : 8;
      c.dictionary_page_offset = at;
      c.data_page_offset = at + 2;
      c.total_compressed_size = length;
      if (c.path_in_schema.join(".").startsWith("bbox.x"))
        c.statistics.min_value = c.statistics.max_value = -0.001;
      at += length;
    }
  }
  function transport({ start, end }) {
    calls.push([start, end]);
    const body = end === size ? tail.slice() : new Uint8Array(end - start);
    if (start < size - 12) {
      for (const offsets of starts) offsets.forEach((offset, i) => {
        if (offset >= start && offset < end) body[offset - start] = i + 1;
      });
      edit?.(body, calls.length, controller);
    }
    return { status: 206, headers: [["Content-Length", String(body.length)],
      ["Content-Range", `bytes ${start}-${end - 1}/${size}`]], body };
  }
  const openRegion = reader({
    catalog: { ...catalog, fileCount: 1, rowCount: groups, parts: [{ ...catalog.parts[0], size, rows: groups, groups }] },
    limits, verifyFooter: () => true, transport,
    transportRanges: batch && (request => batch(request, transport)),
    decoder: { parquetMetadata: () => m, compressors: { ZSTD: assert.fail },
      parquetReadObjects({ file, rowStart }) {
        decoded.push(rowStart);
        if (inspect) inspect(file);
        else starts[rowStart].forEach((offset, i) => {
          const bytes = new Uint8Array(file.slice(offset, offset + sizes[i]));
          assert.equal(bytes.length, sizes[i]);
          assert.equal(bytes[0], i + 1);
        });
        return [{ id: `row${rowStart}`, bbox: { xmin: -0.001, xmax: -0.001, ymin: 1, ymax: 1 },
          names: { primary: `Museum ${rowStart}` }, taxonomy: { primary: "museum" },
          operating_status: "open", phones: null, addresses: null }];
      } }
  });
  const p = provider({ resolve: assert.fail, openRegion, limits: providerBytes ? { bytes: providerBytes } : {} });
  const position = { lat: 1, lon: -0.001 };
  const open = () => openRegion({ ...position, radiusKm: 1, signal });
  const search = () => p.search({ kategorie: "museum", suchbegriff: "Museum", erweitert: true,
    radiusKm: 1, position, ort: "", ortExplizit: false }, { signal });
  return { calls, decoded, open, search, signal };
}

(async () => {
  const widths = [];
  function batch({ release, id, ranges, signal }, read) {
    assert.equal(release, catalog.release);
    assert.equal(id, "00000");
    assert.ok(!signal.aborted);
    widths.push(ranges.length);
    return ranges.map(([start, end]) => read({ start, end }));
  }
  const split = { sizes: Array(9).fill(1000), gaps: Array(8).fill(50000) };
  const grouped = large({ ...split, batch, limits: { requests: 11, bytes: 9012 } });
  const serial = large(split);
  assert.deepEqual(await grouped.search(), await serial.search());
  assert.deepEqual(grouped.calls, serial.calls);
  assert.deepEqual(widths, [4, 4]);
  for (const limits of [{ requests: 10 }, { bytes: 9011 }]) {
    await assert.rejects(large({ ...split, limits, batch: assert.fail }).search(), { code: "BUDGET" });
  }
  for (const corrupt of [p => p.reverse(), p => p.slice(1), p => [...p, p[0]]]) {
    const bad = large({ ...split, batch: (...args) => corrupt(batch(...args)) });
    await assert.rejects(bad.search(), { code: "RANGE" });
    assert.equal(bad.calls.length, 6);
    assert.deepEqual(bad.decoded, []);
  }
  const protectedGap = large({ sizes: [60000, 60000, 60000], gaps: [12000, 50000], batch,
    inspect: file => file.slice(60004, 60005) });
  await assert.rejects(protectedGap.search(), { code: "DECODE_RANGE" });
  const joined = large({ limits: { requests: 3, bytes: 132012 } });
  const separate = large({ limits: { bytes: 120012 } });
  assert.deepEqual(await joined.search(), await separate.search());
  assert.deepEqual(joined.calls.slice(2), [[4, 132004]]);
  assert.deepEqual(separate.calls.slice(2), [[4, 60004], [72004, 132004]]);
  const indexed = large(), index = await indexed.open();
  assert.equal(index.blocks[0].bytes, 132000);
  await assert.rejects(index.readBlock("00000:0", { signal: indexed.signal, rows: 1, maxBytes: 120000 }),
    { code: "BLOCK" });
  for (const inspect of [
    file => file.slice(60004, 60005), file => file.slice(60003, 72005),
    file => { file.slice(4, 60004); file.slice(72004, 132004); file.slice(4, 5); }
  ]) {
    const blocked = large({ inspect });
    await assert.rejects(blocked.search(), { code: "DECODE_RANGE" });
    assert.deepEqual(blocked.calls.slice(2), [[4, 132004]]);
  }
  const logical = large({ gaps: [8192], inspect: file => assert.equal(file.slice(4, 128196).byteLength, 128192) });
  await logical.search();
  const smallest = large({ sizes: [40000, 40000, 40000], gaps: [12000, 9000] });
  await smallest.search();
  assert.deepEqual(smallest.calls.slice(2), [[4, 40004], [52004, 141004]]);
  const MiB = 1024 * 1024;
  for (const [sizes, gaps, count] of [
    [[60000, 60000], [12001], 2], [[300000, 300000], [49152], 1], [[300000, 300000], [49153], 2],
    [[MiB, MiB - 9000], [9000], 1], [[MiB, MiB - 8999], [9000], 2],
    [[800000, 800000, 800000], [11000, 9000], 2],
    [[MiB, MiB, MiB, MiB, MiB, MiB, MiB, MiB / 2, MiB / 2], Array(8).fill(9000), 9]
  ]) {
    const sample = large({ sizes, gaps });
    await sample.search();
    assert.equal(sample.calls.length, count + 2);
    assert.ok(sample.calls.slice(2).every(([a, b]) => b - a <= 2 * MiB));
    assert.ok(sample.calls.slice(2).reduce((n, [a, b]) => n + b - a, 0) <= 8 * MiB);
  }
  for (const budget of [{ limits: { bytes: 240012 } }, { providerBytes: 240000 }]) {
    const exact = large({ groups: 2, ...budget });
    await exact.search();
    assert.deepEqual(exact.decoded, [0, 1]);
    assert.equal(exact.calls.length, 6);
  }
  const partial = large({ groups: 2, limits: { bytes: 252012, requests: 5 } });
  await partial.search();
  assert.deepEqual(partial.calls.slice(2), [[4, 132004], [132004, 192004], [204004, 264004]]);
  await assert.rejects(large({ limits: { bytes: 132011, requests: 3 } }).search(), { code: "BUDGET" });
  const aborted = large({ groups: 2, edit: (_, n, controller) => { if (n === 4) controller.abort(); } });
  await assert.rejects(aborted.search(), { name: "AbortError" });
  assert.deepEqual(aborted.decoded, [0]);
  // Synthetic dense plan: the same 46 groups and rows must fit in 256 requests.
  const dense = { groups: 46, sizes: Array(6).fill(50000), gaps: [9000, 9500, 10000, 18000, 49000] };
  const baseline = large({ ...dense, limits: { bytes: 13800012 } });
  const bundled = large({ ...dense, limits: { requests: 256 } });
  assert.deepEqual(await bundled.search(), await baseline.search());
  assert.deepEqual(bundled.decoded, Array.from({ length: 46 }, (_, i) => i));
  assert.deepEqual(bundled.decoded, baseline.decoded);
  const totals = sample => [sample.calls.length, sample.calls.reduce((n, [a, b]) => n + b - a, 0)];
  assert.deepEqual(totals(baseline), [278, 13800012]);
  assert.deepEqual(totals(bundled), [140, 15111012]);
  for (const extra of [["emails"], ["websites"], ["websites", "emails"]]) {
    const test = fixture({ extra });
    const hits = await test.search();
    assert.equal(hits.length, 2);
    assert.equal(test.calls.at(-1)[2], 9004 + (paths.length + extra.length) * 8);
    await assert.rejects(fixture({ extra, limits: { expanded: 208 } }).search(), { code: "BUDGET" });
    await assert.rejects(fixture({ extra, change(m) {
      m.schema.at(-1).type = "DOUBLE";
      m.row_groups.forEach(g => g.columns.at(-1).meta_data.type = "DOUBLE");
    } }).open(), { code: "METADATA" });
    await assert.rejects(fixture({ extra, change(m) {
      m.row_groups[0].columns.at(-1).meta_data.codec = "SNAPPY";
    } }).open(), { code: "DECODE_LIMIT" });
  }
  const f = fixture();
  await assert.rejects(f.search({ ...f.query, position: undefined, ort: "Tettau", ortExplizit: true }), { code: "AMBIGUOUS_PLACE" });
  assert.equal(await f.open(30), null);
  assert.equal(f.calls.length, 0);
  assert.deepEqual((await f.search()).map(r => r.name), ["M0", "M1"]);
  assert.deepEqual(f.decoded, [0, 0]);
  assert.deepEqual(f.calls.map(([id, a, b]) => [+id, a, b]), [
    [0, 39992, 40000], [0, 39988, 39992], [1, 39992, 40000], [1, 39988, 39992],
    [0, 4, 12], [0, 9012, 9108], [1, 4, 12], [1, 9012, 9108]
  ]);
  // The farther row group can invalidate a contact after the ranking is full.
  const full = {
    reference: { ...catalog, fileCount: 1, rowCount: 31, parts: [{ ...catalog.parts[0], rows: 31 }] },
    change(m) {
      m.num_rows = 31n;
      m.row_groups[0].num_rows = 30n;
      for (const { meta_data: c } of m.row_groups[0].columns) c.num_values = 30n;
      for (const { meta_data: c } of m.row_groups[1].columns) {
        if (c.path_in_schema.join(".").startsWith("bbox.x"))
          c.statistics.min_value = c.statistics.max_value = -0.005;
      }
    },
    decode({ rowStart, rowEnd }) {
      const x = rowStart ? -0.005 : -0.001;
      return Array.from({ length: rowEnd - rowStart }, (_, i) => ({
        id: `m${i}`, names: { primary: `Museum ${i}` }, taxonomy: { primary: "museum" },
        bbox: { xmin: x, xmax: x, ymin: 1, ymax: 1 }, operating_status: "open",
        phones: [rowStart ? "03591000002" : "03591000001"], addresses: null
      }));
    }
  };
  const ranked = fixture(full);
  const hits = await ranked.search();
  assert.deepEqual(ranked.decoded, [0, 30]);
  assert.equal(hits.length, 30);
  assert.equal(hits[0].name, "Museum 0");
  assert.ok(!Object.hasOwn(hits[0], "telefon"));
  assert.equal(hits[1].telefon, "+493591000001");
  const short = fixture({ ...full, limits: { requests: 5 } });
  await assert.rejects(short.search(), { code: "BUDGET" });
  assert.deepEqual(short.decoded, [0]);
  const single = fixture(), region = await single.open(-5);
  assert.equal(region.blocks.length, 2);
  const opts = { rows: 1, maxBytes: 104, signal: single.signal };
  for (const change of [{ rows: 2 }, { maxBytes: 105 }, { signal: new AbortController().signal }])
    await assert.rejects(region.readBlock("00000:1", { ...opts, ...change }), { code: "BLOCK" });
  await assert.rejects(region.readBlock("https://example.invalid", opts), { code: "BLOCK" });
  assert.equal(single.calls.length, 2);
  assert.equal((await region.readBlock("00000:1", opts))[0].bbox.xmin, -5);
  await assert.rejects(region.readBlock("00000:1", opts), { code: "BLOCK" });
  const base = { decoder: f.decoder, transport: assert.fail, verifyFooter: assert.fail };
  for (const pinnedIds of [null, [], ["00002"], ["00000", "00000"]])
    assert.throws(() => reader({ ...base, catalog: { ...catalog, pinnedIds } }), { code: "CATALOG" });
  const pinnedIds = ["00000"];
  const limited = reader({ ...base, catalog: { ...catalog, pinnedIds },
    transport: () => { throw new Error("selected"); } });
  pinnedIds.push("00001");
  const circle = lon => limited({ lat: 1, lon, radiusKm: 1, signal: f.signal });
  await assert.rejects(circle(-5), /selected/);
  for (const lon of [-0.001, 5, 30]) await assert.rejects(circle(lon), { code: "UNSUPPORTED_REGION" });
  for (const patch of [{ rowCount: 3 }, { fileCount: 1 }, { release: "../file" },
    { parts: catalog.parts.toReversed() }, { parts: [{ ...catalog.parts[0], bbox: [1, 1, 0, 0] }, catalog.parts[1]] }])
    assert.throws(() => reader({ ...base, catalog: { ...catalog, ...patch } }), { code: "CATALOG" });
  const edge = (lon, lat, bbox) => reader({ ...base, catalog: { ...catalog, fileCount: 1, rowCount: 2,
    parts: [{ ...catalog.parts[0], bbox }] }, transport: () => { throw new Error("selected"); } })
    ({ lat, lon, radiusKm: 1, signal: f.signal });
  await assert.rejects(edge(179.999, 0, [-180, -1, -179, 1]), /selected/);
  await assert.rejects(edge(10, 89.999, [-90, 89, -80, 90]), /selected/);
  assert.equal(await edge(10, 80, [-90, 89, -80, 90]), null);

  for (const edit of [p => p.status = 200, p => p.headers.pop(), p => p.headers.push(["content-length", "8"]),
    p => p.headers.push(["Content-Encoding", "gzip"]), p => p.headers.push(["Transfer-Encoding", "chunked"]),
    p => p.headers[1][1] = "bytes 39992-40000/40000", p => p.body = p.body.slice(1)])
    await assert.rejects(fixture({ edit }).open(), { code: "RANGE" });
  for (const edit of [p => p.body[7] = 0, p => p.body[3] = 1])
    await assert.rejects(fixture({ edit }).open(), { code: "METADATA" });
  await assert.rejects(fixture({ verify: () => false }).open(), { code: "FOOTER" });
  for (const mutate of [
    m => m.num_rows++, m => m.row_groups.pop(), m => m.schema.pop(), m => m.key_value_metadata.pop(),
    m => m.row_groups[0].columns.pop(), m => m.row_groups[0].columns[0].file_path = "remote",
    m => m.row_groups[0].columns[0].meta_data.path_in_schema = ["other"],
    m => m.row_groups[0].columns[0].meta_data.dictionary_page_offset = -1,
    m => m.row_groups[0].columns[0].meta_data.data_page_offset = 10000000000000000n,
    m => m.row_groups[0].columns[0].meta_data.total_compressed_size = 10000,
    m => m.row_groups[0].columns.at(-1).meta_data.statistics.max_value = NaN,
    m => m.row_groups[0].columns.at(-1).meta_data.statistics.null_count = 1,
    m => m.row_groups[0].columns.at(-1).meta_data.statistics.max_value = 30,
    m => m.row_groups[0].columns[0].meta_data.total_uncompressed_size = 13000000n,
    m => m.row_groups[0].columns[0].meta_data.codec = "other"
  ]) {
    const broken = fixture({ change(m, i) { if (i) mutate(m); } });
    await assert.rejects(broken.search(), error => ["METADATA", "DECODE_LIMIT"].includes(error.code));
    assert.equal(broken.decoded.length, 0);
    assert.equal(broken.calls.length, 4);
  }
  for (const limits of [{ files: 1 }, { bytes: 127 }, { requests: 5 }, { blocks: 1 }, { rows: 1 }, { expanded: 207 }])
    await assert.rejects(fixture({ limits }).search(), { code: "BUDGET" });
  for (const decode of [() => [], () => [{}], () => new Array(1)])
    await assert.rejects(fixture({ decode }).search(), { code: "INCOMPLETE" });
  await assert.rejects(fixture({ decode: ({ file }) => file.slice(4, 9013) }).search(), { code: "DECODE_RANGE" });
  await assert.rejects(fixture({ decode: ({ compressors }) => compressors.ZSTD(new Uint8Array(), 209) }).search(),
    { code: "DECODE_LIMIT" });
  const emptyFrame = zstdCompressSync(Buffer.alloc(0));
  const oneFrame = zstdCompressSync(Buffer.of(42));
  const caps = [];
  const dictionaries = fixture({ decode({ compressors }) {
    assert.equal(compressors.ZSTD(emptyFrame, 0).length, 0);
    assert.equal(compressors.ZSTD(oneFrame, 1)[0], 42);
    return [{ id: "empty", bbox: { xmin: -0.001, xmax: -0.001, ymin: 1, ymax: 1 },
      names: { primary: "Museum" }, taxonomy: { primary: "museum" }, operating_status: null, addresses: null, phones: null }];
  } });
  const decompress = (bytes, maxOutputLength) => {
    caps.push(maxOutputLength);
    return zstdDecompressSync(bytes, { maxOutputLength, params: { [constants.ZSTD_d_windowLogMax]: 23 } });
  };
  dictionaries.decoder.compressors.ZSTD = decompress;
  const first = await dictionaries.open(-0.001);
  await first.readBlock("00000:0", { ...opts, signal: dictionaries.signal });
  assert.deepEqual(caps, [1, 1]);
  const wrong = fixture({ decode: ({ compressors }) => compressors.ZSTD(oneFrame, 0) });
  wrong.decoder.compressors.ZSTD = decompress;
  await assert.rejects(wrong.search(), { code: "DECODE_LIMIT" });
  assert.deepEqual(caps, [1, 1, 1]);
  for (const size of [-1, 0.1, NaN, Infinity, null, "0", 0n]) {
    const invalid = fixture({ decode: ({ compressors }) => compressors.ZSTD(emptyFrame, size) });
    invalid.decoder.compressors.ZSTD = assert.fail;
    await assert.rejects(invalid.search(), { code: "DECODE_LIMIT" });
  }
  const exhausted = fixture({ decode({ compressors }) {
    compressors.ZSTD(new Uint8Array(), 208);
    compressors.ZSTD(emptyFrame, 0);
  } });
  exhausted.decoder.compressors.ZSTD = (_, limit) => {
    assert.equal(limit, 208); // No second call once the group budget is exhausted.
    return new Uint8Array(limit);
  };
  await assert.rejects(exhausted.search(), { code: "DECODE_LIMIT" });
  const late = fixture({ edit(p, n) { if (n === 8) p.status = 200; } });
  await assert.rejects(late.search(), { code: "RANGE" });
  assert.deepEqual(late.decoded, [0]);
  const stopped = fixture();
  stopped.controller.abort();
  await assert.rejects(stopped.open(), { name: "AbortError" });
  assert.deepEqual(stopped.calls, []);
  const pending = fixture({ onRead(c) { c.abort(); return new Promise(() => {}); } });
  await assert.rejects(pending.search(), { name: "AbortError" });
  assert.equal(pending.calls.length, 1);
  console.log("Place reader: partition selection, footer/index, exact ranges, provider, budgets and abort OK");
})().catch(error => { console.error(error); process.exitCode = 1; });
