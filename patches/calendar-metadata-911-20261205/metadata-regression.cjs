'use strict';
function patchSource(s,changes){for(const [a,b] of changes){if(s.split(a).length!==2)throw Error("Nonunique patch anchor: "+a);s=s.replace(a,b);}return s;}
function probe(source){
 const assert=(ok,msg)=>{if(!ok)throw Error(msg);};
 const clone=v=>JSON.parse(JSON.stringify(v));
 const start=source.indexOf("(function () {"),end=source.lastIndexOf('  if (document.readyState === "loading")');assert(start>=0&&end>start,"IIFE markers");
 const time={zoneId:()=> "UTC",wallParts:(z,d)=>({year:d.getUTCFullYear(),month:d.getUTCMonth()+1,day:d.getUTCDate(),hour:d.getUTCHours(),minute:d.getUTCMinutes(),second:d.getUTCSeconds()})};
 const prod=Function("window","document","navigator","localStorage","MagnolieTime","return "+source.slice(start,end)+"  return {normalisiere,normalisiereTermine,saubereProviderMetadaten,vereinigeTerminMetadaten};\n})();")({addEventListener(){}},{addEventListener(){}},{},{},time);
 const findings=[];
 function run(name,fn){try{fn();findings.push({name,pass:true})}catch(e){findings.push({name,pass:false,error:String(e)})}}
 const own=(v,k)=>Object.hasOwn(v,k);
 const record=(extra={})=>({id:"local",uid:"public-uid",datum:"2026-12-05",zeit:"12:00",titel:"synthetic appointment",geaendert:1,...extra});
 const normalize=rows=>prod.normalisiereTermine(rows);
 const single=raw=>normalize([record({providerMetadaten:raw})])[0].providerMetadaten;
 const equal=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
 run("single normalization retains own special object key, filter and ordinary prototype",()=>{
   const raw=JSON.parse('{"google":{"eventId":"42","__proto__":{"providerField":"keep","accessToken":"drop"}}}');
   const before=JSON.stringify(raw),out=single(raw);
   assert(own(out.google,"__proto__")&&out.google["__proto__"].providerField==="keep","own key missing");
   assert(!own(out.google["__proto__"],"accessToken"),"secret retained");
   assert(Object.getPrototypeOf(out.google)===Object.prototype&&!own(Object.prototype,"providerField")&&JSON.stringify(raw)===before,"prototype or input changed");
 });
 run("single primitive special key retained",()=>{const v=single(JSON.parse('{"google":{"__proto__":"opaque"}}'));assert(own(v.google,"__proto__")&&v.google["__proto__"]==="opaque","primitive lost");});
 run("own key inside metadata array retained",()=>{const v=single(JSON.parse('{"google":{"items":[{"__proto__":{"label":"keep"}}]}}'));assert(own(v.google.items[0],"__proto__")&&v.google.items[0]["__proto__"].label==="keep","array item lost");});
 run("normalized metadata survives JSON roundtrip and renormalization",()=>{const v=single(JSON.parse('{"google":{"__proto__":{"id":7},"constructor":"name","toString":"label"}}'));assert(own(v.google,"__proto__")&&equal(single(clone(v)),v),"idempotence/data");});
 run("single allowed ordinary inherited-name keys retained",()=>{const v=single({constructor:{toString:"label",constructor:1}});assert(own(v,"constructor")&&own(v.constructor,"toString")&&v.constructor.toString==="label"&&v.constructor.constructor===1,"ordinary keys");});
 run("duplicate appointment normalization merges right-only own keys",()=>{const rows=[record({providerMetadaten:{google:{eventId:"42"}}}),record({providerMetadaten:JSON.parse('{"google":{"constructor":"ctor","toString":"label","__proto__":{"field":1}}}')})];const before=JSON.stringify(rows),v=normalize(rows);assert(v.length===1,"expected same identity fold");const x=v[0].providerMetadaten.google;assert(own(x,"constructor")&&own(x,"toString")&&own(x,"__proto__")&&x.constructor==="ctor"&&x.toString==="label"&&x["__proto__"].field===1,"own keys lost");assert(x.eventId==="42"&&JSON.stringify(rows)===before,"existing/input changed");});
 run("same identity merge retains special namespace",()=>{const rows=[record({providerMetadaten:{google:{id:"42"}}}),record({providerMetadaten:{constructor:{id:"source"},toString:{id:"name"}}})];const v=normalize(rows)[0].providerMetadaten;assert(own(v,"constructor")&&own(v,"toString")&&v.constructor.id==="source"&&v.toString.id==="name","namespace lost");});
 run("sync metadata own-key merge",()=>{const v=normalize([record({syncQuellen:{a:{id:"42"}}}),record({syncQuellen:JSON.parse('{"a":{"constructor":"right","__proto__":{"reference":"keep"}}}')})])[0].syncQuellen;assert(own(v.a,"constructor")&&own(v.a,"__proto__")&&v.a["__proto__"].reference==="keep"&&v.a.id==="42"&&Object.getPrototypeOf(v.a)===Object.prototype,"sync key loss/prototype");});
 run("existing own special object recursively merged, left conflict unchanged",()=>{const a={providerMetadaten:JSON.parse('{"google":{"__proto__":{"left":1,"id":"old"},"constructor":"left"}}')},b={providerMetadaten:JSON.parse('{"google":{"__proto__":{"right":2,"id":"new"},"constructor":"right"}}')};const before=JSON.stringify(b);prod.vereinigeTerminMetadaten(a,b);const x=a.providerMetadaten.google;assert(own(x,"__proto__")&&equal(x["__proto__"],{left:1,id:"old",right:2})&&x.constructor==="left"&&before===JSON.stringify(b),"conflict priority or right mutation");});
 run("ordinary merge and conflict priority unchanged",()=>{const v=normalize([record({providerMetadaten:{google:{id:"left",one:1,nested:{a:1}}}}),record({providerMetadaten:{google:{id:"right",two:2,nested:{b:2}}}})])[0].providerMetadaten.google;assert(v.id==="left"&&v.one===1&&v.two===2&&equal(v.nested,{a:1,b:2}),"ordinary merge changed");});
 run("secret, invalid namespace and invalid key remain rejected",()=>{const v=single({"bad_token":{id:1},"google":{eventId:"42",accessToken:"hidden","bad key":"no",password:"hidden"},"_invalid":{id:1}});assert(equal(v,{google:{eventId:"42"}}),"filter changed");});
 run("key and namespace bounds remain active",()=>{const google=Object.fromEntries(Array.from({length:51},(_,i)=>["f"+i,i])),raw={google,...Object.fromEntries(Array.from({length:21},(_,i)=>["n"+i,{id:i}]))};const v=single(raw);assert(Object.keys(v.google).length===50&&!own(v.google,"f50")&&Object.keys(v).length===20,"bounds changed");});
 run("depth and array limits remain active",()=>{const v=single({google:{deep:{a:{b:{c:{d:42}}}},items:Array.from({length:60},(_,i)=>i)}});assert(v.google.items.length===50&&!own(v.google.deep.a.b.c,"d"),"depth/array bound changed");});
 run("distinct appointments remain separate",()=>{const v=normalize([record({id:"first",uid:"first"}),record({id:"second",uid:"second",providerMetadaten:{google:{id:"second"}}})]);assert(v.length===2&&v[1].providerMetadaten.google.id==="second","different appointment folded");});
 run("whole book normalization and JSON roundtrip preserve own fields",()=>{const raw=JSON.parse('{"google":{"__proto__":{"id":"opaque"},"constructor":"value","toString":"label"}}');const b={termine:[record({providerMetadaten:raw})],aufgaben:[],kontakte:[],jahrestage:[],notizen:[]};const before=JSON.stringify(b);const a=prod.normalisiere(b),out=prod.normalisiere(clone(a));assert(a.termine.length===1&&out.termine.length===1&&own(out.termine[0].providerMetadaten.google,"__proto__")&&equal(out.termine[0].providerMetadaten,raw)&&JSON.stringify(b)===before,"book roundtrip lost own metadata");});
 return {checks:findings.length,passed:findings.filter(x=>x.pass).length,findings};
}
const edits=[
  [
    "        if (!(name in aus)) aus[name] = kopie(wert);",
    "        if (!Object.hasOwn(aus, name)) Object.defineProperty(aus, name, {\n          value: kopie(wert), enumerable: true, writable: true, configurable: true });"
  ],
  [
    "        if (teil !== undefined) aus[key] = teil;",
    "        if (teil !== undefined) Object.defineProperty(aus, key, {\n          value: teil, enumerable: true, writable: true, configurable: true });"
  ]
];
const fs=require('node:fs');
if(process.argv.length!==3)throw Error('usage: node metadata-regression.cjs path/to/anwendung.js');
const s=fs.readFileSync(process.argv[2],'utf8');const r={before:probe(s),after:probe(patchSource(s,edits))};console.log(JSON.stringify(r,null,2));if(r.after.passed!==r.after.checks)process.exitCode=1;
