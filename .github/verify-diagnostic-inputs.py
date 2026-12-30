"""Functional regression for the effective DiagnoseMaskierungTest fixture on a disposable runner."""
import hashlib,os,subprocess as sp,sys,time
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
before=sp.check_output(['git','show','HEAD^:magnolie-notes/app/build.gradle.kts'])
assert sha(before)=='e3bb9d1462a48e77bf60d061571bced14d814936b97fa30e3cf89c928e5b0894'
assert sha(after)=='86455c69971698c7f0272083165e2ed4647ae18c5766b4ed3c744f56bae7afd1'
folder=Path('app/build/test-results/testReleaseUnitTest')
xml=folder/('TEST-'+test+'.xml')
assert not folder.exists()
def trace():
    if not xml.exists():return None
    return (xml.stat().st_mtime_ns,sha(xml.read_bytes()))
def run(label,state):
    prior=trace()
    start=time.monotonic()
    cmd=['bash','gradlew','--console=plain','--daemon','--no-parallel','--max-workers=1',
         '--no-build-cache','--no-configuration-cache','--dependency-verification','strict',
         '-PmagnolieFdroid=true',':app:testReleaseUnitTest','--tests',test]
    r=sp.run(cmd,stdout=sp.PIPE,stderr=sp.STDOUT,timeout=960 if prior is None else 210)
    lines=r.stdout.decode(errors='replace').splitlines()
    task='> Task :app:testReleaseUnitTest'
    seen=[line for line in lines if line==task or line.startswith(task+' ')]
    print('FIXTURE899',label,state,'exit',r.returncode,'tasks',seen,'seconds',round(time.monotonic()-start,3),flush=True)
    if r.returncode and state!='missing':
        for line in lines:
            if line.startswith(('e: ','FAILURE:','Execution failed for task','* What went wrong:')):print(line[:240])
    assert r.returncode==(1 if state=='missing' else 0)
    if state=='missing':assert seen in ([task+' FAILED'],[task,task+' FAILED'])
    else:assert seen==[task+{'run':'','cached':' UP-TO-DATE'}[state]]
    assert not list(Path('app/build').rglob('*.apk'))
    assert set(folder.glob('*.xml'))=={xml}
    if state=='cached':assert prior and trace()==prior
    else:assert prior is None or trace()[0]>prior[0]
    suite=ET.parse(xml).getroot()
    assert suite.get('name')==test and suite.get('tests')=='1'
    assert suite.get('skipped')==suite.get('errors')=='0'
    case,=suite.findall('testcase')
    assert case.get('name')==method and case.get('classname')==test
    if state=='missing':
        failure,=case.findall('failure')
        assert suite.get('failures')=='1' and failure.get('type')=='java.util.NoSuchElementException'
    else:assert suite.get('failures')=='0' and not list(case)
    assert sha(source.read_bytes())=='f17b935312f16a9634e916c5154e49a5b372f78c80d75b08d522aa099e5b403e'
newdir=not fallback.parent.exists()
try:
    script.write_bytes(before)
    run('prior-baseline','run')
    run('prior-repeat','cached')
    primary.write_bytes(raw+b'\n')
    run('prior-stale','cached')
    primary.write_bytes(raw)
    script.write_bytes(after)
    run('fixed-baseline','run')
    run('fixed-repeat','cached')
    primary.write_bytes(raw+b'\n')
    run('primary-changed','run')
    fallback.parent.mkdir(exist_ok=True)
    fallback.write_bytes(raw)
    run('fallback-added','run')
    primary.unlink()
    run('fallback-selected','run')
    fallback.write_bytes(raw+b'\n')
    run('fallback-changed','run')
    primary.write_bytes(fallback.read_bytes())
    run('primary-back-identical','run')
    primary.unlink()
    run('primary-gone-identical','run')
    fallback.unlink()
    run('both-gone','missing')
    primary.write_bytes(raw)
    run('recovered','run')
    run('stable','cached')
finally:
    primary.write_bytes(raw)
    fallback.unlink(missing_ok=True)
    if newdir and fallback.parent.exists():fallback.parent.rmdir()
    script.write_bytes(after)
    sp.run(['bash','gradlew','--stop'],check=True,timeout=45)
assert not os.path.lexists(fallback) and primary.read_bytes()==raw and script.read_bytes()==after
sp.run(['git','diff','--exit-code','--quiet'],check=True,cwd=root)
print('FIXTURE899 PASS 14 phases, no APK')
