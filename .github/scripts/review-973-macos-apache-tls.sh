#!/bin/bash
set -euo pipefail
umask 077

test "$(uname -m)" = x86_64
test "$(id -u)" != 0
test "${GITHUB_ACTIONS:-}" = true
probe=$(mktemp -d "$RUNNER_TEMP/973-apache-tls.XXXXXXXX")
httpd=/usr/sbin/httpd
keychain=/Library/Keychains/System.keychain
port=18445
base=https://127.0.0.1:$port/files
cert_hash=
server_pid=
cleanup() {
    local status=$? cleanup_status=0
    if [[ -n "$server_pid" ]]; then
        echo 'apache-tls-cleanup stop owned Apache'
        kill "$server_pid" 2>/dev/null || true
        for attempt in {1..40}; do
            if ! jobs -pr | grep -Fxq "$server_pid"; then break; fi
            sleep 0.1
        done
        if jobs -pr | grep -Fxq "$server_pid"; then
            echo 'apache-tls-cleanup Apache did not exit on SIGTERM'
            kill -KILL "$server_pid" 2>/dev/null || true
            cleanup_status=1
        fi
        wait "$server_pid" 2>/dev/null || true
    fi
    if [[ -n "$cert_hash" ]]; then
        python3 - "$probe/root.pem" "$cert_hash" "$keychain" <<'PY' || cleanup_status=1
import subprocess
import sys

root, fingerprint, keychain = sys.argv[1:]
commands = [
    ('remove-trusted-cert', '-d', root),
    ('delete-certificate', '-Z', fingerprint, keychain),
]
failed = False
for operation in commands:
    print('apache-tls-cleanup', operation[0], flush=True)
    try:
        subprocess.run(['sudo', '-n', '/usr/bin/security', *operation],
                       check=True, timeout=10, stdin=subprocess.DEVNULL)
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as error:
        print('apache-tls-cleanup failed', operation[0], type(error).__name__, flush=True)
        failed = True
raise SystemExit(int(failed))
PY
    fi
    if [[ "$status" != 0 || "$cleanup_status" != 0 ]]; then
        for log in "$probe"/{startup,error,access}.log; do
            if [[ -f "$log" ]]; then tail -n 18 "$log"; fi
        done
        exit 1
    fi
    echo 'apache-tls-cleanup completed'
}
trap cleanup EXIT

mkdir -p "$probe"/www/files/{strong,weak} "$probe/locks"
python3 - "$probe" <<'PY'
import hashlib
import os
import struct
import sys
import zlib
from pathlib import Path

root = Path(sys.argv[1])

def chunk(name, body):
    return struct.pack('>I', len(body)) + name + body + struct.pack('>I', zlib.crc32(name + body))

header = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 2, 0, 0, 0))
end = chunk(b'IDAT', zlib.compress(b'\x00\x10\x20\x30')) + chunk(b'IEND', b'')
text = b'Comment\0'
size = 8388731
for target, letter in [('www/files/strong/original.png', b'A'), ('www/files/weak/original.png', b'B'), ('replacement.png', b'C')]:
    padding = letter * (size - len(header) - len(end) - len(text) - 12)
    original = header + chunk(b'tEXt', text + padding) + end
    assert len(original) == size
    (root / target).write_bytes(original)
    os.utime(root / target, (1733986800, 1733986800))
    print('fixture', target, len(original), hashlib.sha256(original).hexdigest())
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
openssl req -new -x509 -nodes -newkey rsa:2048 -sha256 -days 2 -subj "/CN=Magnolie DAV CI $GITHUB_RUN_ID" \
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
<Directory "$probe/www/files/weak">
    FileETag None
</Directory>
CustomLog "$probe/access.log" "%m %U %>s %{Range}i %{SSL_PROTOCOL}x"
EOF
"$httpd" -t -f "$probe/httpd.conf"
"$httpd" -X -f "$probe/httpd.conf" > "$probe/startup.log" 2>&1 &
server_pid=$!
curl --silent --show-error --fail --retry 5 --retry-connrefused --retry-max-time 15 \
    --max-time 5 --cacert "$probe/root.pem" --user "fixture:$MAGNOLIE_APACHE_PASSWORD" -X OPTIONS "$base/" -o /dev/null
cert_hash=$(openssl x509 -in "$probe/root.pem" -noout -fingerprint -sha1 | cut -d= -f2 | tr -d :)
sudo -n security add-trusted-cert -d -r trustRoot -p ssl -k "$keychain" "$probe/root.pem"

if [[ "${1:-}" == --smoke-cleanup ]]; then
    grep -Fx 'OPTIONS /files/ 200 - TLSv1.2' "$probe/access.log"
    exit 0
fi

MACOSX_DEPLOYMENT_TARGET=12.7 swift test --package-path Magnolie-Organizer-macOS-Beta -c release --jobs 2 \
    --filter testRealApacheTLSOriginalDownloads 2>&1 | tee "$probe/xctest.log"
grep -E '^Test Case .*testRealApacheTLSOriginalDownloads.*passed' "$probe/xctest.log"
grep -E '^apache-tls-publication (strong|weak) bytes=8388731 sha256=[0-9a-f]{64}$' "$probe/xctest.log"
python3 - "$probe/access.log" <<'PY'
import sys
from pathlib import Path

requests = [line.split() for line in Path(sys.argv[1]).read_text().splitlines()]
for mode in ('strong', 'weak'):
    path = f'/files/{mode}/original.png'
    calls = [(method, status, interval) for method, url, status, interval, tls in requests if url == path and status != '401']
    if mode == 'strong':
        assert calls == [('GET', '200', '-'), ('HEAD', '200', '-'), ('GET', '206', 'bytes=1048576-8388730')], calls
    else:
        assert calls == [('GET', '200', '-'), ('GET', '200', '-')], calls
    relevant = [row for row in requests if row[1] in (path, f'/files/{mode}/') and row[2] != '401']
    assert all(row[4] == 'TLSv1.2' for row in relevant), relevant
    assert sum(row[:4] == ['PROPFIND', f'/files/{mode}/', '207', '-'] for row in relevant) == 2, relevant
    for row in relevant:
        print('apache-tls-request', *row)
PY
