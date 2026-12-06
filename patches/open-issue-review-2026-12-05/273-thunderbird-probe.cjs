function extract(s,start,end) {
  const a=s.indexOf(start), b=s.indexOf(end,a+start.length);
  if(a<0||b<a) throw Error("missing product method");
  return s.slice(a,b);
}
function runUI(src,linux) {
  let calls=[],snap=[],alerts=[],bridge={vorhanden:true,sende:v=>calls.push(v)},passed=[];
  const check=(name,b)=>{if(!b)throw Error(name);passed.push(name)};
  const fn=new Function("Bruecke","mitMutationsSnapshot","zettel","_",extract(src,"  function starteImport(","  function starteExport(")+"\nreturn starteImport;")(bridge,(key,cb)=>{snap.push(key);cb()},v=>alerts.push(v),x=>x);
  const invoke=(args,expected)=>{calls=[];snap=[];fn(...args);return JSON.stringify(calls)===JSON.stringify([expected])&&snap.length===1&&snap[0]==="pre-contact-import";};
  check("explicit Thunderbird import",linux?invoke(["lokal",false,"thunderbird"],{cmd:"import_lokal",quelle:"thunderbird"}):invoke(["thunderbird"],{cmd:"import_lokal",bereich:"thunderbird"}));
  check("contact-assistant Thunderbird import",linux?invoke(["lokal",true,"thunderbird"],{cmd:"import_lokal",bereich:"kontakte",quelle:"thunderbird"}):invoke(["thunderbird",true],{cmd:"import_lokal",bereich:"thunderbird"}));
  check("other local source",linux?invoke(["lokal",true,"evolution"],{cmd:"import_lokal",bereich:"kontakte",quelle:"evolution"}):invoke(["lokal",true],{cmd:"import_lokal",bereich:"kontakte"}));
  bridge.vorhanden=false;calls=[];snap=[];fn(...(linux?["lokal",false,"thunderbird"]:["thunderbird"]));
  check("unavailable bridge produces no native command",calls.length===0&&snap.length===0&&alerts.length===1);
  return passed;
}
function runAPI(api) {
  const src=extract(api,"function sourceProfile()","async function cardMultiget(");
  const passed=[],check=(n,b)=>{if(!b)throw Error(n);passed.push(n)};
  const fixture=(id,managedFlag)=>{
    const store=new Map([["extensions.magnolie.profileId",id]]);
    const directory=(UID,readOnly=false,dirType=1)=>({UID,readOnly,dirType,fileName:UID,dirName:UID,getStringValue:()=>""});
    const calendar=(id,readOnly=false,disabled=false,type="caldav",url="https://dav.example.test/cal/")=>({id,readOnly,type,name:id,uri:{spec:url},wrappedJSObject:{session:{}},getProperty:key=>key==="disabled"?disabled:key==="capabilities.tasks.supported"?true:""});
    const dirs=[directory("gmx"),directory("webde"),directory("readonly",true),directory("local",false,2),directory("insecure")];
    const cals=[calendar("writable"),calendar("holidays",true),calendar("disabled",false,true),calendar("local",false,false,"storage"),calendar("insecure",false,false,"caldav","http://dav.example.test/cal/")];
    const Services={prefs:{getStringPref:(k,d)=>store.get(k)??d,setStringPref:(k,v)=>store.set(k,v),savePrefFile:()=>{},getBoolPref:()=>managedFlag},uuid:{generateUUID:()=>"{generated-profile}"}};
    const CardDAVDirectory={forFile:id=>({_serverURL:(id==="insecure"?"http":"https")+"://dav.example.test/"+id+"/"})};
    const MailServices={ab:{directories:dirs}},cal={manager:{getCalendars:()=>cals}};
    // Only the simple fixture URLs are modeled; no network or native URL security test.
    class MockURL{constructor(v){const m=/^(https?):\/\/([^/]+)(\/.*)$/.exec(v);if(!m)throw Error("fixture url");this.protocol=m[1]+":";this.origin=m[1]+"://"+m[2];this.pathname=m[3];this.username=this.password="";}}
    return new Function("Services","MailServices","Ci","CardDAVDirectory","cal","managed","URL",src+"\nreturn sources;")(Services,MailServices,{nsIAbManager:{CARDDAV_DIRECTORY_TYPE:1}},CardDAVDirectory,cal,()=>managedFlag,MockURL);
  };
  const f=fixture("profile-A",false),s=f();
  check("generic HTTPS CardDAV sources discovered",s.some(x=>x.uid==="thunderbird-addressbook:profile-A:gmx")&&s.some(x=>x.uid==="thunderbird-addressbook:profile-A:webde"));
  check("read-only CardDAV excluded",!s.some(x=>x.uid.endsWith(":readonly")));
  check("local and HTTP resources excluded",!s.some(x=>/:(local|insecure)$/.test(x.uid)));
  check("writable CalDAV supports tasks",s.some(x=>x.uid.endsWith(":writable")&&x.tasks));
  check("read-only calendar visible without tasks",s.some(x=>x.uid.endsWith(":holidays")&&x.readOnly&&!x.tasks));
  check("disabled calendar excluded",!s.some(x=>x.uid.endsWith(":disabled")));
  check("stable profile UID",JSON.stringify(s.map(x=>x.uid))===JSON.stringify(f().map(x=>x.uid)));
  check("separate personal profiles",!fixture("profile-B",false)().some(x=>s.some(y=>x.uid===y.uid)));
  check("managed/personal IDs separated",!fixture("profile-A",true)().some(x=>s.some(y=>x.uid===y.uid)));
  const fresh=fixture("",false),first=fresh();
  check("profile ID generated and stable",first.every(x=>x.uid.includes(":generated-profile:"))&&JSON.stringify(first.map(x=>x.uid))===JSON.stringify(fresh().map(x=>x.uid)));
  return passed;
}

if (require.main === module) {
  const fs=require("node:fs"),path=require("node:path"),root=process.argv[2]||".";
  const read=p=>fs.readFileSync(path.join(root,p),"utf8");
  console.log(JSON.stringify({windows:runUI(read("magnolie-organizer-windows/app/web/anwendung.js"),false),linux:runUI(read("magnolie-organizer/web/anwendung.js"),true),bridge:runAPI(read("magnolie-organizer-windows/app/thunderbird/api.js"))},null,2));
}
