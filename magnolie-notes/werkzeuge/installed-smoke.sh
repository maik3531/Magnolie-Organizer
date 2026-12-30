#!/usr/bin/env bash
set -euo pipefail

projekt="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
sdk="${ANDROID_SDK_ROOT:-${ANDROID_HOME:-}}"
adb="$sdk/platform-tools/adb"
emulator="$sdk/emulator/emulator"
paket="io.gitlab.maik3531.magnolienotes"
release="$projekt/app/build/outputs/apk/release/app-release.apk"
fixture="$projekt/app/build/outputs/apk/fixture/app-fixture.apk"
android_test="$projekt/app/build/outputs/apk/androidTest/release/app-release-androidTest.apk"

[[ -x "$adb" ]] || { printf 'Installed-Smoke: adb fehlt.\n' >&2; exit 1; }
[[ -s "$release" && -s "$fixture" && -s "$android_test" ]] || {
    printf 'Installed-Smoke: Release-, Fixture- oder Release-Instrumentation-APK fehlt.\n' >&2; exit 1;
}

neues_pruefverzeichnis() {
    (
        local basis="${1:-}" pfad
        [[ "$basis" == /* && "$basis/" != */../* ]] || exit 1
        pfad="$basis"
        while [[ -n "$pfad" ]]; do
            [[ ! -L "$pfad" ]] || exit 1
            pfad="${pfad%/*}"
        done
        umask 077 || exit 1
        mkdir -p -- "$basis" || exit 1
        mktemp -d -- "$basis/versuch.XXXXXXXXXX" || exit 1
    )
}

tmp="$(neues_pruefverzeichnis "$projekt/app/build/tmp/installed-smoke")" || {
    printf 'Installed-Smoke: Protokollordner unter %s/app/build/tmp/installed-smoke konnte nicht erstellt werden.\n' "$projekt" >&2
    exit 1
}
printf 'Installed-Smoke: Protokolle: %s\n' "$tmp" >&2

serial="${MAGNOLIE_ANDROID_TEST_SERIAL:-}"
emulator_pid=""
dediziert=0
if [[ -z "$serial" && -n "${MAGNOLIE_ANDROID_TEST_AVD:-}" ]]; then
    avd="$MAGNOLIE_ANDROID_TEST_AVD"
    "$emulator" -list-avds | grep -Fxq "$avd" || {
        printf 'Installed-Smoke: dediziertes AVD nicht vorhanden.\n' >&2; exit 1;
    }
    port="${MAGNOLIE_ANDROID_TEST_EMULATOR_PORT:-5580}"
    serial="emulator-$port"
    dediziert=1
elif [[ -z "$serial" ]]; then
    printf 'Installed-Smoke: MAGNOLIE_ANDROID_TEST_SERIAL oder MAGNOLIE_ANDROID_TEST_AVD ist erforderlich.\n' >&2
    exit 1
elif [[ "${MAGNOLIE_ANDROID_TEST_DEVICE_CONFIRMED:-0}" != 1 ]]; then
    printf 'Installed-Smoke: ein physisches/externes Geraet wird nur mit MAGNOLIE_ANDROID_TEST_DEVICE_CONFIRMED=1 veraendert.\n' >&2
    exit 1
fi

# Gradle trennt ANDROID_SERIAL am Komma; adb -s erhält genau ein Ziel.
if ! (
    LC_ALL=C
    [[ "$serial" != *[,[:cntrl:][:space:]]* && ( "$dediziert" == 0 || "$port" =~ ^[0-9]+$ ) ]]
); then
    printf 'Installed-Smoke: kein eindeutiges Testziel.\n' >&2
    exit 1
fi

apksigner="$(printf '%s\n' "$sdk"/build-tools/*/apksigner | sort -V | tail -n 1)"
[[ -f "$apksigner" && -x "$apksigner" ]] || { printf 'Installed-Smoke: apksigner fehlt oder ist nicht ausfuehrbar.\n' >&2; exit 1; }
debug_store="${HOME}/.android/debug.keystore"
[[ -f "$debug_store" && -s "$debug_store" ]] || { printf 'Installed-Smoke: lokaler Debug-Keystore fehlt.\n' >&2; exit 1; }
test_release="$tmp/app-release-test-signed.apk"
debug_android_test="$tmp/app-release-androidTest-debug-signed.apk"

paketzeile() {
    local rolle="$1" datei="$2" ausgabe LC_ALL=C
    [[ ! -L "$datei" && -f "$datei" && -s "$datei" ]] || return 1
    sha256sum <"$datei" | {
        # Bis EOF lesen; ein NUL vor EOF ist keine gueltige Ausgabe.
        if IFS= read -r -d '' ausgabe; then return 1; fi
        [[ "$ausgabe" =~ ^([0-9a-f]{64})"  -"$'\n'$ ]] || return 1
        printf '%s  %s\n' "${BASH_REMATCH[1]}" "$rolle"
    }
}

ausgangspakete() {
    paketzeile release "$release" || return 1
    paketzeile androidTest "$android_test" || return 1
    paketzeile fixture "$fixture" || return 1
    if [[ -n "$vorgaenger" ]]; then
        paketzeile predecessor "$vorgaenger" || return 1
    fi
}

debugpakete() {
    paketzeile debugRelease "$test_release" || return 1
    paketzeile debugAndroidTest "$debug_android_test" || return 1
}

pruefe_paketstand() {
    local aktuell
    if aktuell="$(ausgangspakete && debugpakete)" &&
        [[ "$aktuell" == "$erwartet" && ! -L "$beleg" && -f "$beleg" ]] &&
        printf '%s\n' "$erwartet" | cmp -s - "$beleg"; then
        return 0
    fi
    printf 'Installed-Smoke: APK-Stand oder Pruefbeleg fehlt, ist unlesbar oder wurde veraendert.\n' >&2
    return 1
}

readonly vorgaenger="${MAGNOLIE_PREDECESSOR_APK:-}"
readonly beleg="$tmp/prepared-apks.sha256"
ausgang="$(ausgangspakete)" || {
    printf 'Installed-Smoke: Ausgangs-APKs ungueltig oder nicht lesbar.\n' >&2
    exit 1
}
readonly ausgang

"$apksigner" sign --ks "$debug_store" --ks-pass pass:android --key-pass pass:android \
    --ks-key-alias androiddebugkey --out "$test_release" "$release"
"$apksigner" sign --ks "$debug_store" --ks-pass pass:android --key-pass pass:android \
    --ks-key-alias androiddebugkey --out "$debug_android_test" "$android_test"

for testkopie in "$test_release" "$debug_android_test"; do
    [[ ! -L "$testkopie" && -f "$testkopie" && -s "$testkopie" ]] || {
        printf 'Installed-Smoke: Debug-Testkopie fehlt oder ist ungueltig: %s\n' "$testkopie" >&2
        exit 1
    }
done

nach_signieren="$(ausgangspakete)" || exit 1
[[ "$nach_signieren" == "$ausgang" ]] || {
    printf 'Installed-Smoke: Ausgangs-APKs beim Signieren veraendert.\n' >&2
    exit 1
}
kopien="$(debugpakete)" || exit 1
readonly erwartet="$ausgang"$'\n'"$kopien"
(
    umask 077
    set -C
    [[ ! -e "$beleg" && ! -L "$beleg" ]] || exit 1
    printf '%s\n' "$erwartet" >"$beleg"
)
pruefe_paketstand

trap '[[ -z "$emulator_pid" ]] || kill "$emulator_pid" 2>/dev/null || true' EXIT
if [[ "$dediziert" == 1 ]]; then
    "$emulator" -avd "$avd" -port "$port" -no-snapshot-save -no-window >"$tmp/emulator.log" 2>&1 &
    emulator_pid=$!
fi
"$adb" -s "$serial" wait-for-device
boot_abgeschlossen() {
    local antwort
    antwort=$(
        "$adb" -s "$serial" shell getprop sys.boot_completed | LC_ALL=C tr '\000' '?' || exit 1
        # Marker bewahrt alle abschliessenden Zeilenumbrueche in der Variablen.
        printf ':'
    ) || return 1
    [[ "$antwort" == '1:' || "$antwort" == $'1\n:' || "$antwort" == $'1\r\n:' ]]
}

for _ in {1..120}; do
    boot_abgeschlossen 2>/dev/null && break
    sleep 1
done
boot_abgeschlossen || {
    printf 'Installed-Smoke: Testgeraet wurde nicht bereit.\n' >&2; exit 1;
}

pruefe_instrumentierung() {
    # Startup (1), Migration (1), AndroidKeyStore (7).
    LC_ALL=C awk '
        { sub(/\r$/, "") }
        /INSTRUMENTATION_RESULT:/ { result = 1 }
        # Ältere Runner liefern nur Summen. Jeder Status erfordert die ganze Folge.
        /INSTRUMENTATION_STATUS/ {
            if (result || codes || finished == 9) exit 1
            status = 1
            if ($0 ~ /^INSTRUMENTATION_STATUS: (class|test|numtests|current)=/) {
                line = substr($0, length("INSTRUMENTATION_STATUS: ") + 1)
                eq = index(line, "=")
                key = substr(line, 1, eq - 1)
                value = substr(line, eq + 1)
                if ((key in field) || value !~ /[^[:space:]]/ || value ~ /INSTRUMENTATION_STATUS/) exit 1
                field[key] = value
            } else {
                if ($0 != "INSTRUMENTATION_STATUS_CODE: " (active ? 0 : 1)) exit 1
                if (!("class" in field) || !("test" in field) || field["numtests"] !~ /^9$/ ||
                    field["current"] !~ /^[1-9]$/ || field["current"] != finished + 1) exit 1

                # Längenpräfix trennt Klasse und Methode auch bei beliebigen Namen.
                id = length(field["class"]) ":" field["class"] field["test"]
                if (!active) {
                    if (id in seen) exit 1
                    seen[id] = 1
                    started = id
                    active = 1
                } else {
                    if (id != started) exit 1
                    finished++
                    active = 0
                }
                for (key in field) delete field[key]
            }
        }
        $0 == "INSTRUMENTATION_RESULT: failures=0" { failures++; next }
        $0 == "INSTRUMENTATION_RESULT: numtests=9" { ran++; next }
        $0 == "INSTRUMENTATION_RESULT: declaredtests=9" { declared++; next }
        $0 == "INSTRUMENTATION_CODE: -1" {
            if (++codes != 1 || failures != 1 || ran != 1 || declared != 1) exit 1
            next
        }
        /INSTRUMENTATION_RESULT:[[:space:]]*(failures|numtests|declaredtests)/ { exit 1 }
        /INSTRUMENTATION_(CODE|FAILED|ABORTED)/ { exit 1 }
        END {
            if (status && finished != 9) exit 1
            if (codes != 1 || failures != 1 || ran != 1 || declared != 1) exit 1
        }
    ' <"$1"
}

pruefe_startprotokoll() {
    if LC_ALL=C grep -Ei 'FATAL EXCEPTION|ANR in io[.]gitlab[.]maik3531[.]magnolienotes' -- "$1" >/dev/null; then
        printf 'Installed-Smoke: Absturz oder ANR in %s.\n' "$1" >&2
        return 1
    else
        [[ $? == 1 ]]
    fi
}

paket_uid() {
    LC_ALL=C awk '
        { sub(/\r$/, "") }
        /^[[:space:]]*appId=/ {
            if (++count != 1 || $1 !~ /^appId=[0-9]+$/) exit 1
            for (i = 2; i <= NF; i++) if ($i ~ /^appId=/) exit 1
            uid = substr($1, 7)
        }
        END { if (count != 1 || uid == "") exit 1; print uid }
    '
}

smoke_start() {
    local name="$1"
    local previous="${2:-}"
    "$adb" -s "$serial" shell pm grant "$paket" android.permission.POST_NOTIFICATIONS >/dev/null 2>&1 || true
    "$adb" -s "$serial" shell am force-stop "$paket"
    "$adb" -s "$serial" logcat -c
    local startzeit uid pid previous_uid current_uid
    startzeit="$(date --iso-8601=ns)"
    uid="$("$adb" -s "$serial" shell dumpsys package "$paket" | paket_uid)" || {
        printf 'Installed-Smoke: UID fehlt, ist ungueltig oder mehrdeutig (%s).\n' "$name" >&2
        return 1
    }
    "$adb" -s "$serial" shell monkey -p "$paket" -c android.intent.category.LAUNCHER 1 >/dev/null
    sleep 5
    pid="$("$adb" -s "$serial" shell pidof "$paket" | tr -d '\r')"
    [[ "$pid" =~ ^[0-9]+$ && "$uid" =~ ^[0-9]+$ ]]
    if [[ -n "$previous" ]]; then
        if ! previous_uid="$(grep '^uid=' "$tmp/$previous-process.txt")" ||
            [[ "$previous_uid" != "uid=$uid" ]]; then
            printf 'Installed-Smoke: UID fehlt, ist mehrdeutig oder wechselt (%s -> %s).\n' "$previous" "$name" >&2
            return 1
        fi
    fi
    printf 'start=%s\npid=%s\nuid=%s\nserial=%s\n' "$startzeit" "$pid" "$uid" "$serial" >"$tmp/$name-process.txt"
    "$adb" -s "$serial" logcat --pid="$pid" -d >"$tmp/$name-logcat.txt"
    pruefe_startprotokoll "$tmp/$name-logcat.txt"
    "$adb" -s "$serial" shell dumpsys activity activities >"$tmp/$name-activity.txt"
    grep -Eq 'mResumedActivity.*io[.]gitlab[.]maik3531[.]magnolienotes/[.]MainActivity|topResumedActivity=.*io[.]gitlab[.]maik3531[.]magnolienotes/[.]MainActivity' "$tmp/$name-activity.txt"
    "$adb" -s "$serial" shell dumpsys package "$paket" >"$tmp/$name-package.txt"
    if ! current_uid="$(paket_uid <"$tmp/$name-package.txt")" || [[ "$current_uid" != "$uid" ]]; then
        printf 'Installed-Smoke: UID nach Start fehlt, ist mehrdeutig oder wechselt (%s).\n' "$name" >&2
        return 1
    fi
}

instrumentiere() {
    local name="$1"
    local test_apk="$2"
    local sentinel="${3:-}"
    case "$#:$name:$sentinel" in
        3:upgrade:false|3:upgrade-fixture:true) ;;
        *)
            printf 'Installed-Smoke: Sentinel-Vorgabe fehlt, ist mehrdeutig oder falsch (%s).\n' "$name" >&2
            return 1
            ;;
    esac
    "$adb" -s "$serial" uninstall "$paket.test" >/dev/null 2>&1 || true
    "$adb" -s "$serial" install -r "$test_apk" >/dev/null
    "$adb" -s "$serial" logcat -c
    "$adb" -s "$serial" shell am instrument -r -w -e expect_upgrade_sentinel "$sentinel" \
        "$paket.test/$paket.MagnolieTestRunner" >"$tmp/$name-instrumentation.txt"
    local protokoll="$tmp/$name-instrumentation-logcat.txt"
    "$adb" -s "$serial" logcat -d >"$protokoll" || return 1
    LC_ALL=C grep '[^[:space:]]' -- "$protokoll" >/dev/null || {
        printf 'Installed-Smoke: Instrumentierungsprotokoll fehlt, ist unlesbar oder leer (%s).\n' "$name" >&2
        return 1
    }
    pruefe_startprotokoll "$protokoll" || return 1
    pruefe_instrumentierung "$tmp/$name-instrumentation.txt" || {
        printf 'Installed-Smoke: Instrumentierung fehlgeschlagen (%s, expect_upgrade_sentinel=%s).\n' "$name" "$sentinel" >&2
        return 1
    }
}

pruefe_connected_protokoll() {
    # Nur Konsolenplausibilitaet; kein Nachweis einzelner Geraetetests.
    [[ $# == 1 && ! -L "$1" && -f "$1" && -r "$1" && -s "$1" ]] || return 1
    # NUL vor awk in verbotenes ESC wandeln. Die Endmarke muss nach LF allein stehen.
    { LC_ALL=C tr '\000' '\033' <"$1" && printf '\034\n'; } | LC_ALL=C awk '
        $0 == "\034" { ende++; next }
        {
            sub(/\r$/, "")
            if (ende || /[\001-\010\013-\037\177]/) exit 1
        }
        /No tests found, nothing to do[.]|BUILD FAILED|FAILURE:|(^|[[:space:]])FAILED([[:space:]]|$)/ { exit 1 }
        $0 == "> Task :app:connectedReleaseAndroidTest" {
            if (erfolg) exit 1
            ziel = 1
            next
        }
        />[[:space:]]+Task[[:space:]]+:app:connectedReleaseAndroidTest([[:space:]]|$)/ { exit 1 }
        /BUILD SUCCESSFUL/ {
            if (!ziel || ++erfolg != 1) exit 1
            if ($0 !~ /^BUILD SUCCESSFUL in ([0-9]+d )?([0-9]+h )?([0-9]+m )?[0-9]+([.,][0-9]+)?m?s$/) exit 1
        }
        END { if (ende != 1 || erfolg != 1) exit 1 }
    '
}

# Ein dediziertes AVD darf verwaltet werden; externe/physische Geraete wurden oben bestaetigt.
pruefe_paketstand
"$adb" -s "$serial" uninstall "$paket.test" >/dev/null 2>&1 || true
"$adb" -s "$serial" uninstall "$paket" >/dev/null 2>&1 || true
sleep 2
"$adb" -s "$serial" install "$release" >/dev/null
smoke_start frisch

"$adb" -s "$serial" uninstall "$paket" >/dev/null
sleep 2
if [[ -n "${MAGNOLIE_PREDECESSOR_APK:-}" ]]; then
    "$adb" -s "$serial" install "$MAGNOLIE_PREDECESSOR_APK" >/dev/null
    smoke_start vorgaenger
    "$adb" -s "$serial" install -r "$release" >/dev/null
    smoke_start upgrade vorgaenger
    instrumentiere upgrade "$android_test" false
    "$adb" -s "$serial" uninstall "$paket.test" >/dev/null
    "$adb" -s "$serial" uninstall "$paket" >/dev/null
    sleep 2
fi

# Only the plaintext fixture creates fixture-notiz. Always require the
# sentinel in this separate test; never substitute it for the signed upgrade.
"$adb" -s "$serial" install "$fixture" >/dev/null
smoke_start vorgaenger-fixture
"$adb" -s "$serial" install -r "$test_release" >/dev/null
smoke_start upgrade-fixture vorgaenger-fixture
instrumentiere upgrade-fixture "$debug_android_test" true

"$adb" -s "$serial" uninstall "$paket" >/dev/null
sleep 2
"$adb" -s "$serial" install "$release" >/dev/null
smoke_start r8
"$adb" -s "$serial" uninstall "$paket.test" >/dev/null 2>&1 || true
pruefe_paketstand
connected_status=0
ANDROID_SERIAL="$serial" ./gradlew --offline --no-daemon --dependency-verification strict --console=plain :app:connectedReleaseAndroidTest \
    >"$tmp/connectedReleaseAndroidTest.txt" 2>"$tmp/connectedReleaseAndroidTest.stderr.txt" || {
    connected_status=$?
    printf 'Installed-Smoke: Gradle connectedReleaseAndroidTest oder Umleitung fehlgeschlagen (Status %d).\n' "$connected_status" >&2 || :
}
pruefe_paketstand
if (( connected_status != 0 )); then
    exit "$connected_status"
fi
pruefe_connected_protokoll "$tmp/connectedReleaseAndroidTest.txt"

printf 'Installed-Smoke erfolgreich; Protokolle: %s (AVD=%s)\n' "$tmp" "$dediziert"
