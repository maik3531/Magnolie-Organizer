// Worker only. The reader authenticates the footer before parquetMetadata.
// Page bytes are untrusted even when the footer and all offsets are pinned.
const MiB = 1024 ** 2;
const allowed = new Set(["id", "bbox", "taxonomy", "operating_status", "addresses",
  "phones", "names", "websites", "emails"]);
const fixed = new Map([["DOUBLE", 8], ["FLOAT", 4], ["INT64", 8], ["INT32", 4]]);
function check(ok) {
  if (!ok) throw Object.assign(new Error("DECODE_LIMIT"), { code: "DECODE_LIMIT" });
}
function number(value, max = Number.MAX_SAFE_INTEGER) {
  const n = typeof value === "bigint" ? Number(value) : value;
  check(Number.isSafeInteger(n) && n >= 0 && n <= max);
  return n;
}
function budget() {
  return { windows: 64 * MiB, blocks: 8192, pages: 1024, logical: 32 * MiB, output: 6 * MiB };
}

// Exactly one Zstd frame. Inspect even empty dictionaries before fzstd
// sees the window descriptor. Its streaming API emits one chunk per block.
function frame(bytes, size, left) {
  check(bytes instanceof Uint8Array && bytes.length >= 9 && bytes.length <= 2 * MiB);
  check(number(size, MiB) === size && (left.output -= Math.max(size, 1)) >= 0);
  const v = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
  const flags = bytes[4], single = !!(flags & 32), code = flags >>> 6;
  check(v.getUint32(0, true) === 0xfd2fb528 && !(flags & 31) && code !== 3);
  let at = single ? 5 : 6;
  const width = code ? 1 << code : Number(single);
  check(at + width + 3 <= bytes.length);
  const declared = !width ? null : width === 1 ? bytes[at] :
    width === 2 ? v.getUint16(at, true) + 256 : v.getUint32(at, true);
  check(declared === null || declared === size);
  at += width;
  const window = single ? declared : 2 ** (10 + (bytes[5] >>> 3)) * (1 + (bytes[5] & 7) / 8);
  check(window <= 8 * MiB && (left.windows -= window) >= 0);
  const max = Math.min(window, 131072), lengths = [];
  let known = 0, last = false;
  while (!last) {
    check(at + 3 <= bytes.length && lengths.length < 2048 && --left.blocks >= 0);
    const h = bytes[at] | bytes[at + 1] << 8 | bytes[at + 2] << 16;
    const type = (h >>> 1) & 3, n = h >>> 3;
    check(type !== 3 && n <= max && (type === 0 || n > 0) && (type !== 2 || (n >= 2 && size > 0)));
    if (type !== 2) known += n;
    check(known <= size);
    lengths.push(type === 2 ? null : n);
    at += 3 + (type === 1 ? 1 : n);
    last = !!(h & 1);
  }
  check(at === bytes.length && (lengths.includes(null) || known === size));
  return { max, lengths };
}
function inflate(Decompress, bytes, size, { max, lengths }) {
  const output = new Uint8Array(size);
  let used = 0, index = 0, done = false;
  new Decompress((chunk, final) => {
    check(!done && chunk instanceof Uint8Array && chunk.length <= max && chunk.length <= size - used);
    if (final) {
      check(!chunk.length && index === lengths.length);
      done = true;
    } else {
      check(index < lengths.length && (lengths[index] === null || lengths[index] === chunk.length));
      index++;
      output.set(chunk, used);
      used += chunk.length;
    }
  }).push(bytes, true);
  check(done && used === size);
  return output;
}

function cursor(bytes) {
  let at = 0, end = bytes.length;
  const byte = () => { check(at < end); return bytes[at++]; };
  function uint() {
    let value = 0;
    for (let i = 0; i < 5; i++) {
      const b = byte();
      value += (b & 127) * 2 ** (7 * i);
      if (b < 128) {
        check(value <= 0xffffffff && (!i || b));
        return value;
      }
    }
    check(false);
  }
  return {
    byte, uint, get at() { return at; }, get end() { return end; },
    bound(limit) { check(limit >= at && limit <= bytes.length); end = limit; },
    skip(n) { check(n <= end - at); at += n; },
    word() { return byte() + 256 * byte() + 65536 * byte() + 16777216 * byte(); }
  };
}

// Compact Thrift subset: no collections, unknown tags, explicit field IDs,
// unbounded recursion or general-purpose metadata decoder on page headers.
const stats = { 1: 8, 2: 8, 3: 6, 4: 6, 5: 8, 6: 8, 7: 1, 8: 1 };
const shape = { 1: 5, 2: 5, 3: 5, 5: { 1: 5, 2: 5, 3: 5, 4: 5, 5: stats },
  7: { 1: 5, 2: 5, 3: 1 } };
