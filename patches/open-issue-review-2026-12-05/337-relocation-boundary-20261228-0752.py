# Isolated original function bodies from 37512a108af4ccbfd41d3a89557d74cb95f73f03
# Source blobs 616eba07ef4c55840394b5aa072558501c3562c3 / 5e870f290b15f9bb5e548f6fa8dfd8bbd0059545
import itertools
import unicodedata
from collections import Counter

class TransferError(ValueError):
    pass

_RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    prefix + suffix for prefix in ("COM", "LPT") for suffix in "123456789¹²³"}

def _portable_path(path):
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

def grouped_media_path(original, *, animation, capture):
    """Use exactly the same folder order for new files and historical plans."""
    if type(animation) is not bool or type(capture) is not bool:
        raise TransferError('photo_grouping_invalid_layout')
    _portable_path(original)
    return _portable_path(('Eigene Aufnahmen/' if capture else '')+('Animationen/' if animation else '')+original)


def plan_special_folder_path(original, mapped, *, was_animation, was_capture,
        verified_animation, verified_capture, setting, separate):
    """Pure path candidate, never a move grant or a claim about media content.

    A later native journal must supply the authenticated original manifest path,
    mapping, historical flags/eligibility and recheck both filesystem endpoints.
    Current preferences, a basename or a prefix in an album are not evidence.
    """
    if (setting not in ('animation','capture') or any(type(value) is not bool for value in
            (was_animation,was_capture,verified_animation,verified_capture,separate))):
        raise TransferError('photo_grouping_invalid_layout')
    source=grouped_media_path(original,animation=was_animation,capture=was_capture)
    if type(mapped) is not str or mapped!=source or was_animation and not verified_animation or was_capture and not verified_capture:
        raise TransferError('photo_grouping_original_layout_required')
    animation=separate and verified_animation if setting=='animation' else was_animation
    capture=separate and verified_capture if setting=='capture' else was_capture
    target=grouped_media_path(original,animation=animation,capture=capture)
    return None if target==source else target

# Independent expected path table, not derived from product helper.
prefixes={(False,False):'',(True,False):'Animationen/',(False,True):'Eigene Aufnahmen/',(True,True):'Eigene Aufnahmen/Animationen/'}
counts=Counter()
for original in ('Album/photo.jpg','Eigene Aufnahmen/photo.jpg','Animationen/photo.jpg'):
    for wa,wc,va,vc,separate in itertools.product((False,True),repeat=5):
        for setting in ('animation','capture'):
            old=prefixes[wa,wc]+original
            expect='HOLD' if (wa and not va) or (wc and not vc) else prefixes[(separate and va if setting=='animation' else wa),(separate and vc if setting=='capture' else wc)]+original
            if expect==old:expect=None
            args=dict(was_animation=wa,was_capture=wc,verified_animation=va,verified_capture=vc,setting=setting,separate=separate)
            try:
                result=plan_special_folder_path(original,old,**args)
            except TransferError as e:
                assert str(e)=='photo_grouping_original_layout_required',str(e)
                result='HOLD'
            assert result==expect,(original,args,result,expect)
            counts['hold' if result=='HOLD' else 'unchanged' if result is None else 'path candidate']+=1
            try:
                plan_special_folder_path(original,'unrelated/'+old,**args)
            except TransferError as e:
                assert str(e)=='photo_grouping_original_layout_required',str(e)
                counts['wrong mapping rejected']+=1
            else:
                raise AssertionError('wrong mapping accepted')
print(dict(counts));print('TOTAL',sum(counts.values()))
