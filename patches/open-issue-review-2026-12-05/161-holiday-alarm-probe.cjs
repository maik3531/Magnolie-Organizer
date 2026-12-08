// #161 controlled original-Tablet-method observation, not an acceptance test.
// Usage: node 161-holiday-alarm-probe.cjs path/to/web/tablet.js
function probe(fileText){
  const first=fileText.indexOf("  function alarms() {"), last=fileText.indexOf("  function send(message) {",first);
  if(first<0||last<=first)throw Error("Product method not found");
  const source=fileText.slice(first,last);
  const run=new Function("window","tr","status","beta",source+"\nreturn alarms();");
  const school={id:"school",art:"school-holiday",name:"Winterferien",von:"2027-02-01",bis:"2027-02-07",country:"DE",region:"DE-SN"};
  const daily=Array.from({length:3},(_,i)=>({id:"f"+i,datum:`2027-02-0${i+1}`,titel:"Winterferien",icsQuelleId:"synthetic-school-source",standardErinnerung:false,individuelleErinnerungTage:0}));
  const personal={...daily[0],id:"personal",icsQuelleId:"personal-source"};
  const cases=[
    ["native school rows",[],[school],true,0],
    ["native public holiday rows",[],[{...school,art:"public-holiday"}],true,0],
    ["three daily imported school-source rows",daily,[],true,3],
    ["standard reminder disabled but no individual lead",daily.slice(0,1),[],true,1],
    ["ordinary appointment with identical title",[personal],[],true,1],
    ["native plus imported rows",daily,[school],true,3],
    ["global alarms disabled",daily,[school],false,0],
    ["individually configured ordinary reminder",[{...personal,individuelleErinnerungTage:1}],[],true,1]
  ];
  return cases.map(([name,termine,feiertage,an,expected])=>{
    const data=JSON.parse(JSON.stringify({termine,feiertage,aufgaben:[],einstellungen:{erinnerung:{an,vorlauf:0}}}));
    const snapshot=JSON.stringify(data);
    const window={OrganizerTest:{daten:()=>data,customTermineFuerErinnerung:()=>[],customAufgabenFuerErinnerung:()=>[],kalenderKopieErinnerungsschluessel:()=>null,terminZeitpunkt:item=>new Date(item.datum+"T"+(item.zeit||"08:00")+":00Z")},MagnolieTabletActions:{absoluteAlarms:()=>[]}};
    const out=run(window,s=>s,()=>{},()=>0);
    const unchanged=snapshot===JSON.stringify(data);
    if(out.length!==expected||!unchanged)throw Error(name+": unexpected count or input mutation: "+JSON.stringify(out));
    return {name,count:out.length,expected,unchanged,deliveryKeys:out.map(a=>a.deliveryKey)};
  });
}
if(require.main===module) console.log(JSON.stringify(probe(require("node:fs").readFileSync(process.argv[2],"utf8")),null,2));
module.exports=probe;
