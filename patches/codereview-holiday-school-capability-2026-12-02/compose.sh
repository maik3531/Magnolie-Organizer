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

# Compose the six delivered shared Desktop scope stages in their documented order.
# These are separate from the still-reserved GUI selector work.
git show d5aa6545ba5db9cf521da30e65fcc0b067a0b142:patches/codereview-holiday-selection-generation-2026-12-01/selection-generation-860.patch > "$RUNNER_TEMP/desktop-scope-0.patch"
test "$(git hash-object "$RUNNER_TEMP/desktop-scope-0.patch")" = cae34d0c608993f816beb68fb3275a40e82894d3
git apply --check "$RUNNER_TEMP/desktop-scope-0.patch"
git apply "$RUNNER_TEMP/desktop-scope-0.patch"
git apply --reverse --check "$RUNNER_TEMP/desktop-scope-0.patch"
git show cb02e13269b3cfb8c199f4bc819083f1fe46e10b:patches/codereview-holiday-setup-generation-2026-12-01/setup-generation-860.patch > "$RUNNER_TEMP/desktop-scope-1.patch"
test "$(git hash-object "$RUNNER_TEMP/desktop-scope-1.patch")" = e990a749d65f78bdbbe206e482172aaa031680a8
git apply --check "$RUNNER_TEMP/desktop-scope-1.patch"
git apply "$RUNNER_TEMP/desktop-scope-1.patch"
git apply --reverse --check "$RUNNER_TEMP/desktop-scope-1.patch"
git show 80ee16d24a1504cac21b81895240730735d4d285:patches/codereview-holiday-school-scope-persistence-2026-12-01/school-scope-persistence-860.patch > "$RUNNER_TEMP/desktop-scope-2.patch"
test "$(git hash-object "$RUNNER_TEMP/desktop-scope-2.patch")" = 6b3b046f36f2d64e15ec899808b1743b5da7b23a
git apply --check "$RUNNER_TEMP/desktop-scope-2.patch"
git apply "$RUNNER_TEMP/desktop-scope-2.patch"
git apply --reverse --check "$RUNNER_TEMP/desktop-scope-2.patch"
git show 9363fd0985f009f220b198a966ac94faa87ec7c5:patches/codereview-holiday-public-only-2026-12-01/public-only-860.patch > "$RUNNER_TEMP/desktop-scope-3.patch"
test "$(git hash-object "$RUNNER_TEMP/desktop-scope-3.patch")" = 69dffac06875f661a8f13a1a69da0d1b704d8c58
git apply --check "$RUNNER_TEMP/desktop-scope-3.patch"
git apply "$RUNNER_TEMP/desktop-scope-3.patch"
git apply --reverse --check "$RUNNER_TEMP/desktop-scope-3.patch"
git show 672d36e352ad51ba2ca3dbbc3a16f112228975b6:patches/codereview-holiday-explicit-scope-2026-12-01/explicit-scope-860.patch > "$RUNNER_TEMP/desktop-scope-4.patch"
test "$(git hash-object "$RUNNER_TEMP/desktop-scope-4.patch")" = 58aa86b3a45b8a5731ab252e5b36df6dc7f8253c
git apply --check "$RUNNER_TEMP/desktop-scope-4.patch"
git apply "$RUNNER_TEMP/desktop-scope-4.patch"
git apply --reverse --check "$RUNNER_TEMP/desktop-scope-4.patch"
git show 9f92fabfd5178ab3f2e8db34f1e55c7de02dfb5d:patches/codereview-holiday-scope-output-2026-12-01/scope-output-860.patch > "$RUNNER_TEMP/desktop-scope-5.patch"
test "$(git hash-object "$RUNNER_TEMP/desktop-scope-5.patch")" = 362200ed72b5124a8b36f2ea06a49b9d67b5c7fe
git apply --check "$RUNNER_TEMP/desktop-scope-5.patch"
git apply "$RUNNER_TEMP/desktop-scope-5.patch"
git apply --reverse --check "$RUNNER_TEMP/desktop-scope-5.patch"
# Do not credit old CI runs that omitted the shared host gate.
git show "$review_head:patches/codereview-holiday-school-capability-2026-12-02/shared-host-gate-860.patch" > "$RUNNER_TEMP/shared-host-gate.patch"
git show "$review_head:patches/codereview-holiday-school-capability-2026-12-02/host-gate-probe.cjs" > "$RUNNER_TEMP/host-gate-probe.cjs"
test "$(git hash-object "$RUNNER_TEMP/shared-host-gate.patch")" = d8fa2b0b44f4933b2491c6882724ff96c0dbe041
test "$(git hash-object "$RUNNER_TEMP/host-gate-probe.cjs")" = 1665fa5651e0f74d066caf71aaafd7dd4b33b773
cp magnolie-organizer/web/anwendung.js "$RUNNER_TEMP/linux-before-host-gate.js"
cp magnolie-organizer-windows/app/web/anwendung.js "$RUNNER_TEMP/windows-before-host-gate.js"
git apply --check "$RUNNER_TEMP/shared-host-gate.patch"
git apply "$RUNNER_TEMP/shared-host-gate.patch"
git apply --reverse --check "$RUNNER_TEMP/shared-host-gate.patch"
node --check magnolie-organizer/web/anwendung.js
node --check magnolie-organizer-windows/app/web/anwendung.js
node "$RUNNER_TEMP/host-gate-probe.cjs" "$RUNNER_TEMP/linux-before-host-gate.js" magnolie-organizer/web/anwendung.js
node "$RUNNER_TEMP/host-gate-probe.cjs" "$RUNNER_TEMP/windows-before-host-gate.js" magnolie-organizer-windows/app/web/anwendung.js
git diff --exit-code -- contracts/holiday-source-routing.json
git diff --check
echo 'PASS complete pinned regional + native scope + capability + six desktop scope stages + shared host gate composition'

