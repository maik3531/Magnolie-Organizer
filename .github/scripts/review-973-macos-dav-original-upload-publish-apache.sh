#!/bin/bash
set -euo pipefail
umask 077

test "$(uname -m)" = x86_64
test "$(id -u)" != 0
test "${GITHUB_ACTIONS:-}" = true
probe=$(mktemp -d "$RUNNER_TEMP/973-apache-move.XXXXXXXX")
httpd=/usr/sbin/httpd
keychain=/Library/Keychains/System.keychain
port=18445
base=https://127.0.0.1:$port/files
cert_hash=
server_pid=
cleanup() {
    local status=$? cleanup_status=0
    if [[ -n "$server_pid" ]]; then
        kill "$server_pid" 2>/dev/null || true
        for attempt in {1..40}; do
            if ! jobs -pr | grep -Fxq "$server_pid"; then break; fi
            sleep 0.1
        done
        if jobs -pr | grep -Fxq "$server_pid"; then
            kill -KILL "$server_pid" 2>/dev/null || true
            cleanup_status=1
        fi
        wait "$server_pid" 2>/dev/null || true
    fi
    if [[ -n "$cert_hash" ]]; then
        # Removing the admin trust settings can prompt indefinitely on this
        # disposable runner. Remove the exact keychain certificate and let
        # the runner discard its transient trust-settings domain.
        python3 - "$cert_hash" "$keychain" <<'PY' || cleanup_status=1
import subprocess
import sys

cert_hash, keychain = sys.argv[1:]
subprocess.run(['/usr/bin/sudo', '-n', '/usr/bin/security', 'delete-certificate', '-Z', cert_hash, keychain],
               check=True, timeout=8, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
PY
    fi
    if [[ "$status" != 0 || "$cleanup_status" != 0 ]]; then
        for log in "$probe"/{startup,error,access}.log; do
            if [[ -f "$log" ]]; then tail -n 18 "$log"; fi
        done
        exit 1
    fi
    echo 'apache-tls-publication fixture stopped'
}
trap cleanup EXIT

mkdir -p "$probe/www/files/Media" "$probe/locks"
python3 - "$probe/fixture.png" <<'PY'
import hashlib
import struct
import sys
import zlib
from pathlib import Path

def chunk(name, body):
    return struct.pack('>I', len(body)) + name + body + struct.pack('>I', zlib.crc32(name + body))

header = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 2, 0, 0, 0))
end = chunk(b'IDAT', zlib.compress(b'\x00\x10\x20\x30')) + chunk(b'IEND', b'')
text = b'Comment\0'
size = 8388731
original = header + chunk(b'tEXt', text + b'A' * (size - len(header) - len(end) - len(text) - 12)) + end
assert len(original) == size
Path(sys.argv[1]).write_bytes(original)
print('apache-tls-publication input', len(original), hashlib.sha256(original).hexdigest())
PY

cat > "$probe/ca.conf" <<'EOF'
[req]
distinguished_name = distinguished_name
[distinguished_name]
[ca]
basicConstraints=critical,CA:TRUE
keyUsage=critical,keyCertSign,cRLSign
subjectKeyIdentifier=hash
EOF
cat > "$probe/leaf.conf" <<'EOF'
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=IP:127.0.0.1
EOF
openssl req -new -x509 -nodes -newkey rsa:2048 -sha256 -days 2 -subj "/CN=Magnolie DAV MOVE CI $GITHUB_RUN_ID" \
    -config "$probe/ca.conf" -extensions ca -keyout "$probe/root.key" -out "$probe/root.pem" > "$probe/certs.log" 2>&1
openssl req -new -nodes -newkey rsa:2048 -subj /CN=127.0.0.1 -keyout "$probe/leaf.key" -out "$probe/leaf.csr" >> "$probe/certs.log" 2>&1
openssl x509 -req -in "$probe/leaf.csr" -CA "$probe/root.pem" -CAkey "$probe/root.key" -CAcreateserial \
    -sha256 -days 2 -extfile "$probe/leaf.conf" -out "$probe/leaf.pem" >> "$probe/certs.log" 2>&1
export MAGNOLIE_APACHE_ROOT="$probe"
export MAGNOLIE_APACHE_BASE="$base"
export MAGNOLIE_APACHE_PASSWORD=$(openssl rand -hex 18)
printf '%s\n' "$MAGNOLIE_APACHE_PASSWORD" | htpasswd -ni fixture > "$probe/users"

