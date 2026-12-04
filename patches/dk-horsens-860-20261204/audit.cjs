function audit(catalog, facts) {
 const dk=catalog.countries.DK, original=JSON.stringify(catalog); let checks=0;
 function ok(x,msg){if(!x)throw Error(msg);checks++}
 const code=facts.region, rows=facts.rows;
 ok(!dk.regions.includes(code),"region absent");
 ok(!dk.entries.some(r=>r.regions.includes(code)),"no existing rows");
 ok(!dk.regions.includes("DK-RANDERS"),"Randers not selected");
 ok(dk.allowAllRegions===false,"exclusive regions");
 ok(rows.length===18,"18 candidate rows");
 const date=v=>/^\d{4}-\d{2}-\d{2}$/.test(v)&&new Date(v+"T00:00:00Z").toISOString().slice(0,10)===v;
 const weekday=v=>new Date(v+"T00:00:00Z").getUTCDay();
 const seen=new Set();
 for(const [kind,start,end] of rows){
   ok(date(start)&&date(end),"valid ISO");
   ok(start<=end,"inclusive order");
   ok(start>="2026-01-01"&&start<="2028-12-31","start inside window");
   ok(!seen.has(start+"|"+end),"duplicate");seen.add(start+"|"+end);
   if(kind==="summer"){ok(weekday(start)===6&&weekday(end)===0,"summer weekdays")}
   if(kind==="autumn"||kind==="winter"){ok(weekday(start)===6&&weekday(end)===0&&(Date.parse(end)-Date.parse(start))/86400000===8,"nine days")}
   if(kind==="christmas")ok(start.slice(0,4)!==end.slice(0,4),"year crossing");
 }
 const has=(k,a,b)=>rows.some(r=>r[0]===k&&r[1]===a&&r[2]===b);
 ok(has("christmas","2026-12-19","2027-01-04"),"municipal Christmas not gymnasium");
 ok(has("christmas","2028-12-21","2029-01-03"),"end retained");
 ok(has("constitution","2027-06-05","2027-06-05"),"single school day");
 ok(rows.filter(r=>r[1]<="2028-06-05"&&r[2]>="2028-06-05").length===1,"Pentecost overlap once");
 ok(rows.filter(r=>r[0]==="summer").length===3,"summer duplicate handling");
 ok(!dk.entries.some(r=>r.art==="public-holiday"&&r.providerType==="Public"&&r.von==="2027-06-05"),"no public promotion");
 ok(JSON.stringify(catalog)===original,"no input mutation");
 return checks;
}
if(typeof module!=="undefined")module.exports=audit;
if(typeof require!=="undefined"&&require.main===module){
 const fs=require("node:fs"),p=require("node:path"),cp=require("node:child_process");
 const facts=JSON.parse(fs.readFileSync(p.join(__dirname,"facts.json")));
 const root=process.argv[2]||".";
 const blob=cp.execFileSync("git",["-C",root,"hash-object","contracts/holiday-official-catalog.json"],{encoding:"utf8"}).trim();
 if(blob!==facts.catalogBlob)throw Error("unexpected catalog");
 const cat=JSON.parse(fs.readFileSync(p.join(root,"contracts/holiday-official-catalog.json")));
 console.log(JSON.stringify({checks:audit(cat,facts),rows:facts.rows.length,blob}));
}