# The MCP transport candidate was not exercised by the previous workflow.
git show "$review_head:patches/codereview-holiday-school-capability-2026-12-02/mcp-scope-transport-860.patch" > "$RUNNER_TEMP/mcp-scope.patch"
git show "$review_head:patches/codereview-holiday-school-capability-2026-12-02/mcp-scope-probe.cjs" > "$RUNNER_TEMP/mcp-scope-probe.cjs"
test "$(git hash-object "$RUNNER_TEMP/mcp-scope.patch")" = 1fbd8d234ead6dcbaa3a06bf3c0c3124d80919b9
test "$(git hash-object "$RUNNER_TEMP/mcp-scope-probe.cjs")" = a19902afb0a4b708d08648ab21e19eb624580321
cp magnolie-organizer/web/anwendung.js "$RUNNER_TEMP/linux-before-mcp-scope.js"
cp magnolie-organizer-windows/app/web/anwendung.js "$RUNNER_TEMP/windows-before-mcp-scope.js"
git apply --check "$RUNNER_TEMP/mcp-scope.patch"
git apply "$RUNNER_TEMP/mcp-scope.patch"
git apply --reverse --check "$RUNNER_TEMP/mcp-scope.patch"
node --check magnolie-organizer/web/anwendung.js
node --check magnolie-organizer-windows/app/web/anwendung.js
node --check "$RUNNER_TEMP/mcp-scope-probe.cjs"
for edition in linux windows; do
  if test "$edition" = linux; then
    product=magnolie-organizer/web/anwendung.js
  else
    product=magnolie-organizer-windows/app/web/anwendung.js
  fi
  node "$RUNNER_TEMP/mcp-scope-probe.cjs" "$RUNNER_TEMP/$edition-before-mcp-scope.js" "$product" > "$RUNNER_TEMP/$edition-mcp-scope-result.json"
  cat "$RUNNER_TEMP/$edition-mcp-scope-result.json"
  node -e 'const r=JSON.parse(require("fs").readFileSync(process.argv[1],"utf8")); if(r.before.length!==17 || r.after.length!==17 || r.before.filter(x=>x[1]===true).length!==6 || !r.after.every(x=>x[1]===true) || new Set(r.after.map(x=>x[0])).size!==17 || !r.before.every((x,i)=>x[0]===r.after[i][0])) process.exit(1);' "$RUNNER_TEMP/$edition-mcp-scope-result.json"
  echo "PASS $edition MCP scope 6/17 before, 17/17 after"
done
git diff --exit-code -- contracts/holiday-source-routing.json
git diff --check
echo 'PASS complete pinned composition including MCP scope transport'

