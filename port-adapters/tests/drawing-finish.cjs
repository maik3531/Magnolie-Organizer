'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const {createHash}=require('node:crypto');
function macProjection(original,standard,actual) {
  const sha=text=>createHash('sha256').update(text).digest('hex');
  assert.equal(sha(original),'8a4792d1ac654a6f1c80a3f5722eacd778c67d36dbfe8c53049d81c1aaba8891','canonical drawing source');
  assert.equal(sha(standard),'370dd62209fad441c4f78fa7cba968a16c12498b336593ffc5686b1d1770dbd1','original finish/release projection');
  assert.equal(sha(actual),'535229f0a7e59b1db335124686ed04b11bcb4e1b1fdddbc8d6b497334fdcbb15','macOS drawing projection');
  const before=`    canvas.width = Math.max(1, Math.round(width * scale)); canvas.height = Math.max(1, Math.round(height * scale));
    const context = canvas.getContext("2d");`;
  const after=`    const bitmapWidth = Math.max(1, Math.round(width * scale)), bitmapHeight = Math.max(1, Math.round(height * scale));
    // Force a real size change so WebKit resets the bitmap before replay at the same dimensions.
    if (canvas.width === bitmapWidth && canvas.height === bitmapHeight) {
      canvas.width = bitmapWidth === 1 && bitmapHeight === 1 ? 2 : 1;
      canvas.height = 1;
    }
    canvas.width = bitmapWidth; canvas.height = bitmapHeight;
    const context = canvas.getContext("2d");`;
  assert.equal(standard.split(before).length,2,'one original bitmap block');
  assert.equal(actual,standard.replace(before,after),'only the macOS bitmap block changes');
}
function androidProjection(original,standard,actual) {
  const sha=text=>createHash('sha256').update(text).digest('hex');
  assert.equal(sha(original),'8a4792d1ac654a6f1c80a3f5722eacd778c67d36dbfe8c53049d81c1aaba8891','canonical drawing source');
  assert.equal(sha(standard),'370dd62209fad441c4f78fa7cba968a16c12498b336593ffc5686b1d1770dbd1','original finish/release projection');
  assert.equal(sha(actual),'5e4968fb35738edf9e9ff9b7d07d720546bc861b9dbe8b12f77620231db23582','Android drawing projection');
  const before='    const context = canvas.getContext("2d");';
  const after='    const context = canvas.getContext("2d", { willReadFrequently: true });';
  assert.equal(standard.split(before).length,2,'one original drawing context');
  assert.equal(actual,standard.replace(before,after),'only the Android drawing context options change');
}
function cli(args) {
  const [web,flag]=args;
  assert.ok(web&&!web.startsWith('--')&&(args.length===1||(args.length===2&&flag==='--macos')),
    'expected WEB_DIR [--macos]');
  return {web,macOS:flag==='--macos'};
}
module.exports=function run({web,macOS=false}) {
  const repo=path.resolve(__dirname,'../..');
  const canonical=fs.readFileSync(path.join(repo,'magnolie-organizer/web/zeichenblatt.js'),'utf8');
  const patch=JSON.parse(fs.readFileSync(path.join(repo,'port-adapters/drawing-finish-patch.json')));
  const source=fs.readFileSync(path.join(web,'zeichenblatt.js'),'utf8');
  const canonicalBase=canonical.replace(patch.releaseAfter,patch.releaseBefore);
  assert.equal(createHash('sha256').update(canonicalBase).digest('hex'),patch.canonicalSHA256);
  if(macOS)macProjection(canonical,canonical.replace(patch.before,patch.after).replace(patch.releaseBefore,patch.releaseAfter),source);
  else androidProjection(canonical,canonical.replace(patch.before,patch.after).replace(patch.releaseBefore,patch.releaseAfter),source);
  // Execute the actual Android projector validation block with read-only,
  // disposable input maps; invalid inputs must fail before generated output.
  const projector=fs.readFileSync(path.join(repo,'magnolie-organizer-android-tablet/tools/project-web.cjs'),'utf8');
  const start=projector.indexOf('const drawingPatch = '),end=projector.indexOf('// Android does not provide',start);
  assert.ok(start>=0&&end>start);
  const validate=(next,input=canonical)=>vm.runInNewContext(projector.slice(start,end),{
    buffers:new Map([[path.join(repo,'port-adapters/drawing-finish-patch.json'),Buffer.from(JSON.stringify(next))]]),
    parent:repo,path,Buffer,generated:new Map([['assets/web/zeichenblatt.js',Buffer.from(input)]]),
    sha:value=>createHash('sha256').update(value).digest('hex')
  });
  validate(patch,canonicalBase);
  validate(patch,canonicalBase.replace(patch.releaseBefore,patch.releaseAfter));
  assert.throws(()=>validate(patch,canonical+'\n// unreviewed source change'),/Canonical drawing finish anchor changed/);
  for(const invalid of [{...patch,schema:2},{...patch,canonicalSHA256:'0'.repeat(64)},{...patch,before:patch.before+' changed'},{...patch,releaseBefore:patch.releaseBefore+' changed'}])
    assert.throws(()=>validate(invalid),/Canonical drawing finish anchor changed/);
  const manifestPath=path.join(web,'../projection.json');
  if(fs.existsSync(manifestPath)) {
    const manifest=JSON.parse(fs.readFileSync(manifestPath));
    assert.equal(manifest.inputs['port-adapters/drawing-finish-patch.json'],
      createHash('sha256').update(fs.readFileSync(path.join(repo,'port-adapters/drawing-finish-patch.json'))).digest('hex'));
    assert.equal(manifest.outputs['assets/web/zeichenblatt.js'],createHash('sha256').update(source).digest('hex'));
  }
  const defaults=()=>({globalCompositeOperation:'source-over',globalAlpha:1,lineWidth:1});
  function canvas() {
    let state=defaults(),stack=[],width=0,height=0;
    const value={style:{},trace:[],resets:0,handlers:{},addEventListener(name,handler){this.handlers[name]=handler;},removeEventListener(name){delete this.handlers[name];},focus(){},setPointerCapture(){},getBoundingClientRect(){return {left:0,top:0,width:100,height:100};}};
    // Unlike trace, this optional log survives bitmap resets during completion.
    const record=(...entry)=>value.completion?.push(entry);
    const context={};
    for(const name of ['save','restore','clearRect','setTransform','beginPath','arc','fill','moveTo','lineTo','stroke','closePath','bezierCurveTo','drawImage']) {
      context[name]=(...args)=>{
        record(name);
        if(name==='save')stack.push({...state});
        else if(name==='restore')state=stack.pop()||defaults();
        value.trace.push([name,args.map(arg=>typeof arg==='object'?'canvas':arg),{...state}]);
      };
    }
    for(const key of ['globalCompositeOperation','globalAlpha','lineWidth','strokeStyle','fillStyle','lineCap','lineJoin'])
      Object.defineProperty(context,key,{get:()=>state[key],set:v=>{state[key]=v;}});
    const reset=()=>{value.trace=[];state=defaults();stack=[];};
    Object.defineProperties(value,{width:{get:()=>width,set:v=>{record('width',v);width=v;value.resets++;reset();}},height:{get:()=>height,set:v=>{record('height',v);height=v;reset();}}});
    value.getContext=()=>context;return value;
  }
  const sandbox={window:{addEventListener(){},removeEventListener(){}},document:{createElement:canvas}};
  vm.runInNewContext(source,sandbox,{filename:'projected-zeichenblatt.js'});
  const drawing=sandbox.window.MagnolieZeichnen;
  for(const tool of ['pen','eraser','highlighter','quill','brush','rectangle','ellipse','triangle','line','fill']) {
    const target=canvas(),sheet={version:4,width:540,height:236,autoSize:false,strokes:[]};let notifications=0;
    let firstContext;
    if(!macOS) {
      const getContext=target.getContext;
      target.getContext=(...args)=>{
        if(!firstContext)firstContext=args.map((arg,i)=>i===1?{...arg}:arg);
        return getContext(...args);
      };
    }
    const editor=drawing.attach(target,sheet,()=>notifications++);
    if(!macOS)assert.deepEqual(firstContext,['2d',{willReadFrequently:true}],tool+': first Android target context');
    editor.setTool(tool);editor.begin(.2,.3,.7);editor.move(.4,.5,.8);editor.move(.6,.4,.9);
    const model=JSON.stringify(sheet),notified=notifications,resets=target.resets;
    if(macOS) {
      assert.deepEqual([target.width,target.height],[540,236]);
      target.completion=[];
    }
    editor.finish();
    if(macOS)assert.equal(target.resets,resets+2,tool+': temporary and final width writes');
    else assert.equal(target.resets,resets+1,tool+': exactly one canonical render at completion');
    assert.equal(JSON.stringify(sheet),model,tool+': completion preserves all model fields and precision');
    assert.equal(notifications,notified,tool+': completion adds no save notification');
    const direct=canvas();drawing.render(direct,sheet);
    if(macOS) {
      assert.equal(direct.trace.filter(([name])=>name==='clearRect').length,1);
      assert.deepEqual(target.completion,[['width',1],['height',1],['width',540],['height',236],
        ...direct.trace.map(([name])=>[name])],tool+': exact resize sequence then one full replay');
      target.completion=[];
    }
    assert.deepEqual(target.trace,direct.trace,tool+': completed primitive commands match direct replay');
    if(tool==='eraser')assert.ok(target.trace.some(x=>x[0]==='stroke'&&x[2].globalCompositeOperation==='destination-out'));
    const completed=target.resets;editor.finish();editor.finish();
    assert.equal(target.resets,completed,tool+': repeated idle finish does not repaint');
    if(macOS) {
      assert.deepEqual(target.completion,[],tool+': idle finish issues no canvas commands');
      delete target.completion;
    }
    editor.undo();assert.equal(sheet.strokes.length,0);editor.redo();
    assert.equal(JSON.stringify(sheet),model,tool+': Undo/Redo retains exact stroke');
    assert.deepEqual(target.trace,direct.trace,tool+': Redo uses identical primitive commands');
    editor.destroy();assert.equal(JSON.stringify(sheet),model);
  }
  for (const tool of ['pen','quill','brush','highlighter','eraser','line','rectangle','ellipse','triangle','fill']) {
    const target=canvas(),sheet={version:4,width:100,height:100,autoSize:false,strokes:[]};
    const editor=drawing.attach(target,sheet,()=>{});editor.setTool(tool);
    const event=(x,buttons,pointerId=1,pointerType='touch',pressure=1)=>({clientX:x,clientY:50,buttons,button:0,pointerId,pointerType,pressure,preventDefault(){}});
    target.handlers.pointerdown(event(20,1));target.handlers.pointermove(event(40,1));
    target.handlers.pointerup(event(90,0,2));assert.equal(sheet.strokes[0].points.at(-1)[0],.4,'foreign release ignored');
    target.handlers.pointerup(event(90,0));assert.equal(sheet.strokes[0].points.at(-1)[0],.9,tool+': terminal endpoint retained');
    const retained=JSON.stringify(sheet);target.handlers.pointerup(event(95,0));assert.equal(JSON.stringify(sheet),retained);
    editor.undo();assert.equal(sheet.strokes.length,0);editor.redo();assert.equal(JSON.stringify(sheet),retained);editor.destroy();
  }
  for(const termination of ['pointercancel','lostpointercapture']) {
    const target=canvas(),sheet={version:4,width:100,height:100,autoSize:false,strokes:[]};const editor=drawing.attach(target,sheet,()=>{});
    const event=x=>({clientX:x,clientY:50,buttons:1,button:0,pointerId:1,pointerType:'pen',pressure:.7,preventDefault(){}});
    target.handlers.pointerdown(event(20));target.handlers.pointermove(event(40));target.handlers[termination](event(90));
    target.handlers.pointerup({...event(95),buttons:0,pressure:0});assert.equal(sheet.strokes[0].points.at(-1)[0],.4,'cancel must not invent endpoint');editor.destroy();
  }
  for(const includesCurrent of [false,true]) {
    const target=canvas(),sheet={version:4,width:100,height:100,autoSize:false,strokes:[]};const editor=drawing.attach(target,sheet,()=>{});
    const event=(x,buttons,pointerId=1)=>({clientX:x,clientY:50,buttons,button:0,pointerId,pointerType:'touch',pressure:1,preventDefault(){}});
    target.handlers.pointerdown(event(20,1));target.handlers.pointermove(event(40,1));
    const up=event(90,0);up.getCoalescedEvents=()=>[event(99,0,2),event(60,0),...(includesCurrent?[event(90,0)]:[])];
    target.handlers.pointerup(up);
    assert.deepEqual(JSON.parse(JSON.stringify(sheet.strokes[0].points.map(point=>point[0]))),[.2,.4,.6,.9],
      'foreign coalesced samples are ignored and current release is always included exactly once');editor.destroy();
  }
  { const target=canvas(),sheet={version:4,width:100,height:100,autoSize:false,strokes:[]};const editor=drawing.attach(target,sheet,()=>{});
    const event=(x,buttons)=>({clientX:x,clientY:50,buttons,button:0,pointerId:1,pointerType:'touch',pressure:1,preventDefault(){}});
    target.handlers.pointerdown(event(20,1));target.handlers.pointerup(event(20,0));assert.equal(sheet.strokes[0].points.length,1);
    editor.destroy(); }
  { const target=canvas(),sheet={version:4,width:100,height:100,autoSize:false,strokes:[]};const editor=drawing.attach(target,sheet,()=>{});
    const event=(x,buttons)=>({clientX:x,clientY:50,buttons,button:0,pointerId:1,pointerType:'touch',pressure:1,preventDefault(){}});
    target.handlers.pointerdown(event(20,1));target.handlers.pointermove(event(40,0));target.handlers.pointerup(event(90,0));
    assert.equal(sheet.strokes[0].points.length,1,'zero-buttons motion retains cancellation behavior');editor.destroy(); }
  { const target=canvas(),sheet={version:4,width:100,height:100,autoSize:false,strokes:[]};const editor=drawing.attach(target,sheet,()=>{});
    const event=(x,buttons,pressure)=>({clientX:x,clientY:50,buttons,pressure,button:5,pointerId:1,pointerType:'pen',preventDefault(){}});
    target.handlers.pointerdown(event(20,32,.7));target.handlers.pointerup(event(90,0,0));
    assert.equal(sheet.strokes[0].tool,'eraser');assert.equal(sheet.strokes[0].points.at(-1)[0],.9);editor.destroy(); }
  { const target=canvas(),context=Object.fromEntries(['save','restore','clearRect','setTransform','beginPath','arc','fill','moveTo','lineTo','stroke','closePath','bezierCurveTo','drawImage'].map(name=>[name,()=>{}]));
    target.getContext=()=>context;
    const sheet={version:4,width:100,height:100,autoSize:false,strokes:[{tool:'pen',color:'#000000',width:4,points:Array.from({length:199999},()=>[.1,.5,1]),renderVersion:4}]};
    const errors=[],editor=drawing.attach(target,sheet,()=>{},code=>errors.push(code));
    const event=x=>({clientX:x,clientY:50,buttons:1,button:0,pointerId:1,pointerType:'touch',pressure:1,preventDefault(){}});
    target.handlers.pointerdown(event(20));const up={...event(90),buttons:0};up.getCoalescedEvents=()=>[event(60)];target.handlers.pointerup(up);
    assert.equal(sheet.strokes.reduce((sum,stroke)=>sum+stroke.points.length,0),200000);
    assert.deepEqual(errors,['drawing_limit']);editor.destroy(); }
  { const target=canvas(),sheet={version:4,width:100,height:100,autoSize:false,strokes:[]};const editor=drawing.attach(target,sheet,()=>{});
    const event=(x,buttons,pressure)=>({clientX:x,clientY:50,buttons,pressure,button:0,pointerId:1,pointerType:'pen',preventDefault(){}});
    target.handlers.pointerdown(event(20,1,.7));target.handlers.pointerup(event(90,0,0));
    assert.deepEqual(JSON.parse(JSON.stringify(sheet.strokes[0].points.at(-1))),[.9,.5,0]);editor.destroy(); }
  console.log('PASS drawing release: 10 tools, owner/coalescing/current endpoint, tap/cancel/pressure/eraser, actual200000-point limit, Undo/Redo (synthetic events/mock canvas)');
  console.log('PASS drawing completion: 10 tools, exact model/direct commands, erasure, Undo/Redo, idle-finish bounds (mock canvas; native pixels remain required)');
  return 1;
};
module.exports.cli=cli;
module.exports.macProjection=macProjection;
module.exports.androidProjection=androidProjection;
if(require.main===module)module.exports(cli(process.argv.slice(2)));
