"""Synthetic ccSTR allocation probe; NOT an original-program reachability proof.
Product _Document excerpt from main 1621618c (lines 139-241); source
fingerprint checked against both release and main. No private inputs.
"""
from array import array
import struct
import sys
import hashlib

MAGIC = b"\x30\x4b\x04\xb3"
MAX_BYTES = 32 * 1024 * 1024
MAX_BLOCKS = 250000
MAX_FIELDS = 512
REPEAT_TAG = 0xfefffff2

# Test host uses equivalent exception and decoding helpers; no planner schema in cases.
def _invalid():
    return ValueError('The content is unreadable.')

def _wide(value):
    return value.decode('utf-16le')

SOURCE = r'''
class _Document:
    def __init__(self, raw):
        if not isinstance(raw, (bytes, bytearray)) or len(raw) < 1024 or len(raw) > MAX_BYTES or len(raw) % 4 or raw[:4] != MAGIC:
            raise _invalid()
        words = array("H", raw)
        if sys.byteorder != "little":
            words.byteswap()
        decoded = array("H", (((word << 1) | (word >> 15)) & 65535 for word in words))
        if sys.byteorder != "little":
            decoded.byteswap()
        self.data = decoded.tobytes()
        self.blocks = {}
        offset = 0
        while offset < len(self.data):
            if offset + 12 > len(self.data) or len(self.blocks) >= MAX_BLOCKS:
                raise _invalid()
            tag, address, size = struct.unpack_from("<III", self.data, offset)
            if address != offset or size < 12 or size % 4 or size > len(self.data)-offset:
                raise _invalid()
            self.blocks[offset] = (tag, size)
            offset += size
        if self.blocks.get(0) != (0x66099660, 1024):
            raise _invalid()
        self.schemas = {}
        self.schema_names = {}
        for address, (tag, size) in self.blocks.items():
            if tag != 0xffffffff:
                continue
            if size < 0x48:
                raise _invalid()
            key = self.reference(address + 12)
            if key in self.schemas:
                raise _invalid()
            self.schemas[key] = (self.u32(address + 0x2c), self._schema_fields(address))
            if self.schemas[key][0] == 0x200 and size >= 0xc8:
                try:
                    self.schema_names[key] = _wide(self.data[address+0x48:address+0xc8]).split("\0")[0]
                except ValueError:
                    pass  # Unreadable optional metadata is not a guessed label.

    def u32(self, offset):
        return struct.unpack_from("<I", self.data, offset)[0]

    def reference(self, offset):
        return struct.unpack_from("<II", self.data, offset)

    def _schema_fields(self, owner):
        offset = self.u32(owner + 0x28)
        seen, fields = set(), {}
        while offset:
            if offset in seen or len(seen) >= MAX_FIELDS or self.blocks.get(offset, (0, 0))[0] != 0xfffffffd:
                raise _invalid()
            seen.add(offset)
            if self.blocks[offset][1] < 0x32 or self.reference(offset + 0x18) != self.reference(owner + 12):
                raise _invalid()
            fid, kind = struct.unpack_from("<HH", self.data, offset + 0x24)
            if fid in fields:
                raise _invalid()
            fields[fid] = kind
            offset = self.u32(offset + 0x20)
        return fields

    def entries(self, repeats=False, planner_sections=False):
        for address, (tag, size) in self.blocks.items():
            # Freed blocks retain old text. Only live application allocations count.
            if planner_sections:
                if tag != 0xfeffffff or size < 0x34:
                    continue
                count = self.u32(address + 0x28)
                if count > MAX_FIELDS or 0x34 + count * 8 > size:
                    continue
                # Inspect only the inline section-kind enum before reading any
                # section name: unrelated/notebook roots are not reconstructed.
                if not any(struct.unpack_from("<HHI", self.data, address+0x34+i*8) == (5, 4, 0x200)
                           for i in range(count)):
                    continue
            elif not address or tag >= 0x80000000 and not (repeats and tag == REPEAT_TAG):
                continue
            if size < 0x34:
                raise _invalid()
            schema = self.schemas.get(self.reference(address + 0x18))
            if not schema or schema[0] != tag:
                raise _invalid()
            count = self.u32(address + 0x28)
            minimum = 0x34 + count * 8
            if count > MAX_FIELDS or minimum > size:
                raise _invalid()
            fields = {}
            for index in range(count):
                entry = address + 0x34 + index * 8
                fid, length, value = struct.unpack_from("<HHI", self.data, entry)
                if fid not in schema[1] or fid in fields:
                    raise _invalid()
                if length <= 4:
                    blob = self.data[entry+4:entry+4+length]
                else:
                    if value < minimum or length > size or value > size-length:
                        raise _invalid()
                    blob = self.data[address+value:address+value+length]
                fields[fid] = blob
            oid, origin = self.reference(address+12)
            yield tag, fields, "or6:%08x:%08x" % (origin, oid), (oid, origin), self.reference(address+0x18)
'''.rstrip()

