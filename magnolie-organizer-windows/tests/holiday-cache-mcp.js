"use strict";
// Refs #855: real MCP protocol, native response routing and durable SaveACK gate.
const fs = require("node:fs"), path = require("node:path"), Module = require("node:module"), assert = require("node:assert/strict");
const file = path.join(__dirname, "desktop-state-regressions.js");
const harness = new Module(file, module); harness.filename = file; harness.paths = Module._nodeModulePaths(__dirname);
harness._compile(fs.readFileSync(file, "utf8").split("async function run(web)")[0] + "\nmodule.exports={boot,roots};", file);
const plain = value => JSON.parse(JSON.stringify(value));
const old = (id, country = "DE", region = "DE-SN", art = "public-holiday") => ({ id, country, region, regions: [region], art,
  von: "2026-11-01", bis: "2026-11-01", name: "MCP cache fixture", nationwide: false });
const modes = ["success", "failed HTTP", "failed save", "France scoped", "France foreign", "Belgium scoped", "Netherlands foreign", "Poland held", "Germany missing", "Austria missing", "Switzerland missing", "Liechtenstein missing", "Luxembourg missing", "Italy missing", "Spain empty", "Germany unselected", "Italy unselected", "Spain unselected"];
const results = [];
(async () => {
  for (const web of harness.exports.roots) {
    for (const mode of modes) {
      const [land, selectedRegion] = ({ France: ["FR", "FR-ZA"], Belgium: ["BE", "BE-FR"], Netherlands: ["NL", "NL-NO"], Poland: ["PL", ""],
        Austria: ["AT", "AT-9"], Switzerland: ["CH", "CH-ZH"], Liechtenstein: ["LI", ""], Luxembourg: ["LU", ""], Italy: ["IT", "IT-TR-BZ"], Spain: ["ES", "ES-MD"] })[mode.split(" ")[0]] || ["DE", "DE-SN"];
      const region = mode.endsWith("unselected") ? "" : selectedRegion;
      const school = land !== "DE" || mode.startsWith("Germany"), foreign = mode.endsWith("foreign");
      const empty = mode.endsWith("empty"), simple = !school || land === "PL" || mode.endsWith("missing") || empty || mode.endsWith("unselected");
      const b = await harness.exports.boot(web, { einstellungen: { ort: { land, region, ferien: school } },
        feiertage: [old("local", land, region), old("foreign", "US", "US-CA"), old("school", land, region, "school-holiday")] });
      const watchdog = setTimeout(() => { console.error(`Holiday MCP timeout: ${web}/${mode}`); process.exit(1); }, 20000);
      try {
        b.w.eval(fs.readFileSync(path.join(web, "mcp-protocol.js"), "utf8"));
        const session = "c".repeat(48); let sequence = 0;
        const request = (id, method, params) => ({ jsonrpc: "2.0", id, method, ...(params === undefined ? {} : { params }) });
        const call = async message => {
          const invocation = (++sequence).toString(16).padStart(48, "0");
          await b.w.App.mcpRequest({ session, invocation, message });
          const reply = b.messages.find(item => item.cmd === "mcp_antwort" && item.invocation === invocation);
          assert.ok(reply, "MCP invocation settles"); return reply.response;
        };
        await call(request(1, "initialize", { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "holiday-fixture", version: "1" } }));
        await call({ jsonrpc: "2.0", method: "notifications/initialized" });
        const read = (await call(request(2, "tools/call", { name: "organizer_holidays_read" }))).result.structuredContent;
        if (region && school) assert.ok(read.countries.find(item => item.code === land).regionen.some(item => item[0] === region));
        const before = plain(b.t.daten().feiertage), settings = plain(b.t.daten().einstellungen.ort);
        const post = b.w.webkit.messageHandlers.regression.postMessage;
        let nativeRequest, saves = 0;
        b.w.webkit.messageHandlers.regression.postMessage = text => {
          post(text); const message = JSON.parse(text);
          if (message.cmd === "feiertage") {
            nativeRequest = message;
            const rows = empty ? [] : simple
              ? [{ ...old("provider", land, region), name: "Verified public fixture", nationwide: !region, regions: region ? [region] : [] }]
              : foreign ? [old("provider", "AT", "AT-9", "school-holiday")]
              : [{ ...old("provider", land, region, "school-holiday"), name: `Verified ${region} fixture` }];
            b.w.App.feiertageErgebnis(mode === "failed HTTP" ? { requestId: message.requestId, fehler: "Fixture unavailable" } : {
              requestId: message.requestId, jahre: message.jahre, feiertage: rows,
              abrufbereiche: [{ country: land, region: land === "BE" || land === "NL" ? "" : region,
                art: "public-holiday", von: "2026-01-01", bis: "2026-12-31" }] });
          }
          if (message.cmd === "speichern") {
            saves++;
            queueMicrotask(() => b.w.App.gespeichert({ id: message.id, ok: mode !== "failed save", fehler: mode === "failed save" ? "Fixture save rejected" : "" }));
          }
        };
        const response = await call(request(3, "tools/call", { name: "organizer_holidays_retrieve", arguments: { expected_revision: read.revision, years: [2026] } }));
        assert.deepEqual(nativeRequest.jahre, [2026]);
        assert.equal(nativeRequest.region, region); assert.equal(nativeRequest.ferien, school);
        // MEN school calendars now use an explicit Polish province, including
        // when this fixture deliberately leaves the country selection unscoped.
        assert.equal(nativeRequest.regionErforderlich, ["DE", "AT", "CH", "IT", "ES", "PL"].includes(land),
          `${mode}: the native request must retain the country's region requirement`);
        assert.deepEqual(nativeRequest.regionen, [], "MCP retains one explicit school area or the unselected country view");
        if (mode === "success" || land === "PL" || mode.endsWith("missing") || empty || mode.endsWith("unselected")) {
          assert.equal(response.result.isError, false, JSON.stringify(response)); assert.equal(response.result.structuredContent.persisted, true);
          assert.equal(response.result.structuredContent.imported_count, empty ? 0 : 1); assert.ok(saves > 0);
          const data = plain(b.t.daten().feiertage);
          assert.ok(data.some(item => item.id === "foreign") && data.some(item => item.id === "school"));
          assert.equal(data.some(item => item.id === "local"), empty);
          if (!empty) assert.ok(data.some(item => item.name === "Verified public fixture"));
          if (school && !mode.endsWith("unselected")) assert.deepEqual(response.result.structuredContent.unconfirmed_school_holiday_years, [2026]);
          else assert.equal(response.result.structuredContent.unconfirmed_school_holiday_years, undefined);
          if (empty) assert.deepEqual(response.result.structuredContent.unconfirmed_public_holiday_years, [2026]);
          else assert.equal(response.result.structuredContent.unconfirmed_public_holiday_years, undefined);
        } else if (mode.endsWith("scoped")) {
          assert.equal(response.result.structuredContent.persisted, true, `${mode}: ${JSON.stringify(response)}`);
          assert.equal(response.result.structuredContent.imported_count, 1);
          assert.ok(saves > 0);
          assert.ok(JSON.parse(b.saves().at(-1).text).feiertage.some(item => item.name === `Verified ${region} fixture`));
          b.t.oeffneEinstellungen();
          b.w.document.querySelector("#einst-tab-ort").click();
          assert.match(b.w.document.querySelector("#ort-stand").textContent, /coverage could not be confirmed for 2026/);
        } else if (mode === "failed HTTP" || foreign) {
          assert.equal(response.result.isError, true, JSON.stringify(response));
          assert.equal(saves, 0);
          assert.deepEqual(plain(b.t.daten().feiertage), before, "Failed fetch retains original cache");
          assert.deepEqual(plain(b.t.daten().einstellungen.ort), settings, "Failed operation retains retrieval metadata");
        } else {
          // Existing MCP contract keeps a pending in-memory mutation after a
          // failed save; it must report save_failed, never persisted success.
          assert.equal(response.result.isError, true, JSON.stringify(response));
          assert.equal(response.result.structuredContent.code, "save_failed");
          assert.notEqual(response.result.structuredContent.persisted, true);
          assert.ok(saves > 0);
          const remaining = plain(b.t.daten().feiertage);
          assert.deepEqual(remaining.filter(item => item.name !== "Verified public fixture").map(item => item.id), ["foreign", "school"],
            "Even the pending mutation preserves unrelated cache areas");
          assert.ok(remaining.some(item => item.name === "Verified public fixture"));
          const save = b.saves().at(-1); assert.deepEqual(JSON.parse(save.text).feiertage, remaining);
        }
        results.push({ web: path.relative(path.resolve(__dirname, "../.."), web), mode, passed: true });
      } finally {
        clearTimeout(watchdog); b.close();
        await new Promise(resolve => setImmediate(resolve)); if (global.gc) global.gc();
      }
    }
  }
  console.log(`Holiday MCP: ${results.length}/${modes.length * harness.exports.roots.length} actual-protocol/SaveACK cases passed.`);
  if (process.env.MAGNOLIE_HOLIDAY_REPORT) fs.writeFileSync(process.env.MAGNOLIE_HOLIDAY_REPORT, JSON.stringify({ node: process.version, results }, null, 2) + "\n");
})().catch(error => { console.error(error); process.exitCode = 1; });
