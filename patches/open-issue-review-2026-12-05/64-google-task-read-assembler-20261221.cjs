"use strict";
// Review-only, not connected to native provider or a product capability.
async function assembleTasks(expected, readBinding, readPage, limits={}) {
  // Review-only contract: both callbacks must be native trusted, never renderer-provided.
  // Caller must bound each actual request in the provider and serialize source changes.
  const fail=()=>({ok:false,records:[],deleteAuthority:false});
  const fields=["profile","account","list","session","revision"];
  const valid=value=>value && fields.every(k=>typeof value[k]==="string" && value[k].length>0 && value[k].length<=1024) && value.list!=="@default";
  if(!valid(expected))return fail();
  const identity=Object.freeze(Object.fromEntries(fields.map(k=>[k,expected[k]])));
  const matches=value=>valid(value)&&fields.every(k=>value[k]===identity[k]);
  const maxPages=limits.maxPages??1000,maxRows=limits.maxRows??100000,maxBytes=limits.maxBytes??64*1024*1024;
  if(!Number.isSafeInteger(maxPages)||maxPages<1||maxPages>1000||!Number.isSafeInteger(maxRows)||maxRows<1||maxRows>100000||!Number.isSafeInteger(maxBytes)||maxBytes<1||maxBytes>64*1024*1024)return fail();
  const records=[],seenIds=new Set(),seenTokens=new Set();
  let token=null,bytes=0;
  try {
    for(let page=0;page<maxPages;page++){
      if(!matches(await readBinding())) return fail();
      const request=Object.freeze({maxResults:100,showCompleted:true,showHidden:true,showDeleted:true,showAssigned:false,...(token===null?{}:{pageToken:token})});
      const data=await readPage(identity,request);
      if(!matches(await readBinding()))return fail();
      if(!data||data.kind!=="tasks#tasks"||!Array.isArray(data.items)||data.items.length>100)return fail();
      if(data.nextPageToken!==undefined&&(typeof data.nextPageToken!=="string"||data.nextPageToken.length>4096))return fail();
      for(const row of data.items){
        if(!row||row.kind!=="tasks#task"||typeof row.id!=="string"||row.id.length<1||row.id.length>1024||seenIds.has(row.id))return fail();
        if(records.length>=maxRows)return fail();
        const raw=JSON.stringify(row);
        // UTF-16 length times three is a conservative UTF-8 upper bound.
        bytes+=raw.length*3;
        if(bytes>maxBytes)return fail();
        records.push(JSON.parse(raw)); seenIds.add(row.id);
      }
      token=data.nextPageToken||null;
      if(token===null)return {ok:true,records,scope:"unassigned-only",paginationComplete:true,deleteAuthority:false};
      if(seenTokens.has(token))return fail();
      seenTokens.add(token);
    }
  } catch {return fail();}
  return fail();
}
module.exports={assembleTasks};
