"""Refs #860: disposable port DOM test, exact prior patch chain; no live source activation."""
import json, sys, hashlib
from pathlib import Path
root = Path(__file__).resolve().parents[2]
fixture, mac = map(Path, sys.argv[1:3])
data = json.loads(fixture.read_text())
begin = "  // BEGIN GENERATED HOLIDAY SOURCE ROUTING"
end = "  // END GENERATED HOLIDAY SOURCE ROUTING"
app = mac / "web/anwendung.js"
source = app.read_text()
assert source.count(begin) == source.count(end) == 1
assert source.count("function kalenderRegionaleQuellenGebiete(") == 1
print("Mac projected canonical sha256", hashlib.sha256(app.read_bytes()).hexdigest())
# Only the disposable Mac test projection receives synthetic metadata.
app.write_text(source.split(begin)[0] + begin + "\n  const holidaySourceRouting = Object.freeze(" +
    json.dumps(data["metadata"], ensure_ascii=False) + ");\n" + end + source.split(end)[1])
test = root / "Magnolie-Organizer-Android-Tablet-Beta/tests/web.test.cjs"
text = test.read_text()
anchor = "w.eval(read(f));"
assert text.count(anchor) == 1
inject = """w.eval(f === 'anwendung.js' ? regionalInject(read(f)) : read(f));"""
text = text.replace(anchor, inject)
anchor = "const wait = () => new Promise(resolve=>setTimeout(resolve,30));"
assert text.count(anchor) == 1
text = text.replace(anchor, anchor + r'''
const regionalFixture=JSON.parse(fs.readFileSync(process.env.REGIONAL_FIXTURE,'utf8'));
const regionalInject=source=>{
  const begin="  // BEGIN GENERATED HOLIDAY SOURCE ROUTING",end="  // END GENERATED HOLIDAY SOURCE ROUTING";
  assert.equal(source.split(begin).length,2);assert.equal(source.split(end).length,2);
  assert.equal(source.split("function kalenderRegionaleQuellenGebiete(").length,2);
  return source.split(begin)[0]+begin+"\n  const holidaySourceRouting = Object.freeze("+JSON.stringify(regionalFixture.metadata)+");\n"+end+source.split(end)[1];
};
''')
anchor = "    const w=dom.window;"
assert text.count(anchor) == 1
text = text.replace(anchor, anchor + """
    const RealDate=w.Date, fixed=Date.parse('2026-11-28T12:00:00Z');
    w.Date=class extends RealDate {constructor(...args){super(...(args.length?args:[fixed]));}static now(){return fixed;}};
""")
anchor = "  let dom=await open(), w=dom.window, T=w.OrganizerTest;"
assert text.count(anchor) == 1
# Stop after the dedicated new probe; leave the normal full suite unmodified on disk.
text = text.replace(anchor, anchor + r'''
  {
  const school=rows=>rows.filter(r=>r.art==='school-holiday');
  const clone=x=>JSON.parse(JSON.stringify(x));
  const select=region=>{
    Object.assign(T.daten().einstellungen.ort,{land:'DE',region,ferien:true,alleRegionen:false});
    T.oeffneEinstellungen();w.document.querySelector('#einst-tab-ort').click();
    w.document.querySelector('#ort-jahre').value='2026';
  };
  const request=async(region,payload)=>{
    select(region);const count=messages.filter(m=>m.cmd==='feiertage').length;
    w.document.querySelector('#ort-abrufen').click();await wait();
    const req=messages.filter(m=>m.cmd==='feiertage').at(-1);
    assert.equal(messages.filter(m=>m.cmd==='feiertage').length,count+1);
    assert.equal(req.region,region);assert.equal(req.land,'DE');assert.deepEqual(req.jahre,[2026]);
    assert.equal(req.session,dom.authority().session);
    w.Tablet.receive({callback:'feiertageErgebnis',payload:{...payload,...(req.requestId?{requestId:req.requestId}:{})}});
    await wait();T.speichereJetzt();await wait();
  };
  const old={id:'old-sn-port',name:'Old unknown SN',von:'2026-10-12',bis:'2026-10-24',art:'school-holiday',country:'DE',region:'DE-SN',regionName:'',regions:['DE-SN'],nationwide:false};
  T.daten().feiertage.push(old);T.speichereJetzt();await wait();
  const prior=clone(T.daten().feiertage.find(r=>r.id===old.id));
  await request('DE-SN',regionalFixture.owned);
  ok(school(T.daten().feiertage).some(r=>r.sourceId==='synthetic-de-sn'),'regional owner import');
  ok(JSON.stringify(T.daten().feiertage.find(r=>r.id===old.id))===JSON.stringify(prior),'unknown old row retained');
  await request('DE-BY',regionalFixture.sibling);
  const expected=school(regionalFixture.sibling.feiertage)[0];
  ok(school(T.daten().feiertage).some(r=>r.name===expected.name&&r.regions.length===1&&r.regions[0]==='DE-BY'),'positive legacy sibling import');
  const saved=clone(disk);ok(saved.einstellungen.ort.abrufNachweis.offeneJahre.includes(2026),'no full-year authority');
  const p={country:'DE',region:'DE-BY',art:'school-holiday',year:2026,sourceRevision:'',scope:''};
  await request('DE-BY',{...regionalFixture.sibling,quellen:[{...p,sourceId:'openholidays',status:'failed'},{...p,sourceId:'',status:'unavailable'}]});
  const receipts=disk.einstellungen.ort.abrufNachweis.quellen.filter(r=>r.art==='school-holiday');
  assert.deepEqual(receipts,[{...p,sourceId:'openholidays',status:'failed'}]);ok(true,'negative sibling receipt persisted without forged owner receipt');
  const persisted=clone(disk.feiertage);
  await wait();dom.window.close();dom=await open();w=dom.window;T=w.OrganizerTest;
  w.MagnolieI18n.setLocale('en');T.oeffneEinstellungen();w.document.querySelector('#einst-tab-ort').click();
  assert.deepEqual(clone(T.daten().feiertage),persisted);ok(true,'cold projected DOM reopen preserves rows');
  ok(w.document.querySelector('#ort-stand').textContent.includes('OpenHolidays'),'negative source status visible on reopen');
  await wait();dom.window.close();console.log('Regional tablet DOM probe complete; synthetic native callbacks, not Android device.');return;
  }
''')
out=test.with_name("regional-ports-review.test.cjs")
assert not out.exists()
out.write_text(text)
print("Created isolated tablet harness with original boot/save path.")
