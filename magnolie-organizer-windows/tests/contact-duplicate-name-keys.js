"use strict";
// Refs #1213. Exercise the full canonical product module without its startup.
// Host-only: no real UI, bridge, provider, SaveACK or persistence.
const assert = require("node:assert/strict"), fs = require("node:fs"), path = require("node:path"), vm = require("node:vm");
const c = (id, nachname, vorname, extra = {}) => ({id, nachname, vorname, ...extra});
const cases = [
  ["split", [c("a","A|B","C",{email:"a@example.test"}),c("b","A","B|C",{email:"b@example.test"})], []],
  ["split reversed", [c("b","A","B|C"),c("a","A|B","C")], []],
  ["leading separator", [c("a","","A|B"),c("b","|A","B")], []],
  ["trailing separator", [c("a","A|",""),c("b","A","|")], []],
  ["literal separator in either field", [c("a","|",""),c("b","","|")], []],
  ["two independent clusters", [c("a","A|B","C",{email:"a@example.test"}),c("b","A","B|C",{email:"b@example.test"}),c("c","Different","One",{email:"a@example.test"}),c("d","Different","Two",{email:"b@example.test"})], [["a","c"],["b","d"]]],
  ["escaped quote and backslash", [c("a",'A"\\|B',"C"),c("b",'A"\\',"B|C")], []],
  ["normalized actual same name", [c("a","Müller"," Anna "),c("b","MULLER","anna")], [["a","b"]]],
  ["same literal separator pair", [c("a","A|B","C"),c("b","A|B","C")], [["a","b"]]],
  ["empty names", [c("a","",""),c("b"," ","")], []],
  ["same email, different names", [c("a","First","One",{email:"Same@example.test"}),c("b","Second","Two",{email:"same@example.test"})], [["a","b"]]],
  ["same phone, different names", [c("a","First","One",{telefon:"+491234567890"}),c("b","Second","Two",{telefon:"00491234567890"})], [["a","b"]]],
  ["legitimate transitive group", [c("a","First","One"),c("b","First","One",{email:"same@example.test"}),c("c","Second","Two",{email:"same@example.test"})], [["a","b","c"]]],
  ["different normal names and contacts", [c("a","First","One",{email:"a@example.test",telefon:"+491234567890"}),c("b","Second","Two",{email:"b@example.test",telefon:"+491234567891"})], []]
];
function product(source, filename) {
  const start = source.indexOf("(function () {"), end = source.lastIndexOf('  if (document.readyState === "loading"');
  assert.ok(start >= 0 && end > start, "product IIFE/start boundary changed");
  const code = source.slice(start,end) + "return {normalisiere, findeDubletten, setBook: b=> {DATEN=b;} }; })();";
  const time = {zoneId:()=>"UTC",has:z=>z==="UTC",
    candidates:(_z,p)=>[Date.UTC(p.year,p.month-1,p.day,p.hour,p.minute,p.second||0)],offsetAt:()=>0,
    wallParts:(_z,d)=>({year:d.getUTCFullYear(),month:d.getUTCMonth()+1,day:d.getUTCDate(),hour:d.getUTCHours(),minute:d.getUTCMinutes(),second:d.getUTCSeconds()})};
  return vm.runInNewContext(code,{window:{addEventListener(){}},document:{addEventListener(){}},navigator:{},localStorage:{},MagnolieTime:time},{filename,timeout:10000});
}
const explicitSource = process.argv[2];
const files = explicitSource ? [path.resolve(explicitSource)] :
  require("./web-test-roots").map(web => path.join(web, "anwendung.js"));
if (!explicitSource && !process.env.MAGNOLIE_WEB && files.length === 1) {
  // The standalone source archive has no sibling Linux checkout.
  files.push(path.resolve(__dirname, "../shared/magnolie-organizer/web/anwendung.js"));
}
let passed=0, total=0;
for (const file of files) {
  const p = product(fs.readFileSync(file,"utf8"),file);
  for (const [name,contacts,expected] of cases) {
    total++;
    try {
      const book = p.normalisiere({version:6,termine:[],aufgaben:[],kontakte:JSON.parse(JSON.stringify(contacts)),notizen:[],jahrestage:[],einstellungen:{regional:{language:"en",homeCountry:"DE",timeZone:"UTC"}}});
      p.setBook(book);
      assert.equal(book.kontakte.length,contacts.length,"normalization lost contacts");
      const before = JSON.stringify(book.kontakte);
      const groups = JSON.parse(JSON.stringify(p.findeDubletten().map(g=>g.map(k=>k.id).sort()).sort((a,b)=>a[0].localeCompare(b[0]))));
      assert.deepEqual(groups,expected,name+" exact contact groups");
      assert.equal(JSON.stringify(book.kontakte),before,"classification changed contacts");
      console.log("PASS "+name); passed++;
    } catch (e) { console.error("FAIL "+name+": "+e.message); }
  }
}
console.log("CONTACT NAME BOUNDARIES "+passed+"/"+total);
if (passed!==total) process.exitCode=1;
