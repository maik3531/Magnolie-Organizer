#!/bin/sh
set -eu

WURZEL=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
HANDBUCH=${MAGNOLIE_HANDBUCH_SOURCE:-"$(dirname "$WURZEL")/magnolie-handbuch"}
FASSUNG=$(dpkg-parsechangelog -l"$WURZEL/debian/changelog" -SVersion)
AUSGABE=${1:-"$WURZEL/../Magnolie-Organizer-$FASSUNG-x86_64.AppImage"}
ARBEIT=${APPIMAGE_JAMMY_DIR:-"$WURZEL/bau/appimage-jammy"}
ROOTFS="$ARBEIT/rootfs"
BAU="$ARBEIT/bau"
BASIS="$ARBEIT/ubuntu-base-22.04.5-base-amd64.tar.gz"
BASIS_URL=https://cdimage.ubuntu.com/ubuntu-base/releases/22.04/release/ubuntu-base-22.04.5-base-amd64.tar.gz
BASIS_SHA=242cd8898b33ea806ef5f13b1076ed7c76f9f989d18384452f7166692438ff1a
PROOT_DEB="$ARBEIT/proot_5.1.0-1.3_amd64.deb"
PROOT_URL=https://archive.ubuntu.com/ubuntu/pool/universe/p/proot/proot_5.1.0-1.3_amd64.deb
PROOT_SHA=01a5d27c4ac16e184bdb356c9e69fa7d494325ac653c4cd64fae4c3fc63cdbbb
TALLOC_DEB="$ARBEIT/libtalloc2_2.3.3-2build1_amd64.deb"
TALLOC_URL=https://archive.ubuntu.com/ubuntu/pool/main/t/talloc/libtalloc2_2.3.3-2build1_amd64.deb
TALLOC_SHA=0910059bb0329add8d13b502f5a10d18d5b3c5202fbbbe25ef4f6d58e7edfe6c
PROOT_WURZEL="$ARBEIT/proot"
PROOT="$PROOT_WURZEL/usr/bin/proot"
SNAPSHOT=20260820T000000Z
BASIS_STAND="$SNAPSHOT-openssl-theme1-recurrence-tzdata1-cairo1-eds-soup2-compat1-pdf1-audio1-ibus1"

for befehl in bwrap curl dpkg-deb dpkg-parsechangelog dpkg-query sha256sum tar timeout; do
    command -v "$befehl" >/dev/null || {
        printf '%s\n' "Fehlendes Werkzeug fuer den rootlosen AppImage-Bau: $befehl" >&2
        exit 1
    }
done
[ "$(uname -m)" = x86_64 ] || {
    printf '%s\n' 'Die Jammy-Bauumgebung ist fuer x86_64 festgeschrieben.' >&2
    exit 1
}

mkdir -p "$ARBEIT" "$BAU" "$(dirname -- "$AUSGABE")"
if [ ! -f "$BASIS" ] || [ "$(sha256sum "$BASIS" | cut -d' ' -f1)" != "$BASIS_SHA" ]; then
    rm -f "$BASIS"
    curl -L --fail --retry 3 -o "$BASIS" "$BASIS_URL"
