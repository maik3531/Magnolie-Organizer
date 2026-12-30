'use strict';
// Refs #1075: execute the complete real tablet adapter against a minimal, controlled
// native bridge. This is a host regression, not an Android scheduling or UI test.
module.exports = function(source) {
  function setup() {
    let ready=false, sent=[], errors=[], flushes=0;
    const status={textContent:'',parentElement:{hidden:true}}, desk={inert:false}, reload={};
    const document={
      addEventListener(){},
      getElementById(id){return id==='tablet-status'?status:id==='schreibtisch'?desk:id==='tablet-reload'?reload:null},
      querySelector(){return null},
      querySelectorAll(){return []}
    };
    const w={
      document, TabletStrings:{en:['Unavailable','Beta limits']},
      MagnolieI18n:{locale:()=> 'en',gettext:x=>x},
      OrganizerTest:{
        leereDaten:()=>({einstellungen:{regional:{},allgemein:{},update:{},schrift:{}}}),
        normalisiere:book=>book,
        oeffneBuch(){}, speichereJetzt(){flushes++}
      },
      App:{init(){},gespeichert(){}},
      TabletNative:{postMessage(raw){
        const m=JSON.parse(raw);sent.push(m);
        // Model the unchanged native admission rule and its real error callback.
        if(m.cmd==='erinnerung_einrichten'&&!ready){
          errors.push(m.cmd);w.Tablet.receive({callback:'error',payload:'Failed'});
        }
      }}
    };
    new Function("window","navigator","setTimeout",source)(w,{language:'en'},()=>0);
    const send=(cmd,extras={})=>w.webkit.messageHandlers.bridge.postMessage(JSON.stringify({cmd,...extras}));
    const receive=(callback,payload)=>w.Tablet.receive({callback,payload});
    const init=()=>receive('init',{session:'s',revision:'r',daten:null});
    const ack=(s='s',r='r')=>{if(s==='s'&&r==='r')ready=true;receive('ready',{session:s,revision:r})};
    const original=flag=>receive('init',{session:'s',revision:'r',calendarRepairDeclined:flag,
      daten:{...w.OrganizerTest.leereDaten(),termine:[],aufgaben:[],kontakte:[],notizen:[]}});
    return {send,receive,init,ack,status,sent,errors,desk,original,flush:()=>w.Tablet.flush(),
      get declined(){return w.Tablet.declinedRepairReady},get flushes(){return flushes}};
  }
  const tests=[
    ["declined calendar repair opens the original without replacing it",s=>{
      s.original(true);s.send('erinnerung_einrichten');s.ack('other');s.ack('s','wrong');
      if(s.declined||s.flushes)throw Error('wrong readiness acknowledgement');
      s.ack();s.ack();
      if(!s.declined||s.flushes||s.sent.filter(m=>m.cmd==='erinnerung_einrichten').length!==1)
        throw Error('decline rewrote the original or lost reminder refresh');
      s.flush();if(s.flushes!==1)throw Error('explicit save unavailable after decline');
    }],
    ...[false,'true',1].map(flag=>["ordinary ready flush for "+typeof flag,s=>{
      s.original(flag);s.ack();
      if(s.declined||s.flushes!==1)throw Error('skipped an ordinary save');
    }]),
    ["decline does not bypass a storage fence",s=>{
      s.original(true);s.receive('storageBlocked',{outcome:'fenced',text:'Storage blocked'});s.ack();s.flush();
      if(s.declined||s.flushes||!s.desk.inert)throw Error('fenced original reopened');
    }],
    ["no premature dispatch or Failed",s=>{
      s.init();s.send('erinnerung_einrichten',{an:true});
      if(s.errors.length||s.sent.some(m=>m.cmd==='erinnerung_einrichten')||s.status.textContent==='Failed')
        throw Error('premature reminder / Failed');
    }],
    ["coalesced after matched ACK",s=>{
      s.init();s.send('erinnerung_einrichten',{an:true});s.send('erinnerung_einrichten',{an:false});s.ack();
      const r=s.sent.filter(m=>m.cmd==='erinnerung_einrichten');
      if(r.length!==1||r[0].session!=='s'||r[0].revision!=='r'||Object.hasOwn(r[0],'an')||s.errors.length)
        throw Error('not exactly one persisted-state request');
    }],
    ["wrong session and revision do not drain",s=>{
      s.init();s.send('erinnerung_einrichten');s.ack('other','r');s.ack('s','wrong');
      if(s.sent.some(m=>m.cmd==='erinnerung_einrichten'))throw Error('early drain');
      s.ack();if(s.sent.filter(m=>m.cmd==='erinnerung_einrichten').length!==1)throw Error('no drain');
    }],
    ["storage fence never drains",s=>{
      s.init();s.send('erinnerung_einrichten');
      s.receive('storageBlocked',{outcome:'fenced',text:'Storage blocked'});s.ack();
      if(s.sent.some(m=>m.cmd==='erinnerung_einrichten')||!s.desk.inert||!s.status.textContent.includes('fenced'))
        throw Error('fence not preserved');
    }],
    ["normal ready refresh and real error preserved",s=>{
      s.init();s.ack();s.send('erinnerung_einrichten',{an:true});
      const r=s.sent.filter(m=>m.cmd==='erinnerung_einrichten');
      if(r.length!==1||r[0].an!==true)throw Error('normal command changed');
      s.receive('error','Failed');if(s.status.textContent!=='Failed')throw Error('real error hidden');
    }],
    ["duplicate ready does not replay pending",s=>{
      s.init();s.send('erinnerung_einrichten');s.ack();s.ack();
      if(s.sent.filter(m=>m.cmd==='erinnerung_einrichten').length!==1||s.errors.length)
        throw Error('replay or premature');
    }],
    ["no speculative send with no pending work",s=>{
      s.init();s.ack();if(s.sent.some(m=>m.cmd==='erinnerung_einrichten')||s.flushes!==1)
        throw Error('unsolicited reminder or missing flush');
    }]
  ];
  return tests.map(([name,run])=>{
    try {run(setup());return {name,ok:true};}
    catch(error){return {name,ok:false,error:String(error)};}
  });
};
