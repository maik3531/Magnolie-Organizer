#!/usr/bin/env bash
set -euo pipefail

projekt="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# The F-Droid phase checks the signed reference before and after the public Notes
# tag without signing keys or an APK build.
# Dispatch before cd so caller-supplied relative paths keep their meaning.
if [[ ${1:-} == "--fdroid-updates" ]]; then
    shift
    exec "${MAGNOLIE_FDROID_PYTHON:-python3}" "$projekt/werkzeuge/fdroid_update_gate.py" "$@"
fi
cd "$projekt"

if [[ $# -gt 1 || (${1:-} != "" && ${1:-} != "--signing-only" && ${1:-} != "--inputs-only") ]]; then
    printf 'Aufruf: %s [--inputs-only | --signing-only | --fdroid-updates --fdroiddata DIR --tag TAG --commit SHA --approved-apk-sha256 SHA256 --output DIR [--candidate-repo DIR]]\n' "$0" >&2
    exit 2
fi

pruefe_hash() {
    local erwartet="$1"
    local datei="$2"

    if [[ ! -f "$datei" ]]; then
        printf 'Release abgewiesen: %s fehlt.\n' "$datei" >&2
        exit 1
    fi

    local aktuell
    aktuell="$(sha256sum "$datei" | cut -d ' ' -f 1)"
    if [[ "$aktuell" != "$erwartet" ]]; then
        printf 'Release abgewiesen: %s wurde gegenueber dem freigegebenen Stand geaendert.\n' "$datei" >&2
        exit 1
    fi
}

# Pin the released launcher and Wrapper JAR independently of the distribution.
pruefe_hash "734b3879d3501dce471cf0522d3bcbafe76873d9fc5129345b67fb43bd15e933" "gradlew"
if [[ ! -x gradlew ]]; then
    printf '%s\n' 'Release abgewiesen: gradlew ist nicht ausfuehrbar.' >&2
    exit 1
fi
pruefe_hash "81a82aaea5abcc8ff68b3dfcb58b3c3c429378efd98e7433460610fecd7ae45f" "gradle/wrapper/gradle-wrapper.jar"
pruefe_hash "f34e21a981617b8ab59ecbb41b541b35dcf724e01c246e1c0fc8c5420cb66ec0" "gradle/wrapper/gradle-wrapper.properties"
pruefe_hash "49c3787f8264fd3e57f733a5d8d5fb2a5439fd722f08eaeb8e5c103b6a898a0c" "gradle/verification-metadata.xml"
pruefe_hash "5e2d075903b5cd264613e7538c7c51b1484fe2ed489d4ead3e6b4ba0cf3911c4" "settings-gradle.lockfile"
pruefe_hash "49ca7d5935fed719031bcdd2d6b10e563ff124564cbeeaaa69b2573ede5fa444" "app/gradle.lockfile"

dynamische_version='(latest|snapshot|\+|\*|[.]x|\[|\]|\(|\))'
# TOML supports both basic (double-quoted) and literal (single-quoted) strings.
if grep -Eiq -e "=[[:space:]]*\"[^\" ]*${dynamische_version}[^\" ]*\"" \
    -e "=[[:space:]]*'[^' ]*${dynamische_version}[^' ]*'" "gradle/libs.versions.toml"; then
    printf 'Release abgewiesen: Der Versionskatalog enthaelt eine dynamische Version.\n' >&2
    exit 1
elif [[ $? -ne 1 ]]; then
    exit 1
fi

if grep -Eiq "\"[^\" ]+:[^\" ]+:[^\" ]*${dynamische_version}[^\" ]*\"" \
    "build.gradle.kts" "settings.gradle.kts" "app/build.gradle.kts"; then
    printf 'Release abgewiesen: Ein Gradle-Skript enthaelt eine dynamische Version.\n' >&2
    exit 1
elif [[ $? -ne 1 ]]; then
    exit 1
fi

if [[ ${1:-} == "--inputs-only" ]]; then
    printf '%s\n' 'Notes-Releaseeingaben bestanden.'
    exit 0
fi

gradle_parameter=(
    --offline
    --no-daemon
    --dependency-verification strict
)

# Diese separate Phase muss erfolgreich sein, bevor irgendein Release-Build startet.
./gradlew "${gradle_parameter[@]}" pruefeReleaseSigningKonfiguration
if [[ ${1:-} == "--signing-only" ]]; then
    exit 0
fi

./gradlew \
    "${gradle_parameter[@]}" \
    clean testReleaseUnitTest lintRelease \
    assembleDebug assembleRelease assembleReleaseAndroidTest assembleFixture
./gradlew "${gradle_parameter[@]}" testReleaseUnitTest -PmagnolieCrossTests=true --rerun-tasks

sdk="${ANDROID_SDK_ROOT:-${ANDROID_HOME:-}}"
apksigner="$(printf '%s\n' "$sdk"/build-tools/*/apksigner | sort -V | tail -n 1)"
release_apk="app/build/outputs/apk/release/app-release.apk"
if [[ -z "${MAGNOLIE_RELEASE_CERT_SHA256:-}" ]]; then
    printf 'Release abgewiesen: MAGNOLIE_RELEASE_CERT_SHA256 fehlt.\n' >&2
    exit 1
fi
fingerprint() {
    # Build Tools 37 prefixes signers with their scheme; one certificate may
    # appear for several schemes. Keep all distinct APK signer digests.
    "$apksigner" verify --verbose --print-certs "$1" |
        sed -nE 's/^(Signer #[0-9]+|V[0-9]+(\.[0-9]+)? Signer( #[0-9]+)?):? certificate SHA-256 digest: ([[:xdigit:]]{64})[[:space:]]*$/\4/p' |
        tr 'A-F' 'a-f' |
        sort -u
}
if ! release_fingerprint="$(fingerprint "$release_apk")" ||
   [[ "$release_fingerprint" != "${MAGNOLIE_RELEASE_CERT_SHA256,,}" ]]; then
    printf 'Release abgewiesen: unerwarteter Produktionsfingerabdruck.\n' >&2; exit 1;
fi
if [[ -n "${MAGNOLIE_PREDECESSOR_APK:-}" ]]; then
    [[ -n "${MAGNOLIE_PREDECESSOR_CERT_SHA256:-}" ]] || {
        printf 'Vorgaenger-APK angegeben, aber MAGNOLIE_PREDECESSOR_CERT_SHA256 fehlt.\n' >&2; exit 1;
    }
    [[ -s "$MAGNOLIE_PREDECESSOR_APK" ]] || { printf 'Vorgaenger-APK fehlt.\n' >&2; exit 1; }
    if ! predecessor_fingerprint="$(fingerprint "$MAGNOLIE_PREDECESSOR_APK")" ||
       [[ "$predecessor_fingerprint" != "${MAGNOLIE_PREDECESSOR_CERT_SHA256,,}" ]]; then
        printf 'Vorgaenger-APK hat nicht den zwingend angegebenen Fingerabdruck.\n' >&2; exit 1;
    fi
    [[ "$predecessor_fingerprint" == "$release_fingerprint" ]] || {
        printf 'Vorgaenger-APK hat nicht denselben Produktionsfingerabdruck.\n' >&2; exit 1;
    }
fi
./werkzeuge/installed-smoke.sh
printf '%s\n' 'Notes-Paketpruefung bestanden. Fuer eine neue Notes-Version --fdroid-updates vor dem oeffentlichen Tag und vor der F-Droid-Einreichung ausfuehren; siehe F-DROID.md.'
