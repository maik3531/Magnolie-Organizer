/* Refs #860. Run: node audit.cjs raw-DE-SchoolHolidays.json */
const fs=require('node:fs');
const source=require('./source-facts.json');
function audit(data, source){
 const names={autumn:"Herbstferien",christmas:"Weihnachtsferien",winter:"Winterferien",easter:"Osterferien",pentecost:"Pfingstferien",summer:"Sommerferien","school-free-day":"Unterrichtsfreier Tag"};
 const scoped=data.filter(x=>x.subdivisions?.some(s=>s.code===source.region));
 const observed=scoped.map(x=>({id:x.id,start:x.startDate,end:x.endDate,name:x.name?.find(n=>n.language==="DE")?.text,type:x.type,temporalScope:x.temporalScope,regionalScope:x.regionalScope,nationwide:x.nationwide,regions:x.subdivisions.map(s=>s.code)}));
 const matches=source.intervals.map(x=>({identity:x.identity,schoolYear:x.schoolYear,start:x.start,end:x.end,ids:observed.filter(y=>y.start===x.start&&y.end===x.end&&y.name===names[x.identity]&&y.type==="School"&&y.temporalScope==="FullDay"&&y.regionalScope==="Regional"&&y.nationwide===false&&y.regions.length===1&&y.regions[0]===source.region).map(y=>y.id)}));
 return {ok:matches.every(x=>x.ids.length===1)&&observed.length===source.intervals.length&&new Set(observed.map(x=>x.id)).size===observed.length,matched:matches.filter(x=>x.ids.length===1).length,expected:source.intervals.length,observed:observed.length,matches};
}
const data=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
const result=audit(data,source);console.log(JSON.stringify(result,null,2));if(!result.ok)process.exitCode=1;
