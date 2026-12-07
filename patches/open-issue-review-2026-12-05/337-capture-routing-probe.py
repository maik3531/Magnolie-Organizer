import textwrap, unicodedata, hashlib
from types import SimpleNamespace as NS
# Excerpts from the pinned source files, exact UTF-8 bytes verified via FNV-1a.
route = '''            entries={entry.file_id:entry for entry in self._source_media_entries} if snapshot.separate_animations else {}
            capture=snapshot.separate_own_recordings and self._source_album_kind=='camera'
            targets={file.id:grouped_media_path(file.path,
                animation=snapshot.separate_animations and entries[file.id].media_kind=='animation',capture=capture)
                for file in manifest.files}
'''
group = '''def grouped_media_path(original, *, animation, capture):
    """Use exactly the same folder order for new files and historical plans."""
    if type(animation) is not bool or type(capture) is not bool:
        raise TransferError('photo_grouping_invalid_layout')
    _portable_path(original)
    return _portable_path(('Eigene Aufnahmen/' if capture else '')+('Animationen/' if animation else '')+original)
'''
portable = r'''def _portable_path(path):
    if (type(path) is not str or not path or unicodedata.normalize("NFC", path) != path
            or any(unicodedata.category(c).startswith("C") for c in path)
            or len(path) > 1024 or len(path.encode("utf-8", errors="strict")) > 4096):
        raise TransferError("invalid_transfer_path")
    parts = path.split("/")
    if len(parts) > 16:
        raise TransferError("transfer_path_too_deep")
    for part in parts:
        if (not part or part in (".", "..") or len(part.encode("utf-16-le")) // 2 > 255
                or part.endswith((".", " ")) or any(c in '<>:"\\|?*' for c in part)
                or any(unicodedata.category(c).startswith("C") for c in part)
                or part.split(".")[0].rstrip(" ").upper() in _RESERVED):
            raise TransferError("unsafe_transfer_path")
    return path
'''
reserved = '''_RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    prefix + suffix for prefix in ("COM", "LPT") for suffix in "123456789¹²³"}
'''
error = 'class TransferError(ValueError):\n    pass\n\n\n'
def fnv(s):
    h = 14695981039346656037
    for b in s.encode('utf-8'):
        h = ((h ^ b) * 1099511628211) & ((1<<64)-1)
    return f'{h:016x}'
for src, expected in zip((route,group,portable,reserved,error), ('37a038ace2056235','75ca78f8341f9de0','fc5d95a1a5d77c5c','422e1c9940853121','2397d4768a4bf7c9')):
    print(len(src), fnv(src), hashlib.sha256(src.encode()).hexdigest())
    assert fnv(src)==expected, (len(src), expected)
ns={'unicodedata':unicodedata}
for src in (error,reserved,portable,group): exec(src,ns)
run=compile(textwrap.dedent(route),'<pinned route>','exec')
# Test labels are stipulated semantic classes, NOT classifier outputs or decoded images.
cases=[('camera','photo','image',True,True,True),('camera','meme','image',True,True,False),('downloads','photo','image',True,True,True),('downloads','graphic','image',True,True,False),('whatsapp_received','photo','image',True,True,True),('whatsapp_received','meme','image',True,True,False),('screenshots','graphic','image',True,True,False),('camera','photo','image',False,True,False),('camera','animation','animation',False,True,False),('camera','photo','image',True,False,True)]
match=0
for album,semantic,kind,capture,animation,want in cases:
    f=NS(id='f',path='Original/test.gif' if kind=='animation' else 'Original/test.jpg')
    env=dict(ns,self=NS(_source_album_kind=album,_source_media_entries=[NS(file_id='f',media_kind=kind)]),snapshot=NS(separate_own_recordings=capture,separate_animations=animation),manifest=NS(files=[f]))
    exec(run,env)
    target=env['targets']['f']; got=target.startswith('Eigene Aufnahmen/')
    match+=got==want
    assert ('Animationen/' in target)==(animation and kind=='animation')
    print(f'{album:18} {semantic:10} expected_capture={want} observed={got} {"MATCH" if got==want else "MISMATCH"} {target}')
assert match==7,match
print(f'Contract matches {match}/{len(cases)}; expected mismatches 3/10; animation prefix checks 10/10. No actual IO/transfer/image decoding.')
