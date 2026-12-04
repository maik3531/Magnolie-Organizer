/* Refs #860. Diagnostic only; no product activation. */
const facts = {
  "basis": "05d9ab8aed0afdf88a53c1cf9e7568501e88efb3",
  "blob": "8cc2b34395bd5b57cbb66de9bf695a01008a7007",
  "reviewed": "2026-12-04",
  "source": {
    "silkeborg": {
      "url": "https://silkeborg.dk/borger/skole-og-uddannelse/ferier-fridage-og-pasning",
      "revision": "2026-11-11",
      "pdfs": [
        "https://silkeborg.dk/p/Silkeborgdk/Borger/Boern%20Skole%20og%20Familie/Skoler%20SFO%20og%20Klub/Skoleferie/Ferieplan_2026-27_3.pdf",
        "https://silkeborg.dk/p/Silkeborgdk/Borger/Boern%20Skole%20og%20Familie/Skoler%20SFO%20og%20Klub/Skoleferie/Ferieplan_2027-28.pdf"
      ],
      "notes": "HTML current revision and four PDF pages visually checked. 2027 Easter PDF text says Saturday 22 March (actually Monday), grid shades 20–29 and HTML says 20–29. Treat 20–29 as candidate from current HTML and grid, explicitly retain text conflict. Summer 2028 end parenthesized in PDF; hold pending revision clarification. Older indexed municipal version has three different 2026/27 boundaries. No raw bytes or independent confirmation of old 2025/26."
    },
    "viborg": {
      "url": "https://viborg.dk/borger/skole-og-uddannelse/skole/skolernes-ferier-og-fridage/",
      "revision": "2026-11-04",
      "notes": "General municipal school calendar; some kindergarten classes start later, not a basis to extend general interval. Summer 2028 end explicitly not set; no interval. STU calendar is different school scope, not independent general coverage.",
      "crosscheck": "https://stu.viborg.dk/om-os/praktisk-information/"
    }
  },
  "common": [
    [
      "summer",
      "2026-06-27",
      "2026-08-09"
    ],
    [
      "autumn",
      "2026-10-10",
      "2026-10-18"
    ],
    [
      "christmas",
      "2026-12-19",
      "2027-01-04"
    ],
    [
      "winter",
      "2027-02-13",
      "2027-02-21"
    ],
    [
      "easter",
      "2027-03-20",
      "2027-03-29"
    ],
    [
      "ascension",
      "2027-05-06",
      "2027-05-09"
    ],
    [
      "pentecost",
      "2027-05-15",
      "2027-05-17"
    ],
    [
      "summer",
      "2027-06-26",
      "2027-08-08"
    ],
    [
      "autumn",
      "2027-10-16",
      "2027-10-24"
    ],
    [
      "christmas",
      "2027-12-18",
      "2028-01-03"
    ],
    [
      "winter",
      "2028-02-12",
      "2028-02-20"
    ],
    [
      "easter",
      "2028-04-08",
      "2028-04-17"
    ],
    [
      "ascension",
      "2028-05-25",
      "2028-05-28"
    ],
    [
      "pentecost",
      "2028-06-03",
      "2028-06-05"
    ]
  ],
  "held": {
    "silkeborg": {
      "start": "2028-06-24",
      "end": "2028-08-13",
      "reason": "PDF parenthesized end; HTML gives date, not treated as definitive in this review"
    },
    "viborg": {
      "start": "2028-06-24",
      "end": null,
      "reason": "municipality explicitly states end not determined"
    }
  },
  "oldSilkeborg": [
    [
      "christmas",
      "2026-12-19",
      "2027-01-03"
    ],
    [
      "easter",
      "2027-03-22",
      "2027-03-29"
    ],
    [
      "summer",
      "2027-06-26",
      "2027-08-15"
    ]
  ],
  "olderIndexOnly": [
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
    ],
    [
      "constitution-school-only",
      "2026-06-05",
      "2026-06-05"
    ]
  ],
  "activation": false,
  "annualDeletionAuthority": false
};
function audit(catalog, facts) {
 let n=0; const ok=(v,m)=>{if(!v)throw Error(m);n++};
 const dk=catalog.countries.DK;
 ok(dk.regions.length===6,"baseline regions");
 ok(dk.entries.length===131,"baseline DK entries");
 for(const region of ["DK-SILKEBORG","DK-VIBORG"]){
   ok(!dk.regions.includes(region),"region already present");
   ok(!dk.entries.some(e=>e.regions?.includes(region)),"region rows already present");
 }
 ok(facts.common.length===14,"14 exact common intervals");
 ok(facts.activation===false && facts.annualDeletionAuthority===false,"no authority");
 const valid=d=>/^\d{4}-\d{2}-\d{2}$/.test(d)&&new Date(d+"T00:00:00Z").toISOString().slice(0,10)===d;
 let last="";
 for(const [kind,start,end] of facts.common){
   ok(valid(start)&&valid(end)&&start<=end,"invalid interval");
   ok(start>last,"overlap/duplicate");last=end;
   ok(start>="2026-01-01"&&end<="2028-12-31","outside window");
   ok(["summer","autumn","christmas","winter","easter","ascension","pentecost"].includes(kind),"unexpected kind");
 }
 const has=(k,s,e)=>facts.common.some(r=>r[0]===k&&r[1]===s&&r[2]===e);
 for(const [k,s,e] of facts.oldSilkeborg)ok(!has(k,s,e),"stale revision admitted");
 ok(has("christmas","2026-12-19","2027-01-04"),"current Christmas");
 ok(has("easter","2027-03-20","2027-03-29"),"current Easter");
 ok(has("summer","2027-06-26","2027-08-08"),"current summer");
 ok(new Date("2027-03-22T00:00:00Z").getUTCDay()===1,"PDF inconsistency: 22 March is Monday");
 ok(new Date("2027-03-20T00:00:00Z").getUTCDay()===6,"20 March is Saturday");
 ok(facts.held.viborg.end===null,"invented Viborg end");
 ok(facts.held.silkeborg.end==="2028-08-13","Silkeborg provisional date retained as evidence");
 ok(!facts.common.some(r=>r[1]==="2028-06-24"),"held summer admitted");
 ok(has("pentecost","2028-06-03","2028-06-05"),"combined school interval");
 ok(!facts.common.some(r=>r[1]<"2026-06-27"),"older revision admitted");
 return n;
}
const mutations = [x=>x.common[2][2]="2027-01-03",
x=>x.common[4][1]="2027-03-22",
x=>x.common[7][2]="2027-08-15",
x=>x.held.viborg.end="2028-08-13",
x=>x.activation=true,
x=>x.annualDeletionAuthority=true,
x=>x.common.push(["summer","2028-06-24","2028-08-13"]),
x=>x.common[1][1]="2026-02-30"];
if (require.main === module) { const fs=require('node:fs'); const catalog=JSON.parse(fs.readFileSync(process.argv[2] || 'contracts/holiday-official-catalog.json','utf8')); const assertions=audit(catalog,facts); let detected=0; for(const m of mutations){const x=JSON.parse(JSON.stringify(facts));m(x);try{audit(catalog,x)}catch(e){detected++}} if(detected!==mutations.length)throw Error('mutation check'); console.log(JSON.stringify({assertions,detected,mutations:mutations.length})); }
module.exports={facts,audit};
