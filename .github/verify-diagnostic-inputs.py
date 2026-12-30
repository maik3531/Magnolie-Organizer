"""Functional regression for the effective DiagnoseMaskierungTest fixture on a disposable runner."""
import hashlib,os,re,subprocess as sp,sys,time
from pathlib import Path
import xml.etree.ElementTree as ET
assert __debug__ and sys.flags.isolated and sys.dont_write_bytecode
assert os.getenv('GITHUB_ACTIONS')=='true' and os.getenv('RUNNER_ENVIRONMENT')=='github-hosted'
root=Path(os.environ['GITHUB_WORKSPACE'])
assert Path.cwd()==root/'magnolie-notes'
test='io.gitlab.maik3531.magnolienotes.DiagnoseMaskierungTest'
method='sharedVectorsMaskCredentialsAndContactsWithoutLosingTechnicalContext'
primary=root/'contracts/diagnostics-redaction-v1.json'
fallback=Path('contracts/diagnostics-redaction-v1.json')
script=Path('app/build.gradle.kts')
source=Path('app/src/test/java')/(test.replace('.','/')+'.kt')
def sha(b):return hashlib.sha256(b).hexdigest()
raw=primary.read_bytes()
assert sha(raw)=='13692c0ce390c1c96b007dae24b71d95d41f48d0a325e37d71d3c13085e6b36d'
assert sha(source.read_bytes())=='f17b935312f16a9634e916c5154e49a5b372f78c80d75b08d522aa099e5b403e'
assert not os.path.lexists(fallback) and not fallback.parent.is_symlink()
assert not primary.is_symlink() and not script.is_symlink()
after=script.read_bytes()
before=sp.check_output(['git','show','HEAD^^:magnolie-notes/app/build.gradle.kts'],stderr=sp.DEVNULL)
assert sha(before)=='e3bb9d1462a48e77bf60d061571bced14d814936b97fa30e3cf89c928e5b0894'
assert sha(after)=='86455c69971698c7f0272083165e2ed4647ae18c5766b4ed3c744f56bae7afd1'
folder=Path('app/build/test-results/testReleaseUnitTest')
xml=folder/('TEST-'+test+'.xml')
assert not folder.exists()
def trace():
    if not xml.exists():return None
    return (xml.stat().st_mtime_ns,sha(xml.read_bytes()))

# Never echo Gradle lines, exception messages, arbitrary XML attributes or traceback text.
allowed=set('''NoSuchElementException FileNotFoundException AccessDeniedException IOException
    AssertionError ComparisonFailure IllegalArgumentException IllegalStateException
    NullPointerException JsonDecodingException SerializationException StackOverflowError
    PatternSyntaxException InitializationError ClassNotFoundException NoClassDefFoundError
    UnsupportedClassVersionError ExceptionInInitializerError OutOfMemoryError
    TestSuiteExecutionException TestExecutionException GradleException WorkerExecutionException
    TaskExecutionException ExecException ResolveException TimeoutException'''.split())
def markers(label,prior,lines):
    kinds=set()
    def record(name):
        simple=name.rsplit('.',1)[-1]
        kinds.add(simple if simple in allowed else 'other')
    event=test.rsplit('.',1)[-1]+' > '+method+' '
    ran=any(line in (event+'PASSED',event+'FAILED') for line in lines)
    for line in lines:
        m=re.match(r'^\s*(?:Caused by: )?((?:[\w$]+\.)*[\w$]+(?:Exception|Error))(?=:| at |$)',line)
        if m:record(m[1])
    stages = {"no-match":"No tests found", "empty":"Declared test gate must run",
              "input":"input file", "missing-input":"does not exist",
              "worker":"Could not start Gradle Test Executor", "runner":"Could not complete execution",
              "report":"Could not write XML", "failed-tests":"There were failing tests",
              "dependencies":"Could not resolve", "verification":"Dependency verification failed",
              "crash":"Gradle build daemon disappeared", "nonzero":"finished with non-zero exit value"}
    print("DIAG899 categories",sorted(k for k,v in stages.items() if any(v in line for line in lines)),flush=True)
    counts=['?']*3
    matched=False
    reports=list(folder.glob('*.xml'))
    for report in reports[:8]:
        try:
            if report.is_symlink() or report.stat().st_size>8_000_000:continue
            suite=ET.parse(report).getroot()
            fresh=prior is None or report.stat().st_mtime_ns>prior[0]
            if not fresh:continue
            for node in suite.iter():
                if node.tag in ('failure','error'):record(node.get('type',''))
            if report==xml and suite.get('name')==test:
                matched=True
                counts=[v if re.fullmatch('[0-9]{1,6}',v) else '?' for v in
                        (suite.get(k,'') for k in ('tests','failures','errors'))]
                ran=ran or any(c.get('classname')==test and c.get('name')==method
                               and c.find('skipped') is None for c in suite.findall('testcase'))
        except (OSError,ValueError,LookupError,ET.ParseError):continue
    print('FIXTURE899',label,'class',test if matched or ran else 'unconfirmed',
          'xml',len(reports),'tests/failures/errors','/'.join(counts),
          'methodObserved',ran,'types',sorted(kinds)[:10],flush=True)

