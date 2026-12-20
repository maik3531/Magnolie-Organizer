"use strict";
// Re-run on the checkout after applying the documentation patch and dependencies.
// node <this-file> <repository-root>
const fs = require("node:fs"), path = require("node:path"), vm = require("node:vm"), assert = require("node:assert/strict");
const root = path.resolve(process.argv[2] || ".");
const h = path.join(root,"magnolie-handbuch");
const read = file => fs.readFileSync(path.join(h,file),"utf8");
const { handbookData } = require(path.join(h,"werkzeuge/handbook_data.js"));
const data = handbookData(path.join(h,"web"));
const target = data.pages.find(page => page.id === "printing-and-duplicate-contacts");
assert(target && target.inhaltAnhang && !target.inhaltAnhangErsetzt && !target.inhaltAnhangNeutral);
const source = target.inhaltAnhang.en;
const langs = read("po/LINGUAS").trim().split(/\s+/);
const normalized = l => l.toLowerCase().replace("_","-");
const locales = ["en",...langs.map(normalized)];
assert.equal(locales.length,20);
assert.deepEqual(Object.keys(target.inhaltAnhang).sort(),locales.slice().sort());
const entries = text => {
  const out = new Map();
  for (const block of text.split(/\n\s*\n/)) {
    const lines = block.split("\n");
    if (lines.some(x=>x.startsWith("#~"))) continue;
    function field(name) {
      let i=lines.findIndex(x=>x.startsWith(name+" "));
      if(i<0) return null;
      let s=JSON.parse(lines[i].slice(name.length+1));
      while(i+1<lines.length && lines[i+1].startsWith('"')) s+=JSON.parse(lines[++i]);
      return s;
    }
    const key=field("msgid");
    if(key) { assert(!out.has(key)); out.set(key,field("msgstr")); }
  }
  return out;
};
const template=entries(read("po/magnolie-handbuch.pot"));
assert.equal(template.get(source),"");
assert(read("web/i18n-markers.js").split("\n").includes("gettext("+JSON.stringify(source)+");"));
const catalogs=new Map([["en",{}]]);
for(const l of langs){
  const messages=entries(read("po/"+l+".po")), loc=normalized(l);
  assert.equal(messages.get(source),target.inhaltAnhang[loc]);
  catalogs.set(loc,Object.fromEntries(messages));
}
const contract=fs.readFileSync(path.join(root,"contracts/mcp.md"),"utf8");
for(const name of ["begin","read","list_read","decide","cancel","apply"]){
  const tool="organizer_contact_duplicate_review_"+name;
  assert(contract.includes("| \x60"+tool+"\x60 |"));
  assert(source.includes("<code>"+name+"</code>"));
  for(const file of ["magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js"])
    assert(fs.readFileSync(path.join(root,file),"utf8").includes('name: "'+tool+'"'));
}
let count=0;
for(const os of ["linux","windows"]){
  const listeners={},doc={documentElement:{},querySelectorAll:()=>[],addEventListener(n,f){(listeners[n]??=[]).push(f)},dispatchEvent(e){for(const f of listeners[e.type]??[])f(e)}};
  const window={__MAGNOLIE_PLATFORM__:os};
  const ctx=vm.createContext({window,document:doc,CustomEvent:function(type){this.type=type}});
  vm.runInContext(read("web/i18n.js"),ctx);
  const api=window.MagnolieI18n,page=JSON.parse(JSON.stringify(target));
  window.HANDBUCH_SEITEN=[page];api.registerBook(window.HANDBUCH_SEITEN);
  vm.runInContext(read("web/platform.js"),ctx);
  for(const [loc,messages] of catalogs)api.registerCatalog(loc,{messages});
  for(const loc of [...locales,"en","de","zh_CN"]){
    api.setLocale(loc);
    const expected=target.inhaltAnhang[normalized(loc)];
    assert.equal(page.inhalt.split(expected).length,2,os+" "+loc);
    assert(page.inhalt.endsWith(expected),os+" "+loc);
    count++;
  }
}
console.log("MCP duplicate handbook source/locale cases:",count);
