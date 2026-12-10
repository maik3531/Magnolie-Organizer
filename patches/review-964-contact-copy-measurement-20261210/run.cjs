"use strict";
// Review-only controlled comparison. No retry, product change, or native acceptance.
const fs = require("node:fs"), path = require("node:path");
const { createHash } = require("node:crypto"), { spawnSync } = require("node:child_process");
const root = path.resolve(__dirname, "../.."), windows = path.join(root, "magnolie-organizer-windows");
const output = path.resolve(process.env.MAGNOLIE_964_EVIDENCE || path.join(__dirname, "evidence"));
const runtimes = process.argv.slice(2).length ? process.argv.slice(2) : ["node", "bun"];
if (runtimes.some(value => !["node", "bun"].includes(value))) throw new Error("Use only explicit node/bun runtimes");
fs.mkdirSync(output, { recursive: true });
const hash = file => createHash("sha256").update(fs.readFileSync(path.join(root, file))).digest("hex");
const sourceFiles = ["magnolie-organizer/web/anwendung.js", "magnolie-organizer/web/mcp-protocol.js",
  "magnolie-organizer-windows/app/web/anwendung.js", "magnolie-organizer-windows/app/web/mcp-protocol.js",
  "magnolie-organizer-windows/tests/contact-copy-birthday.js", "magnolie-organizer-windows/tests/contact-copy-diagnostics.cjs",
  "magnolie-organizer-windows/tests/contact-copy-diagnostics-cases.js", "magnolie-organizer-windows/tests/desktop-state-regressions.js"];
const report = { issue: 964, startedAt: new Date().toISOString(), commit: process.env.GITHUB_SHA || null,
  platform: process.platform, arch: process.arch, nativeHostAcceptance: false, syntheticTimers: true,
  sourceSha256: Object.fromEntries(sourceFiles.map(file => [file, hash(file)])), runtimeVersions: {}, results: [] };
const save = () => fs.writeFileSync(path.join(output, "report.json"), JSON.stringify(report, null, 2) + "\n");
save();
const parse = outputText => outputText.split(/\r?\n/).flatMap(line => {
  const json = line.startsWith("CONTACT_COPY_DIAGNOSTIC ") ? line.slice("CONTACT_COPY_DIAGNOSTIC ".length) : line;
  try { return [JSON.parse(json)]; } catch { return []; }
});
for (const runtime of runtimes) {
  const version = spawnSync(runtime, ["--version"], { encoding: "utf8", timeout: 10000, windowsHide: true });
  report.runtimeVersions[runtime] = version.status === 0 ? version.stdout.trim() : null;
  for (const spec of [{ name: "helper", helper: true }, { name: "deadline", mode: "deadline" },
    { name: "legacy", mode: "legacy" }, { name: "delayed-deadline", mode: "deadline", delay: true },
    { name: "delayed-legacy", mode: "legacy", delay: true }]) {
    const name = `${runtime}-${spec.name}`, env = { ...process.env, MAGNOLIE_CONTACT_WAIT_MODE: spec.mode || "deadline" };
    delete env.MAGNOLIE_WEB; delete env.MAGNOLIE_LINUX_SOURCE;
    // Isolate deliberate preload configuration from an interactive host's options.
    delete env.NODE_OPTIONS; delete env.BUN_OPTIONS;
    const test = path.join(windows, "tests", spec.helper ? "contact-copy-diagnostics-cases.js" : "contact-copy-birthday.js");
    const args = [...(spec.delay ? [runtime === "bun" ? "--preload" : "--require", path.join(__dirname, "delay-digest.cjs")] : []), test];
    const started = performance.now();
    const result = spawnSync(runtime, args, { cwd: windows, env, encoding: "utf8", timeout: 120000,
      maxBuffer: 32 * 1024 * 1024, windowsHide: true });
    fs.writeFileSync(path.join(output, name + ".stdout.log"), result.stdout || "");
    fs.writeFileSync(path.join(output, name + ".stderr.log"), result.stderr || "");
    const records = parse((result.stdout || "") + "\n" + (result.stderr || ""));
    const measurements = records.filter(record => record.type === "result");
    const summary = records.find(record => record.contactOnlyBirthdayChecks === 321 && record.canonicalGUIs === 2);
    const helper = records.find(record => Number.isInteger(record.contactCopyDiagnosticsChecks) && record.contactCopyDiagnosticsChecks > 0);
    const delayInstalled = records.some(record => record.contactCopyReviewDigestDelay?.installed === true && record.contactCopyReviewDigestDelay.delayMs === 25);
    const completed = !result.error && !result.signal && result.status === 0 && Boolean(spec.helper ? helper : summary);
    const boundary = !result.error && !result.signal && result.status === 1 && spec.mode === "legacy" &&
      measurements.some(record => record.mode === "legacy" && record.outcome === "legacy-limit" && record.pumps === 100 &&
        (!spec.delay || record.digest?.pending > 0)) &&
      !measurements.some(record => ["rejected", "timeout", "pump-error"].includes(record.outcome));
    const contractPassed = (completed || boundary) && (!spec.delay || delayInstalled);
    const entry = { name, runtime, mode: spec.mode || null, deliberateDigestDelayMs: spec.delay ? 25 : 0,
      exitCode: result.status, signal: result.signal, spawnError: result.error?.code || null,
      elapsedMs: Math.round(performance.now() - started), contractPassed,
      observation: boundary ? "legacy-boundary-observed" : completed ? (spec.mode === "legacy" ? "boundary-not-reproduced" : "complete") : "unexpected-failure",
      assertions: summary?.contactOnlyBirthdayChecks || null, helperCases: helper?.contactCopyDiagnosticsChecks || null,
      measurements: measurements.length, delayedPreloadVerified: spec.delay ? delayInstalled : null,
      stdout: name + ".stdout.log", stderr: name + ".stderr.log" };
    report.results.push(entry); save(); console.log(JSON.stringify(entry));
  }
}
report.finishedAt = new Date().toISOString();
report.contractPassed = report.results.every(result => result.contractPassed);
report.legacyBoundaryObserved = report.results.some(result => result.observation === "legacy-boundary-observed");
save();
if (!report.contractPassed) process.exitCode = 1;