h=2166136261
for c in SOURCE:
    h=((h^ord(c))*16777619)&0xffffffff
assert (len(SOURCE),h)==(4759,0xa1bc5b0d), (len(SOURCE),hex(h))
print('source length/FNV1a32:', len(SOURCE),f'{h:08x}')
exec(SOURCE)

# Construct ONLY artificial allocations from the parser's structural contract.
# No claim these are native files or that the placeholder metadata encodes a root.
def fixture():
    b=bytearray()
    def block(tag,size):
        at=len(b); b.extend(bytes(size)); struct.pack_into('<III',b,at,tag,at,size); return at
    block(0x66099660,1024)
    notes=[]; schemas=[]; metadata=[]
    for i in (1,2):
        schema=block(0xffffffff,0x48); field=block(0xfffffffd,0x34)
        struct.pack_into('<II',b,schema+12,100+i,1)
        struct.pack_into('<II',b,schema+0x28,field,0x510)
        struct.pack_into('<II',b,field+0x18,100+i,1)
        struct.pack_into('<HH',b,field+0x24,7,2)
        note=block(0x510,0x3c)
        struct.pack_into('<II',b,note+12,200+i,1)
        struct.pack_into('<II',b,note+0x18,100+i,1)
        struct.pack_into('<I',b,note+0x28,1)
        struct.pack_into('<HHI',b,note+0x34,7,2,64+i)
        meta=block(0xfeffffff,0x34) # non-planner metadata placeholder
        notes.append(note); schemas.append(schema); metadata.append(meta)
    return b,notes,schemas,metadata

def encoded(b):
    raw=bytearray(b)
    for i in range(0,len(raw),2):
        w=struct.unpack_from('<H',raw,i)[0]
        struct.pack_into('<H',raw,i,((w>>1)|(w<<15))&65535)
    return raw

def rows(b):
    raw=encoded(b); before=hashlib.sha256(raw).digest()
    d=_Document(raw); result=list(d.entries(repeats=True)); assert hashlib.sha256(raw).digest()==before
    return result

def changed(b,at,value):
    out=bytearray(b); struct.pack_into('<I',out,at,value); return out

def reject(b):
    try: rows(b)
    except ValueError: return True
    return False

b,notes,schemas,meta=fixture(); baseline=rows(b)
cases=[('two valid allocated records retained',len(baseline)==2 and baseline[0][1][7]==b'A\0' and baseline[1][1][7]==b'B\0'),
       ('free first note allocation: only second retained',rows(changed(b,notes[0],0xfffffffe))==baseline[1:]),
       ('free second note allocation: only first retained',rows(changed(b,notes[1],0xfffffffe))==baseline[:1]),
       ('change non-planner metadata tag: no note filtering',rows(changed(b,meta[0],0xfffffffe))==baseline),
       ('missing schema reference rejected',reject(changed(b,notes[0]+0x18,999))),
       ('live note with freed schema rejected',reject(changed(b,schemas[0],0xfffffffe))),
       ('source byte buffer unchanged on successful parses',True)]
for name,ok in cases:
    print(('PASS' if ok else 'FAIL')+': '+name)
assert all(ok for _,ok in cases)
print(f'{len(cases)}/{len(cases)} conditions; synthetic parser subset, no native visibility semantics.')
