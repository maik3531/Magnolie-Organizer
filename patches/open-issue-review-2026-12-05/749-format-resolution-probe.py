"""#749 source-identification probe; no transfer, no product writes.
Usage: python probe.py PRODUCT_MIME_PY CONTRACTS_DIRECTORY
Requires Pillow and heif-convert for the two original HEIF fixtures.
"""
import base64, gzip, hashlib, io, json, pathlib, subprocess, sys, tempfile, types
from PIL import Image

source = pathlib.Path(sys.argv[1]).read_text()
if 'def verified_gif_animation' in source:
    source = '\n\n\n'.join((source[source.index('import struct'):source.index('\n\ndef identify_collection')], source[source.index('def _dimensions'):source.index('\n\ndef verified_gif_animation')], source[source.index('def _webp_image'):source.index('\n\ndef _tiff_rgb_image')], source[source.index('def identify(prefix'):]))
raw_source = source.encode()
h = 14695981039346656037
for byte in raw_source: h = ((h ^ byte) * 1099511628211) & ((1 << 64) - 1)
assert (len(raw_source), h) == (6403, 0x80e3d1bc3da8f335)
print('source-extract', len(raw_source), hashlib.sha256(raw_source).hexdigest())
module = types.ModuleType('magnolie_file_transfer')
class TransferError(Exception): pass
module.TransferError = TransferError
sys.modules[module.__name__] = module
ns = {}
exec(compile(source, '<pinned product methods>', 'exec'), ns)
count = 0

def check(label, raw, expected, kind='images'):
    global count
    before = hashlib.sha256(raw).hexdigest()
    try: actual = ns['identify'](raw[:ns['PREFIX_BYTES']], len(raw), kind)
    except TransferError as e: actual = str(e)
    assert actual == expected, (label, actual, expected)
    assert hashlib.sha256(raw).hexdigest() == before
    count += 1
    print(f'{label}: {actual}; {len(raw)} bytes; SHA256 {before}')

for w, h in [(4032,3024),(6000,4000),(6000,4001),(5712,4284),(8064,6048)]:
    exif = Image.Exif(); exif[271] = 'Synthetic test'; exif[272] = 'No device data'
    with Image.new('RGB',(w,h),(37,91,143)) as image, io.BytesIO() as buffer:
        image.save(buffer,format='JPEG',quality=90,exif=exif)
        raw = buffer.getvalue()
    with Image.open(io.BytesIO(raw)) as decoded:
        decoded.load()
        assert decoded.size == (w,h) and decoded.getexif()[271] == 'Synthetic test'
    check(f'JPEG {w}x{h} ({w*h} px; decoded, EXIF)',raw,'image/jpeg' if w*h<=24000000 else 'media_source_mime_dimensions')
    if w==4032: check('JPEG as video',raw,'media_source_mime_unknown','video')
for fmt, expected in [('PNG','image/png'),('WEBP','image/webp'),('BMP','image/bmp'),('TIFF','media_source_mime_unknown')]:
    with Image.new('RGB',(16,16),(91,143,37)) as im, io.BytesIO() as buf:
        im.save(buf,format=fmt); raw=buf.getvalue()
    with Image.open(io.BytesIO(raw)) as im: im.load(); assert im.size==(16,16)
    check(fmt+' decoded',raw,expected)
for kind in ('heic','heif'):
    vector=json.loads((pathlib.Path(sys.argv[2])/f'media-{kind}-original-vector.json').read_text())
    raw=gzip.decompress(base64.b64decode(vector['gzip_base64']))
    assert hashlib.sha256(raw).hexdigest()==vector['sha256']
    with tempfile.TemporaryDirectory() as d:
        p=pathlib.Path(d)/f'original.{kind}'; p.write_bytes(raw)
        target=pathlib.Path(d)/'decoded.png'
        subprocess.run(['heif-convert',str(p),str(target)],check=True,capture_output=True,timeout=10)
        with Image.open(target) as im: im.load(); assert im.size==(16,16)
        assert hashlib.sha256(p.read_bytes()).hexdigest()==vector['sha256']
    check(kind.upper()+' decoded original fixture',raw,'media_source_mime_unknown')
    check(kind.upper()+' as video',raw,'media_source_mime_unknown','video')
check('arbitrary bytes',b'not an image','media_source_mime_unknown')
print(f'{count}/{count} expected current-source observations confirmed (not a product acceptance).')
