/* #872: isolated original-handler probe; not a full macOS DOM run. Usage: node 872-mac-motif-probe.cjs <anwendung.js> <ui_host.mjs> */
const fs=require("node:fs"), assert=require("node:assert/strict");
function take(s,n){const a=s.indexOf("  function "+n+"(");if(a<0)throw Error(n);return s.slice(a,s.indexOf("\n  }\n",a)+4)}
function run(src,test){
 const old='  w.document.getElementById("ort-motiv-bestaetigen").click();';
 const repl='  assert.equal(w.document.getElementById("ort-motiv-bestaetigen"), null); assertions++;\n  change("ort-land", "value", "DE");\n  change("ort-land", "value", "FR");';
 if(test.split(old).length!==2)throw Error("expected exact original test line");
 if(src.includes('ort-motiv-bestaetigen'))throw Error("unexpected old control");
 if(!src.includes('wendeOrtAuswahlDatenAn({ land: landWahl.value });'))throw Error("country handler changed");
 const a=src.indexOf("  const LAENDER = ["),b=src.indexOf("\n  ];",a);
 const helpers=["motivOrtNachweis","wendeOrtAuswahlDatenAn","kalenderLandName","kalenderRegionName","kalenderSprachtext","schulferienOhneRegion","hatSchulferiengruppen"];
 const build=new Function("window","const msgid=x=>x,_=x=>x;\n"+src.slice(a,b+5)+"\nlet DATEN;const ortStandAktualisieren=()=>{};\n"+helpers.map(n=>take(src,n)).join("\n")+"\nreturn {reset(o){DATEN={einstellungen:{ort:o}}},select:wendeOrtAuswahlDatenAn,get(){return DATEN.einstellungen.ort}};");
 const app=build({MagnolieI18n:{locale:()=>"en"}});
 const initial=()=>({land:"FR",region:"",alleRegionen:false,feiertage:true,ferien:false,abgerufen:123,jahre:[2027]});
 const results=[];
 function check(name,fn){fn();results.push(name)}
 const hstart=test.indexOf('  function change(id, property, value) {'),hend=test.indexOf('\n  }\n',hstart);
 if(hstart<0||hend<0)throw Error("test change helper missing");
 const helper=test.slice(hstart,hend+4);
 const country={value:"FR",dispatchEvent(ev){assert.equal(ev.type,"change");assert.equal(ev.bubbles,true);app.select({land:this.value})}};
 const w={document:{getElementById(id){return id==="ort-land"?country:null}},Event:class{constructor(type,opts){this.type=type;this.bubbles=opts.bubbles}}};
 const exec=body=>new Function("w","assert","let assertions=0;\n"+helper+"\n"+body)(w,assert);
 app.reset(initial());
 check("old test fails at missing control",()=>assert.throws(()=>exec(old),TypeError));
 check("old test leaves marker absent",()=>assert.equal(app.get().motivLand,undefined));
 app.reset(initial());
 check("new test interaction succeeds",()=>exec(repl));
 check("explicit FR marker",()=>assert.equal(app.get().motivLand,"FR"));
 check("no regional marker",()=>assert.equal(app.get().motivRegion,""));
 check("holiday visibility preserved",()=>assert.equal(app.get().feiertage,true));
 check("school visibility preserved",()=>assert.equal(app.get().ferien,false));
 check("cache timestamp preserved",()=>assert.equal(app.get().abgerufen,123));
 check("cache years preserved",()=>assert.deepEqual(app.get().jahre,[2027]));
 check("exact source roundtrip",()=>assert.equal(test.replace(old,repl).replace(repl,old),test));
 return results;
}
if(typeof require==="function"&&require.main===module) console.log(JSON.stringify(run(fs.readFileSync(process.argv[2],"utf8"),fs.readFileSync(process.argv[3],"utf8")),null,2));