function header(r, fields) {
  const result = Object.create(null);
  let id = 0;
  for (;;) {
    const tag = r.byte();
    if (!tag) return result;
    check(tag >>> 4);
    id += tag >>> 4;
    const kind = tag & 15, expected = fields[id];
    if (typeof expected === "object") {
      check(kind === 12);
      result[id] = header(r, expected);
    } else if (expected === 1) {
      check(kind === 1 || kind === 2);
    } else {
      check(kind === expected);
      if (kind === 8) r.skip(r.uint());
      else {
        const n = r.uint();
        check(!(n & 1));
        result[id] = n >>> 1;
      }
    }
  }
}
function pages(column, left) {
  const { bytes, values, raw, data, start, dictionary } = column;
  const r = cursor(bytes), list = [];
  let count = 0, total = 0;
  while (r.at < bytes.length) {
    check(list.length < 128 && --left.pages >= 0);
    const offset = r.at;
    r.bound(Math.min(bytes.length, offset + 65536));
    const h = header(r, shape), dict = h[1] === 2;
    const size = number(h[2], MiB), length = number(h[3], bytes.length);
    total += r.at - offset + size;
    check(total <= raw && length > 0 && dict === (dictionary && !offset));
    const d = dict ? h[7] : h[5];
    check(d && !(dict ? h[5] : h[7]));
    const n = number(d[1], values);
    if (dict) {
      check(d[2] === 0 && (n === 0) === (size === 0));
    } else {
      check(h[1] === 0 && n && size && d[3] === 3 && d[4] === 3 &&
        (d[2] === 0 || (dictionary && d[2] === 8)));
      if (!count) check(start + offset === data);
      count += n;
      check(count <= values);
    }
    r.bound(bytes.length);
    const input = bytes.subarray(r.at, r.at + length);
    r.skip(length);
    list.push({ n, dict, encoding: d[2], size, input, layout: frame(input, size, left) });
  }
  check(count === values && total === raw);
  return list;
}

// Hyparquet's hybrid reader may write a whole RLE run past the requested
// array length. Validate actual runs, not just their length prefix.
function hybrid(r, width, count, max, visit) {
  check(width <= 17);
  let seen = 0;
  while (seen < count) {
    const tag = r.uint(), run = tag >>> 1;
    check(run > 0);
    if (tag & 1) {
      const n = run * 8;
      check(n <= count - seen + 7);
      let bits = 0, available = 0;
      for (let i = 0; i < n; i++) {
        while (available < width) {
          bits |= r.byte() << available;
          available += 8;
        }
        const value = bits & ((1 << width) - 1);
        bits >>>= width;
        available -= width;
        if (seen++ < count) {
          check(value <= max);
          visit(value, 1);
        } else check(value === 0);
      }
    } else {
      check(run <= count - seen);
      let value = 0;
      for (let i = 0; i < width; i += 8) value |= r.byte() << i;
      check(value <= max && value < 2 ** width);
      visit(value, run);
      seen += run;
    }
  }
  check(r.at === r.end);
}
function levels(r, max, n, visit) {
  const length = r.word(), end = r.end;
  r.bound(r.at + length);
  hybrid(r, 32 - Math.clz32(max), n, max, visit);
  r.bound(end);
}
function plain(r, type, count, dictionary) {
  const lengths = dictionary ? new Uint32Array(count) : null;
  if (type === "BYTE_ARRAY") {
    for (let i = 0; i < count; i++) {
      const length = r.word();
      r.skip(length);
      if (lengths) lengths[i] = length;
    }
  } else {
    const width = fixed.get(type);
    check(width);
    r.skip(count * width);
    lengths?.fill(width);
  }
  check(r.at === r.end);
  return lengths;
}
function payloads(column, rows, left, Decompress) {
  const { type, rep, def } = column;
  let dictionary, rowCount = 0;
  for (const p of column.pages) {
    p.output = inflate(Decompress, p.input, p.size, p.layout);
    const r = cursor(p.output);
    if (p.dict) {
      dictionary = plain(r, type, p.n, true);
      continue;
    }
    if (rep) levels(r, rep, p.n, (v, run) => {
      check(!v || rowCount);
      if (!v) rowCount += run;
    });
    else rowCount += p.n;
    let present = def ? 0 : p.n;
    if (def) levels(r, def, p.n, (v, run) => { if (v === def) present += run; });
    if (p.encoding === 0) plain(r, type, present, false);
    else {
      const width = r.byte();
      const charge = (id, run) => {
        check(id < dictionary.length && (left.logical -= dictionary[id] * run) >= 0);
      };
      if (!width && r.at === r.end) {
        if (present) charge(0, present);
      } else hybrid(r, width, present, dictionary.length - 1, charge);
    }
  }
  check(rowCount === rows);
}

