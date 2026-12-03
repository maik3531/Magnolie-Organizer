#!/bin/sh
set -eu

werkzeuge=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$1
arbeit=$2
cache=$3
snapshot=$4
ausgabe="$arbeit/payload"
quellen="$ausgabe/usr/share/doc/magnolie-organizer/spelling-source"
lib="$ausgabe/usr/lib"
jammy_lib="$root/usr/lib/x86_64-linux-gnu"

test "$snapshot" = 20260820T000000Z
test ! -e "$ausgabe"
mkdir -p "$cache" "$quellen" "$arbeit/build" "$arbeit/install"
while read -r sha pfad; do
    datei=${pfad##*/}
    archiv="$cache/$datei"
    if ! printf '%s  %s\n' "$sha" "$archiv" | sha256sum -c --status; then
        download="$arbeit/$datei"
        curl --fail --location --retry 3 --max-time 120 \
            "https://snapshot.ubuntu.com/ubuntu/$snapshot/$pfad" -o "$download"
        printf '%s  %s\n' "$sha" "$download" | sha256sum -c -
        mv -f -- "$download" "$archiv"
    fi
    install -m 0644 "$archiv" "$quellen/$datei"
    printf '%s  %s\n' "$sha" "$datei" >> "$quellen/SHA256SUMS"
done < "$werkzeuge/appimage-enchant-sources.sha256"
(cd "$quellen"; sha256sum -c --quiet SHA256SUMS)

# Reject mismatched runtime libraries or dictionaries after an APT refresh.
while read -r paket fassung; do
    actual=$(dpkg-query --admindir="$root/var/lib/dpkg" -W -f='${Version}' "$paket")
    if [ "$actual" != "$fassung" ]; then
        printf '%s: expected %s, got %s\n' "$paket" "$fassung" "$actual" >&2
        exit 1
    fi
    install -m 0644 "$root/usr/share/doc/$paket/copyright" "$quellen/$paket-copyright"
done <<'EOF'
libenchant-2-2 2.3.2-1ubuntu2
libaspell15 0.60.8-4build1
libhunspell-1.7-0 1.7.0-4build1
hspell 1.4-3.1build1
python3-enchant 3.2.0-1
hunspell-de-de 20161207-9
hunspell-en-us 1:2020.12.07-2
EOF
for lizenz in GPL-2 GPL-3 LGPL-2 LGPL-2.1 LGPL-3 GFDL-1.2 MPL-1.1; do
    install -m 0644 "$root/usr/share/common-licenses/$lizenz" "$quellen/$lizenz"
done
tar -xOzf "$quellen/hspell_1.4.orig.tar.gz" hspell-1.4/COPYING > "$quellen/hspell-COPYING"

# Mount the prepared Jammy compiler once, without network or host libraries.
# PRoot remains responsible for APT and the regular AppImage packaging step.
bwrap --die-with-parent --unshare-user --unshare-net \
    --ro-bind "$root" / --bind "$arbeit/build" /mnt --bind "$arbeit/install" /opt \
    --ro-bind "$quellen" /media --dev /dev --proc /proc --tmpfs /tmp \
    --chdir /mnt --clearenv --setenv PATH /usr/bin:/bin --setenv HOME /tmp \
    --setenv LC_ALL C.UTF-8 /bin/sh -eu -c '
        dpkg-source --no-check -x /media/enchant-2_2.3.2-1ubuntu2.dsc /mnt/enchant
        cd /mnt/enchant
        ./configure --prefix=/usr --libdir=/usr/lib --sysconfdir=/usr/etc \
            --enable-relocatable --with-hunspell --with-aspell --with-hspell \
            --without-nuspell --without-voikko --without-zemberek --disable-gcc-warnings
        grep -Fx "#define ENABLE_RELOCATABLE 1" config.h
        make -j2
        make DESTDIR=/opt install
    '
install -d "$lib/enchant-2" "$lib/python3/dist-packages" "$ausgabe/usr/share/hunspell"
install -m 0755 "$arbeit/install/usr/lib/libenchant-2.so.2" "$lib/"
for provider in aspell hspell hunspell; do
    install -m 0755 "$arbeit/install/usr/lib/enchant-2/enchant_$provider.so" "$lib/enchant-2/"
done
for datei in libaspell.so.15 libhunspell-1.7.so.0; do
    install -m 0755 "$jammy_lib/$datei" "$lib/"
done
cp -a "$root/usr/lib/python3/dist-packages/enchant" "$lib/python3/dist-packages/"
find "$lib/python3/dist-packages/enchant" -type f -name '*.pyc' -delete
for sprache in de_DE en_US; do
    for endung in aff dic; do
        install -m 0644 "$root/usr/share/hunspell/$sprache.$endung" "$ausgabe/usr/share/hunspell/"
    done
done
find "$ausgabe" -type d -exec chmod 0755 {} +
chmod 0644 "$quellen/SHA256SUMS" "$quellen/hspell-COPYING"
