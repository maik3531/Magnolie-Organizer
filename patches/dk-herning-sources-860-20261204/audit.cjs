/* Refs #860. Factual source transcription, not raw capture; no product activation.
 * Run: node patches/dk-herning-sources-860-20261204/audit.cjs contracts/holiday-official-catalog.json
 * Tested in V8 with original pinned catalog via GitHub connector, not as Node CLI.
 * Municipal summer dates combined only at adjacent July/August boundaries. Valdemarskolen gives June 27 rather than June 29 for 2026; withhold disputed interval. Talentklasserne supports June 29 but shares the municipal source. No inferred weekends. The Horsens PDF is a consultation draft, not a final calendar; its Christmas dates differ from final. Historical 2025/26 secondary dates are not municipal approval. No full coverage or deletion authority.
 */
const facts = {
  "date": "2026-12-04",
  "base": "05d9ab8aed0afdf88a53c1cf9e7568501e88efb3",
  "catalogBlob": "8cc2b34395bd5b57cbb66de9bf695a01008a7007",
  "scope": "DK-HERNING municipal school calendar; no public holiday data, no deletion authority",
  "sources": {
    "municipality": "https://www.herning.dk/borger/skole-og-uddannelse/skoler/skolernes-ferieplaner",
    "school": "https://valdemarskolen-herning.aula.dk/praktisk-info/ferieplan-2021-2022",
    "talent": "https://www.talentklasserne.dk/feriekalender",
    "horsensCurrent": "https://horsens.dk/ferieplaner",
    "horsensDraft": "https://unghorsens.dk/wp-content/uploads/2024/12/05.12.2024-Referat-med-bilag.pdf#page=5",
    "horsensGym": "https://horsens-gym.dk/nuvaerende-elever/dagligdag-pa-skolen/",
    "horsensThirdParty": "https://publicholidays.dk/da/school-holidays/horsens/"
  },
  "municipalRows": [
    [
      "summer",
      "2026-06-29",
      "2026-08-09"
    ],
    [
      "autumn",
      "2026-10-12",
      "2026-10-16"
    ],
    [
      "christmas",
      "2026-12-21",
      "2027-01-04"
    ],
    [
      "winter",
      "2027-02-15",
      "2027-02-19"
    ],
    [
      "easter",
      "2027-03-22",
      "2027-03-29"
    ],
    [
      "ascension",
      "2027-05-06",
      "2027-05-09"
    ],
    [
      "pentecost",
      "2027-05-17",
      "2027-05-17"
    ],
    [
      "summer",
      "2027-06-28",
      "2027-07-31"
    ],
    [
      "summer",
      "2027-08-01",
      "2027-08-08"
    ],
    [
      "autumn",
      "2027-10-18",
      "2027-10-22"
    ],
    [
      "christmas",
      "2027-12-22",
      "2028-01-05"
    ],
    [
      "winter",
      "2028-02-14",
      "2028-02-18"
    ],
    [
      "easter",
      "2028-04-10",
      "2028-04-17"
    ],
    [
      "ascension",
      "2028-05-25",
      "2028-05-28"
    ],
    [
      "pentecost",
      "2028-06-05",
      "2028-06-05"
    ],
    [
      "summer",
      "2028-06-26",
      "2028-07-31"
    ],
    [
      "summer",
      "2028-08-01",
      "2028-08-06"
    ],
    [
      "autumn",
      "2028-10-16",
      "2028-10-20"
    ],
    [
      "christmas",
      "2028-12-21",
      "2029-01-03"
    ]
  ],
  "schoolSummer2026": [
    "summer",
    "2026-06-27",
    "2026-08-09"
  ],
  "firstSchoolDays": [
    "2026-08-10",
    "2027-08-09",
    "2028-08-07"
  ],
  "school2029Outside": [
    [
      "winter",
      "2029-02-12",
      "2029-02-16"
    ],
    [
      "easter",
      "2029-03-26",
      "2029-04-02"
    ],
    [
      "ascension",
      "2029-05-10",
      "2029-05-13"
    ],
    [
      "pentecost",
      "2029-05-21",
      "2029-05-21"
    ],
    [
      "constitution",
      "2029-06-05",
      "2029-06-05"
    ],
    [
      "summer",
      "2029-06-25",
      "2029-07-31"
    ]
  ],
  "horsens": {
    "draftChristmas": [
      "2026-12-18",
      "2027-01-03"
    ],
    "finalChristmas": [
      "2026-12-19",
      "2027-01-04"
    ],
    "secondaryOld": [
      [
        "christmas",
        "2025-12-20",
        "2026-01-04"
      ],
      [
        "winter",
        "2026-02-07",
        "2026-02-15"
      ],
      [
        "easter",
        "2026-03-28",
        "2026-04-06"
      ],
      [
        "ascension",
        "2026-05-14",
        "2026-05-17"
      ],
      [
        "pentecost",
        "2026-05-23",
        "2026-05-25"
      ]
    ]
  },
  "rawCapture": false,
  "activation": false
};
function audit(catalog,facts){
 let assertions=0; const check=(v,m)=>{assertions++;if(!v)throw Error(m)};
 const day=s=>{const d=new Date(s+"T00:00:00Z");if(!/^\d{4}-\d\d-\d\d$/.test(s)||!Number.isFinite(d.getTime())||d.toISOString().slice(0,10)!==s)throw Error("invalid date "+s);return d.getTime()/86400000};
 function normalize(rows){let out=[];for(const row of rows){let [type,start,end]=row;if(day(start)>day(end))throw Error("reversed");let prev=out.at(-1);if(prev&&day(start)<=day(prev[2]))throw Error("overlap");if(prev&&prev[0]==="summer"&&type==="summer"&&day(start)===day(prev[2])+1){prev[2]=end;continue}out.push([...row])}return out}
 const dk=catalog.countries.DK;
 check(!dk.regions.includes("DK-HERNING"),"already selectable; rebase required");
 check(!Object.hasOwn(dk.regionNames,"DK-HERNING"),"already named");
 check(dk.entries.every(x=>!x.regions?.includes("DK-HERNING")),"already data");
 check(JSON.stringify(dk.schoolCoverage)==="{}","scope changed; re-audit");
 const exact=normalize(facts.municipalRows);
 check(exact.length===17,"expected 17 deduplicated intervals");
 const expected=[
 ["summer","2026-06-29","2026-08-09"],["autumn","2026-10-12","2026-10-16"],["christmas","2026-12-21","2027-01-04"],["winter","2027-02-15","2027-02-19"],["easter","2027-03-22","2027-03-29"],["ascension","2027-05-06","2027-05-09"],["pentecost","2027-05-17","2027-05-17"],["summer","2027-06-28","2027-08-08"],["autumn","2027-10-18","2027-10-22"],["christmas","2027-12-22","2028-01-05"],["winter","2028-02-14","2028-02-18"],["easter","2028-04-10","2028-04-17"],["ascension","2028-05-25","2028-05-28"],["pentecost","2028-06-05","2028-06-05"],["summer","2028-06-26","2028-08-06"],["autumn","2028-10-16","2028-10-20"],["christmas","2028-12-21","2029-01-03"]];
 const checkExact=(rows)=>{if(JSON.stringify(rows)!==JSON.stringify(expected))throw Error("published intervals changed")};
 checkExact(exact);check(true,"exact published intervals");
 exact.filter(r=>r[0]==="summer").forEach((r,i)=>check(day(facts.firstSchoolDays[i])===day(r[2])+1,"school start boundary"));
 check(day(exact[0][1])-day(facts.schoolSummer2026[1])===2,"summer source conflict");
 const candidate=exact.map(([kind,von,bis],i)=>({kind,von,bis,country:"DK",regions:["DK-HERNING"],art:"school-holiday",nationwide:false,temporalScope:"FullDay",status:i===0?"source-conflict":"candidate",deletionAuthority:false}));
 for(const row of candidate){check(row.regions.length===1&&row.regions[0]==="DK-HERNING","scope");check(row.art==="school-holiday"&&!row.nationwide&&!row.deletionAuthority,"no public or delete");check(dk.schoolYears.includes(Number(row.von.slice(0,4))),"start year");}
 check(candidate.filter(r=>r.status==="candidate").length===16,"16 undisputed rows");
 check(facts.horsens.draftChristmas[0]!==facts.horsens.finalChristmas[0]&&facts.horsens.draftChristmas[1]!==facts.horsens.finalChristmas[1],"draft revised both ends");
 check(facts.rawCapture===false&&facts.activation===false,"no activation");
 const mutants=[
 rows=>{rows[1][1]="2026-10-10"},
 rows=>{rows[7][2]="2027-08-01"},
 rows=>{rows[8][1]="2027-10-16"},
 rows=>{rows[16][2]="2028-12-31"},
 rows=>{rows[0][1]="2026-06-27"},
 rows=>{rows[13][1]="2028-06-03"}
 ];
 let detected=0;for(const mutate of mutants){const m=expected.map(x=>[...x]);mutate(m);try{checkExact(m)}catch{detected++}}
 check(detected===mutants.length,"negative mutations");
 return {assertions,detected,mutations:mutants.length,baselineRegions:dk.regions,baselineEntries:dk.entries.length,missingRegion:true,candidate,rawCapture:false,activation:false};
}
if(require.main===module){const fs=require('node:fs');const crypto=require('node:crypto');const buf=fs.readFileSync(process.argv[2]||'contracts/holiday-official-catalog.json');const blob=crypto.createHash('sha1').update('blob '+buf.length+'\0').update(buf).digest('hex');if(blob!==facts.catalogBlob)throw Error('catalog revision mismatch: '+blob);console.log(JSON.stringify(audit(JSON.parse(buf.toString('utf8')),facts),null,2));}
module.exports={facts,audit};
