"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const {webcrypto}=require("node:crypto"),{JSDOM}=require("jsdom");
const web=path.resolve(__dirname,"../app/web"),tick=()=>new Promise(resolve=>setTimeout(resolve,10));
(async()=>{
  const dom=new JSDOM(fs.readFileSync(path.join(web,"index.html"),"utf8"),{
    runScripts:"outside-only",url:"https://app.magnolie.invalid/",pretendToBeVisual:true});
  const w=dom.window,messages=[];
  try{
    Object.defineProperty(w,"crypto",{value:webcrypto});w.TextEncoder=TextEncoder;w.TextDecoder=TextDecoder;
    w.__MAGNOLIE_BRUECKE__="test";
    w.webkit={messageHandlers:{test:{postMessage(text){messages.push(JSON.parse(text));}}}};
    w.eval(fs.readFileSync(path.join(web,"i18n.js"),"utf8"));w.MagnolieI18n.setLocale("en");
    w.eval(fs.readFileSync(path.join(web, "normative-timezones.js"), "utf8"));
    w.eval(fs.readFileSync(path.join(web,"anwendung.js"),"utf8"));w.document.dispatchEvent(new w.Event("DOMContentLoaded"));
    w.App.init({neu:false,daten:{kontakte:[{id:"keep",vorname:"Local person"}]}});
    w.OrganizerTest.oeffneEinstellungen();w.document.querySelector("#einst-tab-sync").click();
    const status={bereit:true,google:{tasks:{available:false,transport:"google-tasks"},accounts:["first@example.invalid"],details:[{id:"first@example.invalid",name:"First"}]},
      microsoft:{tasks:{available:false,transport:"eas"},accounts:[{id:"a2",name:"Second",enabled:true}]}};
    assert.equal(messages.find(m=>m.cmd==="internet_konten_status")?.initial,true);
    w.App.internetKontenErststatus(status);
    const rows=()=>w.document.querySelectorAll("#internet-konten-liste .knopfreihe");
    assert.equal(rows().length,2);
    const states=()=>[...rows()].map(row=>row.querySelector(".internet-konto-text").textContent.split(" — ").at(-1));
    const neutral=["Unknown","Connected"];
    assert.deepEqual(states(),neutral);
    {
      const local={...status.google,details:[{...status.google.details[0],enabled:true,error:false}]};
      const show=google=>w.App.internetKontenStatus({...status,google});
      const hint=()=>w.document.querySelector("#internet-konten-status").textContent;
      for(const details of [undefined,[],[{id:"other@example.invalid",enabled:true}],local.details]){
        show({...local,details,pending:false,error:false});
        assert.deepEqual(states(),neutral,"local inventory cannot establish a Google connection");
      }
      show({...local,pending:true,error:false});
      assert.deepEqual(states(),neutral);
      assert.equal(hint(),"Preparing account sign-in …");
      assert.ok([...rows()].every(row=>row.querySelector("button").disabled));
      show({...local,pending:false,error:true});
      assert.deepEqual(states(),neutral);
      assert.ok(hint());
      assert.ok([...rows()].every(row=>!row.querySelector("button").disabled));
      show({...local,details:[{...local.details[0],enabled:false}]});
      assert.deepEqual(states(),["Unavailable","Connected"]);
      show(status.google);
      assert.deepEqual(states(),neutral);
    }
    {
      const draft=w.document.querySelector("#internet-konto-email");
      draft.value="draft@example.invalid";
      const labels=()=>[...rows()].map(row=>row.querySelector(".internet-konto-text").textContent);
      const normal=labels(), beforeOffline=messages.length;
      const offline={...status,thunderbirdOffline:true};
      w.App.internetKontenStatus(offline);
      assert.deepEqual(labels(),normal.map(text=>text.replace(/(?:Unknown|Connected)$/,"Offline")));
      assert.ok([...rows()].every(row=>!row.querySelector("button").disabled));
      assert.equal(w.document.querySelectorAll(".internet-aufgaben-status").length,2);
      w.App.internetKontenStatus({...offline,google:{...status.google,details:[{...status.google.details[0],error:true}]},
        microsoft:{...status.microsoft,accounts:[{...status.microsoft.accounts[0],enabled:false}]}});
      const unavailable=normal.map(text=>text.replace(/(?:Unknown|Connected)$/,"Unavailable"));
      assert.deepEqual(labels(),unavailable);
      w.App.internetKontenStatus(offline);
      w.App.internetKontenStatus({fehler:"DNS failure"});
      assert.deepEqual(labels(),unavailable);
      for(const thunderbirdOffline of [false,"true",1,{},null,undefined]){
        w.App.internetKontenStatus({...status,thunderbirdOffline});
        assert.deepEqual(labels(),normal);
      }
      assert.equal(messages.length,beforeOffline);
      assert.equal(w.document.querySelector("#internet-konto-email").value,"draft@example.invalid");
      draft.value="";
    }
    w.App.internetKontenStatus({...status,google:{...status.google,details:[{id:"first@example.invalid",name:"First",enabled:true,error:true}]},
      microsoft:{...status.microsoft,accounts:[{id:"a2",name:"Second",enabled:false}]}});
    assert.ok([...rows()].every(row => row.querySelector(".internet-konto-text").textContent.endsWith(" — Unavailable")),
      "failed or disabled accounts must not appear connected");
    w.App.internetKontenStatus(status);
    w.App.internetKontenStatus({...status,google:{...status.google,error:true},
      microsoft:{...status.microsoft,login:{error:true}}});
    assert.deepEqual(states(),neutral,"provider errors are not account-specific");
    w.App.internetKontenStatus(status);
    const taskStatus=[...w.document.querySelectorAll(".internet-aufgaben-status")].map(p=>p.textContent);
    assert.deepEqual(taskStatus,["Tasks · Google Tasks — Unavailable","Tasks · Microsoft / EAS — Unavailable"],
      "successful account sign-in must not imply an implemented task adapter");
    w.App.internetKontenStatus({bereit:false,fehler:"Temporary failure"});
    assert.equal(rows().length,2,"a failed status query must not make existing accounts disappear");
    w.App.internetKontenStatus(status);
    for(const row of rows()) {
      const buttons=row.querySelectorAll("button");
      assert.equal(buttons.length,1,"existing accounts offer only the requested removal action");
      assert.equal(buttons[0].textContent,"×");
      assert.match(buttons[0].getAttribute("aria-label"),/^Remove · /);
      assert.equal(buttons[0].title,buttons[0].getAttribute("aria-label"));
    }
    const manage=()=>messages.filter(m=>m.cmd==="internet_konto_verwalten");
    const removeAt=i=>rows()[i].querySelector("button");
    const asking=()=>!w.document.querySelector("#dialog-schleier").classList.contains("verborgen");
    const confirm=async()=>{w.document.querySelector("#dialog-ja").click();await tick();};
    for(const [i,anbieter,konto] of [[0,"google","new@example.invalid"],[1,"microsoft","a2"]]){
      w.App.internetKontenStatus(status);
      const old=removeAt(i), before=manage().length;
      old.click();await tick();
      assert.ok(asking());
      // New Google ID; reused Microsoft ID with a different display name.
      w.App.internetKontenStatus({...status,thunderbirdOffline:true,
        google:{accounts:["new@example.invalid"]},
        microsoft:{accounts:[{id:"a2",name:"Replacement",enabled:false}]}});
      assert.deepEqual(states(),["Offline","Unavailable"]);
      assert.ok(asking());
      await confirm();
      assert.equal(manage().length,before,"confirmation belongs to the old row");
      old.click();await tick();
      assert.ok(!asking(),"detached row cannot open another dialog");
      assert.equal(manage().length,before);
      const current=removeAt(i);
      assert.equal(current.disabled,false);
      current.click();await tick();
      assert.ok(asking());
      assert.match(w.document.querySelector("#dialog-text").textContent,i===0?/new@example.invalid/:/Replacement/);
      await confirm();
      assert.deepEqual(manage().slice(before),[{cmd:"internet_konto_verwalten",anbieter,konto,aktion:"remove"}]);
      w.App.internetKontoVerwaltet({ok:true});
      w.App.internetKontenStatus(status);
      assert.equal(manage().length,before+1);
    }
    rows()[1].querySelector("button").click();await tick();
    const before=messages.length;
    w.document.querySelector("#dialog-nein").click();await tick();
    assert.ok(!messages.slice(before).some(m=>m.cmd==="internet_konto_verwalten"));
    assert.equal(w.OrganizerTest.daten().kontakte[0].id,"keep");
    rows()[0].querySelector("button").click();await tick();
    w.document.querySelector("#dialog-ja").click();await tick();
    const request=messages.filter(m=>m.cmd==="internet_konto_verwalten").at(-1);
    assert.equal(request.anbieter,"google");assert.equal(request.konto,"first@example.invalid");assert.equal(request.aktion,"remove");
    assert.ok([...rows()].every(row=>row.querySelector("button").disabled));
    w.App.internetKontoVerwaltet({ok:true});w.App.internetKontenStatus({bereit:true,google:{accounts:[]},microsoft:status.microsoft});
    assert.equal(rows().length,1);assert.match(rows()[0].textContent,/Second/);
    assert.equal(w.OrganizerTest.daten().kontakte[0].id,"keep");
    assert.ok(messages.filter(m=>m.cmd==="internet_konto_verwalten").every(m=>m.aktion==="remove"));
    const toast=w.document.querySelector("#zettel");
    const cancelled="Microsoft account sign-in was cancelled.";
    const clear=()=>{toast.textContent="";};
    const quiet=()=>assert.equal(toast.textContent,"");
    const shown=()=>{
      assert.equal(toast.textContent,cancelled);
      assert.ok(!toast.classList.contains("verborgen"));
      clear();
    };
    const checkRead=msg=>{
      assert.deepEqual(Object.keys(msg).sort(),["cmd","requestId"]);
      assert.equal(msg.cmd,"internet_konten_status");
      assert.match(msg.requestId,/^gui-status:[1-9][0-9]{0,15}:[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
      return msg.requestId;
    };
    const login={pending:false,error:false,cancelled:true};
    const result={bereit:true,google:{accounts:[],pending:false,error:false},
      microsoft:{accounts:[],ready:true,login}};
    const report=(state=result)=>w.App.internetKontenStatus(state);
    const withLogin=fields=>({...result,microsoft:{...result.microsoft,login:fields}});
    const start=(provider="office365")=>{
      w.document.querySelector("#internet-konto-email").value="user@example.invalid";
      const label={office365:"Microsoft 365","personal-ms":"Outlook.com / Hotmail",google:"Google"}[provider];
      const button=[...w.document.querySelectorAll("#internet-konten button")].find(b=>b.textContent===label);
      assert.ok(button && !button.disabled);
      button.click();
      assert.equal(messages.at(-1).cmd,"internet_konto_anmelden");
      assert.equal(messages.at(-1).anbieter,provider);
    };
    const accept=(fields={})=>w.App.internetKontoAnmeldung({ok:true,...fields});
    clear();report();quiet();
    start();accept();
    const firstId=checkRead(messages.at(-1));
    const follow=(requestId,status=result)=>w.App.internetKontenFolgestatus({requestId,status});
    follow(firstId+"x");quiet();
    follow(firstId,{});quiet();
    follow(firstId);shown();
    const completed=messages.length;
    start();accept();
    const secondId=checkRead(messages.at(-1));
    assert.notEqual(firstId,secondId);
    follow(firstId);quiet();
    assert.equal(messages.length,completed+2);
    follow(secondId);shown();
    follow(secondId);quiet();
    start();accept();
    report({...withLogin({pending:true,error:false}),thunderbirdOffline:true});quiet();
    report({...result,thunderbirdOffline:true});shown();
    report({...result,thunderbirdOffline:true});quiet();
    start();accept();report({...result,thunderbirdOffline:"true"});quiet();report();quiet();
    const bridge=w.webkit.messageHandlers.test, post=bridge.postMessage;
    bridge.postMessage=text=>{
      if(JSON.parse(text).cmd==="internet_konto_anmelden") throw new Error("offline");
      post(text);
    };
    w.document.querySelector("#internet-konto-email").value="user@example.invalid";
    const ms=[...w.document.querySelectorAll("#internet-konten button")].find(b=>b.textContent==="Microsoft 365");
    const beforeFailure=messages.length;
    ms.click();
    bridge.postMessage=post;
    assert.equal(messages.length,beforeFailure);
    assert.equal(ms.disabled,false);
    assert.equal(toast.textContent,"Account sign-in could not be started. Please try again.");
    clear();
    {
      // clear() only cleared the toast. Replace the failed start's stored
      // error with a healthy snapshot before testing the next status send.
      const state=()=>w.document.querySelector("#internet-konten-status").textContent;
      const baseline=messages.length;
      report(status);quiet();
      assert.equal(state(),"");
      assert.equal(ms.disabled,false);
      assert.equal(rows().length,2);
      assert.equal(messages.length,baseline);
      const attempts=[];
      start();
      assert.equal(state(),"Preparing account sign-in …");
      assert.equal(ms.disabled,true);
      assert.deepEqual(messages.slice(baseline),[
        {cmd:"internet_konto_anmelden",anbieter:"office365",email:"user@example.invalid"}
      ]);
      bridge.postMessage=text=>{attempts.push(JSON.parse(text));throw new Error("offline");};
      accept();quiet();
      bridge.postMessage=post;
      assert.equal(attempts.length,1);checkRead(attempts[0]);
      assert.equal(ms.disabled,true);
      assert.equal(w.document.querySelector("#internet-konten-status").textContent,"Unavailable");
      assert.equal(rows().length,2);
      assert.equal(w.document.querySelector("#internet-konto-email").value,"user@example.invalid");
      const before=messages.length;
      report();shown(); // Late display reply still belongs to the accepted attempt.
      assert.equal(ms.disabled,false);
      report();quiet();
      assert.deepEqual(messages.slice(before),[{cmd:"eds_status"}]);
      start();
      const syncBefore=messages.length;
      bridge.postMessage=text=>{
        if(JSON.parse(text).cmd!=="internet_konten_status") return post(text);
        report();throw new Error("after delivery");
      };
      accept();shown();
      bridge.postMessage=post;
      assert.deepEqual(messages.slice(syncBefore),[{cmd:"eds_status"}]);
      assert.equal(ms.disabled,false);
      assert.equal(w.document.querySelector("#internet-konten-status").textContent,"");
    }
    const oldError={...result.google,error:true};
    start();accept();
    checkRead(messages.at(-1));
    report({...withLogin({pending:true,error:false}),google:oldError});quiet();
    report({...result,google:oldError});shown();
    assert.equal(messages.at(-1).cmd,"eds_status");
    report({...result,google:oldError});quiet();
    start("personal-ms");report();quiet();
    accept({cancelled:true});shown();
    assert.equal(messages.at(-1).cmd,"internet_konten_status");
    report();quiet();assert.equal(messages.at(-1).cmd,"eds_status");
    report();quiet();
    start();accept();quiet();
    report(withLogin({pending:true,error:false}));quiet();
    report({bereit:false,fehler:"Temporary failure"});quiet();
    report({bereit:false,runtime_updating:true});quiet();
    report();shown();assert.equal(messages.at(-1).cmd,"eds_status");
    report();quiet();
    start("google");accept({cancelled:true});quiet();report();quiet();
    start("google");accept();report();quiet();
    start();accept();report();shown();report();quiet();
    start();accept({ok:false,fehler:"Failure",cancelled:true});
    assert.equal(toast.textContent,"Failure");clear();report();quiet();
    for(const fields of [{cancelled:"true"},{ok:1,cancelled:true},{cancelled:true,pending:true},
                         {cancelled:true,fehler:"Failure"},{cancelled:true,error:true}]){
      start();accept(fields);quiet();report();quiet();
    }
    for(const state of [withLogin({...login,pending:true}),withLogin({...login,pending:0}),
        withLogin({...login,error:true}),withLogin({...login,cancelled:"true"}),
        withLogin({pending:false,error:false}),{...result,fehler:"Failure"},
        {...result,google:{...result.google,error:"true"}},
        {...result,google:{...result.google,pending:true}},{...result,microsoft:{...result.microsoft,ready:false}}]){
      start();accept();report(state);quiet();report();quiet();
    }
    {
      report(status);
      const old=removeAt(0), before=manage().length;
      old.click();await tick();
      assert.ok(asking());
      w.App.init({neu:false,daten:{kontakte:[{id:"replacement",vorname:"Replacement"}]}});
      if(asking()) await confirm();
      old.click();await tick();
      assert.ok(!asking(),"previous book cannot open another dialog");
      assert.equal(manage().length,before);
      assert.equal(w.OrganizerTest.daten().kontakte[0].id,"replacement");
      report();clear();
    }
    start();accept();const retiredId=checkRead(messages.at(-1));
    w.App.init({gesperrt:true});clear();follow(retiredId);quiet();report();quiet();
    const openBook=id=>{
      w.App.init({neu:false,daten:{kontakte:[{id,vorname:"Local"}]}});
      w.OrganizerTest.oeffneEinstellungen();w.document.querySelector("#einst-tab-sync").click();
    };
    openBook("before-remove");report(status);
    removeAt(0).click();await tick();assert.ok(asking());await confirm();
    w.App.internetKontoVerwaltet({ok:true});
    openBook("after-remove");
    const retry=w.document.querySelector("#internet-konten-status button");
    assert.ok(retry && !retry.disabled);
    const count=()=>messages.filter(m=>["internet_konto_verwalten","internet_konten_status","eds_status"].includes(m.cmd)).length;
    const n=count();
    report();assert.equal(count(),n);assert.ok(removeAt(0).disabled);
    assert.equal(w.document.querySelector("#internet-konten-status button"),retry);
    w.App.init({gesperrt:true});
    const lockedCount=count();
    retry.click();report();assert.equal(count(),lockedCount);
    assert.ok([...w.document.querySelectorAll(".internet-konto-zeile button")].every(b=>b.disabled));
    console.log("ACCOUNT MANAGEMENT UI PASSED: removal-only accessible cross, explicit identity, cancellation, transient status and retained local data");
  }finally{w.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
