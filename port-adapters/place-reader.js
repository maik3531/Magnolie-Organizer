// Worker-side GeoParquet adapter. Only a trusted host supplies the pinned
// catalog, transport, footer verification and bounded decoder. No URL input.
function portPlaceReader({ catalog, transport, transportRanges, verifyFooter, decoder, limits = {} }) {
  function requireValid(ok, code = "METADATA") {
    if (!ok) throw Object.assign(new Error(code), { code });
  }
  const positive = n => Number.isSafeInteger(n) && n > 0;
  const integer = n => {
    const value = typeof n === "bigint" ? Number(n) : n;
    requireValid(Number.isSafeInteger(value) && value >= 0);
    return value;
  };
  const box = b => Array.isArray(b) && b.length === 4 &&
    [b[0], b[1], b[2], b[3]].every(Number.isFinite) &&
    -180 <= b[0] && b[0] <= b[2] && b[2] <= 180 && -90 <= b[1] && b[1] <= b[3] && b[3] <= 90;
  const contains = (a, b) => a[0] <= b[0] && a[1] <= b[1] && a[2] >= b[2] && a[3] >= b[3];
  const MiB = 1024 * 1024;
  const caps = { files: 4, requests: 1024, bytes: 192 * MiB, blocks: 160, rows: 4000000, expanded: 512 * MiB };
  for (const [k, n] of Object.entries(limits)) {
    requireValid(Object.hasOwn(caps, k) && positive(n) && n <= caps[k], "LIMIT");
    caps[k] = n;
  }
  requireValid(typeof document === "undefined" && typeof transport === "function" && typeof verifyFooter === "function" &&
    (transportRanges === undefined || typeof transportRanges === "function") &&
    typeof decoder?.parquetMetadata === "function" && typeof decoder.parquetReadObjects === "function" &&
    typeof decoder.compressors?.ZSTD === "function", "READER");
  const { release, fileCount, rowCount, parts } = catalog;
  requireValid(typeof release === "string" && /^\d{4}-\d\d-\d\d\.\d{1,5}$/.test(release) &&
    positive(fileCount) && fileCount <= 256 && Array.isArray(parts) && parts.length === fileCount, "CATALOG");
  const files = [];
  let total = 0;
  for (const part of parts) {
    const { id, size, rows, groups, bbox } = part;
    requireValid(id === String(files.length).padStart(5, "0") && box(bbox) && positive(size) &&
      size > 12 && size <= 16 * 1024 * MiB && positive(rows) && rows <= 100000000 &&
      positive(groups) && groups <= 2048, "CATALOG");
    files.push({ id, size, rows, groups, bbox: bbox.slice() });
    total += rows;
  }
  requireValid(total === rowCount, "CATALOG");
  // Keep the entire spatial index. Filtering it to pinned files would hide
  // unsupported neighbours on the other side of a partition boundary.
  let pinned = null;
  if (Object.hasOwn(catalog, "pinnedIds")) {
    const ids = catalog.pinnedIds;
    requireValid(Array.isArray(ids) && ids.length > 0 && ids.length <= fileCount, "CATALOG");
    pinned = new Set(ids);
    requireValid(pinned.size === ids.length && files.filter(f => pinned.has(f.id)).length === ids.length, "CATALOG");
  }

  // Enclosing spherical cap rectangle, with a one metre safety margin.
  function touches([w, s, e, n], lat, lon, km) {
    const rad = Math.PI / 180, angle = (km * 1000 + 1) / 6371000;
    if (s > lat + angle / rad || n < lat - angle / rad) return false;
    if (Math.abs(lat) + angle / rad >= 90) return true;
    const dx = Math.asin(Math.min(1, Math.sin(angle) / Math.cos(lat * rad))) / rad;
    return [lon, lon - 360, lon + 360].some(x => w <= x + dx && e >= x - dx);
  }
  const core = ["id", "bbox", "taxonomy", "operating_status", "addresses", "phones", "names"];
  const required = ["id", "names.primary", "taxonomy.primary", "operating_status", "phones.list.element",
    ...["freeform", "locality", "postcode", "country"].map(k => "addresses.list.element." + k),
    "bbox.xmin", "bbox.ymin", "bbox.xmax", "bbox.ymax"];
  function schemaPaths(schema) {
    requireValid(Array.isArray(schema) && schema.length > 1 && schema.length <= 256);
    let cursor = 0;
    const paths = new Map();
    function walk(parent, depth) {
      const field = schema[cursor++];
      requireValid(depth <= 12 && typeof field?.name === "string" && /^[a-zA-Z_]\w{0,99}$/.test(field.name) &&
        !["__proto__", "constructor", "prototype"].includes(field.name));
      const path = depth ? [...parent, field.name] : [];
      if (field.num_children) {
        requireValid(positive(field.num_children) && field.num_children <= 256 && !field.type);
        for (let i = 0; i < field.num_children; i++) walk(path, depth + 1);
      } else {
        const key = path.join(".");
        requireValid(key && !paths.has(key) && typeof field.type === "string");
        paths.set(key, field.type);
      }
    }
    walk([], 0);
    requireValid(cursor === schema.length);
    for (const key of required) requireValid(key.startsWith("bbox.") ?
      ["DOUBLE", "FLOAT"].includes(paths.get(key)) : paths.get(key) === "BYTE_ARRAY");
    return [...paths];
  }
  function indexFile(file, metadata, dataEnd, jobs) {
    requireValid(integer(metadata.num_rows) === file.rows && Array.isArray(metadata.row_groups) &&
      metadata.row_groups.length === file.groups && Array.isArray(metadata.key_value_metadata) &&
      metadata.key_value_metadata.length <= 64);
    const geo = metadata.key_value_metadata.filter(v => v.key === "geo");
    requireValid(geo.length === 1 && typeof geo[0].value === "string" && geo[0].value.length <= 65536);
    const info = JSON.parse(geo[0].value), geometry = info.columns?.geometry;
    requireValid(info.primary_column === "geometry" && geometry?.encoding === "WKB" &&
      Array.isArray(geometry.geometry_types) && geometry.geometry_types.length === 1 &&
      geometry.geometry_types[0] === "Point" && geometry.crs === undefined &&
      box(geometry.bbox) && contains(file.bbox, geometry.bbox));
    for (const key of ["xmin", "ymin", "xmax", "ymax"]) {
      const path = geometry.covering?.bbox?.[key];
      requireValid(Array.isArray(path) && path.length === 2 && path[0] === "bbox" && path[1] === key);
    }
    const paths = schemaPaths(metadata.schema);
    const columns = core.slice();
    for (const root of ["websites", "emails"]) {
      const leaves = paths.filter(([key]) => key.split(".")[0] === root);
      if (!leaves.length) continue;
      requireValid(leaves.length === 1 && leaves[0][0] === root + ".list.element" && leaves[0][1] === "BYTE_ARRAY");
      columns.push(root);
    }
    let rowStart = 0, previousEnd = 4;
    for (const [i, group] of metadata.row_groups.entries()) {
      const rows = integer(group.num_rows), bounds = {}, spans = [];
      requireValid(rows > 0 && rows <= 100000 && Array.isArray(group.columns) && group.columns.length === paths.length);
      let expanded = 0, payload = 0;
      for (const [j, chunk] of group.columns.entries()) {
        const c = chunk.meta_data, [path, type] = paths[j];
        requireValid(!chunk.file_path && !chunk.crypto_metadata && !chunk.encrypted_column_metadata &&
          c?.type === type && Array.isArray(c.path_in_schema) && c.path_in_schema.length <= 12 &&
          c.path_in_schema.every(p => typeof p === "string" && /^\w{1,100}$/.test(p)) &&
          c.path_in_schema.join(".") === path);
        const data = integer(c.data_page_offset), start = integer(c.dictionary_page_offset ?? data);
        const end = start + integer(c.total_compressed_size);
        requireValid(previousEnd <= start && start <= data && data < end && end <= dataEnd);
        previousEnd = end;
        if (!columns.includes(c.path_in_schema[0])) continue;
        payload += end - start;
        const raw = integer(c.total_uncompressed_size);
        const values = integer(c.num_values);
        requireValid(c.codec === "ZSTD" && raw > 0 && values >= rows && values <= 2000000 &&
          (expanded += raw) <= 12 * MiB && end - start <= 2 * MiB, "DECODE_LIMIT");
        if (path.startsWith("bbox.")) {
          const stats = c.statistics;
          requireValid(values === rows && stats && integer(stats.null_count) === 0 &&
            stats.is_min_value_exact !== false && stats.is_max_value_exact !== false &&
            Number.isFinite(stats.min_value) && Number.isFinite(stats.max_value) && stats.min_value <= stats.max_value);
          bounds[path] = stats;
        }
        // Authorise only projected chunks, coalescing bounded gaps as in Hyparquet.
        const last = spans.at(-1);
        if (last && start - last.end <= 8192 && end - last.start <= 2 * MiB)
          last.end = end;
        else spans.push({ start, end });
      }
      const bbox = [bounds["bbox.xmin"].min_value, bounds["bbox.ymin"].min_value,
        bounds["bbox.xmax"].max_value, bounds["bbox.ymax"].max_value];
      requireValid(box(bbox) && contains(geometry.bbox, bbox) &&
        bounds["bbox.xmin"].max_value <= bbox[2] && bounds["bbox.ymin"].max_value <= bbox[3] &&
        bounds["bbox.xmax"].min_value >= bbox[0] && bounds["bbox.ymax"].min_value >= bbox[1]);
      const bytes = spans.reduce((sum, span) => sum + span.end - span.start, 0);
      requireValid(bytes > 0 && bytes <= 8 * MiB && spans.length <= 32, "DECODE_LIMIT");
      const id = file.id + ":" + i;
      jobs.set(id, { file, metadata, columns, spans, ranges: spans, copyBytes: bytes, payload,
        expanded, rowStart, block: { id, rows, bytes, bbox } });
      rowStart += rows;
    }
    requireValid(rowStart === file.rows);
  }

  // Merge for transport only. Keep the original spans and copy allowance
  // independent of both the extra bytes and the order in which gaps close.
  function planRanges(job, spare) {
    const { spans, block, payload } = job;
    const allowance = Math.min(spare, 8 * MiB - block.bytes, Math.floor(payload / 10));
    if (allowance <= 8192 || spans.length < 2) return 0;
    const gaps = [];
    for (let i = 1; i < spans.length; i++) {
      const start = spans[i].start, size = start - spans[i - 1].end;
      if (size <= 48 * 1024 && size <= allowance) gaps.push({ start, size });
    }
    if (!gaps.length) return 0;
    const ranges = spans.map(({ start, end }) => ({ start, end }));
    let extra = 0;
    for (const gap of gaps.sort((a, b) => a.size - b.size)) {
      if (extra + gap.size > allowance) break;
      // Only a merge across this very gap can remove its right start.
      const i = ranges.findIndex(r => r.start === gap.start);
      if (ranges[i].end - ranges[i - 1].start > 2 * MiB) continue;
      ranges[i - 1].end = ranges[i].end;
      ranges.splice(i, 1);
      extra += gap.size;
    }
    job.ranges = ranges;
    block.bytes += extra;
    return extra;
  }

  function response(packet, start, end, size) {
    const { status, headers, body } = packet || {};
    requireValid(status === 206 && Array.isArray(headers) && headers.length <= 64 &&
      body instanceof Uint8Array && body.byteLength === end - start, "RANGE");
    const values = new Map();
    let length = 0;
    for (const pair of headers) {
      requireValid(Array.isArray(pair) && pair.length === 2, "RANGE");
      const [name, value] = pair;
      requireValid(typeof name === "string" && typeof value === "string" &&
        (length += name.length + value.length + 4) <= 8192 && /^[a-z0-9-]+$/i.test(name) &&
        /^[\x20-\x7e]*$/.test(value), "RANGE");
      const key = name.toLowerCase();
      if (["content-length", "content-range", "content-encoding", "transfer-encoding"].includes(key)) {
        requireValid(!values.has(key), "RANGE");
        values.set(key, value);
      }
    }
    requireValid(values.size === 2 && values.get("content-length") === String(end - start) &&
      values.get("content-range") === `bytes ${start}-${end - 1}/${size}`, "RANGE");
    return new Uint8Array(body);
  }
  return async function openRegion({ lat, lon, radiusKm, signal, maxBlockBytes = caps.bytes }) {
    requireValid(Number.isFinite(lat) && Math.abs(lat) <= 90 && Number.isFinite(lon) && Math.abs(lon) <= 180 &&
      [1, 5, 10, 25, 50, 100].includes(radiusKm) && typeof signal?.addEventListener === "function" &&
      positive(maxBlockBytes), "QUERY");
    const abortError = () => Object.assign(new Error("Aborted"), { name: "AbortError" });
    function check() {
      if (signal.aborted) throw abortError();
    }
    async function wait(start) {
      check();
      let cancel;
      const aborted = new Promise((_, reject) => {
        cancel = () => reject(abortError());
        signal.addEventListener("abort", cancel, { once: true });
      });
      try {
        const value = await Promise.race([aborted, Promise.resolve().then(() => { check(); return start(); })]);
        check();
        return value;
      } finally {
        signal.removeEventListener("abort", cancel);
      }
    }
    check();
    const selected = files.filter(f => touches(f.bbox, lat, lon, radiusKm));
    if (pinned) requireValid(selected.length && selected.every(f => pinned.has(f.id)), "UNSUPPORTED_REGION");
    if (!selected.length) return null;
    requireValid(selected.length <= caps.files, "BUDGET");
    const jobs = new Map(), left = { ...caps };
    async function range(file, start, end) {
      check();
      requireValid(positive(start) && start >= 4 && positive(end) && end <= file.size && start < end &&
        end - start <= 4 * MiB && --left.requests >= 0 && (left.bytes -= end - start) >= 0, "BUDGET");
      const packet = await wait(() => transport({ release, id: file.id, start, end, signal }));
      return response(packet, start, end, file.size);
    }
    for (const file of selected) {
      const tail = await range(file, file.size - 8, file.size);
      const length = new DataView(tail.buffer).getUint32(0, true);
      requireValid(tail[4] === 80 && tail[5] === 65 && tail[6] === 82 && tail[7] === 49 &&
        length > 0 && length <= 4 * MiB - 8 && length <= file.size - 12);
      const start = file.size - length - 8;
      const footer = new Uint8Array(length + 8);
      footer.set(await range(file, start, file.size - 8));
      footer.set(tail, length);
      requireValid(await wait(() => verifyFooter({ release, id: file.id, footer: footer.slice(), signal })) === true, "FOOTER");
      check();
      indexFile(file, decoder.parquetMetadata(footer.buffer), start, jobs);
    }
    // Reserve all potentially needed logical bytes before spending anything
    // on gaps. The provider can select a smaller set; it still sees every job.
    const candidates = Array.from(jobs.values()).filter(job => touches(job.block.bbox, lat, lon, radiusKm));
    let spare = Math.min(left.bytes, maxBlockBytes) - candidates.reduce((n, job) => n + job.copyBytes, 0);
    for (const job of candidates) {
      check();
      if (spare <= 8192) break;
      spare -= planRanges(job, spare);
    }
    let busy = false, failed = false;
    async function readBlock(id, options) {
      check();
      const job = jobs.get(id);
      requireValid(!busy && !failed && job && !job.used && options?.signal === signal &&
        options.rows === job.block.rows && options.maxBytes === job.block.bytes, "BLOCK");
      busy = job.used = true;
      try {
        const { block, file, columns, spans, ranges, expanded, metadata, rowStart } = job;
        requireValid(--left.blocks >= 0 && (left.rows -= block.rows) >= 0 && (left.expanded -= expanded) >= 0 &&
          left.requests >= ranges.length && left.bytes >= block.bytes, "BUDGET");
        const buffers = [];
        const width = transportRanges ? 4 : 1;
        for (let i = 0; i < ranges.length; i += width) {
          const batch = ranges.slice(i, i + width);
          if (batch.length === 1) {
            const { start, end } = batch[0];
            buffers.push({ start, end, bytes: await range(file, start, end) });
            continue;
          }
          // Keep the index private: a transport must not change slice permissions.
          const pairs = batch.map(({ start, end }) => [start, end]);
          left.requests -= pairs.length;
          for (const [a, b] of pairs) left.bytes -= b - a;
          const packets = await wait(() => transportRanges({ release, id: file.id, ranges: pairs, signal }));
          requireValid(Array.isArray(packets) && packets.length === batch.length, "RANGE");
          for (const [j, { start, end }] of batch.entries()) {
            buffers.push({ start, end, bytes: response(packets[j], start, end, file.size) });
          }
        }
        let remaining = expanded, copied = job.copyBytes;
        const memory = { byteLength: file.size, slice(start, end) {
          check();
          requireValid(positive(start) && positive(end) && end > start &&
            spans.some(p => p.start <= start && p.end >= end) &&
            (copied -= end - start) >= 0, "DECODE_RANGE");
          const part = buffers.find(p => p.start <= start && p.end >= end);
          return part.bytes.buffer.slice(start - part.start, end - part.start);
        } };
        const compressors = { ZSTD(bytes, size) {
          check();
          // All-null columns can have an empty dictionary. Node's Zstd cap
          // must be positive; charge the cap but verify the actual declaration.
          const limit = size === 0 ? 1 : size;
          requireValid(positive(limit) && (remaining -= limit) >= 0, "DECODE_LIMIT");
          const out = decoder.compressors.ZSTD(bytes, limit);
          requireValid(out instanceof Uint8Array && out.length === size, "DECODE_LIMIT");
          return out;
        } };
        const rows = await wait(() => decoder.parquetReadObjects({ metadata, file: memory, compressors, columns: columns.slice(),
          rowStart, rowEnd: rowStart + block.rows }));
        check();
        requireValid(Array.isArray(rows) && rows.length === block.rows, "INCOMPLETE");
        for (const row of rows) {
          requireValid(row && typeof row === "object" && !Array.isArray(row) &&
            core.every(k => Object.hasOwn(row, k)) && row.bbox, "INCOMPLETE");
          for (const key of ["websites", "emails"])
            requireValid(columns.includes(key) || !Object.hasOwn(row, key), "INCOMPLETE");
          const { xmin, ymin, xmax, ymax } = row.bbox;
          const point = [xmin, ymin, xmax, ymax];
          requireValid(box(point) && contains(block.bbox, point), "INCOMPLETE");
        }
        return rows;
      } catch (error) {
        failed = true;
        throw error;
      } finally { busy = false; }
    }
    return { blocks: Array.from(jobs.values(), ({ block }) => ({ ...block, bbox: block.bbox.slice() })), readBlock };
  };
}
if (typeof module !== "undefined" && module.exports) module.exports = portPlaceReader;