# Bind the actual GUI request/receiver lifecycle after the MCP transport stage.
git show "$review_head:patches/codereview-holiday-school-capability-2026-12-02/gui-scope-transport-860.patch" > "$RUNNER_TEMP/gui-scope.patch"
git show "$review_head:patches/codereview-holiday-school-capability-2026-12-02/gui-scope-probe.cjs" > "$RUNNER_TEMP/gui-scope-probe.cjs"
test "$(git hash-object "$RUNNER_TEMP/gui-scope.patch")" = 6d2337f1c310fe0175c2d511423b0f5169ba6c84
test "$(git hash-object "$RUNNER_TEMP/gui-scope-probe.cjs")" = 5566c3a3f4312a5e87a6f710c6981113a16ebb1f
cp magnolie-organizer/web/anwendung.js "$RUNNER_TEMP/linux-before-gui-scope.js"
cp magnolie-organizer-windows/app/web/anwendung.js "$RUNNER_TEMP/windows-before-gui-scope.js"
git apply --check "$RUNNER_TEMP/gui-scope.patch"
git apply "$RUNNER_TEMP/gui-scope.patch"
git apply --reverse --check "$RUNNER_TEMP/gui-scope.patch"
node --check magnolie-organizer/web/anwendung.js
node --check magnolie-organizer-windows/app/web/anwendung.js
node --check "$RUNNER_TEMP/gui-scope-probe.cjs"
for edition in linux windows; do
  if test "$edition" = linux; then
    product=magnolie-organizer/web/anwendung.js
  else
    product=magnolie-organizer-windows/app/web/anwendung.js
  fi
  node "$RUNNER_TEMP/gui-scope-probe.cjs" "$RUNNER_TEMP/$edition-before-gui-scope.js" "$product" > "$RUNNER_TEMP/$edition-gui-scope-result.json"
  cat "$RUNNER_TEMP/$edition-gui-scope-result.json"
  node -e 'const r=JSON.parse(require("fs").readFileSync(process.argv[1],"utf8")); if(r.before.length!==28 || r.after.length!==28 || r.before.filter(x=>x[1]===true).length!==6 || !r.after.every(x=>x[1]===true) || new Set(r.after.map(x=>x[0])).size!==28 || !r.before.every((x,i)=>x[0]===r.after[i][0])) process.exit(1);' "$RUNNER_TEMP/$edition-gui-scope-result.json"
  echo "PASS $edition GUI scope 28/28 after"
done
git diff --exit-code -- contracts/holiday-source-routing.json
git diff --check
echo 'PASS complete pinned composition including GUI scope transport'

# The status receipt candidate must run against the actual importer and normalizers.
git show "$review_head:patches/codereview-holiday-school-capability-2026-12-02/status-receipt-860.patch" > "$RUNNER_TEMP/status-receipt.patch"
git show "$review_head:patches/codereview-holiday-school-capability-2026-12-02/status-receipt-probe.cjs" > "$RUNNER_TEMP/status-receipt-probe.cjs"
test "$(git hash-object "$RUNNER_TEMP/status-receipt.patch")" = 55bd1eda5bfb2774cc47e42b2922f673e8b3b2c0
test "$(git hash-object "$RUNNER_TEMP/status-receipt-probe.cjs")" = 88b720f0026b4b0b04aecd998de1c62f78241d87
cp magnolie-organizer/web/anwendung.js "$RUNNER_TEMP/linux-before-status-receipt.js"
cp magnolie-organizer-windows/app/web/anwendung.js "$RUNNER_TEMP/windows-before-status-receipt.js"
git apply --check "$RUNNER_TEMP/status-receipt.patch"
git apply "$RUNNER_TEMP/status-receipt.patch"
git apply --reverse --check "$RUNNER_TEMP/status-receipt.patch"
node --check magnolie-organizer/web/anwendung.js
node --check magnolie-organizer-windows/app/web/anwendung.js
node --check "$RUNNER_TEMP/status-receipt-probe.cjs"
for edition in linux windows; do
  if test "$edition" = linux; then
    product=magnolie-organizer/web/anwendung.js
  else
    product=magnolie-organizer-windows/app/web/anwendung.js
  fi
  node "$RUNNER_TEMP/status-receipt-probe.cjs" "$RUNNER_TEMP/$edition-before-status-receipt.js" "$product"
  echo "PASS $edition status receipt 12/17 before, 17/17 after"
done
git diff --exit-code -- contracts/holiday-source-routing.json
git diff --check
echo 'PASS complete pinned composition including skipped-school status receipt'

# Exercise the complete JS GUI/MCP bridge, importer and save-ACK correlation.
# Responses and ACKs in this source probe are controlled, not native I/O.
git show "$review_head:patches/codereview-holiday-school-capability-2026-12-02/bridge-save-probe.cjs" > "$RUNNER_TEMP/bridge-save-probe.cjs"
test "$(git hash-object "$RUNNER_TEMP/bridge-save-probe.cjs")" = 307d2f7179902908ac1a56fb05e7d7cdf6284751
node --check "$RUNNER_TEMP/bridge-save-probe.cjs"
for edition in linux windows; do
  if test "$edition" = linux; then
    product=magnolie-organizer/web/anwendung.js
  else
    product=magnolie-organizer-windows/app/web/anwendung.js
  fi
  node "$RUNNER_TEMP/bridge-save-probe.cjs" "$product" > "$RUNNER_TEMP/$edition-bridge-save-result.json"
  cat "$RUNNER_TEMP/$edition-bridge-save-result.json"
  echo "PASS $edition integrated JS bridge/save 12/12 (controlled host ACK)"
done
git diff --exit-code -- contracts/holiday-source-routing.json
git diff --check
