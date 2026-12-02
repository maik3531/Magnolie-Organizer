// Controlled DOM-double source test; not native/PDF acceptance.
const fs=require("node:fs");
function verify(original, candidate) {
  const countries=["DE","AT","CH","LI","LU","BE","NL","FR","IT","PL","CZ","ES","", "US","pl","XX"];
  function load(source) {
    const nodes=[];
    function el(tag) { return { tag, attrs:{}, dataset:{}, children:[], classes:[], style:{},
      setAttribute(k,v){this.attrs[k]=String(v)}, toggleAttribute(){},
      append(...items){this.children.push(...items)}, classList:{add(v){this.owner.classes.push(v)}},
      querySelectorAll(){return this.children.filter(x=>x.dataset?.appearanceWatermark).map(x=>{x.remove=()=>{this.children=this.children.filter(y=>y!==x)};return x})}
    }; }
    const document={createElementNS(ns,tag){const e=el(tag);e.classList.owner=e;return e},
      querySelector(){return null},querySelectorAll(){return nodes},body:{toggleAttribute(){}}};
    const window={};new Function("window","document",source)(window,document);
    return {api:window.MagnolieAppearance,nodes,el};
  }
  const a=load(original),b=load(candidate);
  const checks=[]; const test=(name,ok)=>checks.push({name,ok:!!ok});
  const motif="polish-memorial-lights";
  let changed=0, compared=0, unexpected=0;
  for(let y=1949;y<=2050;y++){
    for(const date of ["10-31","11-01","11-02","11-11"]){
      for(const c of countries){const iso=y+"-"+date;const before=a.api.holiday(iso,c),after=b.api.holiday(iso,c);
        const target=c==="PL"&&y>=1951&&date==="11-01";
        compared++;if(before!==after)changed++;
        if(target?after!==motif||before===motif:before!==after)unexpected++;
      }
    }
  }
  for(let y=2024;y<=2028;y++)for(let t=Date.UTC(y,0,1);t<Date.UTC(y+1,0,1);t+=86400000){
    const iso=new Date(t).toISOString().slice(0,10);
    for(const c of countries){const before=a.api.holiday(iso,c),after=b.api.holiday(iso,c);compared++;
      const target=c==="PL"&&iso.endsWith("-11-01");
      if(before!==after)changed++;
      if(target?after!==motif||before===motif:before!==after)unexpected++;
      if(a.api.season(iso,c)!==b.api.season(iso,c))unexpected++;
    }
  }
  test("no unrelated date/country/season change",unexpected===0);
  test("expected change count",changed===105);
  for(const year of [1951,1989,2000,2026,2027,2050,9999])test("PL date "+year,b.api.holiday(year+"-11-01","PL")===motif);
  for(const iso of ["1583-11-01","1950-11-01","2027-11-02","2027-10-31","2027-11-31","bad",null])test("not assigned "+iso,b.api.holiday(iso,"PL")!==motif);
  for(const c of countries.filter(c=>c!=="PL"))test("other region "+c,b.api.holiday("2027-11-01",c)!==motif);
  for(const region of ["","PL-02","PL-14","PL-DS"])test("PL regional "+region,b.api.holiday("2027-11-01","PL",region)===motif);
  test("existing PL Independence Day",b.api.holiday("2027-11-11","PL")==="polish-banner");
  const svg=b.api.stamp(motif);
  test("SVG exists",svg?.tag==="svg");
  test("common size",svg?.attrs.viewBox==="0 0 80 80");
  test("decorative aria",svg?.attrs["aria-hidden"]==="true"&&svg?.attrs.focusable==="false");
  test("5 drawn parts",svg?.children.length===5);
  for(const part of ["grave-lantern","flame","lantern-glass","flower-stems","memorial-flowers"])test(part,svg?.children.some(x=>x.attrs["data-motif-part"]===part&&x.attrs.d&&x.attrs.fill==="none"));
  test("common stroke",svg?.children.every(x=>x.attrs.stroke==="currentColor"&&x.attrs["stroke-width"]==="2"&&x.attrs["stroke-linecap"]==="round"));
  const day=b.el("div");b.nodes.push(day);
  b.api.update({today:"2027-11-01",country:"PL",region:"PL-14",developer:false,locked:false});
  b.api.day(day,"2027-11-01");
  test("day attaches style",day.children.length===1&&day.children[0].classes.includes("magnolie-feiertags-schatten")&&day.children[0].dataset.appearanceWatermark===motif);
  b.api.update({today:"2027-11-01",country:"DE",developer:false,locked:false});
  test("country switch removes motif",!day.children.some(x=>x.dataset.appearanceWatermark===motif));
  b.api.update({today:"2027-11-01",country:"PL",developer:false,locked:false});
  test("country switch restores motif",day.children.some(x=>x.dataset.appearanceWatermark===motif));
  b.api.day(day,"2027-11-02");test("date switch removes motif",!day.children.some(x=>x.dataset.appearanceWatermark===motif));
  b.api.day(day,"2027-11-01");b.api.update({today:"2027-11-01",country:"PL",locked:true});
  test("lock removes motif",day.children.length===0);
  test("preview default disabled",candidate.includes("const SHOW_DEVELOPER_PREVIEW = false;"));
  test("preview option registered",candidate.includes('["polish-memorial-lights", "Poland", "11-01"]'));
  return {passed:checks.filter(x=>x.ok).length,total:checks.length,compared,changed,unexpected,checks};
}
const args=process.argv.slice(2); if(args.length!==2)throw Error("usage: node audit_pl_all_saints_853.cjs ORIGINAL_APPEARANCE_JS PATCHED_APPEARANCE_JS");
const result=verify(fs.readFileSync(args[0],"utf8"),fs.readFileSync(args[1],"utf8")); console.log(JSON.stringify(result,null,2)); if(result.passed!==result.total)process.exitCode=1;
