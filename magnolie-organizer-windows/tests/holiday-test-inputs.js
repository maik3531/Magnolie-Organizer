"use strict";

const fs = require("node:fs"), path = require("node:path");
const { execFileSync } = require("node:child_process");

function holidayTestInputs(root = path.resolve(__dirname, "..")) {
  const parent = path.dirname(root);
  const embeddedLinux = path.join(root, "shared/magnolie-organizer");
  const standalone = fs.existsSync(path.join(embeddedLinux, "web/index.html"));
  const linux = standalone ? embeddedLinux : path.join(parent, "magnolie-organizer");
  const ref = process.env.MAGNOLIE_HOLIDAY_SOURCE_REF || "";
  const webRoots = ["magnolie-organizer/web", "magnolie-organizer-windows/app/web"];
  const resolve = relative => {
    const linuxPrefix = "magnolie-organizer/", windowsPrefix = "magnolie-organizer-windows/";
    if (relative.startsWith(linuxPrefix)) return path.join(linux, relative.slice(linuxPrefix.length));
    if (relative.startsWith(windowsPrefix)) return path.join(root, relative.slice(windowsPrefix.length));
    return path.join(standalone ? root : parent, relative);
  };
  if (standalone && ref) throw new Error("A Git revision requires a repository checkout.");
  const git = (...args) => execFileSync("git", args, {
    cwd: parent, encoding: "utf8", maxBuffer: 16 * 1024 * 1024
  });
  const read = relative => ref ? git("show", `${ref}:${relative}`) : fs.readFileSync(resolve(relative), "utf8");
  const sourceCommit = () => !standalone && (ref || fs.existsSync(path.join(parent, ".git")))
    ? git("rev-parse", ref || "HEAD").trim() : null;
  const timezones = () => {
    if (standalone) return read("magnolie-organizer-windows/app/web/normative-timezones.js");
    const source = path.join(parent, "port-adapters/timezones");
    return require(path.join(source, "projection-assets.cjs"))(
      name => fs.readFileSync(path.join(source, name)))["normative-timezones.js"].toString("utf8");
  };
  return { resolve, read, ref, webRoots, timezones, sourceCommit };
}

module.exports = holidayTestInputs;
