"""Offline smoke corpus, not model accuracy or product test. No network or user media."""
import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import PIL
from PIL import Image, ImageDraw, ImageOps
import skimage
from skimage import data

SOURCES = {
    'astronaut.png': 'NASA, public domain',
    'chelsea.png': 'Stefan van der Walt, CC0',
    'coffee.png': 'Rachel Michetti, CC0',
    'rocket.jpg': 'SpaceX, public domain',
}
SOURCE_URL = 'https://scikit-image.org/docs/stable/api/skimage.data.html'

def sha(b):
    return hashlib.sha256(b).hexdigest()

def jpeg(im, tagged):
    out = io.BytesIO()
    e = Image.Exif()
    if tagged:
        e[271] = 'Synthetic Camera A'
        e[272] = 'Synthetic Model B'
        e[34665] = {36867: '2026:01:02 03:04:05'}
    im.save(out, format='JPEG', quality=92, exif=e)
    return out.getvalue()

def read(b):
    with Image.open(io.BytesIO(b)) as im:
        im.load()
        e = im.getexif()
        return sha(im.convert('RGB').tobytes()), (e.get(271), e.get(272), e.get_ifd(34665).get(36867))

def main(root):
    root = Path(root)
    source_dir = Path(data.__file__).parent
    records = []
    for i, (name, rights) in enumerate(SOURCES.items()):
        raw = (source_dir / name).read_bytes()  # deliberately no data fetcher
        with Image.open(io.BytesIO(raw)) as im:
            photo = ImageOps.fit(im.convert('RGB'), (320, 240))
        graphic = Image.new('RGB', photo.size, (25, 45, 80))
        draw = ImageDraw.Draw(graphic)
        draw.rectangle((20, 20, 300, 220), outline='white', width=3)
        draw.ellipse((35+i*12, 45, 170+i*12, 180), fill='orange')
        draw.text((20, 190), 'SYNTHETIC GRAPHIC', fill='white')
        mixed = photo.copy()
        draw = ImageDraw.Draw(mixed)
        draw.rectangle((0, 0, 319, 42), fill='black')
        draw.rectangle((0, 197, 319, 239), fill='black')
        draw.text((10, 10), 'SYNTHETIC MEME', fill='white')
        draw.text((10, 207), 'PHOTO WITH TEXT OVERLAY', fill='white')
        for label, im in [('capture', photo), ('graphic', graphic), ('mixed_review', mixed)]:
            a, b = jpeg(im, False), jpeg(im, True)
            ap, am = read(a)
            bp, bm = read(b)
            assert ap == bp, (name, label, 'pixels changed')
            assert sha(a) != sha(b), (name, label, 'bytes identical')
            assert am == (None, None, None), (name, label, am)
            assert bm == ('Synthetic Camera A', 'Synthetic Model B', '2026:01:02 03:04:05'), (name, label, bm)
            for tagged, payload in [(False, a), (True, b)]:
                file = f'{Path(name).stem}-{label}-{int(tagged)}.jpg'
                (root / file).write_bytes(payload)
                records.append(dict(file=file, source=name, source_sha256=sha(raw), source_rights=rights, label=label, tagged=tagged, sha256=sha(payload), pixels_sha256=ap))
    assert len(records) == 24
    assert len({r['sha256'] for r in records}) == 24
    assert len({r['pixels_sha256'] for r in records}) == 12
    assert all(sha((root / r['file']).read_bytes()) == r['sha256'] for r in records)
    return dict(pillow=PIL.__version__, skimage=skimage.__version__, source_url=SOURCE_URL, pairs=12, files=24, records=records)

if __name__ == '__main__':
    with TemporaryDirectory() as d:
        print(json.dumps(main(d), indent=2))
