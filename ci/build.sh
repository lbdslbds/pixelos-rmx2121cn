#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
mkdir -p artifacts
python3 ci/fetch.py
src="$root/sources/packages/modules/Connectivity"
git -C "$src" apply --check "$root/patches/0001-rmx2121cn-4.14.patch"
git -C "$src" apply "$root/patches/0001-rmx2121cn-4.14.patch"
git -C "$src" diff --check
cd sources
compiler=/usr/bin/clang
"$compiler" --version | tee ../artifacts/toolchain.txt
# Mirrors build/soong/bpf/bpf.go. Use the oldest BPF ISA for MT6885.
flags=(--target=bpf -mcpu=v1 -c -nostdlibinc -no-canonical-prefixes
       -O2 -Wall -Wextra -Werror -g -fdebug-prefix-map="$PWD"=.
       -isystem bionic/libc/include -isystem bionic/libc/kernel/uapi
       -isystem bionic/libc/kernel/uapi/asm-arm64 -isystem bionic/libc/kernel/android/uapi
       -I system/core/libcutils/include -I "$src/bpf/progs" -I "$src/bpf/progs/include")
objects=()
for name in netd clatd offload dscpPolicy test; do
    object="../artifacts/$name.o"
    "$compiler" "${flags[@]}" "$src/bpf/progs/$name.c" -o "$object"
    objects+=("$object")
done
/usr/bin/python3 ../ci/verify_bpf.py "${objects[@]}" | tee ../artifacts/selection.json
cp ../sources.json ../artifacts/
cd ../artifacts
sha256sum *.o > SHA256SUMS
