#!/usr/bin/env bash
set -euo pipefail
test "$(git rev-parse HEAD^)" = "7d4fdb6cfd6da079ff36f3b86e9044d1bfabd434"
test "$(git rev-parse HEAD^^^)" = "b46c9c3238e030b5c5a628ca3eb0c72bf4177b96"
git diff --quiet
test "$(git hash-object 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-js-rebase-20261220.patch')" = '43da8968cc2e23a491c7e21e3e40d4b9cb46677d'
test "$(git hash-object 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-mcp-registration-20261220.patch')" = 'c2a8da745d6407a131b305a90d2af8d9b0b6958d'
test "$(git hash-object 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-list-selection-20261220.patch')" = '4e3c67e457459f4c47ef4d776f249bb8ff3fbbab'
test "$(git hash-object 'patches/open-issue-review-2026-12-05/194-duplicate-linux-exact-snapshot-20261220.patch')" = 'baec51375e8184decbe6395d159c1fe0745afe3a'
test "$(git hash-object 'patches/open-issue-review-2026-12-05/194-duplicate-linux-merge-encryption-20261220.patch')" = '9f8d14cdd437afa5f932d221ca56e09c46df18d6'
test "$(git hash-object 'patches/open-issue-review-2026-12-05/194-duplicate-windows-exact-snapshot-20261220.patch')" = 'f530a0d227f90fc178b9f283f7fe17fd8f314189'
test "$(git hash-object 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-contract-handbook-20261220.patch')" = '796763cd4a622c68eb9009b64e61562b651f3ce9'
test "$(git hash-object 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-full-catalog-20261220-probe.cjs')" = '615d955570b364bc137fb5f38fc3c23d73af6ff7'
test "$(git hash-object 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-contract-handbook-20261220-probe.cjs')" = '83db38c302d3f327af6af891044efe862e52c9eb'
git apply --check 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-js-rebase-20261220.patch'
git apply 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-js-rebase-20261220.patch'
git apply --check 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-mcp-registration-20261220.patch'
git apply 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-mcp-registration-20261220.patch'
git apply --check 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-list-selection-20261220.patch'
git apply 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-list-selection-20261220.patch'
git apply --check 'patches/open-issue-review-2026-12-05/194-duplicate-linux-exact-snapshot-20261220.patch'
git apply 'patches/open-issue-review-2026-12-05/194-duplicate-linux-exact-snapshot-20261220.patch'
git apply --check 'patches/open-issue-review-2026-12-05/194-duplicate-linux-merge-encryption-20261220.patch'
git apply 'patches/open-issue-review-2026-12-05/194-duplicate-linux-merge-encryption-20261220.patch'
git apply --check 'patches/open-issue-review-2026-12-05/194-duplicate-windows-exact-snapshot-20261220.patch'
git apply 'patches/open-issue-review-2026-12-05/194-duplicate-windows-exact-snapshot-20261220.patch'
git apply --check 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-contract-handbook-20261220.patch'
git apply 'patches/open-issue-review-2026-12-05/194-duplicate-desktop-contract-handbook-20261220.patch'
git diff --check
git diff --stat
git diff --name-only
test "$(git diff --name-only | wc -l | tr -d '[:space:]')" = 30
node --check magnolie-organizer/web/anwendung.js
node --check magnolie-organizer-windows/app/web/anwendung.js
