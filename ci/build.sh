#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
mkdir -p artifacts
case "${1:-17-qpr2}" in
    17.0) lock=sources-17.0.json; patch=0001-rmx2121cn-4.14-17.0.patch ;;
    17-qpr2) lock=sources.json; patch=0001-rmx2121cn-4.14.patch ;;
    *) exit 2 ;;
esac
python3 ci/fetch.py "$lock"
if [[ "$lock" == sources.json ]]; then
    make -f ci/device.mk check | tee artifacts/device.txt
fi
src="$root/sources/packages/modules/Connectivity"
git -C "$src" apply --check "$root/patches/$patch"
git -C "$src" apply "$root/patches/$patch"
git -C "$src" diff --check
ndk="$(find "$ANDROID_HOME/ndk" -mindepth 1 -maxdepth 1 -type d | sort -V | tail -1)"
cxx="$ndk/toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android31-clang++"
"$cxx" -std=c++17 -O2 -Wall -Wextra -Werror -fno-exceptions -fno-rtti -static-libstdc++ \
    -I "$src/bpf/headers/include" ci/kernel_check.cpp -o artifacts/rmx2121-kernel-check
readelf -h artifacts/rmx2121-kernel-check | grep AArch64
readelf -l artifacts/rmx2121-kernel-check | grep /system/bin/linker64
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
/usr/bin/python3 ../ci/verify_bpf.py "${1:-17-qpr2}" "${objects[@]}" | tee ../artifacts/selection.json
cp "../$lock" ../artifacts/
cd ../artifacts
sha256sum *.o rmx2121-kernel-check > SHA256SUMS
