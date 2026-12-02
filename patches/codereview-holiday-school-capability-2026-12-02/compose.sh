set -euo pipefail
# The workflow/artefact branch is not the regional source branch.
# Compose exclusively on the exact previously tested regional source tree.
review_head="$(git rev-parse HEAD)"
test "$review_head" = "$GITHUB_SHA"
regional_base=77f27ea4ae0e344c73db819f9ae7eef6a7900af9
test "$(git rev-parse "$regional_base^{commit}")" = "$regional_base"
git worktree add --detach "$RUNNER_TEMP/scope-product" "$regional_base"
cd "$RUNNER_TEMP/scope-product"
test "$(git rev-parse HEAD)" = "$regional_base"
test -z "$(git status --porcelain)"
echo "Review artefacts $review_head; regional product base $regional_base"
git show "$review_head:patches/codereview-holiday-school-capability-2026-12-02/host-capability-860.patch" > "$RUNNER_TEMP/capability.patch"
git show "$review_head:patches/codereview-holiday-school-capability-2026-12-02/projection-probe.cjs" > "$RUNNER_TEMP/projection-probe.cjs"
test "$(git hash-object "$RUNNER_TEMP/projection-probe.cjs")" = d97ac6d06bf26aa0e982ced1a547fbfa001d8fdd
test "$(git hash-object patches/review-regional-integrated-860/SHA256SUMS)" = edc13ea7e9bf00b5035df70e118cb35bafd37957
test "$(git hash-object patches/review-regional-integrated-860/apply-desktop.py)" = 575a32532c381dc0f2d70d5e5c316ec15bdcf403
(cd patches/review-regional-integrated-860 && shasum -a 256 -c SHA256SUMS)
for p in patches/review-regional-integrated-860/0*.patch; do git apply --check "$p"; git apply "$p"; done
python3 -B patches/review-regional-integrated-860/apply-desktop.py
git show 56c1aebb5a810cc259f8d6d7224a42a1020e40f8:patches/codereview-holiday-native-school-scope-linux-2026-12-02/linux-school-scope-860.patch > "$RUNNER_TEMP/scope-0.patch"
printf '%s  %s\n' '972a03f1fc9a8845f6f81ce8fd293036876c86fa59b574dab71e0405f6168535' "$RUNNER_TEMP/scope-0.patch" | shasum -a 256 -c -
git apply --check "$RUNNER_TEMP/scope-0.patch"
git apply "$RUNNER_TEMP/scope-0.patch"
git apply --reverse --check "$RUNNER_TEMP/scope-0.patch"
git show 9930b1a7b336071739eb1ae4321621239e055b76:patches/codereview-holiday-native-school-scope-windows-2026-12-02/windows-school-scope-860.patch > "$RUNNER_TEMP/scope-1.patch"
printf '%s  %s\n' '3a5b558bb9ec7ad4370997918feb0d09e8e1d7d0cb7af5087436c761bb1a872f' "$RUNNER_TEMP/scope-1.patch" | shasum -a 256 -c -
git apply --check "$RUNNER_TEMP/scope-1.patch"
git apply "$RUNNER_TEMP/scope-1.patch"
git apply --reverse --check "$RUNNER_TEMP/scope-1.patch"
git show 5870fe4a1ae86f42a57ff29a9fca78f3adffcb01:patches/codereview-holiday-native-school-scope-mac-2026-12-01/mac-school-scope-860.patch > "$RUNNER_TEMP/scope-2.patch"
printf '%s  %s\n' '050584c0b7539aa1f13cada13273f76c7c0572bf7e593261ae2669de9460ad31' "$RUNNER_TEMP/scope-2.patch" | shasum -a 256 -c -
git apply --check "$RUNNER_TEMP/scope-2.patch"
git apply "$RUNNER_TEMP/scope-2.patch"
git apply --reverse --check "$RUNNER_TEMP/scope-2.patch"
git show 5870fe4a1ae86f42a57ff29a9fca78f3adffcb01:patches/codereview-holiday-native-school-scope-mac-2026-12-01/explicit-ferien-flag-860.patch > "$RUNNER_TEMP/scope-3.patch"
printf '%s  %s\n' 'edc5fe71e0a1b8cddb15bb5f15c9772f097ce987680ca3122ff550acd16df7cd' "$RUNNER_TEMP/scope-3.patch" | shasum -a 256 -c -
git apply --check "$RUNNER_TEMP/scope-3.patch"
git apply "$RUNNER_TEMP/scope-3.patch"
git apply --reverse --check "$RUNNER_TEMP/scope-3.patch"
git show 7192ed2c7a58fc0e8f61c7bab08b8608c80aa3c3:patches/codereview-holiday-native-school-scope-tablet-2026-12-02/tablet-school-scope-860.patch > "$RUNNER_TEMP/scope-4.patch"
printf '%s  %s\n' '6aea87020c3c000b72634f58c1d839c9476a3790b7f6f5793c5e17aa24c6badc' "$RUNNER_TEMP/scope-4.patch" | shasum -a 256 -c -
git apply --check "$RUNNER_TEMP/scope-4.patch"
git apply "$RUNNER_TEMP/scope-4.patch"
git apply --reverse --check "$RUNNER_TEMP/scope-4.patch"
cp Magnolie-Organizer-Android-Tablet-Beta/web/tablet.js "$RUNNER_TEMP/tablet-before.js"
test "$(git hash-object "$RUNNER_TEMP/capability.patch")" = c712b1552ce8311dcc2bc54f2ba47f54c1b699c3
git apply --check "$RUNNER_TEMP/capability.patch"
git apply "$RUNNER_TEMP/capability.patch"
git apply --reverse --check "$RUNNER_TEMP/capability.patch"
git diff --exit-code -- contracts/holiday-source-routing.json
git diff --check
node "$RUNNER_TEMP/projection-probe.cjs" "$RUNNER_TEMP/tablet-before.js" Magnolie-Organizer-Android-Tablet-Beta/web/tablet.js Magnolie-Organizer-macOS-Beta/Projection/macos-beta.js
echo 'PASS complete pinned regional + native scope + capability composition'
