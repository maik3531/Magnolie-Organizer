"""#338 isolated planner: actual equal-size BMP bytes, no native I/O authority.
Run: python3 probe.py /path/to/magnolie_photo_plan.py
The imported transfer binding is a fixture only. Nothing writes except temp BMPs.
"""
import hashlib, importlib.util, json, os, struct, sys, tempfile, types
from dataclasses import dataclass
from pathlib import Path

src = Path(sys.argv[1]).read_bytes()
assert hashlib.sha1(b'blob '+str(len(src)).encode()+b'\0'+src).hexdigest() == 'fac52ad2195c5c0318ea9bb8cf925c8e15923005'
fixture = types.ModuleType('magnolie_file_transfer')
@dataclass(frozen=True)
class Binding:
    sender_id: str
    receiver_id: str
fixture.NativeTransferBinding = Binding
fixture.TransferError = ValueError
fixture.MAX_FILE_BYTES = 50*1024*1024
sys.modules[fixture.__name__] = fixture
spec = importlib.util.spec_from_file_location('magnolie_photo_plan', sys.argv[1])
m = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = m
spec.loader.exec_module(m)

def bmp(bgr):
    # One row, two 24-bit pixels, padded to eight bytes.
    return struct.pack('<2sIHHI', b'BM', 62, 0, 0, 54)+struct.pack('<IiiHHIIiiII',40,2,1,1,24,0,8,0,0,0,0)+bytes(bgr)+b'\x11\x22\x33\x00\x00'

with tempfile.TemporaryDirectory() as td:
    root=Path(td)
    files=[]
    for i, pixel in enumerate(((0,0,255),(0,0,40),(20,150,0))):
        d=root/str(i);d.mkdir();p=d/'photo.bmp';p.write_bytes(bmp(pixel))
        os.utime(p, ns=(1700000000000000000,1700000000000000000));files.append(p)
    def fingerprint(p):
        return (p.name,p.stat().st_size,p.stat().st_mtime_ns,hashlib.sha256(p.read_bytes()).hexdigest())
    before=[fingerprint(p) for p in files]
    assert len({x[:3] for x in before})==1 and len({x[3] for x in before})==3
    old,edited,local=[m.PhotoContentWitness(x[3],x[1]) for x in before]
    a=m.NativePhotoAssociation(Binding('fixture_sender','fixture_receiver'),'a'*64,'b'*64,'c'*64)
    base=m.NativePhotoBaseline(a,old,'d'*64)
    follow=m.NativePhotoBaseline(a,edited,'e'*64)
    def phone(content, proven=True):return m.NativePhotoObservation('present',content,insertion_proven=proven)
    def pc(content, managed=True):return m.NativePhotoObservation('present',content,managed=managed)
    no=m.NativePhotoPlanSupport(); yes=m.NativePhotoPlanSupport(replace_desktop=True,replace_phone=True)
    cases=[
        ('unchanged',base,phone(old),pc(old),yes,'unchanged'),
        ('same_size_phone_edit_no_adapter',base,phone(edited),pc(old),no,'unsupported_desktop_replace'),
        ('same_size_phone_edit_with_adapter',base,phone(edited),pc(old),yes,'replace_managed_desktop'),
        ('same_size_pc_edit_one_way',base,phone(old),pc(local),yes,'keep_local_edit'),
        ('same_size_conflicting_edits',base,phone(edited),pc(local),yes,'conflict_edit_edit'),
        ('same_size_equal_edit',base,phone(edited),pc(edited),yes,'confirm_equal_content'),
        ('same_size_equal_edit_unproven',base,phone(edited,False),pc(edited),yes,'conflict_unproven_source_identity'),
        ('same_size_phone_edit_unproven',base,phone(edited,False),pc(old),yes,'conflict_unproven_source_identity'),
        ('same_size_unmanaged',base,phone(edited),pc(old,False),yes,'conflict_unmanaged_target'),
        ('same_size_follow_scan',follow,phone(edited),pc(edited),yes,'unchanged'),
        ('phone_missing',base,m.NativePhotoObservation('missing'),pc(old),yes,'pause_unconfirmed_absence'),
        ('phone_unknown',base,m.NativePhotoObservation('unknown'),pc(old),yes,'pause_unknown'),
    ]
    results=[]
    for name,b,p,d,s,want in cases:
        got=m.compare_photo(a,b,p,d,support=s)
        assert got.kind==want and not got.grants_write_authority and not got.is_saved_receipt
        assert got.expected_phone==p.content and got.expected_desktop==d.content and got.baseline_receipt==b.receipt_sha256
        results.append({'case':name,'actual':got.kind})
    assert [fingerprint(p) for p in files]==before
    print(json.dumps({'source_sha256':hashlib.sha256(src).hexdigest(),'fixtures':before,'cases':results,'unchanged_files':True},indent=2))
