// Isolated label regression for #380. Run from repository root with Node.
const fs=require("node:fs");
const translations=JSON.parse(fs.readFileSync("tools/waste_exception_date_locales.json","utf8"));
const paths=["magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js"];
function probe(source, translations) {
  function extract(name) {
    const start=source.indexOf("function "+name+"(");
    if(start<0) throw Error("missing "+name);
    const end=source.indexOf("\n  function ",start+1);
    if(end<0) throw Error("missing end "+name);
    return source.slice(start,end);
  }
  const run=new Function("translate","mode",`
    const _=translate; let feldKennung=0, dateCount=0;
    const el=(tag,cls,text="")=>({tag,className:cls,textContent:text,children:[],dataset:{},listeners:{},id:"",disabled:false,checked:false,
      append(...nodes){this.children.push(...nodes)},setAttribute(k,v){this[k]=v},addEventListener(k,v){this.listeners[k]=v},focus(){}});
    const eingabe=(type)=>{const n=el("input","feld"); n.type=type;if(type==="date"&&mode==="target")n.dataset.labelTarget="inner-date-"+(++dateCount);return n};
    const knopf=(text,cls,callback)=>{const n=el("button",cls,text);n.listeners.click=callback;return n};
    const muellAusnahmenNormalisieren=()=>[];
    const termin={};const DATEN={muelltermine:[termin]};
    ${extract("formZeile")}
    ${extract("muellAusnahmenBedienung")}
    const details=muellAusnahmenBedienung(termin,()=>{});
    const rows=details.children.filter(n=>n.className==="formzeile");
    if(rows.length!==3)throw Error("unexpected rows");
    const [original,check,replacement]=rows.map(r=>r.children[1]);
    const labels=rows.map(r=>r.children[0]);
    const bound=rows.every(r=>r.children[0].htmlFor===(r.children[1].dataset.labelTarget||r.children[1].id))&&new Set(labels.map(l=>l.htmlFor)).size===3&&original.type==="date"&&replacement.type==="date"&&check.type==="checkbox";
    const initial=replacement.disabled;check.checked=true;check.listeners.change();const enabled=!replacement.disabled;check.checked=false;check.listeners.change();const disabled=replacement.disabled;
    return {labels:labels.map(n=>n.textContent),bound,toggle:initial&&enabled&&disabled};`);
  const result=[];
  for(const [locale,values] of Object.entries(translations)){
    if(values.length!==2||!values.every(v=>v.trim())||values[0]===values[1])throw Error("invalid locale "+locale);
    const translate=k=>k===translations.en[0]?values[0]:k===translations.en[1]?values[1]:k;
    for(const mode of ["direct","target"]){const a=run(translate,mode);result.push({locale,mode,...a,pass:a.bound&&a.toggle&&a.labels[0]===values[0]&&a.labels[1]==="Create a replacement appointment"&&a.labels[2]===values[1]});}
  }
  return result;
}
const result=paths.map(path=>({path,cases:probe(fs.readFileSync(path,"utf8"),translations)}));
console.log(JSON.stringify(result,null,2));
if(result.some(r=>r.cases.some(c=>!c.pass)))process.exitCode=1;
