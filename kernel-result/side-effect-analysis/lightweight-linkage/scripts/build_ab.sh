#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
root=$PWD
sdk=$root/work/llvm-sdk/usr
cmake=${AB_CMAKE:-$sdk/bin/cmake}
ninja=${AB_NINJA:-$sdk/bin/ninja}
compiler=$sdk/lib/llvm-22/bin
llvm_lib=$sdk/lib/llvm-22/lib
native_lib=$sdk/lib/x86_64-linux-gnu
export LD_LIBRARY_PATH="$native_lib:$llvm_lib"
export LC_ALL=C
source_dir=$root/work/source
mkdir -p "$source_dir/llvm"
build_dir=$root/work/build
mkdir -p evidence/build work/variants/{shared,component}
python3 -B scripts/scope_lld.py "$source_dir"
python3 -B scripts/relocate_sdk.py "$sdk"
for variant in shared component; do
    toggle=OFF
    if [[ "$variant" == component ]]; then toggle=ON; fi
    "$cmake" -S "$source_dir/lld" -B "$build_dir" -G Ninja \
        -DCMAKE_MAKE_PROGRAM="$ninja" \
        -DCMAKE_C_COMPILER="$compiler/clang" -DCMAKE_CXX_COMPILER="$compiler/clang++" \
        -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_FLAGS_RELEASE='-O3 -DNDEBUG' \
        -DCMAKE_SKIP_RPATH=ON -DCMAKE_EXPORT_COMPILE_COMMANDS=ON \
        -DCMAKE_PREFIX_PATH="$sdk" -DCMAKE_INCLUDE_PATH="$sdk/include" \
        -DCMAKE_LIBRARY_PATH="$native_lib" -DLLVM_DIR="$llvm_lib/cmake/llvm" \
        -Dzstd_LIBRARY="$native_lib/libzstd.so" -DLIBXML2_LIBRARY="$native_lib/libxml2.so" \
        -DCURL_LIBRARY_RELEASE="$native_lib/libcurl.so" \
        -DLLVM_INCLUDE_TESTS=OFF -DBUILD_SHARED_LIBS=OFF \
        -DLLD_AB_COMPONENT_LINKAGE="$toggle" > "evidence/build/$variant.configure.log" 2>&1
    cp "$build_dir/compile_commands.json" "evidence/build/$variant.compile_commands.json"
    cp "$build_dir/CMakeCache.txt" "evidence/build/$variant.CMakeCache.txt"
    if [[ "${AB_CONFIGURE_ONLY:-0}" == 1 ]]; then exit; fi
    if [[ "$variant" == shared ]]; then
        "$ninja" -C "$build_dir" -j "${AB_JOBS:-12}" -v lld > "evidence/build/$variant.ninja.log" 2>&1
        "$ninja" -C "$build_dir" -t commands lld | tail -n 1 > "evidence/build/$variant.link-cmd.out"
    else
        python3 -B scripts/relink_component.py "$ninja" > evidence/build/component.relink.log 2>&1
    fi
    cp "$build_dir/bin/lld" "work/variants/$variant/lld.unstripped"
    objcopy --strip-unneeded "work/variants/$variant/lld.unstripped" "work/variants/$variant/ld.lld"
    "work/variants/$variant/ld.lld" --version > "evidence/build/$variant.version.out"
    readelf -W -d "work/variants/$variant/ld.lld" > "evidence/build/$variant.dynamic.out"
    if [[ "$variant" == shared ]]; then
        rg -q 'Shared library: \[libLLVM.so.22.1\]' "evidence/build/$variant.dynamic.out"
    elif rg -q 'Shared library: \[libLLVM' "evidence/build/$variant.dynamic.out"; then
        printf 'Unexpected shared LLVM on the component executable\n' >&2
        exit 1
    fi
    (cd "$build_dir" && find . -name '*.o' -o -name 'liblld*.a' | LC_ALL=C sort | xargs sha256sum) > "evidence/build/$variant.objects.sha256"
done
cmp evidence/build/{shared,component}.objects.sha256
