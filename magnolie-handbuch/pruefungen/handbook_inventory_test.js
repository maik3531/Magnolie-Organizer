"use strict";
const assert = require("node:assert");
const { verifyPageIds } = require("./handbook_inventory");
const pages = require("./handbook-page-ids.json").map(id => ({ id }));
const index = pages.findIndex(page => page.id === "scheduling-sms-and-whatsapp-messages");
assert.ok(index > 0);
assert.deepStrictEqual(verifyPageIds(pages, "complete").slice(index - 1, index + 2),
  ["kde-sms", "scheduling-sms-and-whatsapp-messages", "phone-calls"]);

// Even matching source and package omissions must fail independently.
const incomplete = pages.filter((_, position) => position !== index);
for (const label of ["source", "package"]) {
  assert.throws(() => verifyPageIds(incomplete, label), /expected page scheduling-sms/);
}
const replace = page => [...pages.slice(0, index), page, ...pages.slice(index + 1)];
assert.throws(() => verifyPageIds(replace(pages[index - 1]), "duplicate"), /duplicate handbook/);
assert.throws(() => verifyPageIds(replace({ id: "unknown" }), "replacement"), /expected page/);
assert.throws(() => verifyPageIds(replace({ titel: "Scheduling SMS and WhatsApp messages" }),
  "missing ID"), /expected page/);
assert.throws(() => verifyPageIds([...pages, { id: "extra" }], "extra"), /unexpected trailing/);
assert.throws(() => verifyPageIds(pages.slice(0, -1), "truncated"), /expected page about-maik-walter/);
assert.throws(() => verifyPageIds([...pages.slice(0, -2), ...pages.slice(-2).reverse()],
  "closing order"), /expected page support-with-a-coffee/);
