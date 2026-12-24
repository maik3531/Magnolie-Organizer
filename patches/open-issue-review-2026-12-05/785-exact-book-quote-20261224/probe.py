import ast, hashlib, json, math, re, statistics, sys, time
from pathlib import Path
class _Number(str): pass

def load(path):
    tree=ast.parse(Path(path).read_text()); tree.body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ('_quoted','_parts')]; env={'re':re,'json':json,'math':math,'_Number':_Number}; exec(compile(tree,path,'exec'),env); return env
old,new=map(load,sys.argv[1:3]);
def render(env,value):
    out=bytearray()
    for part in env['_parts'](value):out.extend(part.encode('ascii'))
    return bytes(out)
# Independent fixed expected output, then all Unicode scalar values and chunk edges.
value='\x00\b\t\n\f\r\\"<>&\'+`\x7fÄ中😀'
expected=br'"\u0000\b\t\n\f\r\\\u0022\u003C\u003E\u0026\u0027\u002B\u0060\u007F\u00C4\u4E2D\uD83D\uDE00"'
for e in (old,new): assert render(e,value)==expected
print('PASS independent escape literal')
scalars=''.join(chr(i) for i in range(0x110000) if not 0xD800<=i<=0xDFFF)
a=render(old,scalars); b=render(new,scalars); assert a==b
assert max(map(len,new['_quoted'](scalars))) <= 65536
print('PASS all Unicode scalars',len(scalars),hashlib.sha256(a).hexdigest())
for n in (5460,5461,5462,65535,65536,65537):
    v='a'*n+'😀<\n'+('中'*65537);assert render(old,v)==render(new,v)
print('PASS 6 chunk boundaries')
for e in (old,new):
    for c in ('\ud800','\udfff','\ud800\udc00'):
        try: render(e,c)
        except UnicodeEncodeError: pass
        else: raise AssertionError('surrogate accepted')
print('PASS 3 surrogate rejections per variant')
v={'\ue000':_Number('1E+02'),'\U00010000':[True,None,_Number('-0.00'),value],'unknown':{'x':[]}}
assert render(old,v)==render(new,v)
print('PASS nested exact-number and ordinal-key bytes')
for name,v in [('ASCII','abc 123 '*125000),('mixed','abc <Ä中😀\n '*10000),('Unicode','Ä中😀'*33333),('many fields',[{'name':'Müller','text':'東京😀','n':_Number('1E+02')} for _ in range(2000)])]:
    times=[[],[]]; digest=None
    for _ in range(3):
        for i,e in enumerate((old,new)):
            start=time.perf_counter(); result=render(e,v); times[i].append(time.perf_counter()-start)
            h=hashlib.sha256(result).hexdigest(); assert digest is None or digest==h;digest=h
    print(name,'before',times[0],'after',times[1],'median',*[round(statistics.median(t),6) for t in times], 'sha256',digest)
