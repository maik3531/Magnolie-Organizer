#!/usr/bin/env bash
# Refs #810: transfer exact native outputs without creating a public artifact.
set -euo pipefail
umask 077

[[ "$MAC_ARCH" == arm64 || "$MAC_ARCH" == x86_64 ]]
[[ "$(uname -s):$(uname -m)" == "Darwin:$MAC_ARCH" ]]
[[ "$MAC_SOURCE_COMMIT" =~ ^[0-9a-f]{40}$ ]]
[[ "$MAC_SOURCE_SHA256" =~ ^[0-9a-f]{64}$ ]]
state="$RUNNER_TEMP/private-mac-package"
product="$state/product"
proof="$state/proof"
candidate="$state/candidate"

registry() {
    [[ "$PACKAGE_PROJECT" =~ ^[0-9]+$ ]] || return 1
    [[ -n "$PACKAGE_USER" && -n "$PACKAGE_TOKEN" ]] || return 1
    printf 'https://gitlab.com/api/v4/projects/%s/packages/generic' "$PACKAGE_PROJECT"
}

fetch_intel_evidence() {
    local reference=$1 prior=$2
    [[ "$MAC_ARCH" == x86_64 && "$reference" =~ ^([0-9]+):([0-9a-f]{64})$ ]]
    local previous_run="${BASH_REMATCH[1]}" previous_digest="${BASH_REMATCH[2]}"
    [[ "$previous_run" != "$GITHUB_RUN_ID" ]]
    local url
    url="$(registry)/macos-candidate-return/$previous_run-1/x86_64-evidence.tar"
    curl --silent --show-error --fail --location --proto '=https' --proto-redir '=https' \
        --connect-timeout 15 --max-time 120 --max-filesize 33554432 --user "$PACKAGE_USER:$PACKAGE_TOKEN" \
        --output "$prior" "$url"
    printf '%s  %s\n' "$previous_digest" "$prior" | shasum -a 256 -c -
}

fetch_source() {
    mkdir -p "$product" "$proof"
    local url
    url="$(registry)/macos-candidate-source/$MAC_SOURCE_COMMIT/source.git.tar"
    curl --silent --show-error --fail --location --proto '=https' --proto-redir '=https' \
        --connect-timeout 15 --max-time 240 --user "$PACKAGE_USER:$PACKAGE_TOKEN" \
        --output "$state/source.git.tar" "$url"
    (cd "$state"; printf '%s  source.git.tar\n' "$MAC_SOURCE_SHA256" | shasum -a 256 -c -)
    tar -xf "$state/source.git.tar" -C "$product"
    test "$(git -C "$product" rev-list --all --count)" = 2
    test -z "$(git -C "$product" remote -v)"
    test "$(git -C "$product" rev-parse HEAD)" = "$MAC_SOURCE_COMMIT"
    test "$(git -C "$product" rev-parse refs/heads/published-oracle)" = \
        067c38934b539943d8e1720abafd8a80b401d797
    # The archived repository carries Linux's configuration. On a
    # case-insensitive APFS volume, Tests/ and tests/ share a directory.
    mkdir "$state/Case-Probe"
    if [[ "$state/Case-Probe" -ef "$state/case-probe" ]]; then
        git -C "$product" config --local core.ignoreCase true
    fi
    rmdir "$state/Case-Probe"
    git -C "$product" read-tree "$MAC_SOURCE_COMMIT"
    (umask 022; GIT_LFS_SKIP_SMUDGE=1 git -C "$product" checkout-index --all)
    git -C "$product" diff --quiet "$MAC_SOURCE_COMMIT"
    git -C "$product" --no-optional-locks status --porcelain=v1 --untracked-files=all \
        > "$proof/git-status-after-extract.txt"
    if [[ -n "${MAC_PRIOR_HOST_EVIDENCE:-}" ]]; then
        fetch_intel_evidence "$MAC_PRIOR_HOST_EVIDENCE" "$state/prior-host.tar"
    fi
    if [[ -n "${MAC_PRIOR_RELEASE_EVIDENCE:-}" ]]; then
        [[ -n "${MAC_PRIOR_HOST_EVIDENCE:-}" ]]
        fetch_intel_evidence "$MAC_PRIOR_RELEASE_EVIDENCE" "$state/prior-release.tar"
    fi
}

