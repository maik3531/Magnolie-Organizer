"""Read the actual Calc PDF for case 18 using PyMuPDF. Run: python verify_print.py case-18.pdf"""
import hashlib
import json
from pathlib import Path
import sys
import fitz

file = Path(sys.argv[1])
doc = fitz.open(file)
assert len(doc) == 1
page = doc[0]
drawings = page.get_drawings()
observations = []
for text, rgb in [('So, 04.01.2026','#e8f0eb'), ('Fr, 16.01.2026','#ffffcc'), ('So, 18.01.2026','#f4efe5')]:
    found = page.search_for(text)
    assert len(found) == 2, (text, found)
    for box in found:
        center = fitz.Point((box.x0+box.x1)/2, (box.y0+box.y1)/2)
        fills = ['#' + ''.join(f'{round(v*255):02x}' for v in drawing['fill'])
                 for drawing in drawings if drawing['fill'] and drawing['rect'].contains(center)]
        assert fills and fills[-1] == rgb, (text, fills)
        observations.append({'visible_date':text, 'pdf_fill':fills[-1]})
text = page.get_text()
for fragment in ['08:00','12:00','14:00','15:30','16:30','45','15:45']:
    assert fragment in text
print(json.dumps({'sha256':hashlib.sha256(file.read_bytes()).hexdigest(), 'pages':len(doc),
                  'observations':observations,'total_gross':'16:30','total_break_minutes':45,
                  'total_net':'15:45'},indent=2))
