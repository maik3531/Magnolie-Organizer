"""Report horizontal word and rendered image overruns without retaining any book text."""
import hashlib,json,os,sys,subprocess as sp,xml.etree.ElementTree as ET
from pathlib import Path
from pypdf import PdfReader
assert __debug__
os.umask(0o077)
def measure(f,digest):
    assert f.resolve(strict=True)==f and hashlib.sha256(f.read_bytes()).hexdigest()==digest
    xml=ET.fromstring(sp.check_output(['pdftotext','-bbox-layout','-enc','UTF-8',f,'-'],timeout=60))
    sheets=xml.findall('.//{*}page')
    doc=PdfReader(f)
    assert len(sheets)==expected==len(doc.pages)
    result=dict(sha=digest,pages=len(sheets),words=0,images=0,faults=[])
    for n,(sheet,page) in enumerate(zip(sheets,doc.pages),1):
        w,h=map(float,(sheet.attrib['width'],sheet.attrib['height']))
        assert page.rotation==0 and abs(float(page.mediabox.width)-w)<.001 and abs(w-297*72/25.4)<.001
        assert abs(float(page.mediabox.height)-h)<.001 and abs(h-210*72/25.4)<.001
        def verify(kind,ordinal,left,right,top,bottom):
            assert left<=right and top<=bottom
            margin=5*w/297
            gap=6.5*w/297
            result[kind]+=1
            if not ((margin<=left<=right<=w/2-gap or w/2+gap<=left<=right<=w-margin) and 0<=top<=bottom<=h):
                result['faults'].append(dict(sheet=n,kind=kind,ordinal=ordinal,box=[round(v,6) for v in (left,right,top,bottom)]))
        for i,word in enumerate(sheet.iterfind('.//{*}word'),1):
            if (word.text or '').strip():
                verify('words',i,*[float(word.attrib[k]) for k in ('xMin','xMax','yMin','yMax')])
        seen=[]
        def visitor(op,args,cm,tm):
            if op!=b'Do':return
            image=page['/Resources']['/XObject'][args[0]]
            assert image['/Subtype']=='/Image' and image['/Width']>0 and image['/Height']>0
            a,b,c,d,x,y=cm
            assert b==c==0 and a>0 and d>0
            seen.append(1)
            verify('images',len(seen),x,x+a,h-y-d,h-y)
        if b' Do' in page.get_contents().get_data():page.extract_text(visitor_operand_before=visitor)
    listing=sp.check_output(['pdfimages','-list',f],timeout=45).decode().splitlines()[2:]
    assert result['images']==sum(row.split()[2]=='image' for row in listing)>0
    assert hashlib.sha256(f.read_bytes()).hexdigest()==digest
    return result

if __name__=='__main__':
    pdf,proof=sys.argv[1:]
    import re
    f=Path(pdf)
    m=re.fullmatch(r'PRINT923 PASS ([a-zA-Z_]+) markers=267 sheets=(\d+) sha256=([0-9a-f]{64}) urls=(\d+)\n',Path(proof).read_text())
    assert m and m[1]==f.stem and int(m[4])>=7
    expected=int(m[2])
    result=measure(f,m[3])
    faults=result.pop('faults')
    print('BOUNDS923',f.stem,result['pages'],result['words'],result['images'],len(faults),result['sha'])
    if faults:
        print('OUTSIDE923',f.stem,json.dumps(faults[:6],sort_keys=True))
    assert result['words']>0 and result['images']>0 and not faults