build_image() (
    # Keep the normal package modes inside the private runner directory.
    umask 022
    export HOMEBREW_NO_AUTO_UPDATE=1
    if ! brew list gettext >/dev/null 2>&1; then brew install gettext; fi
    export PATH="$(brew --prefix gettext)/bin:$PATH"
    cd "$product/magnolie-organizer"
    mkdir -p web/i18n
    while IFS= read -r language; do
        python3 -B werkzeuge/po_zu_js.py "$language" "po/$language.po" "web/i18n/$language.js"
    done < po/LINGUAS

    cd "$product/Magnolie-Organizer-macOS-Beta"
    git -C "$product" --no-optional-locks status --porcelain=v1 --untracked-files=all \
        > "$proof/git-status-after-catalogs.txt"
    python3 -B tools/candidate_sources.py record --expected-commit "$MAC_SOURCE_COMMIT" \
        --proof "$proof/source-preflight.json"
    python3 -B tools/check_cloud_environment.py --name "Hosted macOS $MAC_ARCH" \
        --require-native-build --output "$proof/environment.json"
    if [[ -n "${MAC_PRIOR_HOST_EVIDENCE:-}" ]]; then
        python3 -B "$GITHUB_WORKSPACE/.github/scripts/check-private-intel-host-reuse.py" \
            "$state/prior-host.tar" "$MAC_PRIOR_HOST_EVIDENCE" "$proof/source-preflight.json" \
            "$proof/environment.json" > "$proof/host-reused.json"
    fi
    python3 -B tools/project_import_helper.py --prepare-dependencies
    python3 -B tools/import_python_bundle.py --download \
        --source-archive "$state/Python-3.15.2.tar.xz" --output "$state/import-python"

    python3 -m venv "$state/python-env"
    "$state/python-env/bin/pip" install --disable-pip-version-check cryptography==46.0.3
    npm install --prefix "$state/js-env" --ignore-scripts --no-audit --no-fund --save-exact jsdom@26.1.0
    export MACOS_BETA_IMPORT_PYTHON="$state/import-python/ImportPython.app/Contents/MacOS/python3.15"
    export MACOS_BETA_JSDOM="$state/js-env/node_modules/jsdom/lib/api.js"
    export MACOS_BETA_SWIFT="$(command -v swift)"
    export MACOS_BETA_UI_PATH="$PWD/Generated"
    "$state/python-env/bin/python" -B tests/test_import_helper.py
    python3 -B tools/project_ui.py freeze --confirm-desktop-frozen
    python3 -B tools/project_ui.py generate
    python3 -B tools/check_current_sources.py --js-runtime node
    python3 -B tools/check_file_import.py --js-runtime node --ui "$PWD/Generated"
    "$state/python-env/bin/python" -B tools/crypto_vectors.py --check
    if [[ -n "${MAC_PRIOR_HOST_EVIDENCE:-}" ]]; then
        echo 'Reusing only the attested Intel host suite. The optimized native suite and DMG checks run below.'
    else
        "$state/python-env/bin/python" -B tests/test_host.py
    fi
    set -- --import-runtime "$state/import-python" --non-notarized-output "$candidate" --expected-commit "$MAC_SOURCE_COMMIT"
    if [[ -n "${MAC_PRIOR_RELEASE_EVIDENCE:-}" ]]; then
        python3 -B "$GITHUB_WORKSPACE/.github/scripts/check-private-intel-host-reuse.py" \
            "$state/prior-release.tar" "$MAC_PRIOR_RELEASE_EVIDENCE" "$proof/source-preflight.json" \
            "$proof/environment.json" --release > "$proof/release-tests-reused.json"
        set -- "$@" --retry-live-holidays "$proof/release-tests-reused.json"
    fi
    MACOS_BETA_LIVE_HOLIDAYS=1 python3 -B tools/build_dev.py "$@"
    python3 -B tools/check_candidate_dmg.py --candidate "$candidate" --output "$proof/native"

    local image
    image=$(python3 -B -c 'import json, sys; print(json.load(open(sys.argv[1]))["image"]["name"])' "$candidate/candidate.json")
    test "$image" = "Magnolie-Organizer-macOS-1.0.1-$MAC_ARCH-not-notarized.dmg"
    local mount="$state/focused-volume"
    mkdir "$mount"
    hdiutil attach -readonly -nobrowse -mountpoint "$mount" "$candidate/$image" >/dev/null
    (
        trap 'hdiutil detach "$mount" >/dev/null' EXIT
        TZ=UTC node "$GITHUB_WORKSPACE/.github/scripts/check-private-macos-2034-web.mjs" \
            "$PWD/tests/ui_harness.mjs" "$mount/Magnolie Organizer macOS.app/Contents/Resources/UI" \
            > "$proof/focused-packaged-ui.log" 2>&1
    )
    mkdir "$state/return"
    cp "$candidate/$image" "$candidate/candidate.json" "$candidate/sources.json" "$state/return/"
    cd "$state/return"
    shasum -a 256 "$image" candidate.json sources.json > "$proof/PACKAGE-SHA256SUMS"
    shasum -a 256 -c "$proof/PACKAGE-SHA256SUMS"
    touch "$state/package-verified"
)

transfer_result() {
    # A failed build transfers only its private diagnostic report.
    [[ "$GITHUB_RUN_ID" =~ ^[0-9]+$ && "$GITHUB_RUN_ATTEMPT" =~ ^[0-9]+$ ]]
    [[ -d "$proof" ]] || return 0
    local filename status url
    filename="$MAC_ARCH-evidence.tar"
    if [[ -f "$state/package-verified" ]]; then
        filename="$MAC_ARCH-package.tar"
        tar -C "$state" -cf "$state/$filename" proof return
    else
        tar -C "$state" -cf "$state/$filename" proof
    fi
    url="$(registry)/macos-candidate-return/$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT/$filename"
    status=$(curl --silent --show-error --fail --proto '=https' \
        --connect-timeout 15 --max-time 240 --user "$PACKAGE_USER:$PACKAGE_TOKEN" \
        --output "$state/upload-reply.json" --write-out '%{http_code}' \
        --upload-file "$state/$filename" "$url")
    test "$status" = 201
    echo "Private result returned for $MAC_ARCH."
}

case "$1" in
    fetch) fetch_source ;;
    build) build_image > "$proof/build.log" 2>&1 ;;
    transfer) transfer_result ;;
    *) exit 2 ;;
esac
