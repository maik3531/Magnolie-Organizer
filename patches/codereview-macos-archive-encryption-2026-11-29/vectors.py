import json,base64,hashlib
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pathlib import Path
b=lambda x:base64.b64encode(x).decode()
marker='magnolie-verschluesselt'; password='prüf-Passwort'; salt=bytes(range(16)); rounds=50000
key=hashlib.pbkdf2_hmac('sha256',password.encode(),salt,rounds); dek=bytes(range(32,64)); ident=bytes(range(64,80))
archive=' {"magnolie":"magnolie-gesamtarchiv","daten":{"x":1E+03,"text":"Grüße"}}\n'.encode()
book=b'{"termine":[],"aufgaben":[],"kontakte":[],"notizen":[]}'
aad=lambda purpose: b'magnolie-daten-v2\0'+purpose.encode()+b'\0'+ident
out={}
for i,(name,payload) in enumerate([('archive',archive),('book',book),('unknown',b'{"magnolie":"other"}'),('invalidUTF8',b'\xff'),('duplicate',b'{"magnolie":"other","magnolie":"magnolie-gesamtarchiv"}')]):
    for v in (1,2):
        root={'magnolie':marker,'fassung':v,'salz':b(salt),'runden':rounds,'extension':'keep'}
        nonce=(i*4+v).to_bytes(12,'big')
        if v==1: root.update(verfahren='AES-256-GCM/PBKDF2-SHA256',nonce=b(nonce),daten=b(AESGCM(key).encrypt(nonce,payload,marker.encode())))
        else:
            wrapnonce=(100+i).to_bytes(12,'big'); root.update(verfahren='AES-256-GCM+DEK/PBKDF2-SHA256',dekKennung=b(ident),dekNonce=b(wrapnonce),dekDaten=b(AESGCM(key).encrypt(wrapnonce,dek,aad('dek'))),datenNonce=b(nonce),daten=b(AESGCM(dek).encrypt(nonce,payload,aad('inhalt'))))
        out[name+str(v)]=json.dumps(root,separators=(',',':'))
out['archiveBytes']=b(archive);out['bookBytes']=b(book)
Path('vectors.json').write_text(json.dumps(out,indent=2,ensure_ascii=False)+'\n')
