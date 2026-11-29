#!/usr/bin/env python3
"""Render captured HTML into stable review text using only stdlib."""
import html.parser
import json
from pathlib import Path
import re
import sys

class Text(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(); self.parts=[]; self.skip=0
    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style', 'noscript'): self.skip+=1
        if not self.skip and tag in ('h1','h2','h3','h4','p','li','tr','br','div','table'): self.parts.append('\n')
        if not self.skip and tag in ('td','th'): self.parts.append(' | ')
    def handle_endtag(self, tag):
        if tag in ('script', 'style', 'noscript'): self.skip=max(0,self.skip-1)
        if not self.skip and tag in ('h1','h2','h3','h4','p','li','tr'): self.parts.append('\n')
    def handle_data(self, data):
        if not self.skip: self.parts.append(data)
    def value(self):
        return '\n'.join(re.sub(r'\s+', ' ', l).strip() for l in ''.join(self.parts).splitlines() if l.strip())

def extract(path):
    p=Text(); p.feed(Path(path).read_text(errors='replace')); return p.value()

if __name__=='__main__':
    root=Path(__file__).resolve().parent
    m=json.loads((root/'sources.json').read_text()); (root/'review-text').mkdir(exist_ok=True)
    for key, entry in m.items():
        if entry.get('mime')=='text/html':
            (root/'review-text'/f'{key}.txt').write_text(extract(root/entry['rawFile'])+'\n')
    for key in sys.argv[1:]: print((root/'review-text'/f'{key}.txt').read_text())
