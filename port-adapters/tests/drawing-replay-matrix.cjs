// Lifecycle/guard tests only. Fake pixels do not prove native canvas rendering.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
module.exports=function run() {
 const source=fs.readFileSync(path.join(__dirname,'domain-scenarios.js'),'utf8');
 const block=source.slice(source.indexOf('  function drawingReplayDiff('),source.indexOf('  async function drawingProof()'));
 assert(block.includes('function drawingReplayMatrix('));
 // Bound the guards to drawingProof and stop at its first save, even if a later save exists.
 const proof=source.match(/  async function drawingProof\(\) \{([\s\S]*?)^  \}/m);
 assert(proof,'Missing drawingProof body');
 const save=proof[1].search(/\bsave\s*\(/);
 assert(save>=0 && /\bawait\s+$/.test(proof[1].slice(0,save)));
 assert.match(proof[1].slice(save),/^save\s*\(\s*\)\s*;/);
 let pending=proof[1].slice(0,save);
 for(const guard of [
  /if\(afterRedo\.png!==after\)\s*\{\s*try\s*\{window\.__domainReplayDiagnostics\.matrix=drawingReplayMatrix\([^;]+;\s*\}\s*catch\(error\)\s*\{window\.__domainReplayDiagnostics\.matrix=\{error:[^;]+;\s*\}\s*\}/,
  /assert\(afterRedo\.png===after,'Drawing Redo did not restore rendered pixels'\);/,
  /assert\(freshRedo,/,
  /for\(const phase of \['redo','freshRedo'\]\)\s*\{/,
  /for\(const \[check,equal\] of Object\.entries\(replay458\[phase\]\)\)\s*assert\(equal,[^;]+;\s*\}/
 ]) {
  const match=guard.exec(pending);
  assert(match,`Missing or out-of-order drawingProof guard before save: ${guard}`);
  pending=pending.slice(match.index+match[0].length);
 }
 let count=2;
 function execute({failure=false,failAt=1,points=3,mutate=false,width=2,height=2,budgetPixels=null}={}) {
  const nodes=[],controllers=[],book={unknown:{keep:'exact'},drawing:'actual native book'},initial=JSON.stringify(book);
  const fixture={version:4,width,height,autoSize:true,strokes:[{tool:'pen',color:'#1d2433',width:4,points:Array.isArray(points)?points:Array.from({length:points},(_,i)=>[i/(points||1),.5,1]),renderVersion:4}]};
  let reads=0;
  const document={createElement(){const node={width:0,height:0,style:{},toDataURL(){return 'data:image/png;base64,synthetic';},setAttribute(){},remove(){this.removed=true;},getContext(){return {getImageData(){reads++;if(failure&&reads===failAt)throw Error('synthetic read failure');return {data:new Uint8ClampedArray(16)};},drawImage(){}}}};nodes.push(node);return node;},body:{append(node){node.attached=true;}}};
  const engine={render(node){node.width=width;node.height=height;},attach(node,sheet){node.width=width;node.height=height;let saved;
   const controller={setTool(){},setWidth(){},setColor(){},begin(...p){sheet.strokes=[{...fixture.strokes[0],points:[p]}];},move(...p){sheet.strokes[0].points.push(p);},finish(){},undo(){saved=sheet.strokes;sheet.strokes=[];},redo(){sheet.strokes=saved;if(mutate)book.drawing='corrupted';},destroy(){this.destroyed=true;}};
   controllers.push(controller);return controller;}};
  const context={T:{daten:()=>book},clone:value=>JSON.parse(JSON.stringify(value)),assert:(value,message)=>{if(!value)throw Error(message);},document,MagnolieZeichnen:engine,performance:{now:()=>0},TextEncoder,Uint8ClampedArray,$:()=>({getBoundingClientRect:()=>({left:1,top:2,width:2,height:2})})};
  vm.createContext(context);vm.runInContext((budgetPixels===null?block:block.replace('readbackLimitPixels=4000000',`readbackLimitPixels=${budgetPixels}`))+'\nthis.matrix=drawingReplayMatrix;',context);
  const result=context.matrix(new Uint8ClampedArray(16),new Uint8ClampedArray(16),fixture);
  return {result,nodes,controllers,reads,bookUnchanged:initial===JSON.stringify(book)};
 }
 const good=execute();assert.equal(good.result.bookUnchanged,true);assert.equal(good.result.fixtureUnchanged,true);
 assert.equal(Object.keys(good.result.comparisons).length,13);assert(good.nodes.every(node=>node.removed));assert(good.controllers.every(controller=>controller.destroyed));
 assert.equal(good.nodes.filter(node=>node.attached).length,1);assert.equal(good.bookUnchanged,true);count++;
 assert.deepEqual(JSON.parse(JSON.stringify(good.result.readback)),{unit:'pixels',limit:4000000,used:72,reads:18,nativeReadsReserved:5});
 assert.equal(good.result.readbackSequences.pngOnly.pngReads,6);assert.equal(good.result.readbackSequences.pngOnly.rgbaReads,0);
 assert.equal(good.result.readbackSequences.getImageDataBeforeEachPNG.rgbaReads,6);count++;
 const android=execute({width:794,height:236});assert(!android.result.error,android.result.error);assert.equal(android.result.readback.used,3372912);count++;
 // #458 isolated synthetic gesture, Android API 34 / WebView 113 (20261230T051015, beforeUndo).
 const tabletPoints=[
  [0.1982364430147059,0.4492753623188406,1],
  [0.2211224724264706,0.4492753623188406,1],
  [0.2344582950367647,0.4492753623188406,1],
  [0.25948701746323527,0.4492753623188406,1],
  [0.28517348345588234,0.4492753623188406,1],
  [0.3042738970588235,0.4492753623188406,1],
  [0.32864200367647056,0.4492753623188406,1],
  [0.3497156479779412,0.4492753623188406,1],
  [0.3747443704044118,0.4492753623188406,1],
  [0.3958208869485294,0.4492753623188406,1],
  [0.41952837775735297,0.4492753623188406,1],
  [0.7514705882352941,0.4492753623188406,1]
 ];
 assert.equal(tabletPoints.length,12);
 const tablet=execute({width:684,height:280,points:tabletPoints});
 assert(!tablet.result.error,tablet.result.error);assert.equal(tablet.result.fixtureUnchanged,true);
 assert.equal(tablet.reads,13);assert.equal(Object.keys(tablet.result.comparisons).length,13);
 assert.deepEqual(JSON.parse(JSON.stringify(tablet.result.readback)),{unit:'pixels',limit:4000000,used:3447360,reads:18,nativeReadsReserved:5});count++;
 for(const [width,height] of [[795,236],[793,236],[794,235],[540,237],[683,280],[685,280],[684,279],[684,281]]) {const rejected=execute({width,height});assert.match(rejected.result.error,/approved pen fixture bounds/);assert.equal(rejected.reads,0);}count++;
 const budget=execute({budgetPixels:40});assert.match(budget.result.error,/readback pixel budget exceeded/);assert(budget.result.readback.used<=40);assert(budget.nodes.every(node=>node.removed));assert(budget.controllers.every(controller=>controller.destroyed));count++;
 const failed=execute({failure:true});assert.match(failed.result.error,/synthetic read failure/);assert.equal(failed.result.bookUnchanged,true);assert(failed.nodes.every(node=>node.removed));count++;
 const late=execute({failure:true,failAt:7});assert.match(late.result.error,/synthetic read failure/);assert.equal(late.controllers.length,2);assert(late.controllers.every(controller=>controller.destroyed));assert(late.nodes.every(node=>node.removed));count++;
 const oversized=execute({points:26});assert.match(oversized.result.error,/approved pen fixture bounds/);assert.equal(oversized.nodes.length,0);assert.equal(oversized.reads,0);count++;
 const mutated=execute({mutate:true});assert.equal(mutated.result.bookUnchanged,false);assert(mutated.nodes.every(node=>node.removed));assert(mutated.controllers.every(controller=>controller.destroyed));count++;
 return count;
};
if(require.main===module)console.log(`Drawing matrix lifecycle/guard checks: ${module.exports()} passed; native rendering not claimed.`);
