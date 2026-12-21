#!/usr/bin/env bash
set -euo pipefail
test "$(git rev-parse HEAD^)" = "b46c9c3238e030b5c5a628ca3eb0c72bf4177b96"
git diff --quiet
test "$(git hash-object 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-js-rebase-20261220.patch')" = '43da8968cc2e23a491c7e21e3e40d4b9cb46677d'
git apply --check 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-js-rebase-20261220.patch'
git apply 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-js-rebase-20261220.patch'
test "$(git hash-object 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-mcp-registration-20261220.patch')" = 'c2a8da745d6407a131b305a90d2af8d9b0b6958d'
git apply --check 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-mcp-registration-20261220.patch'
git apply 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-mcp-registration-20261220.patch'
test "$(git hash-object 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-list-selection-20261220.patch')" = '4e3c67e457459f4c47ef4d776f249bb8ff3fbbab'
git apply --check 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-list-selection-20261220.patch'
git apply 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-list-selection-20261220.patch'
test "$(git hash-object 'patches/open-issue-review-2026-12-05/194-duplicate-linux-exact-snapshot-20261220.patch')" = 'baec51375e8184decbe6395d159c1fe0745afe3a'
git apply --check 'patches/open-issue-review-2026-12-05/194-duplicate-linux-exact-snapshot-20261220.patch'
git apply 'patches/open-issue-review-2026-12-05/194-duplicate-linux-exact-snapshot-20261220.patch'
test "$(git hash-object 'patches/open-issue-review-2026-12-05/194-duplicate-linux-merge-encryption-20261220.patch')" = '9f8d14cdd437afa5f932d221ca56e09c46df18d6'
git apply --check 'patches/open-issue-review-2026-12-05/194-duplicate-linux-merge-encryption-20261220.patch'
git apply 'patches/open-issue-review-2026-12-05/194-duplicate-linux-merge-encryption-20261220.patch'
test "$(git hash-object 'patches/open-issue-review-2026-12-05/194-duplicate-windows-exact-snapshot-20261220.patch')" = 'f530a0d227f90fc178b9f283f7fe17fd8f314189'
git apply --check 'patches/open-issue-review-2026-12-05/194-duplicate-windows-exact-snapshot-20261220.patch'
git apply 'patches/open-issue-review-2026-12-05/194-duplicate-windows-exact-snapshot-20261220.patch'
test "$(git hash-object 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-contract-handbook-20261220.patch')" = '796763cd4a622c68eb9009b64e61562b651f3ce9'
git apply --check 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-contract-handbook-20261220.patch'
git apply 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-contract-handbook-20261220.patch'
test "$(git hash-object 'patches/open-issue-review-2026-12-05/194-weather-windows-combined-20261217.patch')" = '9ee01c79e2e45e02bc981e09cbab21c54103ae37'
git apply --check 'patches/open-issue-review-2026-12-05/194-weather-windows-combined-20261217.patch'
git apply 'patches/open-issue-review-2026-12-05/194-weather-windows-combined-20261217.patch'
test "$(git hash-object 'patches/open-issue-review-2026-12-05/194-weather-mcp-linux-types-20261217.patch')" = '8db69ec700b5aae1a1fda1e2ee83c696b17646ec'
git apply --check 'patches/open-issue-review-2026-12-05/194-weather-mcp-linux-types-20261217.patch'
git apply 'patches/open-issue-review-2026-12-05/194-weather-mcp-linux-types-20261217.patch'
test "$(git hash-object 'patches/open-issue-review-2026-12-05/194-medication-index-launch-integrated-20261221.patch')" = '8c8c5f75a248a9d5b5233153d662304db9fa505b'
git apply --check 'patches/open-issue-review-2026-12-05/194-medication-index-launch-integrated-20261221.patch'
git apply 'patches/open-issue-review-2026-12-05/194-medication-index-launch-integrated-20261221.patch'
test "$(git hash-object 'patches/open-issue-review-2026-12-05/194-medication-linux-dispatch-20261217.patch')" = '7a73d1abaa172207b60158b70eb6aa4fd8d57b47'
git apply --check 'patches/open-issue-review-2026-12-05/194-medication-linux-dispatch-20261217.patch'
git apply 'patches/open-issue-review-2026-12-05/194-medication-linux-dispatch-20261217.patch'
test "$(git hash-object 'patches/open-issue-review-2026-12-05/194-weather-windows-native-route-20261221.patch')" = 'cde0fae08e9e8118da160d033f078f7344de13c8'
git apply --check 'patches/open-issue-review-2026-12-05/194-weather-windows-native-route-20261221.patch'
git apply 'patches/open-issue-review-2026-12-05/194-weather-windows-native-route-20261221.patch'
test "$(git hash-object 'patches/open-issue-review-2026-12-05/194-weather-public-registration-20261221.patch')" = '3d20d8a302704da269a4ec59894811493f316a24'
git apply --check 'patches/open-issue-review-2026-12-05/194-weather-public-registration-20261221.patch'
git apply 'patches/open-issue-review-2026-12-05/194-weather-public-registration-20261221.patch'
git diff --check
git diff --stat
git status --short
node --check magnolie-organizer/web/anwendung.js
node --check magnolie-organizer-windows/app/web/anwendung.js
node --check magnolie-organizer-windows/tests/mcp-ui.js