fi
printf '%s  %s\n' "$BASIS_SHA" "$BASIS" | sha256sum -c -
for beschreibung in "$PROOT_DEB|$PROOT_URL|$PROOT_SHA" \
    "$TALLOC_DEB|$TALLOC_URL|$TALLOC_SHA"; do
    ziel=${beschreibung%%|*}
    rest=${beschreibung#*|}
    url=${rest%%|*}
    summe=${rest#*|}
    if [ ! -f "$ziel" ] || [ "$(sha256sum "$ziel" | cut -d' ' -f1)" != "$summe" ]; then
        rm -f "$ziel"
        curl -L --fail --retry 3 -o "$ziel" "$url"
    fi
    printf '%s  %s\n' "$summe" "$ziel" | sha256sum -c -
done
if [ ! -x "$PROOT" ]; then
    rm -rf "$PROOT_WURZEL"
    mkdir -p "$PROOT_WURZEL"
    dpkg-deb -x "$PROOT_DEB" "$PROOT_WURZEL"
    dpkg-deb -x "$TALLOC_DEB" "$PROOT_WURZEL"
fi
export LD_LIBRARY_PATH="$PROOT_WURZEL/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"

MARKER="$ROOTFS/.magnolie-snapshot"
apt_ausfuehren() {
    zeitlimit=600
    [ "$1" != update ] || zeitlimit=180
    for pause in 0 15 45; do
        [ "$pause" -eq 0 ] || sleep "$pause"
        if timeout --foreground "$zeitlimit" "$PROOT" \
                -0 -r "${APT_WURZEL:-$ROOTFS}" -b /dev -b /proc -w / \
                /usr/bin/env DEBIAN_FRONTEND=noninteractive \
                /usr/bin/apt-get -o APT::Sandbox::User=root \
                -o Acquire::Retries=2 -o Acquire::http::Timeout=30 \
                -o Acquire::https::Timeout=30 "$@"; then
            return 0
        fi
        printf '%s\n' 'APT-Aufruf fehlgeschlagen; erneuter Versuch folgt.' >&2
    done
    return 1
}
if [ ! -f "$MARKER" ] || [ "$(cat "$MARKER")" != "$BASIS_STAND" ]; then
    if [ ! -x "$ROOTFS/bin/sh" ]; then
        rm -rf "$ROOTFS"
        mkdir -p "$ROOTFS"
        tar --no-same-owner -xzf "$BASIS" -C "$ROOTFS"
    fi
    printf '%s\n' \
        "deb [check-valid-until=no] https://snapshot.ubuntu.com/ubuntu/$SNAPSHOT jammy main universe" \
        "deb [check-valid-until=no] https://snapshot.ubuntu.com/ubuntu/$SNAPSHOT jammy-updates main universe" \
        "deb [check-valid-until=no] https://snapshot.ubuntu.com/ubuntu/$SNAPSHOT jammy-security main universe" \
        > "$ROOTFS/etc/apt/sources.list"
    rm -f "$ROOTFS/etc/resolv.conf"
    cp /etc/resolv.conf "$ROOTFS/etc/resolv.conf"
    mkdir -p "$ROOTFS/etc/ssl/certs"
    cp /etc/ssl/certs/ca-certificates.crt "$ROOTFS/etc/ssl/certs/ca-certificates.crt"
    apt_ausfuehren update
    apt_ausfuehren install -y --no-install-recommends \
        binutils ca-certificates curl dpkg-dev file gcc gettext gir1.2-ayatanaappindicator3-0.1 \
        gir1.2-ecal-2.0 gir1.2-ebook-1.2 gir1.2-gstreamer-1.0 gir1.2-gtk-3.0 gir1.2-ical-3.0 \
        gir1.2-notify-0.7 gir1.2-webkit2-4.0 gir1.2-xapp-1.0 gobject-introspection \
        ibus-gtk3 libibus-1.0-5 \
        gnome-themes-extra-data libayatana-appindicator3-1 libglib2.0-bin libgtk-3-0 libwebkit2gtk-4.0-37 \
        libxapp1 libfakekey0 libxtst6 xapp python3 python3-cryptography python3-gi python3-gi-cairo \
        python3-ifaddr python3-openssl python3-phonenumbers \
        python3-qrcode python3-zeroconf python3-cffi python3-pil python3-brotli tzdata pulseaudio-utils
    printf '%s\n' "$BASIS_STAND" > "$MARKER"
fi

if [ ! -e "$ROOTFS/usr/lib/x86_64-linux-gnu/libfakekey.so.0" ]; then
    apt_ausfuehren install -y --no-install-recommends libfakekey0 libxtst6
fi

# Keep build dependencies and their APT upgrades out of the platform runtime.
SPELL_ARBEIT=$(mktemp -d "$ARBEIT/spelling-XXXXXX")
trap 'rm -rf -- "$SPELL_ARBEIT"' EXIT
cp -a --reflink=auto "$ROOTFS" "$SPELL_ARBEIT/root"
APT_WURZEL="$SPELL_ARBEIT/root" apt_ausfuehren install -y --no-install-recommends \
    make g++ pkg-config libglib2.0-dev libhunspell-dev libpspell-dev hspell zlib1g-dev \
    python3-enchant hunspell-en-us hunspell-de-de
/bin/sh "$WURZEL/werkzeuge/appimage_enchant.sh" "$SPELL_ARBEIT/root" "$SPELL_ARBEIT" \
    "$ARBEIT/spelling-source-cache" "$SNAPSHOT"

"$PROOT" -0 -r "$ROOTFS" -b /dev -b /proc -b "$WURZEL" -b "$HANDBUCH" -b "$ARBEIT" \
    -b "$(dirname -- "$AUSGABE")" -w "$WURZEL" \
    /usr/bin/env MAGNOLIE_CONTRIBUTOR_HASH="${MAGNOLIE_CONTRIBUTOR_HASH:-}" \
    SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-}" APPIMAGE_BUILD_DIR="$BAU/appimage" \
    APPIMAGE_ENCHANT_PAYLOAD="$SPELL_ARBEIT/payload" \
    APPIMAGE_TOOL_DIR="$BAU/werkzeuge" /bin/sh werkzeuge/appimage_bauen.sh \
    "$AUSGABE"
