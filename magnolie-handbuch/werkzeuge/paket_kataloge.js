#!/usr/bin/env node
"use strict";

// Refs #923: validate the catalogs that are actually shipped, using fresh
// compiler output rather than possibly stale generated files in the source.
const assert = require("node:assert");
const childProcess = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

function verifyPackageCatalogs({ sourceRoot, prefix }) {
  const languages = fs.readFileSync(path.join(sourceRoot, "po/LINGUAS"), "utf8")
    .trim().split(/\s+/).filter(Boolean);
  assert.ok(languages.length && new Set(languages).size === languages.length &&
    languages.every(language => language !== "en" && /^[A-Za-z][A-Za-z0-9_@-]*$/.test(language)),
  "source po/LINGUAS must contain unique non-English language identifiers");
  const jsLanguages = ["en", ...languages];
  assert.strictEqual(jsLanguages.length, 20, "expected exactly 20 JS catalogs including English");
  const web = path.join(prefix, "share/magnolie-handbuch/web");
  const bootFiles = ["index.html", "i18n.js", "i18n-start.js"];
  const same = (installed, expected, description) => {
    assert.ok(fs.existsSync(installed), `built package does not contain ${description}`);
    assert.ok(fs.readFileSync(installed).equals(fs.readFileSync(expected)),
      `built package contains stale ${description}`);
  };

  for (const relative of bootFiles) {
    same(path.join(web, relative), path.join(sourceRoot, "web", relative), `web/${relative}`);
  }

  const i18n = path.join(web, "i18n");
  assert.ok(fs.lstatSync(i18n).isDirectory(), "web/i18n must be a real directory");
  const entries = new Set(fs.readdirSync(i18n));
  for (const language of jsLanguages) {
    const name = `${language}.js`;
    assert.ok(entries.delete(name), `built package does not contain ${language} JS catalog`);
    assert.ok(fs.lstatSync(path.join(i18n, name)).isFile(), `web/i18n/${name} must be a regular file`);
  }
  assert.ok(!entries.size, `unexpected web/i18n entries: ${[...entries].join(", ")}`);

  const temporary = fs.mkdtempSync(path.join(os.tmpdir(), "magnolie-handbook-catalogs-"));
  try {
    for (const language of languages) {
      const expected = path.join(temporary, `${language}.mo`);
      childProcess.execFileSync("msgfmt", ["--check", "--check-format", "-o", expected,
        path.join(sourceRoot, "po", `${language}.po`)]);
      same(path.join(prefix, "share/locale", language, "LC_MESSAGES/magnolie-handbuch.mo"),
        expected, `${language} MO catalog`);
    }
    for (const language of jsLanguages) {
      const po = language === "en" ? "po/english/protected.po" : `po/${language}.po`;
      const expected = path.join(temporary, `${language}.js`);
      childProcess.execFileSync("python3", ["-B", path.join(sourceRoot, "werkzeuge/po_zu_js.py"),
        language, path.join(sourceRoot, po), expected]);
      same(path.join(i18n, `${language}.js`), expected, `${language} JS catalog`);
    }
  } finally {
    fs.rmSync(temporary, { recursive: true, force: true });
  }

  // Generated JS/MO files are deliberately omitted from source archives. Bind
  // their rebuild inputs and this check to the same source instead.
  const sourceFiles = ["po/LINGUAS", "po/english/protected.po",
    ...languages.map(language => `po/${language}.po`), "werkzeuge/kataloge_bauen.py", "werkzeuge/po_zu_js.py",
    "werkzeuge/paket_kataloge.js", ...bootFiles.map(relative => `web/${relative}`)];
  return { languages, jsLanguages, sourceFiles };
}

module.exports = { verifyPackageCatalogs };

if (require.main === module) {
  if (process.argv.length !== 4) {
    console.error("usage: node werkzeuge/paket_kataloge.js SOURCE_ROOT PREFIX");
    process.exitCode = 2;
  } else {
    try {
      const result = verifyPackageCatalogs({ sourceRoot: process.argv[2], prefix: process.argv[3] });
      console.log(`PACKAGE CATALOGS PASSED (${result.languages.length} MO catalogs; ${result.jsLanguages.length} JS catalogs)`);
    } catch (error) {
      console.error(error.message);
      process.exitCode = 1;
    }
  }
}
