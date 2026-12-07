"""Offline reproduction against an unpatched checkout: python 503-webcam-thread-start-probe.py /path/to/repo.
No real threads, socket, camera, audio, driver, installation or device access."""
import ast, hashlib, pathlib, re, sys, threading, time, uuid
from unittest.mock import patch

NATIVE='magnolie-organizer/bin/magnolie_phone_webcam.py'
RECEIVER='magnolie-organizer/bin/magnolie_phone_camera_receiver.py'

def source(root, path, cls, method):
    text=(root/path).read_text()
    node=next(n for n in ast.parse(text).body if isinstance(n,ast.ClassDef) and n.name==cls)
    fn=next(n for n in node.body if isinstance(n,ast.FunctionDef) and n.name==method)
    return ''.join(text.splitlines(keepends=True)[fn.lineno-1:fn.end_lineno])

root=pathlib.Path(sys.argv[1])
ni=source(root,NATIVE,'NativeWebcamSession','__init__')
nc=source(root,NATIVE,'NativeWebcamSession','close')
ri=source(root,RECEIVER,'WebcamReceiveRun','__init__')
for name,s in [('native-init',ni),('native-close',nc),('receiver-init',ri)]:
    print(name, hashlib.sha256(s.encode()).hexdigest())

def corrected(s, attr, target, label):
    block=f"        self.{attr} = threading.Thread(target=self.{target}, name='Magnolie webcam {label}', daemon=True)\n        self.{attr}.start()\n"
    assert s.count(block)==1
    return s.replace(block,'').replace('        except BaseException:\n',''.join('    '+line for line in block.splitlines(keepends=True))+'        except BaseException:\n',1)

class CleanupError(RuntimeError): pass
class StartError(RuntimeError): pass

class FakeThread:
    mode='ok'
    def __init__(self, **kw):
        if self.mode=='construct': raise StartError('thread construction failed')
        self.started=False
    def start(self):
        if self.mode=='start': raise StartError('thread start failed')
        self.started=True

class Out:
    def __init__(self, fail=False):
        self.closed=False; self.fail=fail
        self.error=None
    def close(self):
        self.closed=True
        if self.fail:
            error=CleanupError('original cleanup unconfirmed'); error.native_cleanup_owner=self
            raise error
    def arm_media_deadline(self): pass

class Sock:
    def __init__(self): self.closed=False
    def close(self): self.closed=True

for variant in ('before','after'):
    a,b=ni,ri
    if variant=='after':
        a=corrected(a,'monitor','_monitor','lifetime'); b=corrected(b,'worker','_receive','receiver')
    namespace=dict(threading=threading,time=time,uuid=uuid,re=re,LinuxVideoOutput=Out,LinuxAudioOutput=Out,
                   _PresentationClock=lambda:None,WebcamUnavailable=RuntimeError,WebcamMediaSocket=lambda *a,**kw:object())
    exec('class NativeWebcamSession:\n'+a+nc+'    def _monitor(self): pass\n',namespace)
    exec('class WebcamReceiveRun:\n'+b+'    def _receive(self): pass\n',namespace)
    native=namespace['NativeWebcamSession']; recv=namespace['WebcamReceiveRun']
    results=[]
    def case(name,fn):
        try: fn(); results.append((name,True))
        except AssertionError: results.append((name,False))
    def native_case(mode, muted, cleanup=False):
        video,audio=Out(),Out(cleanup); FakeThread.mode=mode
        with patch.object(threading,'Thread',FakeThread):
            try:
                obj=native('virtual',lambda:None,muted=muted,video_factory=lambda _:video,audio_factory=lambda _:audio)
                assert mode=='ok' and obj.monitor.started and not video.closed
                obj.close()
            except (StartError,CleanupError) as e:
                assert mode!='ok'
                assert isinstance(e,CleanupError)==cleanup
                if cleanup: assert e.native_cleanup_owner is audio
            assert video.closed and (muted or audio.closed)
            if muted: assert not audio.closed
    def recv_case(mode, muted, cleanup=False):
        sock=Sock(); outputs=Out(cleanup); FakeThread.mode=mode; ready=[]; agreed=[]
        def announce(): ready.append(1)
        def data(): agreed.append(1); assert ready
        with patch.object(threading,'Thread',FakeThread):
            try:
                obj=recv(sock,'a'*32,b'x'*32,'virtual',lambda:None,muted=muted,output_factory=lambda *a,**kw:outputs,receiver_ready=announce,data_guard=data)
                assert mode=='ok' and obj.worker.started and not outputs.closed and not sock.closed
                sock.close(); outputs.close()
            except (StartError,CleanupError) as e:
                assert mode!='ok'
                assert isinstance(e,CleanupError)==cleanup
                if cleanup: assert e.native_cleanup_owner is outputs
            assert ready==[1] and agreed and sock.closed and outputs.closed
    for name,fn in [('native',native_case),('receiver',recv_case)]:
        for mode in ('construct','start','ok'):
            for muted in (False,True): case(f'{name}/{mode}/muted={muted}',lambda m=mode,t=muted,f=fn:f(m,t))
        case(f'{name}/cleanup-owner',lambda f=fn:f('start',False,True))
    print(variant, sum(ok for _,ok in results), '/',len(results))
    for name,ok in results: print('PASS' if ok else 'FAIL',name)
    if variant=='after': assert all(ok for _,ok in results)
