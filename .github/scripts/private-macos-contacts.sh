#!/usr/bin/env bash
set -euo pipefail
umask 077

[[ ${RUNNER_ENVIRONMENT:-} == github-hosted && $(uname -s) == Darwin && $(uname -m) == "${MAC_ARCH:?}" ]]
case "$MAC_ARCH" in
    arm64)
        commit=70340df4789cbe134235a5794ae4f17ede356940
        image_sha=49fdc0f7f4cf69afa80d2e733517866c69b24be6c36ae1436a1da0de58f6855b
        archive_sha=b739e17f2a32a44006e9e73e3524f857708bc09215ce59cf2b72dd4d2c8da29b
        previous_run=47146987327
        ;;
    x86_64)
        commit=c974d30e89c21574a43d50c2a67ecf9d21768328
        image_sha=0b3b5766ca4cf8fb45371af6979cb2d2b912e4fe0e338da608c3cde5ce0fa714
        archive_sha=2a6ba859baaf5a5afa6bc0eba3a4a0be4a95f68576f8ac0d70de6eb6efececef
        previous_run=47294562250
        ;;
    *) exit 65 ;;
esac
scratch="${RUNNER_TEMP:?}/private-macos-contact-import"
filename="Magnolie-Organizer-macOS-1.0.0-$MAC_ARCH-not-notarized.dmg"
image="$scratch/$filename"
evidence="$scratch/evidence"

registry() {
    [[ ${PACKAGE_PROJECT:?} =~ ^[0-9]+$ ]]
    printf 'https://gitlab.com/api/v4/projects/%s/packages/generic' "$PACKAGE_PROJECT"
}

case "${1:-}" in
    fetch)
        mkdir -p "$evidence"
        archive="$scratch/candidate.tar"
        curl --silent --show-error --fail --location --proto '=https' --proto-redir '=https' \
            --connect-timeout 15 --max-time 150 --max-filesize 40000000 --user "${PACKAGE_USER:?}:${PACKAGE_TOKEN:?}" \
            --output "$archive" "$(registry)/macos-candidate-return/$previous_run-1/$MAC_ARCH-package.tar"
        printf '%s  %s\n' "$archive_sha" "$archive" | shasum -a 256 -c -
        tar -xOf "$archive" "return/$filename" > "$image"
        printf '%s  %s\n' "$image_sha" "$image" | shasum -a 256 -c -
        ;;
    verify)
        product="$GITHUB_WORKSPACE/mac-contact-fixtures"
        gui="$GITHUB_WORKSPACE/mac-contact-driver"
        [[ $(git -C "$gui" rev-parse HEAD) == 775bd7e7463be1db6611f316ad1bcbc3dee20de0 ]]
        git -C "$gui" diff --quiet HEAD -- packagecheck
        fixtures="$product/magnolie-organizer/pruefungen/fixtures"
        [[ $(git hash-object "$fixtures/golden-kontakt.vcf") == 6e719419ccf02536727b01734546f8094137a0c2 ]]
        [[ $(git hash-object "$fixtures/golden-kontakt.ldif") == 6a945725114ba1b5e2a1ea94b7ad63cdd28d1cea ]]
        printf '%s  %s\n' "$image_sha" "$image" | shasum -a 256 -c -
        mount="$scratch/mounted"
        mkdir "$mount" "$scratch/Applications"
        mounted=false
        cleanup() {
            if $mounted; then hdiutil detach "$mount" >> "$evidence/mount.log" 2>&1; fi
        }
        trap cleanup EXIT
        hdiutil verify "$image" > "$evidence/mount.log" 2>&1
        hdiutil attach -readonly -nobrowse -mountpoint "$mount" "$image" >> "$evidence/mount.log" 2>&1
        mounted=true
        apps=("$mount"/*.app)
        [[ ${#apps[@]} == 1 && -d ${apps[0]} && ! -L ${apps[0]} ]]
        installed="$scratch/Applications/${apps[0]##*/}"
        ditto "${apps[0]}" "$installed"
        codesign --verify --deep --strict "$installed" > "$evidence/codesign.log" 2>&1
        hdiutil detach "$mount" >> "$evidence/mount.log" 2>&1
        mounted=false
        bash "$gui/packagecheck/run-gui.sh" "$installed" "$evidence" "$product"
        codesign --verify --deep --strict "$installed" >> "$evidence/codesign.log" 2>&1
        jq -e --arg arch "$MAC_ARCH" '.result=="pass" and .arch==$arch and .formats==["VCF","LDIF"] and
            .observedNativePanels==2 and .checkpointVerification==true and .normalCloseAndReopen==true' \
            "$evidence/contact-ui-result.json" > /dev/null
        jq -n --arg arch "$MAC_ARCH" --arg commit "$commit" --arg sha "$image_sha" \
            '{scope:"native VCF and LDIF import", architecture:$arch, sourceCommit:$commit,
              dmgSha256:$sha, fullNativeAcceptance:false, publicationPerformed:false}' > "$evidence/dmg-binding.json"
        ;;
    transfer)
        [[ -d $evidence ]]
        result="$scratch/$MAC_ARCH-contact-evidence.tar"
        tar -cf "$result" -C "$scratch" evidence
        digest=$(shasum -a 256 "$result" | cut -d' ' -f1)
        url="$(registry)/macos-dmg-contact-evidence/${GITHUB_RUN_ID:?}-${GITHUB_RUN_ATTEMPT:?}/${result##*/}"
        status=$(curl --silent --show-error --fail --proto '=https' --connect-timeout 15 --max-time 120 \
            --user "${PACKAGE_USER:?}:${PACKAGE_TOKEN:?}" --upload-file "$result" --output /dev/null \
            --write-out '%{http_code}' "$url")
        [[ $status == 201 ]]
        printf 'Private contact evidence %s %s\n' "$MAC_ARCH" "$digest"
        ;;
    *) exit 64 ;;
esac
