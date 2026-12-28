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
    w.App.internetKontenStatus(status);
    const rows=()=>w.document.querySelectorAll("#internet-konten-liste .knopfreihe");
    assert.equal(rows().length,2);
    assert.ok([...rows()].every(row => row.querySelector(".internet-konto-text").textContent.endsWith(" — Connected")),
      "Google and Microsoft must expose the same connected status");
    w.App.internetKontenStatus({...status,google:{...status.google,details:[{id:"first@example.invalid",name:"First",enabled:true,error:true}]},
      microsoft:{...status.microsoft,accounts:[{id:"a2",name:"Second",enabled:false}]}});
    assert.ok([...rows()].every(row => row.querySelector(".internet-konto-text").textContent.endsWith(" — Unavailable")),
      "failed or disabled accounts must not appear connected");
    w.App.internetKontenStatus(status);
    w.App.internetKontenStatus({...status,google:{...status.google,error:true},
      microsoft:{...status.microsoft,login:{error:true}}});
    assert.ok([...rows()].every(row=>row.querySelector(".internet-konto-text").textContent.endsWith(" — Connected")),
      "an unrelated sign-in failure must not disconnect existing accounts in the UI");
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
        {...result,google:{...result.google,pending:true}},{...result,microsoft:{...result.microsoft,ready:false}}]){
      start();accept();report(state);quiet();report();quiet();
    }
    start();accept();w.App.init({gesperrt:true});clear();report();quiet();
    console.log("ACCOUNT MANAGEMENT UI PASSED: removal-only accessible cross, explicit identity, cancellation, transient status and retained local data");
  }finally{w.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
