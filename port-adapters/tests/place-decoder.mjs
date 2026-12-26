import assert from "node:assert/strict";
import { zstdCompressSync, zstdDecompressSync } from "node:zlib";
import { portPlaceDecoder } from "../place-decoder.mjs";
import reader from "../place-reader.js";
import sample from "./place-fixture.cjs";

const bytes = (...a) => Uint8Array.from(a.flat());
const word = n => [n & 255, n >>> 8 & 255, n >>> 16 & 255, n >>> 24];
const uint = n => n < 128 ? [n] : [128 | n & 127, ...uint(Math.floor(n / 128))];
const zig = n => uint(2 * n);
const magic = [40, 181, 47, 253];
const raw = a => bytes(magic, 32, a.length, word(8 * a.length + 1).slice(0, 3), a);
function page(a, { dict = false, n = 1, encoding = 0, stats = [], size = a.length, frame = raw(a) } = {}) {
  const header = [21, dict ? 4 : 0, 21, ...zig(size), 21, ...zig(frame.length),
    dict ? 76 : 44, 21, ...zig(n), 21, ...zig(encoding), ...(dict ? [] : [21, 6, 21, 6, ...stats]), 0, 0];
  return { header, frame, size, dict };
}
const plain = () => page(word(42));
const dict = () => page(word(42), { dict: true });
const ids = (a, n = 1) => page(a, { n, encoding: 8 });
const levels = (...a) => [...word(a.length), ...a];
const invalid = { code: "DECODE_LIMIT" };

// Test-only stand-in for the fzstd streaming callback, on small single blocks.
class Stream {
  constructor(emit) { this.emit = emit; }
  push(input, final) {
    assert.equal(final, true);
    this.emit(zstdDecompressSync(input, { maxOutputLength: 1024 ** 2 }), false);
    this.emit(new Uint8Array(), true);
  }
}
function fixture(groups, { rows = 1, rep = "REQUIRED", type = "INT32", values = rows,
  edit, Decompress = Stream, read } = {}) {
  const columns = ["id", "phones", "names", "addresses", "taxonomy", "bbox", "operating_status", "emails", "websites"];
  const metadata = { num_rows: BigInt(rows), schema: [{ name: "schema", num_children: groups.length }],
    row_groups: [{ num_rows: BigInt(rows), columns: [] }] };
  const source = new Map(), calls = { read: 0, inflate: 0, slices: 0 };
  let at = 4;
  for (const [i, pages] of groups.entries()) {
    const name = columns[i];
    metadata.schema.push({ name, type, repetition_type: rep });
    const body = bytes(...pages.map(p => [...p.header, ...p.frame]));
    source.set(at, body);
    metadata.row_groups[0].columns.push({ meta_data: {
      type, path_in_schema: [name], codec: "ZSTD", num_values: BigInt(values),
      total_uncompressed_size: BigInt(pages.reduce((s, p) => s + p.header.length + p.size, 0)),
      total_compressed_size: BigInt(body.length),
      dictionary_page_offset: pages[0].dict ? BigInt(at) : undefined,
      data_page_offset: BigInt(at + (pages[0].dict ? pages[0].header.length + pages[0].frame.length : 0))
    } });
    at += body.length;
  }
  edit?.(metadata.row_groups[0].columns.at(-1).meta_data);
  const decoder = portPlaceDecoder({ fzstd: { Decompress: class extends Decompress {
    constructor(cb) { super(cb); calls.inflate++; }
  } }, hyparquet: {
    parquetMetadata: () => metadata,
    parquetReadObjects(opts) {
      calls.read++;
      if (read) return read(opts);
      assert.equal(opts.filter, undefined);
      const data = new Uint8Array(opts.file.slice(4, at));
      let off = 0;
      for (const p of groups.flat()) {
        off += p.header.length;
        const out = opts.compressors.ZSTD(data.subarray(off, off + p.frame.length), p.size);
        assert.equal(out.length, p.size);
        off += p.frame.length;
      }
      return [{ id: 42 }];
    }
  } });
  const opts = { metadata: decoder.parquetMetadata(new ArrayBuffer(9)), columns: columns.slice(0, groups.length),
    rowStart: 0, rowEnd: rows, filter: {}, compressors: { ZSTD: assert.fail },
    file: { byteLength: at, slice(start, end) {
      calls.slices++;
      const array = source.get(start);
      assert.equal(array.length, end - start);
      return array.buffer;
    } } };
  return { decoder, opts, calls, run: () => decoder.parquetReadObjects(opts) };
}
async function reject(pages, opts, beforeInflate = false) {
  const f = fixture([pages], opts);
  await assert.rejects(f.run(), invalid);
  assert.equal(f.calls.read, 0);
  if (beforeInflate) assert.equal(f.calls.inflate, 0);
}
const valid = fixture([[plain()], [dict(), ids([1, 2, 0])]]);
await valid.run();
assert.deepEqual(valid.calls, { read: 1, inflate: 3, slices: 2 });
await assert.rejects(valid.decoder.parquetReadObjects({ ...valid.opts, metadata: structuredClone(valid.opts.metadata) }), invalid);
await fixture([[page(word(5), { stats: [28, 24, 1, 7, 0] })]]).run();
await fixture([[dict(), ids([0])]]).run();
await fixture([[dict(), ids([1, 3, 0])]]).run();
await fixture([[page([], { dict: true, n: 0 }), ids([...levels(2, 0), 0])]], { rep: "OPTIONAL" }).run();
await fixture([[page([...levels(3, 2), ...levels(4, 1), ...word(1), ...word(2)], { n: 2 })]],
  { rep: "REPEATED", values: 2 }).run();
