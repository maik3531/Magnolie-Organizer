"use strict";
// Synthetic partitions shared by the reader and worker tests.
const axes = ["xmin", "ymin", "xmax", "ymax"];
const paths = ["id", "phones.list.element", "names.primary", "taxonomy.primary", "operating_status",
  ...["freeform", "locality", "postcode", "country"].map(k => "addresses.list.element." + k),
  ...axes.map(k => "bbox." + k)];
function schema(name, children) {
  const grouped = new Map();
  for (const [head, ...tail] of children) {
    if (!grouped.has(head)) grouped.set(head, []);
    if (tail.length) grouped.get(head).push(tail);
  }
  if (!grouped.size) return [{ name, type: axes.includes(name) ? "DOUBLE" : "BYTE_ARRAY" }];
  return [{ name, num_children: grouped.size }, ...Array.from(grouped, ([k, v]) => schema(k, v)).flat()];
}
const catalog = {
  release: "2030-01-01.1", fileCount: 2, rowCount: 4,
  parts: [[-10, 0, 0, 10], [0, 0, 10, 10]].map((bbox, i) =>
    ({ id: String(i).padStart(5, "0"), bbox, size: 40000, rows: 2, groups: 2 }))
};
const tail = Uint8Array.of(4, 0, 0, 0, 80, 65, 82, 49);
function metadata(i, extra = []) {
  const leaves = [...paths, ...extra.map(k => k + ".list.element")];
  const geometry = { encoding: "WKB", geometry_types: ["Point"], bbox: catalog.parts[i].bbox,
    covering: { bbox: Object.fromEntries(axes.map(k => [k, ["bbox", k]])) } };
  return {
    num_rows: 2n, schema: schema("schema", leaves.map(p => p.split("."))),
    key_value_metadata: [{ key: "geo", value: JSON.stringify({ primary_column: "geometry", columns: { geometry } }) }],
    row_groups: [0, 1].map(group => ({
      num_rows: 1n, columns: leaves.map((path, j) => {
        const x = (i ? 1 : -1) * (group ? 5 : 0.001), value = path.startsWith("bbox.x") ? x : 1;
        const offset = 4 + group * 15000 + j * 8 + (j ? 9000 : 0);
        return { meta_data: { path_in_schema: path.split("."), type: path.startsWith("bbox.") ? "DOUBLE" : "BYTE_ARRAY",
          codec: "ZSTD", num_values: 1n, dictionary_page_offset: BigInt(offset), data_page_offset: BigInt(offset + 2),
          total_compressed_size: 8n, total_uncompressed_size: 16n,
          statistics: { min_value: value, max_value: value, null_count: 0n } } };
      })
    }))
  };
}
module.exports = { catalog, metadata, paths, tail };
