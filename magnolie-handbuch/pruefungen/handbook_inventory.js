"use strict";
const assert = require("node:assert");

// Reviewed reading order, including appended and dynamically inserted pages.
// Update explicitly with approved content changes; never derive it at test time.
const expected = Object.freeze(require("./handbook-page-ids.json"));
assert.ok(expected.length && expected.every(id => typeof id === "string" &&
  /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(id)), "invalid handbook inventory");
assert.strictEqual(new Set(expected).size, expected.length, "duplicate ID in handbook inventory");

function verifyPageIds(pages, label) {
  assert.ok(Array.isArray(pages), `${label}: missing handbook pages`);
  // Create a local array even for pages supplied by JSDOM.
  const ids = Array.from(pages, page => page?.id);
  assert.strictEqual(new Set(ids).size, ids.length, `${label}: duplicate handbook page ID`);
  for (const [index, id] of expected.entries()) {
    assert.strictEqual(ids[index], id,
      `${label}: expected page ${id} at position ${index + 1}, found ${ids[index]}`);
  }
  assert.strictEqual(ids.length, expected.length, `${label}: unexpected trailing handbook pages`);
  return ids;
}

module.exports = { verifyPageIds };