await fixture([[plain(), plain()]], { rows: 2 }).run();
const bad = plain();
bad.header[0] = 25;
const lastBad = fixture([[plain()], [bad]]);
await assert.rejects(lastBad.run(), invalid);
assert.deepEqual(lastBad.calls, { slices: 2, read: 0, inflate: 0 });
const lastRun = fixture([[plain()], [dict(), ids([1, 4, 0])]]);
await assert.rejects(lastRun.run(), invalid);
assert.equal(lastRun.calls.read, 0);
for (let i = 0; i < plain().header.length; i++)
  await reject([{ ...plain(), header: plain().header.slice(0, i) }], {}, true);
for (const [i, v] of [[0, 28], [1, 6], [3, 1], [3, 0], [5, 120], [6, 25], [8, 0],
  [8, 4], [10, 16], [10, 10], [12, 0], [14, 2], [15, 28]]) {
  const p = plain();
  p.header[i] = v;
  await reject([p], {}, true);
}
for (const prefix of [[21, 128, 0], [21, 255, 255, 255, 255, 16], [21, 255, 255, 255, 255, 255, 0]]) {
  await reject([{ ...plain(), header: [...prefix, ...plain().header.slice(2)] }], {}, true);
}
for (const edit of [c => c.total_compressed_size++, c => c.total_uncompressed_size++,
  c => c.num_values++, c => c.num_values = 100001n, c => c.codec = "SNAPPY",
  c => c.total_uncompressed_size = 1048577n, c => c.dictionary_page_offset = c.data_page_offset])
  await reject([plain()], { edit }, true);
await reject([dict(), plain()], { edit: c => c.data_page_offset++ }, true);
await reject([dict(), dict(), plain()], {}, true);
await reject([page([], { dict: true }), plain()], {}, true);
await reject([page(word(1), { stats: [28, 24, 255, 1, 0] })], {}, true);
await reject(Array.from({ length: 129 }, plain), { rows: 129 }, true);
for (const [window, blocks, count] of [[104, 1, 9], [0, 2048, 5]]) {
  const frame = bytes(magic, 0, window, Array((blocks - 1) * 3).fill(0), 33, 0, 0, word(42));
  const p = page(word(42), { frame });
  const f = fixture(Array.from({ length: count }, () => [p]));
  await assert.rejects(f.run(), invalid);
  assert.equal(f.calls.inflate, 0);
}
for (const [values, size] of [[90000, 1], [1, 800000]]) {
  const f = fixture(Array.from({ length: 9 }, () => [plain()]), { values });
  for (const c of f.opts.metadata.row_groups[0].columns) c.meta_data.total_uncompressed_size = size;
  await assert.rejects(f.run(), invalid);
  assert.equal(f.calls.slices, 0);
}
for (const stream of [[1, 0], [18, 2, 0], [1, 4, 0], [1, 2, 1], [1, 3, 1], [1, 5, 0, 0],
  [1, 2, 0, 0], [1, ...uint(0xfffffffe), 0], [1, ...uint(0xffffffff)], [1, 3], [0, 4]])
  await reject([dict(), ids(stream)]);