function schemaLevels(schema) {
  const paths = new Map();
  let index = 0;
  function visit(path, rep, def) {
    const field = schema[index++];
    check(field && path.length <= 12);
    if (index > 1) {
      check(["OPTIONAL", "REQUIRED", "REPEATED"].includes(field.repetition_type));
      path = [...path, field.name];
      if (field.repetition_type === "REPEATED") rep++;
      if (field.repetition_type !== "REQUIRED") def++;
    } else check(field.repetition_type !== "REPEATED");
    if (field.num_children) {
      const n = number(field.num_children, 256);
      for (let i = 0; i < n; i++) visit(path, rep, def);
    } else {
      const key = path.join(".");
      check(!paths.has(key));
      paths.set(key, { rep, def, type: field.type });
    }
  }
  check(schema.length <= 256);
  visit([], 0, 0);
  check(index === schema.length);
  return paths;
}

function projection(metadata, columns, rowStart, rowEnd, file) {
  check(Array.isArray(columns) && columns.length && columns.length <= allowed.size &&
    columns.every(k => allowed.has(k)) && new Set(columns).size === columns.length);
  const paths = schemaLevels(metadata.schema);
  let first = 0, group;
  for (const g of metadata.row_groups) {
    if (first === rowStart) { group = g; break; }
    first += number(g.num_rows, 100000);
  }
  const rows = number(group?.num_rows, 100000);
  check(rows && rowEnd === first + rows && group.columns.length === paths.size);
  let total = 0, expanded = 0, compressed = 0, previous = 4;
  const selected = [], found = new Set();
  for (const chunk of group.columns) {
    const c = chunk.meta_data, root = c.path_in_schema[0];
    const key = c.path_in_schema.join("."), info = paths.get(key);
    check(info && paths.delete(key) && c.type === info.type);
    if (!columns.includes(root)) continue;
    found.add(root);
    const values = number(c.num_values, 100000), raw = number(c.total_uncompressed_size, MiB);
    const length = number(c.total_compressed_size, 2 * MiB);
    const data = number(c.data_page_offset), dictionary = c.dictionary_page_offset != null;
    const start = dictionary ? number(c.dictionary_page_offset) : data, end = start + length;
    check((info.type === "BYTE_ARRAY" || fixed.has(info.type)) &&
      c.codec === "ZSTD" && values >= rows && start >= previous && data >= start &&
      data < end && end <= file.byteLength && raw && (total += values) <= 800000 &&
      (expanded += raw) <= 6 * MiB && (compressed += length) <= 8 * MiB);
    previous = end;
    selected.push({ ...info, start, end, data, dictionary, values, raw });
  }
  check(found.size === columns.length);
  return selected;
}

// Only serve the private snapshots already checked, including when reads
// are coalesced. Gaps contain zeros. Never consult the source a second time.
function replay(selected, byteLength) {
  const pending = new Set(selected.flatMap(c => c.pages));
  let copied = 8 * MiB, compared = 32 * MiB;
  const file = { byteLength, slice(start, end) {
    number(start); number(end);
    check(end > start && (copied -= end - start) >= 0 &&
      selected.some(c => c.start === start) && selected.some(c => c.end === end));
    const out = new Uint8Array(end - start);
    for (const c of selected) if (c.start >= start && c.end <= end) out.set(c.bytes, c.start - start);
    return out.buffer;
  } };
  const compressors = { ZSTD(input, size) {
    for (const p of pending) {
      if (size !== p.size || input.length !== p.input.length) continue;
      check((compared -= input.length) >= 0);
      if (p.input.every((b, i) => b === input[i])) {
        pending.delete(p);
        return p.output;
      }
    }
    check(false);
  } };
  return { file, compressors, complete: () => !pending.size };
}

export function portPlaceDecoder({ hyparquet, fzstd }) {
  const { parquetMetadata, parquetReadObjects } = hyparquet;
  const { Decompress } = fzstd;
  check(typeof document === "undefined" &&
    [parquetMetadata, parquetReadObjects, Decompress].every(fn => typeof fn === "function"));
  const known = new WeakSet();
  return Object.freeze({
    parquetMetadata(buffer) {
      check(buffer instanceof ArrayBuffer && buffer.byteLength > 8 && buffer.byteLength <= 4 * MiB);
      const metadata = parquetMetadata(buffer);
      known.add(metadata);
      return metadata;
    },
    compressors: Object.freeze({ ZSTD(input, size) {
      return inflate(Decompress, input, size, frame(input, size, budget()));
    } }),
    async parquetReadObjects({ metadata, columns, rowStart, rowEnd, file }) {
      check(known.has(metadata));
      columns = columns.slice();
      const selected = projection(metadata, columns, rowStart, rowEnd, file);
      const left = budget();
      for (const c of selected) {
        const buf = file.slice(c.start, c.end);
        check(buf instanceof ArrayBuffer && buf.byteLength === c.end - c.start);
        c.bytes = new Uint8Array(buf.slice(0));
        c.pages = pages(c, left);
      }
      for (const c of selected) payloads(c, rowEnd - rowStart, left, Decompress);
      const checked = replay(selected, file.byteLength);
      const result = await parquetReadObjects({ metadata, columns, rowStart, rowEnd,
        file: checked.file, compressors: checked.compressors });
      check(checked.complete());
      return result;
    }
  });
}
