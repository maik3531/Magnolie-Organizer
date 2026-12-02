// Refs #860. Controlled product-function receipt roundtrip, not installed or native I/O.
function probe(source) {
  function extract(n){const k=source.indexOf("  function "+n+"(");if(k<0)throw Error("missing "+n);const e=source.indexOf("\n  }",k);return source.slice(k,e+4)}
  const k=source.indexOf("  const LAENDER = ["),e=source.indexOf("\n  ];",k);
  const registry=source.slice(source.indexOf("  const holidaySourceRouting ="),source.indexOf("  // END GENERATED HOLIDAY SOURCE ROUTING"));
  const names=["enumWert","ausISO","isoVon","gueltigesISO","feiertagRegionen","feiertagRegionsformGueltig","feiertagMetadaten","feiertagHerkunft","kalenderQuellenRegel","kalenderRegionaleQuellenGebiete","kalenderQuellenZustaendig","kalenderRegionaleLegacyZeile","kalenderQuelle","normalisiereFeiertagsQuellenNachweise","feiertagGepruefteQuelle","feiertagQuelltyp","feiertagGebietIstGewaehlt","istGanzerGesetzlicherFeiertag","istEchterFerientag","feiertagLand","feiertagPasstZurAuswahl","kalenderGebietGiltIn","hatSchulferiengruppen","schulferienOhneRegion","legacySchulbereich","normalisiereSchulbereichAuswahl","schulbereichAbrufKompatibel","normalisiereFeiertagsAbrufNachweis","normalisiereFeiertagsAbrufVerlauf","feiertagsAuswahlPasst","ortStandText","wendeFeiertageDatenAn"];
  const fixture=String.raw`
    const msgid=x=>x, _=x=>x, S=x=>String(x??""), pad2=x=>String(x).padStart(2,"0");
    const uebersetzt=(s,v)=>s.replace(/%\(([^)]+)\)s/g,(_,k)=>String(v[k]));
    const uebersetztMehrzahl=(a,b,n)=>uebersetzt(n===1?a:b,{count:n});
    let DATEN, feiertageLaufen=false, feiertageAnfrage=null, letzteSchulferienAbrufe=new WeakMap(), seq=0;
    const uid=()=>"fixture-"+(++seq), ortStandAktualisieren=()=>{};
  `;
  const tests=String.raw`
    const result=[];
    const ok=(name,condition)=>result.push([name,!!condition]);
    const profile=holidaySourceRouting.sources["pl-men-general"];
    const region=profile.regions[0], country=LAENDER.find(x=>x.code==="PL");
    const selection={land:"PL",region,alleRegionen:false,ferien:true,regionName:region,
      schulbereichAuswahl:{version:1,country:"PL",region,scope:profile.scope}};
    const warn="School holiday coverage could not be confirmed for ";
    const pub={id:"old-public",art:"public-holiday",country:"PL",nationwide:true,region:"",regions:[],name:"Fixture public holiday",von:"2027-01-01",bis:"2027-01-01"};
    const row={...pub,id:"old-school",art:"school-holiday",nationwide:false,region,regions:[region],name:"Fixture prior school row",sourceId:"pl-men-general",sourceRevision:profile.revision,sourceRecordId:"fixture-old",sourceScope:profile.scope};
    const proof={country:"PL",region,art:"school-holiday",year:2027,sourceId:"pl-men-general",sourceRevision:profile.revision,status:"verified",scope:profile.scope};
    const reset=(o=selection,entries=[row])=>{DATEN={einstellungen:{ort:JSON.parse(JSON.stringify(o))},feiertage:JSON.parse(JSON.stringify(entries))};letzteSchulferienAbrufe=new WeakMap();};
    const request=(wanted=true,year=2027,entries=[pub])=>wendeFeiertageDatenAn({jahre:[year],feiertage:entries,abrufbereiche:[],quellen:[]},{...DATEN.einstellungen.ort,ferien:false,ferienAuswahl:wanted,daten:DATEN,jahre:[year]});
    const reopen=()=>{const saved=JSON.parse(JSON.stringify(DATEN)),raw=saved.einstellungen.ort;
      const normalized=normalisiereFeiertagsAbrufNachweis(raw.abrufNachweis,true);
      raw.abrufNachweis=normalized;
      raw.abrufVerlauf=normalisiereFeiertagsAbrufVerlauf(raw.abrufVerlauf,normalized);
      raw.schulbereichAuswahl=normalisiereSchulbereichAuswahl(raw,raw);
      DATEN=saved;letzteSchulferienAbrufe=new WeakMap();};
    reset();
    ok("exact PL selection is supported",schulbereichAbrufKompatibel(DATEN.einstellungen.ort));
    ok("actual importer accepts public row",request()===1);
    ok("fallback reports skipped school year before reopen",ortStandText().includes(warn+"2027"));
    ok("fallback keeps previous school row and selected scope",DATEN.feiertage.some(x=>x.id==="old-school")&&DATEN.einstellungen.ort.schulbereichAuswahl.scope===profile.scope);
    ok("receipt does not claim school fetch",DATEN.einstellungen.ort.abrufNachweis.ferien===false);
    reopen();
    ok("warning survives receipt JSON roundtrip",ortStandText().includes(warn+"2027"));
    ok("scope survives normalizer roundtrip",DATEN.einstellungen.ort.schulbereichAuswahl.scope===profile.scope);
    ok("fallback marker durable",DATEN.einstellungen.ort.abrufNachweis.ferienNichtAbgerufen===true&&DATEN.einstellungen.ort.abrufNachweis.offeneJahre.includes(2027));
    request(false);reopen();
    ok("ordinary public refresh cannot erase skipped school receipt",ortStandText().includes(warn+"2027"));
    reset();request(false);reopen();
    ok("ordinary public-only import does not invent school warning",!ortStandText().includes(warn));
    reset();
    const old={land:"PL",region,ferien:true,alleRegionen:false,jahre:[2027],offeneJahre:[],offeneFeiertagsJahre:[],quellen:[proof]};
    DATEN.einstellungen.ort.abrufNachweis=old;
    DATEN.einstellungen.ort.abrufVerlauf=normalisiereFeiertagsAbrufVerlauf([],old);
    request();reopen();
    ok("prior school source receipt retained",DATEN.einstellungen.ort.abrufVerlauf.some(x=>x.ferien&&x.quellen?.some(p=>p.sourceId==="pl-men-general")));
    ok("skipped refresh warns even with earlier school evidence",ortStandText().includes(warn+"2027"));
    // Controlled later display receipt, not a real complete PL source/claim.
    DATEN.einstellungen.ort.abrufNachweis=old;
    DATEN.einstellungen.ort.abrufVerlauf=normalisiereFeiertagsAbrufVerlauf(DATEN.einstellungen.ort.abrufVerlauf,old);
    reopen();
    ok("later complete display receipt clears skipped warning",!ortStandText().includes(warn));
    reset();request();DATEN.einstellungen.ort.region=profile.regions[1];
    ok("warning not shown for another region",!ortStandText().includes(warn));
    const local=LAENDER.find(x=>x.ferienArt==="local");
    reset({land:local.code,region:local.regionen[0]?.[0]||"",alleRegionen:false,ferien:true},[]);
    request(true,2027,[]);reopen();
    ok("local calendars not marked as skipped remote school request",!DATEN.einstellungen.ort.abrufNachweis?.ferienNichtAbgerufen&&!ortStandText().includes(warn));
    const bad={...old,ferien:false,offeneJahre:[],ferienNichtAbgerufen:true};
    ok("inconsistent stored marker not accepted",!normalisiereFeiertagsAbrufNachweis(bad,true)?.ferienNichtAbgerufen);
    reset();
    const invalid=wendeFeiertageDatenAn({jahre:[2028],feiertage:[pub]},{...selection,ferien:false,ferienAuswahl:true,jahre:[2027],daten:DATEN});
    ok("wrong response year cannot mutate receipt",invalid===null&&!DATEN.einstellungen.ort.abrufNachweis);
    return result;
  `;
  return new Function(fixture+"\n"+registry+"\n"+source.slice(k,e+5)+"\n"+names.map(extract).join("\n")+"\n"+tests)();
}
const fs=require("node:fs");
if(process.argv.length!==4) throw Error("usage: node status-receipt-probe.cjs BEFORE AFTER");
const before=probe(fs.readFileSync(process.argv[2],"utf8")),after=probe(fs.readFileSync(process.argv[3],"utf8"));
console.log(JSON.stringify({before,after},null,2));
if(before.length!==17 || before.filter(x=>x[1]===true).length!==12 || after.length!==17 || !after.every(x=>x[1]===true) || new Set(after.map(x=>x[0])).size!==17 || !before.every((x,i)=>x[0]===after[i][0])) process.exitCode=1;
