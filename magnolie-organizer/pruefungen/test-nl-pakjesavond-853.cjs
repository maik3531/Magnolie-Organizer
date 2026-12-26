"use strict";
const fs=require("node:fs"),path=require("node:path");
function probe(source){
 const results=[];
 const check=(name,fn)=>{try{results.push({name,pass:!!fn()});}catch(e){results.push({name,pass:false,error:String(e)});}};
 class N{
 constructor(tag=""){this.tag=tag;this.children=[];this.dataset={};this.attrs={};this.events={};this.style={};this.classList={names:new Set(),add(...names){names.forEach(name=>this.names.add(name));},contains(name){return this.names.has(name);}};this.value="";this.textContent="";this.parent=null;}
 get isConnected(){return this.tag==="body"||!!this.parent?.isConnected;}
 append(...items){for(const n of items){n.parent=this;this.children.push(n);}}
 prepend(n){n.parent=this;this.children.unshift(n);}
 remove(){if(this.parent){this.parent.children=this.parent.children.filter(n=>n!==this);this.parent=null;}}
 replaceChildren(...items){for(const n of this.children)n.parent=null;this.children=[];this.append(...items);}
 setAttribute(k,v){this.attrs[k]=v;}
 toggleAttribute(k,v){if(v)this.attrs[k]="";else delete this.attrs[k];}
 addEventListener(k,f){this.events[k]=f;}
 querySelectorAll(s){const match=n=>s==="[data-appearance-test]"?n.dataset.appearanceTest!==undefined:s===":scope > [data-appearance-watermark]"?n.dataset.appearanceWatermark!==undefined:s===":scope > .magnolie-feiertags-schatten"?n.classList.contains("magnolie-feiertags-schatten"):s==="#magnolie-test-hinweis"?n.id==="magnolie-test-hinweis":s==="#schreibtisch"?n.id==="schreibtisch":s==="#magnolie-saison"?n.id==="magnolie-saison":s===".wo-tag[data-appearance-date]"?n.dataset.appearanceDate!==undefined:false;const all=n=>n.children.flatMap(c=>[c,...all(c)]);return (s.startsWith(":scope")?this.children:all(this)).filter(match);}
 querySelector(s){return this.querySelectorAll(s)[0]??null;}
 }
 const body=new N("body"),doc={body,createElement:t=>new N(t),createElementNS:(ns,t)=>new N(t),createTextNode:t=>Object.assign(new N("#text"),{textContent:t}),querySelector:s=>body.querySelector(s),querySelectorAll:s=>body.querySelectorAll(s)};
 const window={};
 new Function("document","window",source)(doc,window);

 const a=window.MagnolieAppearance,kind="pakjesavond-shoe";
 for(const y of [2000,2001,2024,2026,2027,2099]) {
   check(y+" Netherlands Dec 5",()=>a.holiday(y+"-12-05","NL")===kind);
   check(y+" Dec 4",()=>a.holiday(y+"-12-04","NL")==="none");
   check(y+" Dec 6 legacy",()=>a.holiday(y+"-12-06","NL")==="boots");
 }
 for(const y of [1900,1999]) check(y+" conservative boundary",()=>a.holiday(y+"-12-05","NL")==="none");
 for(const c of ["DE","AT","CH","LI","LU","BE","FR","IT","PL","CZ","ES","XX","","nl","NL-NH"])
   check("other country "+c,()=>a.holiday("2026-12-05",c)==="none");
 for(const region of ["","NL-NORTH","NL-MIDDLE","NL-SOUTH","NL-NH"])
   check("region "+region,()=>a.holiday("2026-12-05","NL",region)===kind);
 for(const [date,c,want] of [["2026-04-27","NL","kings-crown"],["2026-01-06","ES","three-kings"],["2026-01-06","IT","befana-stocking"],["1994-02-14","DE","valentine-carnival-streamers"],["2026-04-30","DE","none"],["2026-12-24","NL","santa"],["2026-12-31","NL","rocket"],["2027-01-01","NL","glass"],["2026-02-30","NL","none"]])
   check(date+" "+c,()=>a.holiday(date,c)===want);
 const image=a.stamp(kind);
 check("SVG attributes",()=>image?.attrs.viewBox==="0 0 80 80"&&image.attrs["aria-hidden"]==="true"&&image.attrs.focusable==="false");
 check("four original paths in currentColor",()=>image?.children.length===4&&image.children.every(x=>x.tag==="path"&&x.attrs.stroke==="currentColor"&&x.attrs["stroke-width"]==="2"&&x.attrs.fill==="none"));
 check("motif parts",()=>["shoe","shoe-detail","gift","poem"].every(p=>image?.children.some(x=>x.attrs["data-motif-part"]===p)));
 a.update({today:"2026-12-05",country:"NL",developer:true,locked:false});a.mountDeveloper(body,x=>x);
 check("default preview disabled",()=>body.children.length===0);
 const cell=new N("div");body.append(cell);
 a.day(cell,"2026-12-05");check("calendar",()=>cell.children[0]?.dataset.appearanceWatermark===kind);
 a.day(cell,"2026-12-05");check("idempotent",()=>cell.children.length===1);
 a.update({today:"2026-12-05",country:"BE",developer:false,locked:false});check("country switch clears",()=>cell.children.length===0);
 a.update({today:"2026-12-05",country:"NL",developer:false,locked:false});check("country switch restores",()=>cell.children[0]?.dataset.appearanceWatermark===kind);
 a.day(cell,"2026-12-06");check("date switch",()=>cell.children.length===1&&cell.children[0].dataset.appearanceWatermark==="boots");
 a.day(cell,"2026-12-05");a.update({today:"2026-12-05",country:"NL",locked:true});check("lock clears",()=>cell.children.length===0);
 cell.remove();
 new Function("document","window",source.replace("const SHOW_DEVELOPER_PREVIEW = false;","const SHOW_DEVELOPER_PREVIEW = true;"))(doc,window);
 const b=window.MagnolieAppearance,calls=[];
 b.update({today:"2026-12-05",country:"NL",developer:true,locked:false});b.mountDeveloper(body,x=>"T:"+x,x=>calls.push(x));
 const walk=n=>[n,...n.children.flatMap(walk)],nodes=walk(body);
 const sel=nodes.find(n=>n.dataset.appearanceTest==="holiday"),sample=nodes.find(n=>n.dataset.appearanceSample==="watermark");
 check("localized preview option",()=>sel.children.some(n=>n.value===kind&&n.textContent==="T:Netherlands · 12-05"));
 check("automatic preview",()=>sample.children[0]?.dataset.appearanceWatermark===kind);
 sel.value="none";sel.events.change();sel.value=kind;sel.events.change();
 check("explicit preview",()=>sample.children[0]?.dataset.appearanceWatermark===kind);
 check("no native calls",()=>calls.length===0);
 return results;
}
function compare(before,after){
 const make=src=>{const doc={body:{toggleAttribute(){},querySelectorAll(){return[]}},querySelector(){return null},querySelectorAll(){return[]}},window={};new Function("document","window",src)(doc,window);return window.MagnolieAppearance};
 const a=make(before),b=make(after);let checked=0;const mismatches=[];
 for(const y of [1999,2000,2024,2026,2027,2099])for(const c of ["DE","AT","CH","LI","LU","BE","NL","FR","IT","PL","CZ","ES","XX",""]){
  for(let day=new Date(Date.UTC(y,0,1));day.getUTCFullYear()===y;day.setUTCDate(day.getUTCDate()+1)){
   const iso=day.toISOString().slice(0,10),old=a.holiday(iso,c),actual=b.holiday(iso,c);
   const expected=c==="NL"&&y>=2000&&iso.endsWith("-12-05")?"pakjesavond-shoe":old;
   checked++;if(actual!==expected)mismatches.push({iso,c,old,expected,actual});
  }
 }
 return {checked,mismatches};
}
const root=process.argv[2]||".";let failed=0;for(const name of ["magnolie-organizer/web/appearance.js","magnolie-organizer-windows/app/web/appearance.js"]){const src=fs.readFileSync(path.join(root,name),"utf8"),result=probe(src);console.log(name,JSON.stringify(result));failed+=result.filter(x=>!x.pass).length;if(process.argv[3]){const comparison=compare(fs.readFileSync(path.join(process.argv[3],name),"utf8"),src);console.log("comparison",JSON.stringify(comparison));failed+=comparison.mismatches.length;}}process.exitCode=failed?1:0;
