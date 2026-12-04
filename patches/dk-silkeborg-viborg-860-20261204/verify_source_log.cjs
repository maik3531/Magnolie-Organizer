/* Refs #860. Verify original job log locally without republishing source text.
 * Usage: node verify_source_log.cjs path/to/original-source-job.log */
const {facts}=require("./source-audit.cjs");
const fs=require("node:fs");
const log=fs.readFileSync(process.argv[2],"utf8");
const caps=log.split("\n").filter(x=>/Z \{"source": "(silkeborg|viborg)", "capture": "ok"/.test(x)).map(x=>JSON.parse(x.slice(x.indexOf("{"))));
if(caps.length!==2||new Set(caps.map(x=>x.source)).size!==2)throw Error("capture count");
const months=["januar","februar","marts","april","maj","juni","juli","august","september","oktober","november","december"];
const kinds={summer:"Sommerferie",autumn:"Efterårsferie",christmas:"Juleferie",winter:"Vinterferie",easter:"Påskeferie",ascension:"Kr. Himmelfartsferie",pentecost:"Pinseferie"};
const series=[...facts.common.slice(0,8),...facts.common.slice(7),["summer","2028-06-24",null]];
if(series.length!==16)throw Error("series length");
let rawChecks=0;
for(const cap of caps){
 const list=cap.source==="silkeborg"?[...series.slice(0,8),...series.slice(0,8),...series.slice(8),...series.slice(8)]:series;
 if(cap.dateRows.length!==list.length)throw Error("unexpected raw row count "+cap.source);
 for(let i=0;i<list.length;i++){
   const [k,start,end]=list[i], [label,value]=cap.dateRows[i];
   if(!label.startsWith(kinds[k]))throw Error("label "+label);
   const dates=[...value.matchAll(new RegExp("(\\d{1,2})\\.\\s+("+months.join("|")+")(?:\\s+(20\\d{2}))?","gi"))];
   const same=(m,d)=>m&&Number(m[1])===Number(d.slice(8,10))&&months.indexOf(m[2].toLowerCase())+1===Number(d.slice(5,7))&&(!m[3]||m[3]===d.slice(0,4));
   if(!same(dates[0],start))throw Error("start "+cap.source+" "+i);
   if(end){if(!same(dates[1],end))throw Error("end "+cap.source+" "+i)}
   else if(cap.source==="silkeborg"){if(!same(dates[1],facts.held.silkeborg.end))throw Error("provisional Silkeborg end")}
   else if(dates.length!==1||!value.includes("slutdato ikke fastlagt endnu"))throw Error("Viborg unknown end");
   rawChecks++;
 }
}
console.log(JSON.stringify({rawChecks,captures:caps.map(({dateRows,...c})=>c)}));
