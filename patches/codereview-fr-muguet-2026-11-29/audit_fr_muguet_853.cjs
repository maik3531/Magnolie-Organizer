/* #853: exact source-module probe, no native DOM/GTK claim. */
const fs = require("node:fs");
function check(original,changed){
 function load(src){
  const days=[];
  function node(name){
   return {name,attrs:{},dataset:{},children:[],style:{},classes:[],isConnected:true,
    setAttribute(k,v){this.attrs[k]=v},append(...x){this.children.push(...x);for(const y of x)y.parent=this},
    prepend(x){this.children.unshift(x);x.parent=this},remove(){if(this.parent)this.parent.children=this.parent.children.filter(x=>x!==this)},
    querySelectorAll(q){if(q===":scope > [data-appearance-watermark]")return this.children.filter(x=>x.dataset.appearanceWatermark);return []},
    querySelector(){return null},toggleAttribute(){},classList:{add(v){}}};
  }
  const document={createElementNS:(_,n)=>node(n),createElement:n=>node(n),querySelector:()=>null,querySelectorAll:q=>q===".wo-tag[data-appearance-date]"?days:[],body:node("body")},window={};
  new Function("window","document",src)(window,document);
  return {api:window.MagnolieAppearance,days,node};
 }
 const old=load(original),now=load(changed),failures=[];let passed=0,comparisons=0,expectedChanges=0;
 function eq(label,a,b){if(a===b)passed++;else failures.push({label,a,b})}
 const motif="may-lily-of-the-valley";
 for(const year of [2000,2001,2002,2003,2008,2024,2026,2027,2099,2100]){
  const expect=year>=2002?motif:"none";
  eq(year+" FR May 1",now.api.holiday(`${year}-05-01`,"FR"),expect);
  eq(year+" Apr 30",now.api.holiday(`${year}-04-30`,"FR"),old.api.holiday(`${year}-04-30`,"FR"));
  eq(year+" May 2",now.api.holiday(`${year}-05-02`,"FR"),old.api.holiday(`${year}-05-02`,"FR"));
 }
 const countries=["DE","AT","CH","LI","LU","BE","NL","FR","IT","PL","CZ","ES","","US","IN","CN","XX"];
 for(const country of countries){
  eq("scope "+country,now.api.holiday("2027-05-01",country),country==="FR"?motif:old.api.holiday("2027-05-01",country));
 }
 for(const region of ["","FR-IDF","FR-A","FR-B","FR-C","FR-COR","UNKNOWN"]){
  eq("FR region "+region,now.api.holiday("2027-05-01","FR",region),motif);
 }
 for(const date of ["2027-02-29","2027-05-00","2027-5-1","10000-05-01","","2027-13-01"]){eq("invalid "+date,now.api.holiday(date,"FR"),"none")}
 const svg=now.api.stamp(motif);eq("SVG exists",!!svg,true);if(svg){
 eq("80x80",svg.attrs.viewBox,"0 0 80 80");eq("aria-hidden",svg.attrs["aria-hidden"],"true");eq("focusable",svg.attrs.focusable,"false");eq("four paths",svg.children.length,4);
 eq("SVG identity",svg.dataset.appearanceWatermark,motif);eq("parts",svg.children.map(x=>x.attrs["data-motif-part"]).join(","),"flower-stem,bell-flowers,leaves,ribbon");
 for(const p of svg.children){eq("path "+p.attrs["data-motif-part"],p.name,"path");eq("stroke",p.attrs.stroke,"currentColor");eq("fill",p.attrs.fill,"none");eq("width",p.attrs["stroke-width"],"2")}
 }
 const d=now.node("div");now.days.push(d);
 now.api.update({today:"2027-05-01",country:"FR",region:"FR-IDF",developer:false,locked:false});now.api.day(d,"2027-05-01");
 eq("actual day stamp",d.children[0]?.dataset.appearanceWatermark,motif);
 now.api.day(d,"2027-05-01");eq("no duplicate",d.children.length,1);
 now.api.update({today:"2027-05-01",country:"BE",developer:false,locked:false});eq("switch country removes",d.children.length,0);
 now.api.update({today:"2027-05-01",country:"FR",developer:false,locked:false});eq("switch back",d.children[0]?.dataset.appearanceWatermark,motif);
 now.api.update({today:"2027-05-01",country:"FR",developer:true,locked:true});eq("locked removes",d.children.length,0);
 const root=now.node("div");now.api.update({today:"2027-05-01",country:"FR",developer:true,locked:false});now.api.mountDeveloper(root,x=>x);eq("developer preview stays disabled",root.children.length,0);
 eq("preview choice",changed.includes('["may-lily-of-the-valley", "France", "05-01"]'),true);
 let unexpected=0,seasonDiff=0;
 for(let y=2000;y<=2030;y++)for(let dt=new Date(Date.UTC(y,0,1));dt.getUTCFullYear()===y;dt.setUTCDate(dt.getUTCDate()+1)){
 const date=dt.toISOString().slice(0,10);for(const c of countries){
 const a=old.api.holiday(date,c),b=now.api.holiday(date,c);
 const intended=c==="FR"&&y>=2002&&date.endsWith("-05-01");
 if(intended){expectedChanges++;if(a!=="none"||b!==motif)unexpected++}else if(a!==b)unexpected++;
 if(old.api.season(date,c)!==now.api.season(date,c))seasonDiff++;
 comparisons++;
 }}
 eq("date matrix intended count",expectedChanges,29);eq("date matrix unexpected",unexpected,0);eq("season matrix unchanged",seasonDiff,0);
 return {passed,failed:failures.length,failures,comparisons,expectedChanges,unexpected,seasonDiff};
}
const [oldPath,newPath]=process.argv.slice(2);
if(!oldPath||!newPath)throw Error("Usage: node audit_fr_muguet_853.cjs ORIGINAL PATCHED");
const result=check(fs.readFileSync(oldPath,"utf8"),fs.readFileSync(newPath,"utf8"));
console.log(JSON.stringify(result,null,2));
if(result.failed)process.exitCode=1;