for (const stream of [[4, 1], [2, 2], [0], [3, 255], [3], [2, 1, 0]])
  await reject([page([...levels(...stream), ...word(42)])], { rep: "OPTIONAL" });
await reject([page([...word(999), 2, 1, ...word(42)])], { rep: "OPTIONAL" });
await reject([page([...levels(2, 1), ...levels(2, 1), ...word(42)])], { rep: "REPEATED" });
await reject([page(word(999))], { type: "BYTE_ARRAY" });
await reject([page([], { dict: true, n: 0 }), ids([0])]);
await reject([page([...word(400), ...Array(400).fill(1)], { dict: true }), ids([0], 100000)],
  { type: "BYTE_ARRAY", rows: 100000 });
for (const emit of [cb => cb(bytes(1), false), cb => cb(bytes(1, 2, 3, 4, 5), false),
  cb => cb(bytes(1, 2, 3, 4), false), cb => cb(bytes(), true)]) {
  await reject([plain()], { Decompress: class { constructor(cb) { this.push = () => emit(cb); } } });
}
for (const read of [() => [], o => o.file.slice(3, 9), o => o.compressors.ZSTD(raw(word(2)), 4)])
  await assert.rejects(fixture([[plain()]], { read }).run(), invalid);

function frameTests(ZSTD) {
  for (const n of [0, 1, 129, 256, 4096, 100000]) {
    const data = Buffer.alloc(n, 42), frame = zstdCompressSync(data);
    const slice = Buffer.concat([Buffer.alloc(7), frame, Buffer.alloc(7)]).subarray(7, -7);
    assert.deepEqual(Buffer.from(ZSTD(slice, n)), data);
    for (const invalidSize of [-1, n + 1, NaN, 1.5, "1", 1048577])
      assert.throws(() => ZSTD(frame, invalidSize), invalid);
    for (const end of [0, 5, 8, frame.length - 1]) assert.throws(() => ZSTD(frame.subarray(0, end), n), invalid);
    for (const flag of [1, 2, 4, 8, 16, 192]) {
      const bad = frame.slice().map((v, i) => i === 4 ? v | flag : v);
      assert.throws(() => ZSTD(bad, n), invalid);
    }
    assert.throws(() => ZSTD(Buffer.concat([frame, frame]), n), invalid);
  }
  for (const b of [105, 112, 176, 248, 255])
    assert.throws(() => ZSTD(bytes(magic, 0, b, 1, 0, 0), 0), invalid);
  for (const h of [7, 15, 8 * 131073 + 1])
    assert.throws(() => ZSTD(bytes(magic, 0, 104, word(h).slice(0, 3)), 0), invalid);
  assert.throws(() => ZSTD(bytes(magic, 32, 0, Array(2048 * 3).fill(0), 1, 0, 0), 0), invalid);
}
frameTests(valid.decoder.compressors.ZSTD);
console.log("Places decoder: synthetic headers, levels, dictionaries, frames, budgets and guarded replay OK");

