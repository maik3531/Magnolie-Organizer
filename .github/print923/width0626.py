"""Use the actual print stylesheet and a two-leaf synthetic WeasyPrint document."""
from pathlib import Path
import sys,hashlib,io,base64,json,subprocess
from PIL import Image
assert __debug__
root=Path('magnolie-handbuch')
def check(path,digest):
    b=path.read_bytes()
    assert hashlib.sha256(b).hexdigest()==digest
    return b
check(root/'bin/magnolie_print_pdf.py','d0e23972d0d1e2b64dfe05c4f2fa09fd2d2f2edade1791ea6ce37af9f8ed962c')
print('Manifest SHA256',hashlib.sha256((Path(sys.argv[1])/'runtime-manifest.json').read_bytes()).hexdigest())
sys.path.insert(0,str((root/'bin').resolve()))
from magnolie_print_pdf import activate_runtime
activate_runtime(sys.argv[1])
from weasyprint import HTML,__version__
assert __version__=='70.0'
src=check(root/'web/handbuch.js','5f43c04a755cc7855eb53ebb5243f7100b784647902dfc9afd150e4e15cf4038').decode()
def style(s):
    block=s[s.index('function druckStil()'):s.index('function druckHuelle(')]
    return subprocess.check_output(['node','-e',block+'process.stdout.write(druckStil())']).decode()
def image(width,height):
    b=io.BytesIO()
    Image.new('RGB',(width,height),(0,128,50)).save(b,'PNG')
    return f'<img width="{width}" height="{height}" src="data:image/png;base64,{base64.b64encode(b.getvalue()).decode()}">'
def sheet(shape,side):
    caption=' '.join(['Beispiel für einen mehrzeiligen Bildtext']*3)
    following=' '.join(['Weiterer Abschnitt mit einem Querverweis']*2)
    return f'''<section class="blatt" data-seite="{side}"><div class="blatt-inhalt">
        <div class="kapitel">Test</div><h2>Probedruck</h2><div class="text">
        <figure class="notes-native-figure"><div class="notes-native-images">{''.join(image(*s) for s in shape)}</div>
        <figcaption>{caption}</figcaption></figure>
        <p>{following}</p></div></div><div class="fuss"><span>Test</span><span>1</span></div></section>'''
def measure(css,shape,direction):
    markup=f'<html dir="{direction}"><head><style>{css}</style></head><body><div class="bogen"><div class="seiten">'
    markup+=sheet(shape,'links')+'<div class="bindung">'+'<div class="ring"></div>'*7+'</div>'+sheet(shape,'rechts')+'</div></div></body></html>'
    doc=HTML(string=markup).render()
    assert len(doc.pages)==1
    leaves=[x for x in doc.pages[0]._page_box.descendants() if x.element_tag=='section' and x.element.get('class')=='blatt']
    assert len(leaves)==2
    rows=[]
    for leaf in leaves:
        start=leaf.content_box_x()
        end=start+leaf.width
        assert abs(leaf.width-121*96/25.4)<0.1
        boxes=list(leaf.descendants())
        lines=[x for x in boxes if x.__class__.__name__=='TextBox' and x.element_tag in ('figcaption','p')]
        images=[x for x in boxes if x.element_tag=='img' and hasattr(x,'replacement')]
        assert len(images)==len(shape) and len(lines)>=2
        def overflow(box):return max(0,start-box.position_x,box.position_x+box.border_width()-end)
        rows.append(dict(text=round(max(map(overflow,lines)),3),image=round(max(map(overflow,images)),3),
            lines=len(lines),widths=[round(x.width,3) for x in images],height=round(leaf.height,3)))
    return rows
rule='.blatt-inhalt { flex: 1; min-height: 0; }'
variants={'original':None}
for key,spec in [('min','min-width: 0;'),('fixed','min-width: 0; width: 121mm;'),
                 ('percent','min-width: 0; width: 100%;'),('limit','max-width: 121mm;'),
                 ('picture','} .notes-native-images { max-width: 121mm;'),
                 ('pair','} .notes-native-images img:not(:only-child) { max-width: 59.5mm; min-width: 0;')]:
    variants[key]=(rule,rule[:-1]+spec+' }')
count=0
for label,change in variants.items():
    current=src
    if change:
        a,b=change
        assert src.count(a)==1
        current=src.replace(a,b)
    css=style(current)
    for shape in (((506,448),(684,395)),((506,695),(506,695)),((576,624),)):
        for direction in ('ltr','rtl'):
            rows=measure(css,shape,direction)
            print('WIDTH923',json.dumps([label,shape,direction,rows],separators=(',',':')))
            count+=len(rows)
assert count==84
print('WIDTH923 COMPLETE',count)
