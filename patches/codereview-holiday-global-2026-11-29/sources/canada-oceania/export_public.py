#!/usr/bin/env python3
"""Create an explicit publication allowlist; never copy publisher full text."""
import hashlib
import json
from pathlib import Path
import shutil

ROOT=Path(__file__).resolve().parent
FILES=[
    'holiday-official-catalog.canada-oceania.json','build_catalog.py','verify_catalog.py',
    'capture_sources.py','inspect_sources.py','write_review_artifacts.py','export_public.py',
    'sources.json','source_urls.json','source_licenses.json','facts-manifest.json',
    'ATTRIBUTION.md','SOURCE_REVIEW.md','review-verification.full.json',
    'review-verification.full.log','review-verification.facts.json','review-verification.facts.log']


def main():
    dest=ROOT/'public';dest.mkdir(exist_ok=True)
    for name in FILES:
        source=ROOT/name
        if not source.exists():raise SystemExit('Missing publication input: '+name)
        shutil.copyfile(source,dest/name)
    (dest/'.gitignore').write_text('raw/\nreview-text/\n__pycache__/\n')
    unexpected=[str(p.relative_to(dest)) for p in dest.rglob('*') if p.is_file() and p.name not in FILES+['.gitignore','publication-manifest.json']]
    if unexpected:raise SystemExit('Unexpected public files; inspect before publication: '+repr(unexpected))
    manifest={'reviewedOn':'2026-11-29','publisherFullTextIncluded':False,
              'excluded':['raw/','review-text/','complete indexed search responses'],
              'files':{name:hashlib.sha256((dest/name).read_bytes()).hexdigest() for name in FILES}}
    (dest/'publication-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(f'Public facts package ready: {dest} ({len(FILES)} allowlisted files)')


if __name__=='__main__':main()
