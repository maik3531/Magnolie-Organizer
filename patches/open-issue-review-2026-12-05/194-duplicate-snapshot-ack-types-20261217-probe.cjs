'use strict';
const assert = require('node:assert/strict');
const old = "    mutationsSnapshot(nutzlast) {\n      const token = String((nutzlast || {}).token || \"\");\n      const eintrag = mutationsAktionen.get(token); mutationsAktionen.delete(token);\n      if (!(nutzlast || {}).ok) {\n        zettel(nutzlast.fehler || _(\"The required recovery snapshot could not be created.\"));\n        eintrag?.beiFehler(new Error(nutzlast.fehler || _(\"The required recovery snapshot could not be created.\")));\n        return;\n      }\n      if (eintrag) eintrag.aktion();\n    },";
const fixed = "    mutationsSnapshot(nutzlast) {\n      if (!nutzlast || typeof nutzlast.token !== \"string\") return;\n      const token = nutzlast.token;\n      const eintrag = mutationsAktionen.get(token);\n      if (!eintrag) return;\n      mutationsAktionen.delete(token);\n      if (nutzlast.ok !== true) {\n        const fehler = typeof nutzlast.fehler === \"string\" && nutzlast.fehler || _(\"The required recovery snapshot could not be created.\");\n        zettel(fehler);\n        eintrag.beiFehler(new Error(fehler));\n        return;\n      }\n      eintrag.aktion();\n    },";
const cases = [
 ['valid', [{token:'t',ok:true}], [1,0,0,0]],
 ['negative', [{token:'t',ok:false,fehler:'failed'}], [0,1,1,0]],
 ['missing ok', [{token:'t'}], [0,1,1,0]],
 ['string false', [{token:'t',ok:'false'}], [0,1,1,0]],
 ['string true', [{token:'t',ok:'true'}], [0,1,1,0]],
 ['number', [{token:'t',ok:1}], [0,1,1,0]],
 ['object', [{token:'t',ok:{}}], [0,1,1,0]],
 ['array', [{token:'t',ok:[]}], [0,1,1,0]],
 ['null payload', [null], [0,0,0,1]],
 ['undefined payload', [undefined], [0,0,0,1]],
 ['unknown token negative', [{token:'other',ok:false}], [0,0,0,1]],
 ['unknown token positive', [{token:'other',ok:true}], [0,0,0,1]],
 ['array token', [{token:['t'],ok:true}], [0,0,0,1]],
 ['duplicate positive', [{token:'t',ok:true},{token:'t',ok:true}], [1,0,0,0]],
 ['duplicate negative', [{token:'t',ok:false},{token:'t',ok:false}], [0,1,1,0]],
 ['negative then late positive', [{token:'t',ok:false},{token:'t',ok:true}], [0,1,1,0]],
 ['wrong then correct', [{token:'other',ok:false},{token:'t',ok:true}], [1,0,0,0]],
 ['invalid error type', [{token:'t',ok:false,fehler:{}}], [0,1,1,0]],
];
function run(source) {
 return cases.map(([name, payloads, expected])=>{
  let mutations=0,errors=0,toasts=0; const pending=new Map([['t',{aktion(){mutations++},beiFehler(e){errors++;assert.equal(typeof e.message,'string')}}]]);
  const handler=Function('mutationsAktionen','zettel','_','return ({'+source+'}).mutationsSnapshot')(pending, x=>{assert.equal(typeof x,'string');toasts++}, x=>x);
  try { for(const p of payloads)handler(p); const actual=[mutations,errors,toasts,pending.size];assert.deepEqual(actual,expected);return {name,pass:true}; } catch(e){return {name,pass:false,error:e.message};}
 });
}
const result={before:run(old),after:run(fixed)}; console.log(JSON.stringify(result,null,2)); assert(result.after.every(x=>x.pass));
