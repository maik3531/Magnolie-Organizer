// Refs #923: independent control-flow test for PR #1191, not a package/compiler acceptance.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const cp = require('node:child_process');
const crypto = require('node:crypto');
const gitBlob = p => { const b=fs.readFileSync(p); return crypto.createHash('sha1').update(`blob ${b.length}\0`).update(b).digest('hex'); };
const checker=path.resolve(process.argv[2]), list=path.resolve(process.argv[3]);
assert.equal(gitBlob(checker),'487f58b9f0777075ee42695bff8ba845338567bd');
assert.equal(gitBlob(list),'2d4fdc5cb25f99b81004a287cb9500845c9a1500');
const {verifyPackageCatalogs}=require(checker);
const langs=fs.readFileSync(list,'utf8').trim().split(/\s+/), all=['en',...langs];
const boot=['index.html','i18n.js','i18n-start.js'];
const realExec=cp.execFileSync, realTmp=os.tmpdir;
const fingerprint = root => {
  const out={}; function walk(p){for(const e of fs.readdirSync(p,{withFileTypes:true}).sort((a,b)=>a.name.localeCompare(b.name))){const f=path.join(p,e.name);if(e.isDirectory())walk(f);else out[path.relative(root,f)]=crypto.createHash('sha256').update(fs.readFileSync(f)).digest('hex');}} walk(root);return out;
};
const results=[];
function test(name, {linguas=langs.join('\n'),failAt=0,omitAt=0,missingBoot=false,staleAt=0,extra=false,want=null,count=39}={}){
  const dir=fs.mkdtempSync(path.join(realTmp(),'magnolie-1191-probe-'));
  try{
    const source=path.join(dir,'source tree'), prefix=path.join(dir,'package tree'), stage=path.join(dir,'scratch');fs.mkdirSync(stage);
    const web=path.join(prefix,'share/magnolie-handbuch/web');
    const put=(p,s)=>{fs.mkdirSync(path.dirname(p),{recursive:true});fs.writeFileSync(p,s);};
    put(path.join(source,'po/LINGUAS'),linguas);
    const po=l=>path.join(source,l==='en'?'po/english/protected.po':`po/${l}.po`);
    const installed=(l,kind)=>kind==='mo'?path.join(prefix,`share/locale/${l}/LC_MESSAGES/magnolie-handbuch.mo`):path.join(web,`i18n/${l}.js`);
    for(const l of all){put(po(l),`fixture ${l}\n`);put(installed(l,'js'),`js ${l}\n`);if(l!=='en')put(installed(l,'mo'),`mo ${l}\n`);}
    for(const b of boot){put(path.join(source,'web',b),b);put(path.join(web,b),b);}
    if(missingBoot)fs.unlinkSync(path.join(web,'i18n-start.js'));
    if(staleAt){const l=staleAt<=19?langs[staleAt-1]:all[staleAt-20];put(installed(l,staleAt<=19?'mo':'js'),'stale');}
    if(extra)put(path.join(web,'i18n','extra-fixture.js'),'extra');
    const before=fingerprint(dir);let calls=0;
    os.tmpdir=()=>stage;
    cp.execFileSync=(cmd,args)=>{
      calls++;const kind=calls<=19?'mo':'js', l=kind==='mo'?langs[calls-1]:all[calls-20];
      assert.equal(cmd,kind==='mo'?'msgfmt':'python3');
      const out=kind==='mo'?args[3]:args[4];
      assert.equal(path.basename(out),`${l}.${kind}`);
      assert.equal(path.dirname(path.dirname(out)),stage);
      assert.equal(kind==='mo'?args[4]:args[3],po(l));
      assert.equal(fs.readFileSync(po(l),'utf8'),`fixture ${l}\n`);
      if(kind==='mo')assert.deepEqual(args.slice(0,3),['--check','--check-format','-o']);
      else assert.deepEqual(args.slice(0,3),['-B',path.join(source,'werkzeuge/po_zu_js.py'),l]);
      if(calls===failAt)throw new Error(`synthetic compiler failure ${calls}`);
      if(calls!==omitAt)put(out,`${kind} ${l}\n`);
    };
    if(want)assert.throws(()=>verifyPackageCatalogs({sourceRoot:source,prefix}),want);
    else{const r=verifyPackageCatalogs({sourceRoot:source,prefix});assert.deepEqual(r.languages,langs);assert.deepEqual(r.jsLanguages,all);assert.equal(r.sourceFiles.length,26);assert.equal(new Set(r.sourceFiles).size,26);assert.ok(r.sourceFiles.includes('po/english/protected.po'));assert.ok(!r.sourceFiles.includes('po/en.po'));}
    assert.equal(calls,count);assert.deepEqual(fs.readdirSync(stage),[]);assert.deepEqual(fingerprint(dir),before);
    results.push({name,pass:true,calls});
  }catch(e){results.push({name,pass:false,error:e.stack});}finally{cp.execFileSync=realExec;os.tmpdir=realTmp;fs.rmSync(dir,{recursive:true,force:true});}
}
test('canonical language list and compiler argument binding');
test('whitespace around canonical identifiers',{linguas:' \n'+langs.join('\t  ')+'\n ',count:39});
for(const [name,linguas] of [['empty','  \n'],['duplicate','de de'],['english','de en'],['traversal','de ../x'],['absolute','de /tmp/x'],['leading hyphen','de -x'],['punctuation','de zh.CN'],['leading number','de 1xx']])test('reject '+name+' before any compiler',{linguas,want:/unique non-English/,count:0});
test('missing boot before any compiler',{missingBoot:true,want:/does not contain web\/i18n-start.js/,count:0});
for(const n of [1,19,20,39])test('compiler failure propagates and scratch removed at '+n,{failAt:n,want:/synthetic compiler failure/,count:n});
for(const n of [1,20,39])test('successful compiler without output rejected and scratch removed at '+n,{omitAt:n,want:/ENOENT/,count:n});
for(const n of [1,20,39])test('stale output rejected and scratch removed at '+n,{staleAt:n,want:/contains stale/,count:n});
test('known limitation: extra JS not rejected by this PR alone',{extra:true});
console.log(JSON.stringify({node:process.version,checker:gitBlob(checker),list:gitBlob(list),passed:results.filter(x=>x.pass).length,total:results.length,results},null,2));
if(results.some(x=>!x.pass))process.exitCode=1;