// Optional local module probe. No import of external packages by the suite.
export async function offline(hyparquet, fzstd) {
  const decoder = portPlaceDecoder({ hyparquet, fzstd });
  frameTests(decoder.compressors.ZSTD);
  // Compact Thrift footer for one required INT32 column, one row.
  const p = plain(), data = bytes(p.header, ...p.frame);
  const footer = [21, 2, 25, 44, 72, 1, 114, 21, 2, 0, 21, 2, 37, 0, 24, 2, 105, 100, 0,
    22, 2, 25, 28, 25, 28, 38, 8, 28, 21, 2, 25, 21, 0, 25, 24, 2, 105, 100, 21, 12,
    22, 2, 22, ...zig(p.header.length + 4), 22, ...zig(data.length), 38, 8, 0, 0,
    22, ...zig(p.header.length + 4), 22, 2, 0, 0];
  const metadata = decoder.parquetMetadata(bytes(footer, word(footer.length), 80, 65, 82, 49).buffer);
  const rows = await decoder.parquetReadObjects({ metadata, columns: ["id"], rowStart: 0, rowEnd: 1,
    file: { byteLength: data.length + 4, slice: () => data.buffer } });
  assert.deepEqual(rows, [{ id: 42 }]);
  // Keep the synthetic metadata fixture, run the real row decoder and codec.
  for (const [pages, rep, id] of [
    [[dict(), ids([1, 2, 0])], "REQUIRED", 42],
    [[dict(), ids([1, 3, 0])], "REQUIRED", 42],
    [[dict(), ids([0])], "REQUIRED", 42],
    [[page([], { dict: true, n: 0 }), ids([...levels(2, 0), 0])], "OPTIONAL", null]
  ]) {
    const f = fixture([pages], { rep, Decompress: fzstd.Decompress, read: hyparquet.parquetReadObjects });
    assert.deepEqual(await f.run(), [{ id }]);
  }
  await projected(hyparquet, fzstd, []);
  await projected(hyparquet, fzstd, ["websites", "emails"]);
  console.log("Places decoder: offline Hyparquet + fzstd, synthetic footer, dictionaries and 7/9 columns OK");
}

async function projected(hyparquet, fzstd, extra) {
  const m = sample.metadata(0, extra), file = new Uint8Array(40000);
  file.set(sample.tail, file.length - 8);
  for (const field of m.schema) field.repetition_type = "REQUIRED";
  const contact = { websites: "https://museum.de", emails: "post@museum.de" };
  for (const key of extra) {
    const index = m.schema.findIndex(f => f.name === key);
    Object.assign(m.schema[index], { repetition_type: "OPTIONAL", converted_type: "LIST" });
    m.schema[index + 1].repetition_type = "REPEATED";
    Object.assign(m.schema[index + 2], { repetition_type: "OPTIONAL", converted_type: "UTF8" });
  }
  let at = 4;
  for (const group of m.row_groups) {
    for (const { meta_data: c } of group.columns) {
      const value = new DataView(new ArrayBuffer(8));
      value.setFloat64(0, c.statistics.min_value, true);
      const text = contact[c.path_in_schema[0]];
      const chunk = page(text ? [...levels(2, 0), ...levels(2, 3), ...word(text.length), ...Buffer.from(text)] :
        c.type === "DOUBLE" ? [...new Uint8Array(value.buffer)] : [...word(1), 65]);
      delete c.dictionary_page_offset;
      c.data_page_offset = BigInt(at);
      c.total_compressed_size = BigInt(chunk.header.length + chunk.frame.length);
      c.total_uncompressed_size = BigInt(chunk.header.length + chunk.size);
      file.set(chunk.header, at);
      file.set(chunk.frame, at + chunk.header.length);
      at += Number(c.total_compressed_size) + 2;
    }
  }
  let verified = false;
  const open = reader({ catalog: sample.catalog, verifyFooter() { return verified = true; },
    decoder: portPlaceDecoder({ fzstd, hyparquet: {
      parquetMetadata() { assert.ok(verified); return m; },
      parquetReadObjects: hyparquet.parquetReadObjects
    } }),
    transport({ start, end }) {
      return { status: 206, headers: [["Content-Length", String(end - start)],
        ["Content-Range", `bytes ${start}-${end - 1}/${file.length}`]], body: file.slice(start, end) };
    } });
  const { signal } = new AbortController();
  const region = await open({ lat: 1, lon: -5, radiusKm: 1, signal });
  assert.equal(region.blocks.length, 2);
  for (const b of region.blocks) {
    const result = await region.readBlock(b.id, { signal, rows: b.rows, maxBytes: b.bytes });
    assert.equal(result.length, 1);
    assert.equal(Object.keys(result[0]).length, 7 + extra.length);
    for (const key of extra) assert.deepEqual(result[0][key], [contact[key]]);
  }
}
