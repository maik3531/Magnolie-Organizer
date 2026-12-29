'use strict';
// Regression #954. Full JS drawing module; mock Canvas, no native pixel claims.
function probe(source) {
  function canvas(){const ctx=new Proxy({}, {get(t,k){return k in t?t[k]:(()=>{})},set(t,k,v){t[k]=v;return true}});return {width:0,height:0,style:{},getContext:()=>ctx,addEventListener(){},removeEventListener(){},getBoundingClientRect(){return {width:100,height:100,left:0,top:0}}}}
  const w={addEventListener(){},removeEventListener(){}};
  new Function("window","document",source)(w,{createElement:canvas});
  const d=w.MagnolieZeichnen,clone=x=>JSON.parse(JSON.stringify(x)),eq=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  function fresh(initial){const sheet=initial?clone(initial):d.create();sheet.autoSize=false;return {sheet,e:d.attach(canvas(),sheet,()=>{})};}
  function draw(e,x=.1){if(!e.begin(x,.2,1))throw Error("begin");e.move(x+.1,.4,.7);e.finish();}
  function history(ctx,steps){const {sheet,e}=ctx, snapshots=[clone(sheet)];for(const step of steps){if(step(e,sheet)===false)throw Error("action rejected");snapshots.push(clone(sheet));}const failures=[];
    for(let i=steps.length-1;i>=0;i--){e.undo();if(!eq(sheet,snapshots[i]))failures.push({phase:"undo",i,expected:snapshots[i].strokes.length,actual:sheet.strokes.length});}
    for(let i=1;i<=steps.length;i++){e.redo();if(!eq(sheet,snapshots[i]))failures.push({phase:"redo",i,expected:snapshots[i].strokes.length,actual:sheet.strokes.length});}
    return failures;}
  const scenarios={
    ordinary:()=>history(fresh(),[e=>draw(e),e=>draw(e,.5)]),
    rotate:()=>history(fresh(),[e=>draw(e),e=>e.rotateSheet(90)]),
    identical:()=>history(fresh(),[e=>draw(e),e=>draw(e),e=>e.rotateSheet(90)]),
    mixedRotations:()=>history(fresh(),[e=>draw(e),e=>e.rotateSheet(90),e=>draw(e,.5),e=>e.rotateSheet(180),e=>draw(e,.7)]),
    replace:()=>history(fresh(),[e=>draw(e),e=>e.replaceSheet({...d.create(),autoSize:false}),e=>draw(e,.5)]),
    clear:()=>history(fresh(),[e=>draw(e),e=>e.rotateSheet(90),e=>e.clear(),e=>draw(e,.5)]),
    selectionCutPaste:()=>history(fresh(),[e=>draw(e),e=>e.rotateSheet(90),e=>{e.setTool("select");e.begin(0,0,1);e.move(1,1,1);e.finish();return e.cut();},e=>e.paste()]),
    loaded:()=>{let seed=fresh();draw(seed.e);draw(seed.e);let c=fresh(seed.sheet);let original=clone(c.sheet);c.e.rotateSheet(90);c.e.undo();c.e.undo();let n=c.sheet.strokes.length;c.e.undo();let m=c.sheet.strokes.length;c.e.redo();c.e.redo();return n===1&&m===0&&eq(c.sheet,original)?[]:[{n,m,actual:c.sheet.strokes.length,exact:eq(c.sheet,original)}]},
    resizedAfterRestore:()=>{let c=fresh();draw(c.e);c.e.rotateSheet(90);c.e.undo();c.e.setSize(400,300);let before=clone(c.sheet);c.e.undo();let n=c.sheet.strokes.length;c.e.redo();return n===0&&eq(c.sheet,before)?[]:[{n,actual:c.sheet.strokes.length,exact:eq(c.sheet,before)}]},
    branchAfterUndo:()=>{let c=fresh();draw(c.e);c.e.rotateSheet(90);c.e.undo();c.e.undo();draw(c.e,.6);return c.sheet.strokes.length===1&&!c.e.canRedo()&&c.sheet.strokes[0].points[0][0]===.6?[]:[{n:c.sheet.strokes.length,redo:c.e.canRedo()}]},
    historyCap:()=>{let c=fresh();for(let i=0;i<105;i++)draw(c.e);c.e.rotateSheet(90);c.e.undo();for(let i=0;i<99;i++)c.e.undo();let n=c.sheet.strokes.length;for(let i=0;i<100;i++)c.e.redo();return n===6&&c.sheet.strokes.length===105?[]:[{n,actual:c.sheet.strokes.length}]}
  };
  return Object.entries(scenarios).map(([name,run])=>{try{const failures=run();return {name,pass:failures.length===0,failures}}catch(e){return {name,pass:false,error:String(e)}}});
}
module.exports=probe;
if(require.main===module){
  const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),assert=require('node:assert/strict');
  const root=path.resolve(__dirname,'../..'),m=JSON.parse(fs.readFileSync(path.join(root,'port-adapters/drawing-finish-patch.json'),'utf8'));
  // With a web directory, exercise the full projector's actual output. The
  // normal no-argument run also keeps both canonical Desktop variants covered.
  const {cli,macProjection}=require('./drawing-finish.cjs');
  const {web,macOS}=process.argv.length>2 ? cli(process.argv.slice(2)) : {};
  const projected=web ? fs.readFileSync(path.join(web,'zeichenblatt.js'),'utf8') : null;
  let count=0;
  for(const name of ["magnolie-organizer/web/zeichenblatt.js","magnolie-organizer-windows/app/web/zeichenblatt.js"]){
    const source=fs.readFileSync(path.join(root,name),'utf8');
    const base=source.replace(m.releaseAfter,m.releaseBefore);
    assert.equal(crypto.createHash('sha256').update(base).digest('hex'),m.canonicalSHA256);
    const portSource=base.replace(m.before,m.after).replace(m.releaseBefore,m.releaseAfter);
    if(macOS){macProjection(source,portSource,projected);continue;}
    if(projected!==null){assert.equal(projected,portSource,'actual projected drawing source must match the reviewed manifest');continue;}
    for(const input of [source,portSource]){
      const results=probe(input); for(const result of results){assert(result.pass,JSON.stringify(result));count++;}
    }
  }
  if(projected!==null){for(const result of probe(projected)){assert(result.pass,JSON.stringify(result));count++;}}
  console.log(count+' drawing history groups passed (model only, mock Canvas)');
}
