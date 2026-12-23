"use strict";
// Review-only candidate. Both callbacks and the snapshot must stay inside the trusted native host.
// The actual provider transport must independently enforce request time/body limits and authentication.
function createTaskListReader() {
  const keys=["profile","account","session","revision"];
  const valid=b=>!!b&&keys.every(k=>typeof b[k]==="string"&&b[k].length>0&&b[k].length<=1024);
  const same=(a,b)=>valid(a)&&valid(b)&&keys.every(k=>a[k]===b[k]);
  const listId=v=>typeof v==="string"&&v.length>0&&v.length<=1024&&v!=="@default";
  const fail=()=>({ok:false,lists:[],deleteAuthority:false});
  const snapshots=new WeakMap();
  async function read(expected,readBinding,readPage,limits={}) {
    if(!valid(expected))return fail();
    const identity=Object.freeze(Object.fromEntries(keys.map(k=>[k,expected[k]])));
    const maxPages=limits.maxPages??20,maxLists=limits.maxLists??2000;
    if(!Number.isSafeInteger(maxPages)||maxPages<1||maxPages>20||
       !Number.isSafeInteger(maxLists)||maxLists<1||maxLists>2000)return fail();
    const rows=[],ids=new Set(),tokens=new Set();
    let token=null;
    try {
      for(let page=0;page<maxPages;page++){
        if(!same(identity,await readBinding()))return fail();
        const req=Object.freeze({maxResults:1000,...(token===null?{}:{pageToken:token})});
        const data=await readPage(identity,req);
        if(!same(identity,await readBinding()))return fail();
        if(!data||data.kind!=="tasks#taskLists"||!Array.isArray(data.items)||data.items.length>1000)return fail();
        if(data.nextPageToken!==undefined&&(typeof data.nextPageToken!=="string"||data.nextPageToken.length>4096))return fail();
        for(const row of data.items){
          if(!row||row.kind!=="tasks#taskList"||!listId(row.id)||ids.has(row.id)||rows.length>=maxLists||
             (row.title!==undefined&&(typeof row.title!=="string"||row.title.length>1024)))return fail();
          ids.add(row.id);
          // Never use a display title, selfLink or @default as the resource identity.
          rows.push(Object.freeze({id:row.id,title:row.title??""}));
        }
        token=data.nextPageToken||null;
        if(token===null){
          const snapshot=Object.freeze({ok:true,lists:Object.freeze(rows),paginationComplete:true,deleteAuthority:false});
          snapshots.set(snapshot,{identity,ids});
          return snapshot;
        }
        if(tokens.has(token))return fail();
        tokens.add(token);
      }
    } catch {return fail();}
    return fail();
  }
  async function select(snapshot,selectedId,readBinding){
    const saved=snapshots.get(snapshot);
    if(!saved||!listId(selectedId)||!saved.ids.has(selectedId))return {ok:false};
    try {
      if(!same(saved.identity,await readBinding()))return {ok:false};
      return {ok:true,binding:Object.freeze({...saved.identity,list:selectedId}),deleteAuthority:false};
    } catch {return {ok:false};}
  }
  return Object.freeze({read,select});
}
module.exports={createTaskListReader};
