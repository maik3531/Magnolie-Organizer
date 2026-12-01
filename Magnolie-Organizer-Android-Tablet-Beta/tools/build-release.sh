#!/usr/bin/env bash
# Refs #810: bounded unsigned production build; signing remains a separate gate.
set -euo pipefail
ROOT="$(dirname "$(dirname "$(realpath "$0")")")"
if [[ $# == 1 && "$1" == --help ]]; then
    exec python3 -B "$ROOT/tools/release-build.py" --help
fi
export JAVA_HOME="${JAVA_HOME:-/usr/lib/jvm/java-21-openjdk-amd64}"
if [[ -n "${ANDROID_HOME:-}" && -n "${ANDROID_SDK_ROOT:-}" &&
      "$(realpath -m "$ANDROID_HOME")" != "$(realpath -m "$ANDROID_SDK_ROOT")" ]]; then
    printf '%s\n' 'ANDROID_HOME and ANDROID_SDK_ROOT must identify the same SDK' >&2; exit 2
fi
export ANDROID_HOME="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/.local/share/android-sdk}}"
export ANDROID_SDK_ROOT="$ANDROID_HOME"
export GRADLE_USER_HOME="${GRADLE_USER_HOME:-$HOME/.gradle}"
export MAGNOLIE_JS_RUNTIME="${MAGNOLIE_JS_RUNTIME:-$HOME/.bun/bin/bun}"
# Validate arguments, policy and the exact checkout before starting a service.
python3 -B "$ROOT/tools/release-build.py" --preflight "$@"
bash "$ROOT/tools/build-beta.sh" --readiness >/dev/null
printf '%s\n' 'Existing production-build prerequisites ready; no key generation or emulator start.'
exec systemd-run --user --wait --pipe --collect \
    --setenv="MAGNOLIE_JS_RUNTIME=$MAGNOLIE_JS_RUNTIME" \
    --setenv="ANDROID_HOME=$ANDROID_HOME" --setenv="ANDROID_SDK_ROOT=$ANDROID_SDK_ROOT" \
    --setenv="NODE_PATH=${NODE_PATH:-}" \
    --setenv="JAVA_HOME=$JAVA_HOME" --setenv="GRADLE_USER_HOME=$GRADLE_USER_HOME" \
    -p MemoryMax=6G -p MemorySwapMax=0 -p CPUQuota=200% -p RuntimeMaxSec=890 \
    -p TimeoutStopSec=10 -p KillMode=control-group -p UMask=0077 \
    --working-directory="$ROOT" python3 -B tools/release-build.py "$@" </dev/null
