"use strict";
const fs=require("node:fs");
function audit(source){
 const fn=name=>{const i=source.indexOf("  function "+name+"(");return i<0?"":source.slice(i,source.indexOf("\n  }",i)+4)};
 const p=source.indexOf("    const farbe = (wert, fallback) =>"),q=source.indexOf("    const schichtIds = new Set();",p);
 const norm=source.slice(p,q);
 const names=["isoVon","ausISO","gueltigesISO","tageDiff","muellGrundterminTrifft","muellAusnahmenNormalisieren","muellAusnahmeSetzen","muellAusnahmeEntfernen","muellAusnahmenBedienung","muelltermineAm","wendeMuellDatenAn"];
 const make=new Function(`
 const pad2=n=>String(n).padStart(2,"0"),S=v=>v==null?"":String(v),N=v=>Number(v)||0;
 const uid=()=>"new-id",isoHeute=()=>"2026-12-25",DATEN={muelltermine:[],termine:[],einstellungen:{kalender:{muellkalenderAn:true}}};
 const normalisiereTermine=v=>JSON.parse(JSON.stringify(v));
 const muellImportVorkommen=(g,iso)=>g.importierteTermine.filter(t=>t.datum===iso);
 const _=s=>s,datumAnzeige=s=>s,datumswert=e=>e.value,setzeDatumswert=(e,v)=>{e.value=v};
 const el=(tag,cls,content)=>{const e={tag,cls,children:[],listeners:{},attrs:{},value:"",checked:false,disabled:false,focus(){this.focused=true},append(...v){this.children.push(...v)},setAttribute(k,v){this.attrs[k]=v},addEventListener(k,f){this.listeners[k]=f}};Object.defineProperty(e,"textContent",{get(){return this._text||""},set(v){this._text=v;this.children=[]}});e.textContent=content||"";return e};
 const eingabe=(tag,value)=>Object.assign(el("input"),{type:tag,value});
 const knopf=(label,cls,fn)=>Object.assign(el("button",cls,label),{click:fn});
 const formZeile=(label,e)=>Object.assign(el("label",null,label),{field:e});
 ${names.map(fn).join("\n")}
 function normalize(roh){const d={muelltermine:[]};${norm}return d.muelltermine;}
 return {DATEN,normalize,project:muelltermineAm,update:wendeMuellDatenAn,set:typeof muellAusnahmeSetzen==="function"?muellAusnahmeSetzen:null,remove:typeof muellAusnahmeEntfernen==="function"?muellAusnahmeEntfernen:null,ui:typeof muellAusnahmenBedienung==="function"?muellAusnahmenBedienung:null};`);
 const standard={id:"bin",von:"2026-12-25",name:"Residual",intervallTage:7,farbe:"#4c4b47",art:"residual"};
 const exc=(ersatz="")=>[{datum:"2027-01-01",ersatz}];
 const t=(data=standard)=>{let T=make();T.DATEN.muelltermine=T.normalize({muelltermine:JSON.parse(JSON.stringify(Array.isArray(data)?data:[data]))});T.g=T.DATEN.muelltermine[0];T.has=d=>T.project(d).length;return T};
 const eq=(a,b)=>{if(JSON.stringify(a)!==JSON.stringify(b))throw Error(JSON.stringify({actual:a,expected:b}));};
 const results=[],test=(name,f)=>{try{f();results.push({name,ok:true})}catch(e){results.push({name,ok:false,detail:String(e.message||e)})}};
 const dates=["2026-12-25","2027-01-01","2027-01-02","2027-01-08"];
 test("legacy_no_automatic_holiday_shift",()=>{let T=t();eq(dates.map(T.has),[1,1,0,1]);eq(T.g,standard)});
 test("skip_only",()=>eq(dates.map(t({...standard,muellAusnahmen:exc()}).has),[1,0,0,1]));
 test("replacement_only",()=>eq(dates.map(t({...standard,muellAusnahmen:exc("2027-01-02")}).has),[1,0,1,1]));
 test("replacement_before_start",()=>eq(["2026-12-24","2026-12-25","2027-01-01"].map(t({...standard,muellAusnahmen:[{datum:standard.von,ersatz:"2026-12-24"}]}).has),[1,0,1]));
 test("one_time_collection",()=>eq(["2026-12-25","2026-12-26","2027-01-01"].map(t({...standard,intervallTage:0,muellAusnahmen:[{datum:standard.von,ersatz:"2026-12-26"}]}).has),[0,1,0]));
 test("other_bin_unchanged",()=>eq(t([{...standard,muellAusnahmen:exc()},{...standard,id:"other"}]).project("2027-01-01").map(x=>x.id),["other"]));
 test("disabled_invalid",()=>{let T=t({...standard,muellAusnahmen:exc("2027-01-02")});eq(T.has("2027-02-30"),0);T.DATEN.einstellungen.kalender.muellkalenderAn=false;eq(T.has("2027-01-02"),0)});
 const imported={...standard,importQuelle:"waste:ics:"+"a".repeat(64),importierteTermine:[{datum:"2027-01-01"}]};
 test("import_branch_unchanged",()=>{let T=t({...imported,muellAusnahmen:exc("2027-01-02")});eq(["2027-01-01","2027-01-02"].map(T.has),[1,0]);eq(T.g.muellAusnahmen,undefined)});
 test("lookup_readonly",()=>{let T=t({...standard,muellAusnahmen:exc("2027-01-02")});let b=JSON.stringify(T.DATEN);dates.map(T.has);eq(JSON.stringify(T.DATEN),b)});
 test("json_roundtrip",()=>{let T=t({...standard,muellAusnahmen:exc("2027-01-02")}),U=t(T.g);eq(U.g.muellAusnahmen,exc("2027-01-02"));eq(dates.map(U.has),[1,0,1,1])});
 test("malformed_not_skip",()=>{let T=t({...standard,muellAusnahmen:[{datum:"2027-01-01",ersatz:"bad"},{datum:"2027-01-08"},{datum:"2027-01-15",ersatz:"2027-01-15"}]});eq(["2027-01-01","2027-01-08","2027-01-15"].map(T.has),[1,1,1]);eq(T.g.muellAusnahmen,undefined)});
 test("duplicate_first_valid",()=>{let T=t({...standard,muellAusnahmen:[...exc("2027-01-02"),...exc("2027-01-03")]});eq(T.g.muellAusnahmen,exc("2027-01-02"));eq(["2027-01-01","2027-01-02","2027-01-03"].map(T.has),[0,1,0])});
 test("set_restore_no_other_mutation",()=>{let T=t();eq(T.set(T.g,"2027-01-01","2027-01-02"),true);eq(T.g.muellAusnahmen,exc("2027-01-02"));eq(T.remove(T.g,"2027-01-01"),true);eq(T.g,standard);eq(T.DATEN.termine,[])});
 test("invalid_and_collision",()=>{let T=t();for(const [a,b] of [["2027-01-02",""],["2027-01-01","2027-01-01"],["2027-01-01","2027-01-08"],["2027-01-01","2027-02-30"],["2027-02-30",""]])eq(T.set(T.g,a,b),false);eq(T.g,standard)});
 test("duplicate_action",()=>{let T=t();eq(T.set(T.g,"2027-01-01","2027-01-02"),true);eq(T.set(T.g,"2027-01-01",""),false);eq(T.set(T.g,"2027-01-08","2027-01-02"),false);eq(T.g.muellAusnahmen,exc("2027-01-02"))});
 test("import_actions_refused",()=>{let T=t(imported),b=JSON.stringify(T.g);eq(T.set(T.g,"2027-01-01",""),false);eq(T.remove(T.g,"2027-01-01"),false);eq(JSON.stringify(T.g),b)});
 test("changed_series_dormant",()=>{let T=t({...standard,muellAusnahmen:exc("2027-01-02")});T.update(T.g,{von:"2026-12-27",intervallTage:7});eq(T.g.muellAusnahmen,exc("2027-01-02"));eq(T.has("2027-01-02"),0)});
 const open=T=>{let saves=0;const d=T.ui(T.g,()=>saves++),[from,check,to]=d.children.filter(x=>x.tag==="label").map(x=>x.field);return {d,from,check,to,save:d.children.find(x=>x.tag==="button"),saves:()=>saves}};
 test("ui_skip_restore",()=>{let T=t(),U=open(T);eq(U.saves(),0);eq(U.to.disabled,true);U.from.value="2027-01-01";U.save.click();eq(U.saves(),1);eq(T.has("2027-01-01"),0);U.d.children.at(-1).children[0].children.find(x=>x.tag==="button").click();eq(U.saves(),2);eq(T.has("2027-01-01"),1);eq(T.g,standard)});
 test("ui_replacement_explicit_date",()=>{let T=t(),U=open(T);U.from.value="2027-01-01";U.check.checked=true;U.check.listeners.change();eq(U.to.disabled,false);U.save.click();eq(U.saves(),0);eq(T.has("2027-01-01"),1);U.to.value="2027-01-02";U.save.click();eq(U.saves(),1);eq(dates.map(T.has),[1,0,1,1]);eq(U.to.disabled,true)});
 test("ui_stale_target",()=>{let T=t(),U=open(T);U.from.value="2027-01-01";T.DATEN.muelltermine=[];U.save.click();eq(U.saves(),0);eq(T.g,standard)});
 return results;
}
for(const path of process.argv.slice(2)){const r=audit(fs.readFileSync(path,"utf8"));console.log(JSON.stringify({path,passed:r.filter(x=>x.ok).length,total:r.length,results:r},null,2));if(r.some(x=>!x.ok))process.exitCode=1;}
