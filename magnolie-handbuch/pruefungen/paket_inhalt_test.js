"use strict";
const assert = require("assert");
const childProcess = require("child_process");
const crypto = require("crypto");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { handbookData } = require("../werkzeuge/handbook_data.js");
const { verifyPageIds } = require("./handbook_inventory");
const { verifyPackageCatalogs } = require("../werkzeuge/paket_kataloge.js");

const root = path.resolve(__dirname, "..");
const archive = process.argv[2];
const sourceArchive = process.argv[3];
if (!archive || !sourceArchive) {
  throw new Error("usage: node pruefungen/paket_inhalt_test.js PACKAGE.deb SOURCE.tar.xz");
}
const temporary = fs.mkdtempSync(path.join(os.tmpdir(), "magnolie-handbook-package-"));
const digest = (file) => crypto.createHash("sha256").update(fs.readFileSync(file)).digest("hex");

try {
  childProcess.execFileSync("dpkg-deb", ["-x", archive, temporary]);
  const catalogs = verifyPackageCatalogs({ sourceRoot: root, prefix: path.join(temporary, "usr") });
  const source = path.join(root, "web", "inhalt.js");
  const installed = path.join(temporary, "usr", "share", "magnolie-handbuch", "web", "inhalt.js");
  assert.ok(fs.existsSync(installed), "built package does not contain web/inhalt.js");
  assert.strictEqual(digest(installed), digest(source), "built package contains stale handbook content");
  const reporter = path.join(temporary, "usr", "lib", "magnolie-handbuch", "magnolie_crash.py");
  assert.ok(fs.existsSync(reporter), "built package does not contain its private crash reporter");
  assert.ok(!fs.existsSync(path.join(temporary, "usr", "bin", "magnolie_crash.py")),
    "built handbook package must not own the organizer crash reporter path");
  const privateRuntime = path.join(temporary, "usr", "lib", "magnolie-handbuch");
  const printModules = ["magnolie_print_pdf.py", "magnolie_print_gtk.py", "magnolie_print_process.py",
    "magnolie_print_operation.py", "magnolie_print_portal.py", "pdf-runtime-lock.json"];
  for (const name of printModules) {
    assert.strictEqual(digest(path.join(privateRuntime, name)), digest(path.join(root, "bin", name)),
      `built package contains missing or stale PDF module ${name}`);
  }
  childProcess.execFileSync("python3", ["-B", "-c",
    "import sys;sys.path.insert(0,sys.argv[1]);from magnolie_print_pdf import verify_runtime;verify_runtime()", privateRuntime],
    { env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1" }, stdio: "pipe" });
  childProcess.execFileSync(path.join(temporary, "usr", "bin", "magnolie-handbuch"), ["--help"],
    { env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1" }, stdio: "pipe" });
  for (const relative of ["stil.css", "01.jpg", "02.jpg", "03.jpg",
    "02-woche.png", "03-aufgaben.png", "06-jahrestage.png", "10-pin-abfrage.png",
    "book-layout-desktop.png", "book-layout-tablet.png", "book-layout-guide.png",
    "11-stand.png", "14-karteikarte.png", "15-rechtsklick-anrufen.png",
    "19-karte-mit-sms.png", "21-sms-getippt.png", "kaffee-qr.mga", "maik-walter.mga",
    "maik-walter-FOTO-NUTZUNG.txt", "schriften/DejaVuSans.ttf",
    "schriften/DejaVuSans-Bold.ttf", "schriften/DejaVuSans-Oblique.ttf",
    "schriften/DejaVuSans-BoldOblique.ttf", "schriften/NotoSerif-Regular.ttf",
    "schriften/NotoSerif-Bold.ttf", "schriften/NotoSerif-Italic.ttf",
    "schriften/NotoSerif-BoldItalic.ttf", "schriften/DejaVu-LIZENZ.txt",
    "schriften/Noto-LIZENZ.txt"]) {
    const sourceFile = path.join(root, "web", relative);
    const installedFile = path.join(temporary, "usr", "share", "magnolie-handbuch", "web", relative);
    assert.ok(fs.existsSync(installedFile), `built package does not contain web/${relative}`);
    assert.strictEqual(digest(installedFile), digest(sourceFile),
      `built package contains stale web/${relative}`);
  }
  for (const forbidden of ["kaffee-qr.png", "maik-walter.jpg"]) {
    assert.ok(!fs.existsSync(path.join(temporary, "usr", "share", "magnolie-handbuch", "web", forbidden)),
      `built package contains plaintext personal asset ${forbidden}`);
  }
  const sourcePages = verifyPageIds(handbookData(path.dirname(source)).pages, "source");
  const installedPages = verifyPageIds(handbookData(path.dirname(installed)).pages, "built package");
  assert.strictEqual(sourcePages.length, 173, "source package does not contain exactly 173 pages");
  for (const id of ["desktop-book-layout", "tablet-book-layout", "command-line-and-man-page", "reminder-command-modes",
    "linux-diagnostic-reminder-logs", "windows-diagnostic-logs",
    "supported-environment-variables", "glossary-a-m", "glossary-n-z", "sending-selected-notes"]) {
    assert.ok(sourcePages.includes(id), `source package is missing required page: ${id}`);
  }
  assert.deepStrictEqual(installedPages, sourcePages, "built package slug list differs from source");

  const pdfSources = [...printModules.map(name => "bin/" + name), "werkzeuge/pdf_runtime.py"];
  const runtime = [...pdfSources,
    "bin/pdf-runtime/runtime-manifest.json", "bin/pdf-runtime/typing_extensions.py", ...["weasyprint", "pydyf", "tinyhtml5", "tinycss2",
      "cssselect2", "fontTools", "pypdf", "pyphen", "webencodings"].map(name => `bin/pdf-runtime/${name}/__init__.py`)];
  const checked = [...pdfSources,
    "web/inhalt.js", "web/mobile-downloads.js", "web/platform.js", "werkzeuge/handbook_data.js",
    "pruefungen/handbook-page-ids.json", "pruefungen/handbook_inventory.js",
    "pruefungen/handbook_inventory_test.js", "pruefungen/handbuch_test.js",
    "pruefungen/paket_inhalt_test.js", "pruefungen/test_package_catalogs.py",
    "pruefungen/test_source_packaging.py", ...catalogs.sourceFiles];
  childProcess.execFileSync("python3", ["-I", "-B", path.join(__dirname, "source_archive.py"),
    sourceArchive, JSON.stringify({ runtime, checked })], { stdio: "inherit" });
  console.log(`PACKAGE CONTENT PASSED (${sourcePages.length} pages; ${catalogs.languages.length} MO catalogs; ${catalogs.jsLanguages.length} JS catalogs; ${digest(source)})`);
} finally {
  fs.rmSync(temporary, { recursive: true, force: true });
}
