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
scope="${MAC_EXISTING_DMG_SCOPE:-contacts}"
case "$scope" in
    contacts|calendar) ;;
    restore|matrix|matrix-special|markers|notifications)
        previous_run=47359533281
        if [[ $MAC_ARCH == arm64 ]]; then
            commit=efc75cf042cfdd01e8fedcdda39411fbbc284f4f
            image_sha=79ba9f0b9f27fa2b7608dff69001709f509b22070979eab584330fa067093ada
            archive_sha=1e04b0d47760d15b80e86a84066d97808ed5be8be21ebd8e4bb3ce4d7abbec65
        else
            commit=461308bfb16675b48d958c917a2473e4fcb762d0
            image_sha=a5da2591428a10a54f9bdad951e8d29b723487d22a6b7bd28baaab842ad4df0e
            archive_sha=7302a64704d4112e2d550e1463e475a5879d8ee36d4c9997b162c0fac65fd866
        fi
        ;;
    *) exit 64 ;;
esac
scratch="${RUNNER_TEMP:?}/private-macos-$scope-import"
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
            --connect-timeout 15 --max-time 150 --max-filesize 48000000 --user "${PACKAGE_USER:?}:${PACKAGE_TOKEN:?}" \
            --output "$archive" "$(registry)/macos-candidate-return/$previous_run-1/$MAC_ARCH-package.tar"
        printf '%s  %s\n' "$archive_sha" "$archive" | shasum -a 256 -c -
        tar -xOf "$archive" "return/$filename" > "$image"
        printf '%s  %s\n' "$image_sha" "$image" | shasum -a 256 -c -
        ;;
    verify|verify-built)
        smoke=()
        if [[ $1 == verify-built ]]; then
            [[ $scope == calendar ]]
            built="$RUNNER_TEMP/private-mac-package"
            [[ -f $built/package-verified ]]
            image="$built/return/$filename"
            commit="${MAC_SOURCE_COMMIT:?}"
            image_sha=$(jq -er --arg name "$filename" \
                '.image | select(.name==$name) | .sha256 | select(test("^[a-f0-9]{64}$"))' \
                "$built/return/candidate.json")
            [[ $(git -C "$built/product" rev-parse HEAD) == "$commit" ]]
            evidence="$built/proof/native-calendar-import"
            mkdir "$scratch" "$evidence"
            smoke=("$built/proof/native/bundle-smoke.json")
        fi
        product="$GITHUB_WORKSPACE/mac-contact-fixtures"
        gui="$GITHUB_WORKSPACE/mac-contact-driver"
        [[ $(git -C "$gui" rev-parse HEAD) == 775bd7e7463be1db6611f316ad1bcbc3dee20de0 ]]
        git -C "$gui" diff --quiet HEAD -- packagecheck
        fixtures="$product/magnolie-organizer/pruefungen/fixtures"
        if [[ $scope == calendar ]]; then
            [[ $(git hash-object "$fixtures/golden-komplex.ics") == 81ca44e34ac9a347e116268cef01b7f8c5f6548b ]]
        elif [[ $scope == contacts ]]; then
            [[ $(git hash-object "$fixtures/golden-kontakt.vcf") == 6e719419ccf02536727b01734546f8094137a0c2 ]]
            [[ $(git hash-object "$fixtures/golden-kontakt.ldif") == 6a945725114ba1b5e2a1ea94b7ad63cdd28d1cea ]]
        fi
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
        if [[ $scope == matrix || $scope == matrix-special ]]; then
            oracle="$product/port-adapters/tests/timezone-interop-oracle.json"
            printf '%s  %s\n' 03c3278c744c8e121c3cdb4d1b6f7b3518adebdb10bca36affb3b7a6def72238 "$oracle" |
                shasum -a 256 -c -
            swiftc -swift-version 5 -parse-as-library .github/scripts/private-macos-timezone-matrix.swift \
                -o "$scratch/matrix-host" > "$evidence/matrix-build.log" 2>&1
            matrix_script=.github/scripts/private-macos-timezone-matrix.js
            test_scope='native WKWebView timezone matrix from exact DMG web resources'
            if [[ $scope == matrix-special ]]; then
                cases=.github/scripts/private-macos-timezone-special-cases.js
                printf '%s  %s\n' 2923f2c3bbd16cd51e49f93eb8307e8162a6b2697d28362924efb1b9130843a8 "$cases" |
                    shasum -a 256 -c - > "$evidence/special-cases-sha256.txt"
                {
                    sed '/^try {$/,$d' "$matrix_script"
                    printf '\nconst initialize = data => window.MacBeta.receive("init", data);\n'
                    cat "$cases"
                } > "$scratch/matrix-special.js"
                matrix_script="$scratch/matrix-special.js"
                test_scope='native WKWebView timezone special cases from exact DMG web resources'
            fi
            "$scratch/matrix-host" "$installed/Contents/Resources/UI/web/index.html" \
                "$matrix_script" "$oracle" "$evidence/matrix-ui-result.json" \
                > "$evidence/matrix-runtime.log" 2>&1
            jq -e --arg scope "$scope" '.result=="pass" and .phases==["UTC","America/New_York","UTC"]
                and .nativeWorker==true and .payloadSHA256=="2e6b1c9da8c9b2a98d8b9c9c6addb4b93b6de37a19e76120361eff245cc87e9c"
                and (if $scope=="matrix-special" then .assertions==48 and (.rows|length)==48 and .workerResponses>=24
                     else .assertions==444 and .clocks==37 and .workerResponses>=222 end)' \
                "$evidence/matrix-ui-result.json" > /dev/null
        elif [[ $scope == notifications ]]; then
            swiftc -swift-version 5 -parse-as-library .github/scripts/private-macos-notification-capture.swift \
                -o "$scratch/notification-capture" > "$evidence/notification-build.log" 2>&1
            python3 -B .github/scripts/private-macos-notifications.py "$installed" "$evidence" \
                "$gui/packagecheck/contact-ui.js" "$scratch/notification-capture" > "$evidence/notification-runtime.log" 2>&1
            jq -e --arg arch "$MAC_ARCH" '.result=="pass" and .arch==$arch and .foregroundBannerAndAudio==2
                and .silentControl==1 and .normalClose==true and .savedFixture==true' "$evidence/notifications-ui-result.json" > /dev/null
            test_scope='installed macOS foreground notification, system audio and silent control'
        elif [[ $scope == markers ]]; then
            python3 -B .github/scripts/private-macos-calendar-import.py --markers "$installed" "$evidence" \
                "$gui/packagecheck/contact-ui.js" "$fixtures" > "$evidence/marker-runtime.log" 2>&1
            jq -e --arg arch "$MAC_ARCH" '.result=="pass" and .arch==$arch and .observedNativePanels==3
                and .normalCloseAndReopen==true and .separateReimportProfile==true and (.verifiedCases|length)==4' \
                "$evidence/markers-ui-result.json" > /dev/null
            test_scope='native marker timezone import, export and separate reimport'
        elif [[ $scope == restore ]]; then
            python3 -B .github/scripts/private-macos-calendar-import.py --restore "$installed" "$evidence" \
                "$gui/packagecheck/contact-ui.js" "$fixtures"
            jq -e --arg arch "$MAC_ARCH" '.result=="pass" and .arch==$arch and
                .observedNativePanels==1 and .normalCloseAndReopen==true and
                .priorBookRecovered==true and .separateProcess==true' "$evidence/restore-ui-result.json" > /dev/null
            test_scope='native local calendar backup restore and separate process reopen'
        elif [[ $scope == calendar ]]; then
            python3 -B .github/scripts/private-macos-calendar-import.py "$installed" "$evidence" \
                "$gui/packagecheck/contact-ui.js" "$fixtures/golden-komplex.ics" ${smoke[@]+"${smoke[@]}"}
            jq -e --arg arch "$MAC_ARCH" '.result=="pass" and .arch==$arch and
                .observedNativePanels==2 and .repeatedImportSkipped==true and .normalCloseAndReopen==true' \
                "$evidence/calendar-ui-result.json" > /dev/null
            test_scope='native ICS series import and duplicate suppression'
        else
            bash "$gui/packagecheck/run-gui.sh" "$installed" "$evidence" "$product"
            jq -e --arg arch "$MAC_ARCH" '.result=="pass" and .arch==$arch and .formats==["VCF","LDIF"] and
                .observedNativePanels==2 and .checkpointVerification==true and .normalCloseAndReopen==true' \
                "$evidence/contact-ui-result.json" > /dev/null
            test_scope='native VCF and LDIF import'
        fi
        codesign --verify --deep --strict "$installed" >> "$evidence/codesign.log" 2>&1
        jq -n --arg arch "$MAC_ARCH" --arg commit "$commit" --arg sha "$image_sha" --arg scope "$test_scope" \
            '{scope:$scope, architecture:$arch, sourceCommit:$commit,
              dmgSha256:$sha, fullNativeAcceptance:false, publicationPerformed:false}' > "$evidence/dmg-binding.json"
        ;;
    transfer)
        [[ -d $evidence ]]
        registry_scope=$scope
        [[ $scope != contacts ]] || registry_scope=contact
        result="$scratch/$MAC_ARCH-$registry_scope-evidence.tar"
        tar -cf "$result" -C "$scratch" evidence
        digest=$(shasum -a 256 "$result" | cut -d' ' -f1)
        url="$(registry)/macos-dmg-$registry_scope-evidence/${GITHUB_RUN_ID:?}-${GITHUB_RUN_ATTEMPT:?}/${result##*/}"
        status=$(curl --silent --show-error --fail --proto '=https' --connect-timeout 15 --max-time 120 \
            --user "${PACKAGE_USER:?}:${PACKAGE_TOKEN:?}" --upload-file "$result" --output /dev/null \
            --write-out '%{http_code}' "$url")
        [[ $status == 201 ]]
        printf 'Private %s evidence %s %s\n' "$registry_scope" "$MAC_ARCH" "$digest"
        ;;
    *) exit 64 ;;
esac