last_report=None
def run(label,state,p,f=None):
    global last_report
    prior=last_report
    start=time.monotonic()
    cmd=['bash','gradlew','--console=plain','--daemon','--no-parallel','--max-workers=1',
         '--no-build-cache','--no-configuration-cache','--dependency-verification','strict',
         '--stacktrace','-PmagnolieFdroid=true',':app:testReleaseUnitTest','--tests',test]
    def inputs():
        assert script.read_bytes()==(before if label.startswith('prior-') else after)
        for path,expected in ((Path('../contracts')/primary.name,p),(fallback,f)):
            assert not path.parent.is_symlink() and not path.is_symlink()
            if expected is None:assert not os.path.lexists(path)
            else:assert path.is_file() and path.read_bytes()==expected
    lines=[]
    try:
        assert trace()==prior and (prior is None)==(label=='prior-baseline')
        inputs()
        try:r=sp.run(cmd,stdout=sp.PIPE,stderr=sp.STDOUT,timeout=960 if prior is None else 210)
        except sp.TimeoutExpired as e:
            lines=(e.stdout or b'').decode(errors='replace').splitlines()
            raise
        lines=r.stdout.decode(errors='replace').splitlines()
        task='> Task :app:testReleaseUnitTest'
        seen=[line for line in lines if line==task or line.startswith(task+' ')]
        safe=[s if s in (task,task+' FAILED',task+' UP-TO-DATE') else 'unexpected' for s in seen[:3]]
        print('FIXTURE899',label,state,'exit',r.returncode,'tasks',safe,'seconds',round(time.monotonic()-start,3),flush=True)
        inputs()
        assert r.returncode==(1 if state=='missing' else 0)
        if state=='missing':assert seen in ([task+' FAILED'],[task,task+' FAILED'])
        else:assert seen==[task+{'run':'','cached':' UP-TO-DATE'}[state]]
        assert not list(Path('app/build').rglob('*.apk'))
        assert set(folder.glob('*.xml'))=={xml}
        current=trace()
        if state=='cached':assert prior and current==prior
        else:assert prior is None or current[0]>prior[0]
        suite=ET.parse(xml).getroot()
        assert suite.get('name')==test and suite.get('tests')=='1'
        assert suite.get('skipped')==suite.get('errors')=='0'
        case,=suite.findall('testcase')
        assert case.get('name')==method and case.get('classname')==test
        if state=='missing':
            failure,=case.findall('failure')
            assert suite.get('failures')=='1' and failure.get('type')=='java.util.NoSuchElementException'
            assert list(case)==[failure]
        else:assert suite.get('failures')=='0' and not list(case)
        assert sha(source.read_bytes())=='f17b935312f16a9634e916c5154e49a5b372f78c80d75b08d522aa099e5b403e'
        assert current and trace()==current
        last_report=current
    except Exception:
        try:markers(label,prior,lines)
        finally:raise SystemExit(1) from None

newdir=not fallback.parent.exists()
changed=raw+b'\n'
try:
    script.write_bytes(before)
    run('prior-baseline','run',raw)
    run('prior-repeat','cached',raw)
    primary.write_bytes(changed)
    run('prior-stale','cached',changed)
    primary.write_bytes(raw)
    script.write_bytes(after)
    run('fixed-baseline','run',raw)
    run('fixed-repeat','cached',raw)
    primary.write_bytes(changed)
    run('primary-changed','run',changed)
    fallback.parent.mkdir(exist_ok=True)
    fallback.write_bytes(raw)
    run('fallback-added','run',changed,raw)
    primary.unlink()
    run('fallback-selected','run',None,raw)
    fallback.write_bytes(changed)
    run('fallback-changed','run',None,changed)
    primary.write_bytes(fallback.read_bytes())
    run('primary-back-identical','run',changed,changed)
    primary.unlink()
    run('primary-gone-identical','run',None,changed)
    fallback.unlink()
    run('both-gone','missing',None)
    primary.write_bytes(raw)
    run('recovered','run',raw)
    run('stable','cached',raw)
finally:
    primary.write_bytes(raw)
    fallback.unlink(missing_ok=True)
    if newdir and fallback.parent.exists():fallback.parent.rmdir()
    script.write_bytes(after)
    sp.run(['bash','gradlew','--stop'],check=True,timeout=45,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
assert not os.path.lexists(fallback) and primary.read_bytes()==raw and script.read_bytes()==after
sp.run(['git','diff','--exit-code','--quiet'],check=True,cwd=root,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
print('FIXTURE899 PASS 14 phases, no APK')
