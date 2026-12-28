"""Independent #337 probe: a bounded video preview is not whole-video evidence.
Run with PYTHONPATH=<checkout>/magnolie-organizer/bin python3 <this file>.
Only generated media, no device/account/model or writes to user files.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from magnolie_media_preview import preview_held_file, image_bounds
from magnolie_file_transfer import TransferError


def run(args, **kw):
    return subprocess.run(args, check=True, timeout=15, **kw)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def preview(path, mode, current=lambda: True):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        return preview_held_file(fd, path.stat().st_size, 'video', mode, current)
    finally:
        os.close(fd)


def main():
    ffmpeg = shutil.which('ffmpeg')
    assert ffmpeg and shutil.which('prlimit'), 'native optional decoder unavailable'
    width, height = 320, 240
    frame_size = width * height * 3
    gray = bytes((96, 96, 96)) * (width * height)
    red = bytes((220, 32, 32)) * (width * height)
    blue = bytes((32, 32, 220)) * (width * height)
    results = []
    def check(name, condition):
        assert condition, name
        results.append(name)
    with tempfile.TemporaryDirectory(prefix='magnolie-337-preview-') as tmp:
        paths = [Path(tmp) / n for n in ('a.mkv', 'b.mkv')]
        for path, tail in zip(paths, (red, blue)):
            run([ffmpeg, '-nostdin', '-loglevel', 'error', '-threads', '1',
                 '-f', 'rawvideo', '-pixel_format', 'rgb24', '-video_size',
                 f'{width}x{height}', '-framerate', '2', '-i', 'pipe:0',
                 '-an', '-c:v', 'ffv1', '-threads', '1', str(path)],
                input=gray + tail + tail, stdout=subprocess.DEVNULL)
        originals = [p.read_bytes() for p in paths]
        inodes = [p.stat().st_ino for p in paths]
        check('different original hashes', digest(originals[0]) != digest(originals[1]))
        full = [run([ffmpeg, '-nostdin', '-loglevel', 'error', '-threads', '1',
                     '-i', str(p), '-map', '0:v:0', '-f', 'rawvideo',
                     '-pix_fmt', 'rgb24', '-threads', '1', 'pipe:1'],
                    stdout=subprocess.PIPE).stdout for p in paths]
        check('both three-frame originals decoded', all(len(x) == 3 * frame_size for x in full))
        check('first frame equal', full[0][:frame_size] == full[1][:frame_size] == gray)
        check('later frames differ', full[0][frame_size:] == red * 2 and full[1][frame_size:] == blue * 2)
        output_hashes = {}
        for mode, side in (('thumbnail', 192), ('preview', 1024)):
            a, b = [preview(p, mode) for p in paths]
            check(mode + ': identical result', a == b)
            decoded = base64.b64decode(a['data_base64'], validate=True)
            check(mode + ': JPEG bounds', a['mime_type'] == 'image/jpeg' and
                  image_bounds(decoded) == ('jpeg', a['width'], a['height']) and
                  max(a['width'], a['height']) <= side)
            output_hashes[mode] = digest(decoded)
        for stop in range(1, 6):
            calls = 0
            def current():
                nonlocal calls
                calls += 1
                return calls < stop
            try:
                preview(paths[0], 'thumbnail', current)
            except TransferError as e:
                check(f'withdrawal at check {stop}', str(e) == 'media_preview_owner_changed' and calls == stop)
            else:
                raise AssertionError(f'withdrawal at check {stop} ignored')
        check('original bytes unchanged', [p.read_bytes() for p in paths] == originals)
        check('original inodes unchanged', [p.stat().st_ino for p in paths] == inodes)
        check('no additional files', set(Path(tmp).iterdir()) == set(paths))
    print(json.dumps({'passed': len(results), 'checks': results,
                      'original_sha256': [digest(x) for x in originals],
                      'preview_sha256': output_hashes}, indent=2))


if __name__ == '__main__':
    main()