modules=/usr/libexec/apache2
if [[ -f "$modules/mod_mpm_event.so" ]]; then mpm=mpm_event; else mpm=mpm_prefork; fi
for mod in "$mpm" unixd log_config authn_core authn_file auth_basic authz_core authz_user dav dav_fs ssl; do
    if ! "$httpd" -l | grep -qw "${mod}.c" && ! "$httpd" -l | grep -qw "mod_${mod}.c"; then
        test -f "$modules/mod_$mod.so"
        printf 'LoadModule %s_module "%s/mod_%s.so"\n' "$mod" "$modules" "$mod"
    fi
done > "$probe/modules.conf"
cat > "$probe/httpd.conf" <<EOF
ServerRoot "$probe"
Include "$probe/modules.conf"
ServerName 127.0.0.1
Listen 127.0.0.1:$port
User $(id -un)
Group $(id -gn)
PidFile "$probe/apache.pid"
ErrorLog "$probe/error.log"
LogLevel warn
DocumentRoot "$probe/www"
DavLockDB "$probe/locks/session"
SSLEngine on
SSLProtocol -all +TLSv1.2
SSLCertificateFile "$probe/leaf.pem"
SSLCertificateKeyFile "$probe/leaf.key"
<Directory "$probe/www">
    Dav On
    FileETag MTime Size
    AllowOverride None
    AuthType Basic
    AuthName "Magnolie fixture"
    AuthUserFile "$probe/users"
    Require valid-user
</Directory>
CustomLog "$probe/access.log" "%m %U %>s %{If-None-Match}i %{Content-Length}i %{SSL_PROTOCOL}x %{Overwrite}i %{Destination}i %{If-Match}i %{ETag}o"
EOF
"$httpd" -t -f "$probe/httpd.conf"
"$httpd" -X -f "$probe/httpd.conf" > "$probe/startup.log" 2>&1 &
server_pid=$!
curl --silent --show-error --fail --retry 5 --retry-connrefused --retry-max-time 15 \
    --max-time 5 --cacert "$probe/root.pem" --user "fixture:$MAGNOLIE_APACHE_PASSWORD" -X OPTIONS "$base/" -o /dev/null
cert_hash=$(openssl x509 -in "$probe/root.pem" -noout -fingerprint -sha1 | cut -d= -f2 | tr -d :)
sudo -n security add-trusted-cert -d -r trustRoot -p ssl -k "$keychain" "$probe/root.pem"

MACOSX_DEPLOYMENT_TARGET=12.7 swift test --package-path Magnolie-Organizer-macOS-Beta -c release --jobs 2 \
    --filter 'DAV(Tests|FileOriginalStreamTests|ResourceReadTests|Account(Service|Lease)Tests|CredentialStoreTests)' 2>&1 | tee "$probe/xctest.log"
grep -E '^Test Case .*testRealApacheTLSDAVPublishesOnceAndPreservesLateOccupant.*passed' "$probe/xctest.log"
grep -E '^Test Case .*testNativeGenericUploadPreservesLostMOVEAndRecoversOnlyByReadingExactFinal.*passed' "$probe/xctest.log"
python3 - "$probe/access.log" <<'PY'
import sys
from pathlib import Path

requests = [line.split() for line in Path(sys.argv[1]).read_text().splitlines()]
puts = [row for row in requests if row[0] == 'PUT' and row[2] != '401']
moves = [row for row in requests if row[0] == 'MOVE' and row[2] != '401']
assert len(puts) == 2 and len(moves) == 2, (puts, moves)
assert {row[1] for row in puts} == {row[1] for row in moves}, (puts, moves)
for row in puts:
    assert row[1].startswith('/files/Media/.magnolie-upload-') and row[1].endswith('.part'), row
    assert row[2:6] == ['201', '*', '8388731', 'TLSv1.2'], row
for name, code, count in [('original.png', '201', 2), ('collision.png', '412', 1)]:
    final = '/files/Media/' + name
    destination = 'https://127.0.0.1:18445' + final
    matches = [row for row in moves if row[7] == destination]
    assert len(matches) == 1, matches
    move = matches[0]
    assert move[2] == code and move[5:7] == ['TLSv1.2', 'F'] and move[8] != '-', move
    assert [(row[0], row[2]) for row in requests if row[1] == move[1]] == [
        ('PUT', '201'), ('HEAD', '200'), ('GET', '200'), ('MOVE', code)]
    reads = [row for row in requests if row[0] == 'GET' and row[1] == final]
    assert len(reads) == count and all(row[2] == '200' and row[5] == 'TLSv1.2' and row[8] != '-' for row in reads), reads
    print('apache-tls-publication move', *move)
    for row in reads:
        print('apache-tls-publication final-read', *row)
PY
