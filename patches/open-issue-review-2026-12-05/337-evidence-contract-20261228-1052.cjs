// Isolierter Review-Referenzvertrag, KEIN Produktcode und keine Dateiautorität.
function candidate(expected,evidence) {
  // Review-only pure reference. The caller must independently verify original,
  // authorization, model allowlist and sampling plan. No filesystem authority.
  const hash=v=>typeof v==="string"&&/^[a-f0-9]{64}$/.test(v);
  if(!expected||!evidence||expected.policyApproved!==true||expected.originalVerified!==true||expected.active!==true) return "unknown";
  const keys=["originalSha256","weightsSha256","preprocessingSha256","policySha256"];
  if(keys.some(k=>!hash(expected[k])||expected[k]!==evidence[k])) return "unknown";
  if(expected.kind!==evidence.kind||!["photo","video"].includes(expected.kind)||evidence.status!=="complete") return "unknown";
  const plan=expected.presentationTimesMs, samples=evidence.samples;
  if(!Array.isArray(plan)||!Array.isArray(samples)||plan.length!==samples.length||!plan.length) return "unknown";
  if(expected.kind==="photo"&&(plan.length!==1||plan[0]!==0))return "unknown";
  if(expected.kind==="video"&&(plan.length<2||!Number.isSafeInteger(expected.durationMs)||expected.durationMs<=0||expected.durationMs!==evidence.durationMs))return "unknown";
  let result=null;
  for(let i=0;i<plan.length;i++){
    const t=plan[i],s=samples[i];
    if(!Number.isSafeInteger(t)||t<0||(i>0&&t<=plan[i-1])||(expected.kind==="video"&&t>=expected.durationMs))return "unknown";
    if(!s||s.timeMs!==t||!["recording","graphic"].includes(s.label))return "unknown";
    if(result!==null&&result!==s.label)return "unknown";
    result=s.label;
  }
  return result??"unknown";
}
function runTests(){
  const base={policyApproved:true,originalVerified:true,active:true,originalSha256:"a".repeat(64),weightsSha256:"b".repeat(64),preprocessingSha256:"c".repeat(64),policySha256:"d".repeat(64),kind:"video",durationMs:1000,presentationTimesMs:[0,300,800]};
  const ev={originalSha256:base.originalSha256,weightsSha256:base.weightsSha256,preprocessingSha256:base.preprocessingSha256,policySha256:base.policySha256,kind:"video",durationMs:1000,status:"complete",samples:[0,300,800].map(timeMs=>({timeMs,label:"recording"}))};
  const rows=[];
  const check=(name,expectedValue,mutate)=>{const a=JSON.parse(JSON.stringify(base)),b=JSON.parse(JSON.stringify(ev));if(mutate)mutate(a,b);const actual=candidate(a,b);rows.push({name,expected:expectedValue,actual,pass:actual===expectedValue});};
  check("video unanimous recording","recording");
  check("video unanimous graphic","graphic",(_,b)=>b.samples.forEach(s=>s.label="graphic"));
  check("photo recording","recording",(a,b)=>{a.kind=b.kind="photo";a.presentationTimesMs=[0];b.samples=b.samples.slice(0,1)});
  check("photo graphic","graphic",(a,b)=>{a.kind=b.kind="photo";a.presentationTimesMs=[0];b.samples=[{timeMs:0,label:"graphic"}]});
  for(const key of ["originalSha256","weightsSha256","preprocessingSha256","policySha256"]){
    check("different "+key,"unknown",(_,b)=>b[key]="e".repeat(64));
    check("missing "+key,"unknown",(_,b)=>delete b[key]);
    check("invalid matching "+key,"unknown",(a,b)=>a[key]=b[key]="bad");
  }
  for(const key of ["policyApproved","originalVerified","active"]){
    check("false "+key,"unknown",a=>a[key]=false);
    check("string "+key,"unknown",a=>a[key]="true");
  }
  for(const status of ["partial","timeout","cancelled","decoder-error","unknown",null])check("status "+status,"unknown",(_,b)=>b.status=status);
  check("kind mismatch","unknown",(_,b)=>b.kind="photo");
  check("unsupported animation","unknown",(a,b)=>a.kind=b.kind="animation");
  check("duration mismatch","unknown",(_,b)=>b.durationMs=900);
  check("zero duration","unknown",(a,b)=>a.durationMs=b.durationMs=0);
  check("noninteger duration","unknown",(a,b)=>a.durationMs=b.durationMs=999.5);
  check("only first video frame","unknown",(a,b)=>{a.presentationTimesMs=[0];b.samples=b.samples.slice(0,1)});
  check("missing sample","unknown",(_,b)=>b.samples.pop());
  check("extra sample","unknown",(_,b)=>b.samples.push({timeMs:900,label:"recording"}));
  check("duplicated sample","unknown",(_,b)=>b.samples[1]=b.samples[0]);
  check("duplicated planned time","unknown",(a,b)=>{a.presentationTimesMs[1]=0;b.samples[1].timeMs=0});
  check("reordered plan","unknown",(a,b)=>{a.presentationTimesMs=[300,0,800];b.samples=[b.samples[1],b.samples[0],b.samples[2]]});
  check("negative sample","unknown",(a,b)=>{a.presentationTimesMs[0]=-1;b.samples[0].timeMs=-1});
  check("sample at end","unknown",(a,b)=>{a.presentationTimesMs[2]=1000;b.samples[2].timeMs=1000});
  check("mismatching timestamp","unknown",(_,b)=>b.samples[2].timeMs=799);
  check("mixed last frame","unknown",(_,b)=>b.samples[2].label="graphic");
  check("unknown first frame","unknown",(_,b)=>b.samples[0].label="unknown");
  check("unrecognized label","unknown",(_,b)=>b.samples[0].label="photo");
  check("null sample","unknown",(_,b)=>b.samples[1]=null);
  check("malformed samples","unknown",(_,b)=>b.samples={});
  check("photo multiple samples","unknown",(a,b)=>a.kind=b.kind="photo");
  check("photo time nonzero","unknown",(a,b)=>{a.kind=b.kind="photo";a.presentationTimesMs=[1];b.samples=[{timeMs:1,label:"recording"}]});
  return rows;
}
const rows=runTests(); process.stdout.write(JSON.stringify(rows,null,2)+'\n'); if(rows.some(r=>!r.pass)) process.exitCode=1;
