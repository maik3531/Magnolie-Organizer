// Review-only transcription check. Not product or ICS parser.
const evidence = {
  "reviewedOn": "2026-12-01",
  "country": "DE",
  "region": "DE-SN",
  "schoolYear": "2026/2027",
  "status": "review-only-not-activated",
  "schoolScope": "regular general schools subject to B II 1, excluding the exceptions in B II 2; no existing product scope selector asserted",
  "sources": {
    "revosax": {
      "url": "https://www.revosax.sachsen.de/vorschrift/21547",
      "publication": "2026-04-23",
      "correction": "https://revosax.sachsen.de/vorschrift/21574-Ber-VwV-Bedarf-und-Schuljahresablauf-2026-2027",
      "correctionDate": "2026-06-03",
      "rows": [
        [
          "autumn",
          "2026-10-12",
          "2026-10-24"
        ],
        [
          "christmas",
          "2026-12-23",
          "2027-01-02"
        ],
        [
          "winter",
          "2027-02-08",
          "2027-02-19"
        ],
        [
          "easter",
          "2027-03-26",
          "2027-04-02"
        ],
        [
          "pentecost",
          "2027-05-15",
          "2027-05-18"
        ],
        [
          "summer",
          "2027-07-10",
          "2027-08-20"
        ],
        [
          "instruction-free",
          "2027-05-07",
          "2027-05-07"
        ]
      ]
    },
    "kmk": {
      "url": "https://www.kmk.org/service/ferienregelung/ferienkalender.html",
      "displayedRevision": "2025-10-09",
      "rows": [
        [
          "autumn",
          "2026-10-12",
          "2026-10-24"
        ],
        [
          "christmas",
          "2026-12-23",
          "2027-01-02"
        ],
        [
          "winter",
          "2027-02-08",
          "2027-02-19"
        ],
        [
          "easter",
          "2027-03-26",
          "2027-04-02"
        ],
        [
          "instruction-free",
          "2027-05-07",
          "2027-05-07"
        ],
        [
          "pentecost",
          "2027-05-15",
          "2027-05-18"
        ],
        [
          "summer",
          "2027-07-10",
          "2027-08-20"
        ]
      ]
    },
    "portal": {
      "url": "https://www.schule.sachsen.de/schuljahrestermine-4793.html",
      "rows": [
        [
          "christmas",
          "2026-12-23",
          "2027-01-02"
        ],
        [
          "winter",
          "2027-02-08",
          "2027-02-19"
        ],
        [
          "easter",
          "2027-03-26",
          "2027-04-02"
        ],
        [
          "pentecost",
          "2027-05-15",
          "2027-05-18"
        ],
        [
          "summer",
          "2027-07-10",
          "2027-08-20"
        ],
        [
          "instruction-free",
          "2027-05-07",
          "2027-05-07"
        ]
      ]
    }
  },
  "rawBytesVerified": false,
  "rawSourceHashes": null,
  "schoolSpecificMovableDays": 1,
  "schoolCoverage": {},
  "publicCoverage": {},
  "rights": "Factual dates from official administrative regulation; §5 UrhG https://www.gesetze-im-internet.de/urhg/__5.html; no HTML/ICS redistribution or general license assertion."
};
function verify(e) {
 const result=[];
 const check=(name,ok)=>{result.push({name,pass:!!ok});};
 const norm=rows=>JSON.stringify([...rows].sort((a,b)=>a[0].localeCompare(b[0])));
 const a=e.sources.revosax.rows,b=e.sources.kmk.rows,c=e.sources.portal.rows;
 const map=new Map(a.map(r=>[r[0],r]));
 for(const r of b)check("KMK "+r[0],JSON.stringify(map.get(r[0]))===JSON.stringify(r));
 for(const r of c)check("Portal "+r[0],JSON.stringify(map.get(r[0]))===JSON.stringify(r));
 const days=(s,t)=>(Date.parse(t)-Date.parse(s))/86400000+1;
 const expected={autumn:13,christmas:11,winter:12,easter:8,pentecost:4,summer:42,"instruction-free":1};
 for(const [k,s,t] of a)check("Inclusive duration "+k,days(s,t)===expected[k]);
 check("Exact set",norm(a)===norm(b)&&a.length===7&&map.size===7);
 check("Portal subset not deletion authority",c.length===6&&!c.some(r=>r[0]==="autumn")&&map.has("autumn"));
 check("Correction missing Pentecost rejected",norm(a.filter(r=>r[0]!=="pentecost"))!==norm(b));
 check("Exclusive end misread rejected",days("2026-12-23","2027-01-03")!==expected.christmas);
 check("Single instruction-free day separate",map.get("instruction-free")[2]==="2027-05-07"&&map.get("pentecost")[1]==="2027-05-15");
 check("No guessed movable day",e.schoolSpecificMovableDays===1&&a.length===7&&!map.has("movable"));
 check("No deletion authority or source activation",Object.keys(e.schoolCoverage).length===0&&Object.keys(e.publicCoverage).length===0&&e.status==="review-only-not-activated"&&!e.rawBytesVerified&&e.rawSourceHashes===null);
 return result;
}
const results = verify(evidence);
for (const r of results) console.log(`${r.pass ? 'PASS' : 'FAIL'} ${r.name}`);
console.log(`RESULT ${results.filter(r=>r.pass).length}/${results.length}`);
if (results.some(r=>!r.pass)) process.exitCode = 1;
