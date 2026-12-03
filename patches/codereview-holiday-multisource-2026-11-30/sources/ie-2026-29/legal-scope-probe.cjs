// #860 reference data audit; not a native product test.
function audit(candidate,routing,generator){
  const checks=[];function check(name,condition){checks.push({name,pass:!!condition});}
  const known={2026:{ascension:"05-14",corpus:"06-04",goodFriday:"04-03",febPublic:"02-02"},2027:{ascension:"05-06",corpus:"05-27",goodFriday:"03-26",febPublic:"02-01"},2028:{ascension:"05-25",corpus:"06-15",goodFriday:"04-14",febPublic:"02-07"}};
  for(const [year,days] of Object.entries(known)){
    const dates=candidate.publicDates[year];
    for(const [kind,d] of Object.entries({epiphany:"01-06",ascension:days.ascension,corpus:days.corpus,assumption:"08-15",allSaints:"11-01",immaculateConception:"12-08",goodFriday:days.goodFriday}))check(year+" "+kind+" not general public holiday",!dates.includes(d));
    check(year+" statutory February date",dates.includes(days.febPublic));
    check(year+" Feb 1 only when actual statutory date",dates.includes("02-01")===(days.febPublic==="02-01"));
    check(year+" no recurring 2022 commemoration",!dates.includes("03-18"));
    check(year+" Boxing/St Stephen statutory date unshifted",dates.includes("12-26")&&!dates.includes("12-28"));
  }
  check("candidate not activated",candidate.status==="source-candidate-not-activated");
  check("no public deletion grant",candidate.publicDeletionAuthority===false);
  check("no school deletion grant",candidate.schoolDeletionAuthority===false);
  check("no IE profile in actual main",!Object.values(routing.sources).some(s=>s.country==="IE"));
  check("no IE policy in actual main",!routing.policies.some(s=>s.country==="IE"));
  check("generator requires source SHA256 format",generator.includes('digest(item["sha256"])'));
  check("generator binds normalized calendar revision",generator.includes('hashlib.sha256(canonical.encode("utf-8")).hexdigest() == profile["revision"]'));
  return checks;
}
module.exports={audit};
