#!/usr/bin/env bash
set -euxo pipefail
test "$(git rev-parse HEAD^)" = '6182b919495f9d65b99f770ae928d5a376d01bc3'
test "$(git rev-parse HEAD^^^^)" = '015d720604b99f6b7e25e6e08abf5a941f0157c4'
cd "$(git rev-parse --show-toplevel)"
test "$(git hash-object 'patches/review-785-archive-integrated-20261212/01-archive-payload-785.patch')" = '056c6deb0bd39a5d578b8fc05a2fb1a3f38b3eb3'
test "$(git hash-object 'patches/review-785-archive-integrated-20261212/02-archive-encryption-785.patch')" = 'b8228450c210b7d77e9e3c6d5efd64482a481e73'
test "$(git hash-object 'patches/review-785-archive-integrated-20261212/03-archive-helper-785.patch')" = '8cf74d362741f0f57eb7ee4f0d463f6c22f5d1a3'
test "$(git hash-object 'patches/review-785-archive-integrated-20261212/04-archive-native-protocol-785.patch')" = '78cbebf2ec54553773ee44e4ff89ead304ffd8bc'
test "$(git hash-object 'patches/review-785-archive-integrated-20261212/05-archive-pipe-785.patch')" = '136b8d6c444c73e1dd40e9e08e6857beafd58dde'
test "$(git hash-object 'patches/review-785-archive-integrated-20261212/06-archive-selection-785.patch')" = '0bb17c5a4db7d9d85fbb519c70f7c20c18082b80'
test "$(git hash-object 'patches/review-785-archive-integrated-20261212/07-archive-device-settings-785.patch')" = 'c4d79bbb7793b6605ef98211653b777226dd26e6'
test "$(git hash-object 'patches/review-785-archive-integrated-20261212/08-archive-task-graph-785.patch')" = '0a453bb3999dff79a9e55e82787de7d3b32dd9d9'
test "$(git hash-object 'patches/review-785-archive-integrated-20261212/09-archive-normalization-785.patch')" = '505bf260663598a8f3d0b76327bb86f4ae12f10f'
test "$(git hash-object 'patches/review-785-archive-integrated-20261212/10-archive-exact-book-785.patch')" = '6d83d5fbfb01f8ff0a19da11c402193cb9ca775d'
test "$(git hash-object 'patches/review-785-archive-integrated-20261212/11-archive-exact-receipt-785.patch')" = '4471a22dbfab6387d76d155647b6ebe21b27948b'
test "$(git hash-object 'patches/review-785-archive-integrated-20261212/12-archive-kind-785.patch')" = 'b0f659567eeb18b5e4cb64703c5aa6c853376c3d'
test "$(git hash-object 'patches/review-785-archive-integrated-20261212/13-archive-exact-representability-785.patch')" = '74918c68c2ceffeeaa28964a0e157fc71477d07b'
test "$(git hash-object 'patches/review-785-archive-integrated-20261212/14-archive-native-number-roundtrip-785.patch')" = 'da4da8d828a46169d67b25260397f02ed8d4d5a1'
files=('patches/review-785-archive-integrated-20261212/01-archive-payload-785.patch' 'patches/review-785-archive-integrated-20261212/02-archive-encryption-785.patch' 'patches/review-785-archive-integrated-20261212/03-archive-helper-785.patch' 'patches/review-785-archive-integrated-20261212/04-archive-native-protocol-785.patch' 'patches/review-785-archive-integrated-20261212/05-archive-pipe-785.patch' 'patches/review-785-archive-integrated-20261212/06-archive-selection-785.patch' 'patches/review-785-archive-integrated-20261212/07-archive-device-settings-785.patch' 'patches/review-785-archive-integrated-20261212/08-archive-task-graph-785.patch' 'patches/review-785-archive-integrated-20261212/09-archive-normalization-785.patch' 'patches/review-785-archive-integrated-20261212/10-archive-exact-book-785.patch' 'patches/review-785-archive-integrated-20261212/11-archive-exact-receipt-785.patch' 'patches/review-785-archive-integrated-20261212/12-archive-kind-785.patch' 'patches/review-785-archive-integrated-20261212/13-archive-exact-representability-785.patch' 'patches/review-785-archive-integrated-20261212/14-archive-native-number-roundtrip-785.patch')
for f in "${files[@]}"; do echo "apply $f"; git apply --check "$f"; git apply "$f"; done
git diff --check
for ((i=${#files[@]}-1;i>=0;i--)); do git apply -R --check "${files[i]}"; git apply -R "${files[i]}"; done
test -z "$(git status --porcelain --untracked-files=all)"
echo 'All 14 patches applied and reversed; clean checkout restored.'
for f in "${files[@]}"; do git apply "$f"; done
git diff --check
