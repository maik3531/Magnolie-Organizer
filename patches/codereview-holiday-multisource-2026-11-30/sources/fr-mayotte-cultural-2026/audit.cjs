// Usage: node audit.cjs evidence.json FR-PublicHolidays.json
const fs=require("node:fs"),crypto=require("node:crypto");
function audit(e,rows){
 const out=[]; const check=(name,ok)=>out.push({name,ok:!!ok});
 const facts={"miradj":"2026-01-17","eid-al-fitr":"2026-03-21","eid-al-adha":"2026-05-28","mawlid":"2026-08-26"};
 check("exact-region",e.region==="FR-YT");check("exact-year",e.year===2026);check("four-unique-identities",e.events.length===4&&new Set(e.events.map(x=>x.id)).size===4);
 check("no-approval",["productApproved","complete","deleteAuthority","workTimeAuthority","cultureRuleApproved"].every(k=>e[k]===false));
 for(const x of e.events){check(x.id+":local-date",x.localDate===facts[x.id]);check(x.id+":one-day-later",(Date.parse(x.localDate)-Date.parse(x.comparisonDate))===86400000);check(x.id+":two-local-reports",x.sources.length===2&&new Set(x.sources.map(s=>s.split("/")[2])).size===2);check(x.id+":no-primary-pretence",x.sourceStatus==="secondary-local-report");check(x.id+":scope",x.workScope===(x.id==="eid-al-adha"?"1998-interprofessional-agreement-current-applicability-unverified":"agreement-or-usage"))}
 check("frozen-provider-length",rows.length===57);
 const relevant=rows.filter(x=>x.nationwide===true||x.subdivisions?.some(s=>s.code==="FR-YT"));
 const aliases=/mirad[jg]|mi['’]?raj|maoul|mawlid|mouled|(?:a[iï]d|eid|idi|ide)[\s-]*(?:al|el)?[\s-]*(?:fitr|k[eé]b[iî]r|kabir|adha|ad[hḥ]a)|f[eê]te du sacrifice|opferfest|zuckerfest|prophet.s birthday/i;
 check("no-named-four-festivals-in-frozen-provider",!relevant.some(x=>x.name?.some(n=>aliases.test(n.text))));
 for(const yr of [2026,2027,2028])check("preserve-statutory-april-"+yr,relevant.filter(x=>x.startDate===`${yr}-04-27`&&x.endDate===x.startDate&&x.type==="Public"&&x.nationwide===false&&x.subdivisions?.some(s=>s.code==="FR-YT")).length===1);
 return out;
}
const e=JSON.parse(fs.readFileSync(process.argv[2],"utf8")), bytes=fs.readFileSync(process.argv[3]);
const sha=crypto.createHash("sha1").update("blob "+bytes.length+"\0").update(bytes).digest("hex");
if(sha!==e.rawBlob)throw Error("unexpected input blob "+sha);
const r=audit(e,JSON.parse(bytes)); console.log(JSON.stringify(r,null,2));if(r.some(x=>!x.ok))process.exitCode=1;
