# Quickbuild sandbox: x86_64 BOLT is on by default; other architectures unchanged.
%bcond_without llvm_speedup
%bcond_without hybrid_link
%bcond_without clang_pgo
%ifarch x86_64
%bcond_without clang_bolt
%else
%bcond_with clang_bolt
%endif
%global llvm_hybrid_enabled 0
%global llvm_bolt_enabled 0
%global llvm_pgo_enabled 0
%if %{with llvm_speedup}
%if %{with hybrid_link}
%global llvm_hybrid_enabled 1
%endif
%if %{with clang_bolt}
%global llvm_bolt_enabled 1
%endif
%ifarch x86_64
%if %{with clang_pgo}
%global llvm_pgo_enabled 1
%define llvm_pgo_sources Source1202: T-clang.profdata.xz \
Source1204: llvm-profiles.manifest
%global llvm_pgo_post_enabled --enabled
%if %{llvm_bolt_enabled}
%define llvm_pgo_bolt_asset Source1203: T-clang.fdata.xz
%define llvm_pgo_bolt_source --bolt-profile "%{SOURCE1203}"
%endif
%endif
%endif
%endif

# Capture the project toolchain before this spec selects a bootstrap compiler.
# Base-Dev x86_64 may use Clang to build LLVM without changing its default linker.
%global _tizen_clang_default_lld 0
%if "%{?_toolchain}" == "clang"
%global _tizen_clang_default_lld 1
%endif

%define keepstatic 1

# MLGO AOT support for LLVM MLGO (Ahead-of-Time compilation)
# TODO: switch back to a project_config-controlled macro after MLGO is enabled
# for all required arches.
# %%bcond_with mlgo
%ifarch armv7l aarch64 x86_64
%bcond_without mlgo
%endif

%if %{defined _toolchain}
%define _toolchain_override clang
%define llvm_release_build 0
%else
%define llvm_release_build 1
%endif

%define llvm_version 22

%define sdk_install_prefix /home/owner/share/tmp/sdk_tools/lldb
%define sdk_bin_dir %{sdk_install_prefix}/bin
%define sdk_lib_dir %{sdk_install_prefix}/%{_lib}

%if 0%{llvm_release_build}
# Disable debug packages building
%define debug_package %{nil}
%define __debug_install_post %{_rpmconfigdir}/find-debuginfo.sh %{?_find_debuginfo_opts} %{?_find_debuginfo_strip_opts} %{?_find_debuginfo_ko_strip_opts} "%{_builddir}/%{?buildsubdir}"\
	rm -rf "%{buildroot}/usr/lib/debug"\
	rm -rf "%{buildroot}/usr/src/debug"
%endif

Name:      llvm
Summary:   The LLVM Project is a collection of modular and reusable compiler and toolchain technologies
Version:   22.1.8
Release:   1
Group:     Development/Toolchain
License:   NCSA
Source0:   %{name}-%{version}.tar.gz
Source1001: llvm.manifest

# Bundled MLGO AOT assets for the inliner and regalloc models.
# These override build-time AOT compilation, avoiding the need for TensorFlow
# Python in GBS.
Source1002: mlgo_arm_model.tar.gz
Source1003: mlgo_aarch_model.tar.gz
Source1004: mlgo_x86_model.tar.gz
Source1005: llvm-static-archives-native.py
Source1200: clang-bolt-v2.fdata.xz
Source1201: clang-bolt-helper.py
%{?llvm_pgo_sources}
%{?llvm_pgo_bolt_asset}
%ifarch x86_64
BuildRequires: util-linux
%endif


%{!?mlgo_build_jobs: %define mlgo_build_jobs 6}
%{!?mlgo_verify_configure_only: %define mlgo_verify_configure_only 0}
# binutils-devel below also supplies readelf for the hybrid linkage assertion.
BuildRequires: cmake
BuildRequires: python3
BuildRequires: python3-devel
BuildRequires: patchelf
BuildRequires: binutils-devel
BuildRequires: libxml2-devel
%if 0%{llvm_release_build}
BuildRequires: sed
%endif
BuildRequires: ninja
%ifarch x86_64
BuildRequires: python3 >= 3.9
%if %{llvm_bolt_enabled}
BuildRequires: xz elfutils
%endif
%endif

%if %{undefined _toolchain}
%ifarch x86_64
BuildRequires: clang, llvm, libllvm
%{!?_toolchain: %define _toolchain clang}
%endif
%endif


Requires: libllvm = %{version}-%{release}
# llvm provides these legacy package names and obsoletes older versions.
Provides: llvm-xray = %{version}-%{release}
Obsoletes: llvm-xray < %{version}-%{release}
Provides: llvm-prof-tools = %{version}-%{release}
Obsoletes: llvm-prof-tools < %{version}-%{release}

%description
LLVM is a compiler infrastructure designed for compile-time, link-time, runtime,
and idle-time optimization of programs from arbitrary programming languages.
LLVM is written in C++ and has been developed since 2000 at the University of
Illinois and Apple. It currently supports compilation of C and C++ programs,
using front-ends derived from GCC 4.0.1. A new front-end for the C family of
languages is in development. The compiler infrastructure
includes mirror sets of programming tools as well as libraries with equivalent
functionality.

%package devel
Summary: Libraries and Header Files for LLVM %{version}
Requires: %{name} = %{version}

%description devel
This package contains library and header files needed to develop
new native programs that use the LLVM infrastructure.

%package static-devel
Summary: Static libraries for LLVM
Requires: %{name} = %{version}

%description static-devel
This package contains static libraries needed to develop new
native programs that use the LLVM infrastructure.

%package -n libllvm
Summary: LLVM shared libraries

%description -n libllvm
Shared libraries for the LLVM compiler infrastructure.

%package -n clang
Summary: Clang %{version} (C Language family frontend for LLVM)
License: NCSA
Requires: llvm = %{version}-%{release}
Provides: libclang.so.%{version}
# clang provides the legacy clang-analyzer name and obsoletes older versions.
Provides: clang-analyzer = %{version}-%{release}
Obsoletes: clang-analyzer < %{version}-%{release}

%description -n clang
A new front-end for the C family of languages is in development.

%package -n clang-devel
Summary: Clang %{version} Development Library
Requires: clang = %{version}-%{release}

%description -n clang-devel
This package contains the clang (C language) frontend for LLVM.
(development files)

%package -n lldb
Summary: LLDB
License: NCSA

%description -n lldb
LLDB is a next generation, high-performance debugger. It is built as a set
of reusable components which highly leverage existing libraries in the
larger LLVM Project, such as the Clang expression parser and LLVM
disassembler.

%package -n lldb-devel
Summary: Development header files for LLDB
Requires: lldb = %{version}-%{release}

%description -n lldb-devel
The package contains header files for the LLDB debugger.

%package -n compiler-rt
Summary: Compiler runtime libraries

%description -n compiler-rt
Compiler runtime libraries

%package -n libomp
Summary:    OpenMP runtime

%description -n libomp
OpenMP runtime.

%package -n libomp-devel
Summary:    Development files for the OpenMP runtime

%description -n libomp-devel
Development files for the OpenMP runtime.

%package -n python-clang
Summary: Python bindings to parts of the Clang library

%description -n python-clang
Python bindings to parts of the Clang library

%prep
%setup -q
%if %{with mlgo}
mkdir -p mlgo_verify_assets
%ifarch armv7l
tar -C mlgo_verify_assets -xzf %{SOURCE1002}
%endif
%ifarch aarch64
tar -C mlgo_verify_assets -xzf %{SOURCE1003}
%endif
%ifarch x86_64
tar -C mlgo_verify_assets -xzf %{SOURCE1004}
%endif
%endif

%build
%if 0%{llvm_release_build}
# Not to build debug info
RELCFLAGS=$(echo $CFLAGS | sed -e 's*\(^\|[[:space:]]\)-g\([[:digit:]]\+\|gdb\|dwarf-[[:digit:]]\)\?* *g')
export CFLAGS=${RELCFLAGS}
RELCXXFLAGS=$(echo $CXXFLAGS | sed -e 's*\(^\|[[:space:]]\)-g\([[:digit:]]\+\|gdb\|dwarf-[[:digit:]]\)\?* *g')
export CXXFLAGS=${RELCXXFLAGS}
RELFFLAGS=$(echo $FFLAGS | sed -e 's*\(^\|[[:space:]]\)-g\([[:digit:]]\+\|gdb\)|dwarf-[[:digit:]]\\?* *g')
export FFLAGS=${RELFFLAGS}
%endif

cp %{SOURCE1001} .
%{?asan:%gcc_unforce_options}

%ifarch armv7l
export QEMU_RESERVED_VA=0x100000000
%endif

%ifarch x86_64
TIZEN_LLVM_RELEASE=%{llvm_release_build}
# BEGIN TIZEN_LLVM_FIXED_FLAGS
# The x86_64 policy is the certified Toolchain command (QB 1215143).
# Only architecture and debug-mode options are inherited. Token matching is
# exact: stripping -fstack-protector must never leave a -strong suffix.
# Reviewed Base-Dev options (QB 1214821) that this policy knowingly discards.
TIZEN_LLVM_EXPECTED_DROPPED='-fno-inline-functions -Wl,-z,relro,--as-needed -feliminate-unused-debug-types --param=ssp-buffer-size=4'
tizen_llvm_flags()
{
    tizen_llvm_kind=$1
    tizen_llvm_input=$2
    tizen_llvm_release=$3
    case $tizen_llvm_release in 0|1) ;; *)
        echo "TIZEN_LLVM_FIXED_FLAGS_FAILED invalid TIZEN_LLVM_RELEASE=$tizen_llvm_release" >&2
        return 1 ;;
    esac
    tizen_llvm_debug_sequence=
    TIZEN_LLVM_UNREVIEWED=
    tizen_llvm_arch=
    tizen_llvm_debug_head=
    tizen_llvm_debug_tail=
    TIZEN_LLVM_NORMALIZED=
    TIZEN_LLVM_DROPPED=
    tizen_llvm_ifs_set=${IFS+x}
    tizen_llvm_saved_ifs=${IFS-}
    unset IFS
    case $- in *f*) tizen_llvm_glob_off=1 ;; *) tizen_llvm_glob_off=0; set -f ;; esac
    for tizen_llvm_token in $tizen_llvm_input; do
        case $tizen_llvm_token in
            -O0|-O1|-O2|-O3|-Os|-Oz|-Og|-Ofast|\
            -fstack-protector|-fstack-protector-strong|-fstack-protector-all|\
            -momit-leaf-frame-pointer|-fno-omit-frame-pointer)
                TIZEN_LLVM_NORMALIZED="${TIZEN_LLVM_NORMALIZED}${TIZEN_LLVM_NORMALIZED:+ }$tizen_llvm_token"
                continue ;;
            -march=native|-mtune=native)
                if test "$tizen_llvm_ifs_set" = x; then IFS=$tizen_llvm_saved_ifs; else unset IFS; fi
                if test "$tizen_llvm_glob_off" = 0; then set +f; fi
                echo "TIZEN_LLVM_FIXED_FLAGS_FAILED host-dependent option: $tizen_llvm_token" >&2
                return 1 ;;
            -m64|-march=*|-mtune=*|-msse*|-mfpmath=*)
                tizen_llvm_arch="${tizen_llvm_arch}${tizen_llvm_arch:+ }$tizen_llvm_token"
                continue ;;
            -g|-g[0-9]|-ggdb*|-gdwarf-*|-gline*|-gno-*)
                tizen_llvm_debug_sequence="${tizen_llvm_debug_sequence}${tizen_llvm_debug_sequence:+ }$tizen_llvm_token"
                if test "$tizen_llvm_release" = 0; then
                    tizen_llvm_debug_head="${tizen_llvm_debug_head}${tizen_llvm_debug_head:+ }$tizen_llvm_debug_tail"
                    tizen_llvm_debug_tail=$tizen_llvm_token
                fi
                continue ;;
        esac
        case $tizen_llvm_kind:$tizen_llvm_token in
            CFLAGS:-ffunction-sections|CXXFLAGS:-ffunction-sections|\
            CFLAGS:-fdata-sections|CXXFLAGS:-fdata-sections|\
            CFLAGS:-Wno-unused-command-line-argument|CXXFLAGS:-Wno-unused-command-line-argument|\
            CFLAGS:-Wno-error=unused-but-set-variable|CXXFLAGS:-Wno-error=unused-but-set-variable|\
            CFLAGS:-Wno-error=unused-command-line-argument|CXXFLAGS:-Wno-error=unused-command-line-argument|\
            CFLAGS:-pipe|CXXFLAGS:-pipe|CFLAGS:-Wall|CXXFLAGS:-Wall|\
            CFLAGS:-Wp,-D_FORTIFY_SOURCE=2|CXXFLAGS:-Wp,-D_FORTIFY_SOURCE=2|\
            CFLAGS:-fexceptions|CXXFLAGS:-fexceptions|CFLAGS:-Wformat|CXXFLAGS:-Wformat|\
            CFLAGS:-Wformat-security|CXXFLAGS:-Wformat-security|\
            CFLAGS:-fmessage-length=0|CXXFLAGS:-fmessage-length=0|\
            CFLAGS:-frecord-gcc-switches|CXXFLAGS:-frecord-gcc-switches|\
            CFLAGS:-fdiagnostics-color=never|CXXFLAGS:-fdiagnostics-color=never|\
            CFLAGS:-fasynchronous-unwind-tables|CXXFLAGS:-fasynchronous-unwind-tables|\
            CFLAGS:-flto=thin|CXXFLAGS:-flto=thin|\
            CFLAGS:-fomit-frame-pointer|CXXFLAGS:-fomit-frame-pointer|\
            LDFLAGS:-Wl,-z,relro,--as-needed|LDFLAGS:-Wl,--gc-sections) ;;
            *)
                TIZEN_LLVM_DROPPED="${TIZEN_LLVM_DROPPED}${TIZEN_LLVM_DROPPED:+ }$tizen_llvm_token"
                case " $TIZEN_LLVM_EXPECTED_DROPPED " in
                    *" $tizen_llvm_token "*) ;;
                    *) TIZEN_LLVM_UNREVIEWED="${TIZEN_LLVM_UNREVIEWED}${TIZEN_LLVM_UNREVIEWED:+ }$tizen_llvm_token" ;;
                esac ;;

        esac
    done
    if test "$tizen_llvm_ifs_set" = x; then IFS=$tizen_llvm_saved_ifs; else unset IFS; fi
    if test "$tizen_llvm_glob_off" = 0; then set +f; fi
    case $tizen_llvm_kind:$tizen_llvm_release in
        CFLAGS:0|CXXFLAGS:0)
            if test "$tizen_llvm_debug_sequence" != '-g2 -gdwarf-4 -g'; then
                if test -n "$tizen_llvm_debug_sequence"; then
                    tizen_llvm_debug_description="[$tizen_llvm_debug_sequence]"
                else
                    tizen_llvm_debug_description="no debug options"
                fi
                echo "TIZEN_LLVM_FLAGS_WARNING uncertified debug option sequence: $tizen_llvm_debug_description"
                echo "TIZEN_LLVM_FLAGS_WARNING uncertified debug option sequence: $tizen_llvm_debug_description" >&2
            fi ;;
    esac
    case $tizen_llvm_kind in
        CFLAGS|CXXFLAGS)
            # Preserve the exact certified CMake string, including whitespace,
            # option order and the repeated warning option. Do not inherit
            # other project flags, even when the project selects GCC.
            TIZEN_LLVM_RESULT=" -ffunction-sections -fdata-sections  -Wno-unused-command-line-argument -Wno-error=unused-but-set-variable -Wno-error=unused-command-line-argument   $tizen_llvm_debug_head -pipe -Wall -Wp,-D_FORTIFY_SOURCE=2 -fexceptions -Wformat -Wformat-security -fmessage-length=0 -frecord-gcc-switches -fdiagnostics-color=never $tizen_llvm_arch -fasynchronous-unwind-tables  $tizen_llvm_debug_tail -O3 -flto=thin -fomit-frame-pointer -Wno-unused-command-line-argument" ;;
        LDFLAGS)
            # Executable/shared linker flags are explicit in the spec, not read
            # from LDFLAGS. CMAKE_MODULE_LINKER_FLAGS is initialized from this
            # environment value, unchanged from the Toolchain project value.
            TIZEN_LLVM_RESULT="-Wl,-z,relro,--as-needed -Wl,--gc-sections${tizen_llvm_arch:+ }$tizen_llvm_arch${tizen_llvm_debug_head:+ }$tizen_llvm_debug_head${tizen_llvm_debug_tail:+ }$tizen_llvm_debug_tail" ;;
        *) return 1 ;;
    esac
}
tizen_llvm_report_warnings()
{
    if test -n "$1$2$3"; then
        tizen_llvm_warning="TIZEN_LLVM_FLAGS_WARNING unreviewed project options dropped: CFLAGS=[$1] CXXFLAGS=[$2] LDFLAGS=[$3] (manual review of the build log required)"
        printf '%%s\n' "$tizen_llvm_warning"
        printf '%%s\n' "$tizen_llvm_warning" >&2
    fi
}
tizen_llvm_flags CFLAGS "$CFLAGS" "$TIZEN_LLVM_RELEASE" || exit 1
CFLAGS=$TIZEN_LLVM_RESULT
tizen_llvm_normalized_c=$TIZEN_LLVM_NORMALIZED
tizen_llvm_dropped_c=$TIZEN_LLVM_DROPPED
tizen_llvm_unreviewed_c=$TIZEN_LLVM_UNREVIEWED
tizen_llvm_flags CXXFLAGS "$CXXFLAGS" "$TIZEN_LLVM_RELEASE" || exit 1
CXXFLAGS=$TIZEN_LLVM_RESULT
tizen_llvm_normalized_cxx=$TIZEN_LLVM_NORMALIZED
tizen_llvm_dropped_cxx=$TIZEN_LLVM_DROPPED
tizen_llvm_unreviewed_cxx=$TIZEN_LLVM_UNREVIEWED
tizen_llvm_flags LDFLAGS "$LDFLAGS" "$TIZEN_LLVM_RELEASE" || exit 1
LDFLAGS=$TIZEN_LLVM_RESULT
printf 'TIZEN_LLVM_NORMALIZED_FLAGS CFLAGS=[%%s] CXXFLAGS=[%%s] LDFLAGS=[%%s]\n' "$tizen_llvm_normalized_c" "$tizen_llvm_normalized_cxx" "$TIZEN_LLVM_NORMALIZED"
printf 'TIZEN_LLVM_DROPPED_FLAGS CFLAGS=[%%s] CXXFLAGS=[%%s] LDFLAGS=[%%s]\n' "$tizen_llvm_dropped_c" "$tizen_llvm_dropped_cxx" "$TIZEN_LLVM_DROPPED"
tizen_llvm_report_warnings "$tizen_llvm_unreviewed_c" "$tizen_llvm_unreviewed_cxx" "$TIZEN_LLVM_UNREVIEWED"
export CFLAGS CXXFLAGS LDFLAGS
# END TIZEN_LLVM_FIXED_FLAGS
%endif

# Set up MLGO AOT model paths from bundled verify assets
%if %{with mlgo}
# Ensure verify assets exist even when %%prep is skipped (incremental builds)
if [ ! -d mlgo_verify_assets ]; then
    mkdir -p mlgo_verify_assets
%ifarch armv7l
    tar -C mlgo_verify_assets -xzf %{SOURCE1002}
%endif
%ifarch aarch64
    tar -C mlgo_verify_assets -xzf %{SOURCE1003}
%endif
%ifarch x86_64
    tar -C mlgo_verify_assets -xzf %{SOURCE1004}
%endif
fi
MLGO_AOT_DIR="$PWD/mlgo_verify_assets"
MLGO_BUILD_DIR="$PWD/build"
MLGO_RUNTIME_OBJECTS="${MLGO_AOT_DIR}/xla_runtime_objects/xla_compiled_cpu_function.cc.o;${MLGO_AOT_DIR}/xla_runtime_objects/cpu_function_runtime.cc.o;${MLGO_AOT_DIR}/xla_runtime_objects/custom_call_status.cc.o;${MLGO_AOT_DIR}/xla_runtime_objects/executable_run_options.cc.o;${MLGO_AOT_DIR}/xla_runtime_objects/runtime_single_threaded_matmul_f32.cc.o"
MLGO_REQUIRED_RUNTIME_OBJECTS="xla_compiled_cpu_function.cc.o cpu_function_runtime.cc.o custom_call_status.cc.o executable_run_options.cc.o runtime_single_threaded_matmul_f32.cc.o"
%endif

mkdir -p build
cd build
%if %{llvm_pgo_enabled}
%if %{llvm_release_build}
%global llvm_pgo_project D
%else
%global llvm_pgo_project T
%endif
python3 -B %{SOURCE1201} pgo-prepare "%{SOURCE1204}" %{llvm_pgo_project} "$PWD/pgo-profiles" "%{SOURCE1202}" %{?llvm_pgo_bolt_source} || exit 1
%endif
cmake \
    -G Ninja \
    -DTIZEN=1 \
%if %{llvm_pgo_enabled}
    -DLLVM_PROFDATA_FILE="$PWD/pgo-profiles/clang.profdata" \
    -DTIZEN_PGO_EXCLUDE_RUNTIMES=ON \
%endif
%ifarch x86_64
    -DCMAKE_C_COMPILER=clang \
    -DCMAKE_CXX_COMPILER=clang++ \
%else
    -DCMAKE_C_COMPILER=%__cc \
    -DCMAKE_CXX_COMPILER=%__cxx \
%endif
    -DLLVM_HOST_TRIPLE=%{_host} \
    -DLLVM_DEFAULT_TARGET_TRIPLE=%{_host} \
    -DLLVM_TARGET_TRIPLE_ENV=%{_host} \
    -DCMAKE_ASM_FLAGS="$CFLAGS" \
    -DCMAKE_C_FLAGS="$CFLAGS" \
    -DCMAKE_CXX_FLAGS="$CXXFLAGS" \
%if %{defined _toolchain}
    -DCMAKE_SHARED_LINKER_FLAGS="-fuse-ld=lld -flto=thin -ffunction-sections -fdata-sections -Wl,--gc-sections -Wl,--build-id=sha1" \
    -DCMAKE_EXE_LINKER_FLAGS="-fuse-ld=lld -flto=thin -ffunction-sections -fdata-sections -Wl,--gc-sections -Wl,--build-id=sha1" \
    -DLLVM_USE_LINKER=lld \
    -DLLVM_ENABLE_LTO=Thin \
    -DCMAKE_RANLIB=%{_bindir}/llvm-ranlib \
    -DCMAKE_AR=%{_bindir}/llvm-ar \
%endif
    -DLLVM_ENABLE_ASSERTIONS=No \
    -DLLVM_ENABLE_RTTI=ON \
%ifarch x86_64 i686
    -DCMAKE_BUILD_TYPE=Release \
    -DLLVM_TARGETS_TO_BUILD='X86;ARM;AArch64;BPF' \
%endif
%ifarch armv7l
    -DCMAKE_BUILD_TYPE=MinSizeRel \
    -DLLVM_TARGETS_TO_BUILD='ARM;BPF' \
    -DLLVM_TARGET_ARCH="ARM" \
%endif
%ifarch aarch64
    -DCMAKE_BUILD_TYPE=Release \
    -DLLVM_TARGETS_TO_BUILD='AArch64;BPF' \
    -DLLVM_TARGET_ARCH="AArch64" \
%endif
%ifarch riscv64
    -DCMAKE_BUILD_TYPE=Release \
    -DLLVM_TARGETS_TO_BUILD='RISCV;BPF' \
%endif
    -DCLANG_ENABLE_ARCMT=OFF \
    -DLLVM_BUILD_LLVM_DYLIB=ON \
    -DCLANG_BUILD_CLANG_DYLIB=ON \
%ifarch x86_64
%if %{llvm_hybrid_enabled}
    -DLLVM_LINK_LLVM_DYLIB=ON \
    -DCLANG_LINK_CLANG_DYLIB=ON \
    -DTIZEN_HYBRID_LINK=ON \
    -DBUILD_SHARED_LIBS=OFF \
    -DLLVM_TOOL_LLVM_DRIVER_BUILD=OFF \
%else
    -DTIZEN_HYBRID_LINK=OFF \
    -UBUILD_SHARED_LIBS \
    -ULLVM_TOOL_LLVM_DRIVER_BUILD \
    -DLLVM_LINK_LLVM_DYLIB=OFF \
    -DCLANG_LINK_CLANG_DYLIB=OFF \
%endif
%else
%if %{defined _toolchain}
    -DLLVM_LINK_LLVM_DYLIB=ON \
    -DCLANG_LINK_CLANG_DYLIB=ON \
%endif
%endif
    -DLLVM_ENABLE_PROJECTS="clang;lldb;clang-tools-extra;lld;compiler-rt;openmp" \
%if %{_tizen_clang_default_lld}
    -DCLANG_DEFAULT_LINKER=lld \
%endif
    -DLLVM_ENABLE_PER_TARGET_RUNTIME_DIR=OFF \
    -DLLVM_BUILD_EXAMPLES=OFF \
    -DLLVM_INCLUDE_EXAMPLES=OFF \
    -DLLVM_BUILD_TESTS=OFF \
    -DLLVM_INCLUDE_TESTS=OFF \
    -DLLVM_ENABLE_DOXYGEN=OFF \
    -DLLVM_BUILD_DOCS=OFF \
    -DLLVM_INCLUDE_DOCS=OFF \
    -DLLVM_OPTIMIZED_TABLEGEN=ON \
    -DCMAKE_INSTALL_PREFIX=%{_prefix} \
    -DLLVM_LIBDIR_SUFFIX=`echo %{_lib} | sed s/lib//g` \
    -DCLANG_RESOURCE_DIR="../%{_lib}/clang/%{llvm_version}" \
    -DLLVM_BINUTILS_INCDIR=/usr/include \
    -DLLVM_PARALLEL_COMPILE_JOBS=6 \
    -DLLVM_PARALLEL_LINK_JOBS=2 \
%if %{with mlgo}
%ifarch armv7l aarch64 x86_64
    -DTENSORFLOW_AOT_PATH="${MLGO_AOT_DIR}/mlgo_sysroot" \
    -DLLVM_MLGO_EXPORT_TF_XLA_RUNTIME=OFF \
    -DLLVM_MLGO_EMBED_TF_XLA_RUNTIME_OBJECTS="${MLGO_RUNTIME_OBJECTS}" \
    -DLLVM_OVERRIDE_MODEL_HEADER_INLINERSIZEMODEL="${MLGO_AOT_DIR}/InlinerSizeModel.h" \
    -DLLVM_OVERRIDE_MODEL_OBJECT_INLINERSIZEMODEL="${MLGO_AOT_DIR}/InlinerSizeModel.o" \
    -DLLVM_OVERRIDE_MODEL_HEADER_REGALLOCEVICTMODEL="${MLGO_AOT_DIR}/RegAllocEvictModel.h" \
    -DLLVM_OVERRIDE_MODEL_OBJECT_REGALLOCEVICTMODEL="${MLGO_AOT_DIR}/RegAllocEvictModel.o" \
%else
    -DLLVM_INLINER_MODEL_PATH=none \
    -DLLVM_RAEVICT_MODEL_PATH=none \
%endif
%else
    -DLLVM_INLINER_MODEL_PATH=none \
    -DLLVM_RAEVICT_MODEL_PATH=none \
%endif
    ../llvm
%if %{llvm_pgo_enabled}
test -f build.ninja || exit 1
python3 -B %{SOURCE1201} pgo-check-ninja "$PWD" || exit 1
%endif

%if 0%{mlgo_verify_configure_only}
  # ---- configure-only probe: guard against §0 traps; check sentinels, GBS exit code non-0 is expected ----
  # Note: %%build does not guarantee set -e, so each assertion explicitly uses '|| { ...; exit 1; }'
  # Assertion 0: MLGO_BUILD_DIR is correct (fail immediately with clear error if wrong)
  test -f CMakeCache.txt || \
    { echo "FATAL: MLGO_BUILD_DIR wrong (CMakeCache.txt not found in $(pwd))"; exit 1; }
%if %{with mlgo}
  # Assertion 1: override actually took effect (COPYONLY artifacts exist from configure stage)
  test -f lib/Analysis/InlinerSizeModel.h || \
    { echo "FATAL: Missing InlinerSizeModel.h (override not effective, likely trap 1: silent fallback to none)"; exit 1; }
  test -f lib/Analysis/InlinerSizeModel.o || \
    { echo "FATAL: Missing InlinerSizeModel.o (override not effective)"; exit 1; }
  test -f lib/CodeGen/RegAllocEvictModel.h || \
    { echo "FATAL: Missing RegAllocEvictModel.h(regalloc override not effective)"; exit 1; }
  test -f lib/CodeGen/RegAllocEvictModel.o || \
    { echo "FATAL: Missing RegAllocEvictModel.o(regalloc override not effective)"; exit 1; }
  for mlgo_runtime_object in ${MLGO_REQUIRED_RUNTIME_OBJECTS}; do
    test -f "${MLGO_AOT_DIR}/xla_runtime_objects/${mlgo_runtime_object}" || \
        { echo "FATAL: missing MLGO runtime object: ${mlgo_runtime_object}"; exit 1; }
  done
  # Assertion 1b: bundled objects must match the target arch.
%ifarch armv7l
  MLGO_EXPECT_MACHINE="ARM"
%endif
%ifarch aarch64
  MLGO_EXPECT_MACHINE="AArch64"
%endif
%ifarch x86_64
  MLGO_EXPECT_MACHINE="X86-64"
%endif
  for mlgo_obj in lib/Analysis/InlinerSizeModel.o lib/CodeGen/RegAllocEvictModel.o; do
    readelf -h "${mlgo_obj}" | grep -q "Machine:.*${MLGO_EXPECT_MACHINE}" || \
      { echo "FATAL: ${mlgo_obj} arch mismatch (expected ${MLGO_EXPECT_MACHINE})"; exit 1; }
  done
  for mlgo_runtime_object in ${MLGO_REQUIRED_RUNTIME_OBJECTS}; do
    mlgo_obj="${MLGO_AOT_DIR}/xla_runtime_objects/${mlgo_runtime_object}"
    readelf -h "${mlgo_obj}" | grep -q "Machine:.*${MLGO_EXPECT_MACHINE}" || \
      { echo "FATAL: ${mlgo_obj} arch mismatch (expected ${MLGO_EXPECT_MACHINE})"; exit 1; }
  done
  # Assertion 2: did not fall into autogenerate mock. Use && short-circuit: file missing => FATAL, don't let '! grep' pass
  test -f CMakeCache.txt && \
    ! grep -qE 'LLVM_INLINER_MODEL_PATH(:[^=]+)?=autogenerate' CMakeCache.txt || \
    { echo "FATAL: Fell into autogenerate mock or CMakeCache missing (trap 2)"; exit 1; }
  test -f CMakeCache.txt && \
    ! grep -qE 'LLVM_RAEVICT_MODEL_PATH(:[^=]+)?=autogenerate' CMakeCache.txt || \
    { echo "FATAL: regalloc fell into autogenerate mock"; exit 1; }
  # Assertion 3: MLGO runtime is embedded and tf_xla_runtime is not exported.
  grep -q '^LLVM_MLGO_EXPORT_TF_XLA_RUNTIME:BOOL=OFF$' "${MLGO_BUILD_DIR}/CMakeCache.txt" || \
    { echo "FATAL: MLGO TensorFlow runtime export is not disabled"; exit 1; }
  for mlgo_runtime_object in ${MLGO_REQUIRED_RUNTIME_OBJECTS}; do
    grep -q "xla_runtime_objects/${mlgo_runtime_object}" "${MLGO_BUILD_DIR}/CMakeCache.txt" || \
      { echo "FATAL: MLGO runtime object is not embedded: ${mlgo_runtime_object}"; exit 1; }
  done
  cmake --build . --target tf_xla_runtime || \
    { echo "FATAL: tf_xla_runtime build failed"; exit 1; }
  MLGO_PROBE_ROOT="$PWD/mlgo_probe_root"
  rm -rf "${MLGO_PROBE_ROOT}"
  mkdir -p "${MLGO_PROBE_ROOT}"
  DESTDIR="${MLGO_PROBE_ROOT}" cmake --install . \
    --prefix /usr --component tf_xla_runtime --verbose
  ! find "${MLGO_PROBE_ROOT}" -name libtf_xla_runtime.a | grep -q . || \
    { echo "FATAL: tf_xla_runtime archive should not be installed"; exit 1; }
%endif
  echo MLGO_VERIFY_CONFIGURE_PASS
  exit 86
%endif

# Full build using ninja (already in build/ directory after cd build)
%ifarch x86_64
%if %{llvm_bolt_enabled}
ninja -d keeprsp -j %{mlgo_build_jobs} || exit 1
%else
ninja -j %{mlgo_build_jobs}
%endif
%else
ninja -j %{mlgo_build_jobs}
%endif
%ifarch x86_64
%if %{llvm_hybrid_enabled}
# These drivers must retain component linkage even when BOLT is disabled.
for hybrid_tool in bin/clang-22 bin/lld bin/llvm-ar bin/llvm-tblgen bin/clang-tblgen bin/lldb-tblgen bin/llvm-config bin/llvm-exegesis; do
    if ! test -f "$hybrid_tool"; then
        case "$hybrid_tool" in
            bin/clang-22|bin/lld|bin/llvm-ar)
                echo "TIZEN_HYBRID_LINK_FAILED missing $hybrid_tool" >&2; exit 1 ;;
            *) echo "TIZEN_HYBRID_LINK_SKIP $hybrid_tool"; continue ;;
        esac
    fi
    hybrid_dynamic=$(LC_ALL=C readelf -dW "$hybrid_tool") || {
        echo "TIZEN_HYBRID_LINK_FAILED readelf: $hybrid_tool" >&2; exit 1;
    }
    if LC_ALL=C grep -E '\(NEEDED\).*\[(libLLVM[^]]*\.so|libclang-cpp[^]]*\.so)' <<EOF_HYBRID_DYNAMIC
$hybrid_dynamic
EOF_HYBRID_DYNAMIC
    then
        echo "TIZEN_HYBRID_LINK_FAILED shared LLVM/Clang dependency: $hybrid_tool" >&2
        exit 1
    else
        hybrid_grep_status=$?
        test "$hybrid_grep_status" = 1 || {
            echo "TIZEN_HYBRID_LINK_FAILED grep status=$hybrid_grep_status: $hybrid_tool" >&2; exit 1;
        }
    fi
done
echo TIZEN_HYBRID_LINK_OK
%endif
%endif

%install
cd build
%if %{llvm_pgo_enabled}
export TIZEN_PGO_STATE="$PWD/pgo-profiles/state.json"
%endif
# Use DESTDIR with the normal install prefix: OpenMP creates the
# libgomp/libiomp5 symlinks under $DESTDIR plus its configured
# library directory (%{_libdir} for this build).
DESTDIR=%{buildroot} cmake -DCMAKE_INSTALL_PREFIX=/usr -P cmake_install.cmake
# Do not ship the GCC-compatible libgomp/libiomp5 links: gcc's libgomp package
# provides libgomp.so and libgomp.so.1 on the target.
rm -f %{buildroot}%{_libdir}/libgomp.so %{buildroot}%{_libdir}/libgomp.so.1 %{buildroot}%{_libdir}/libiomp5.so
%ifarch x86_64
%if %{llvm_bolt_enabled}

# Reject debug-named buildroots before any BOLT action.
# Keep the ordinary install and BOLT payload under the same platform debug-path policy.
case $(printf '%%s' '%{buildroot}' | LC_ALL=C tr '[:upper:]' '[:lower:]') in
  *debug*) echo 'BOLT buildroot absolute path contains debug' >&2; exit 1 ;;
esac
BOLT_BUILD="$PWD"
BOLT_WORK="$PWD/clang-bolt"
BOLT_INSTALL_ROOT="%{buildroot}"
BOLT_PROFILE_SOURCE="%{SOURCE1200}"
export BOLT_BUILD BOLT_WORK BOLT_INSTALL_ROOT BOLT_PROFILE_SOURCE
bolt_fail() {
  python3 -B %{SOURCE1201} disk-diagnose "$1" "$2" || bolt_status_exit $?
  exit 1
}
bolt_status_exit() {
  case "$1" in
    129|130|143) exit "$1" ;;
    *) exit 1 ;;
  esac
}
bolt_checked() {
  bolt_stage=$1
  bolt_log=$2
  shift 2
  if bolt_output=$("$@" 2>&1); then
    printf '%%s\n' "$bolt_output" || bolt_fail "$bolt_stage-output" -
  else
    bolt_status=$?
    printf '%%s\n' "$bolt_output" || true
    case "$bolt_status" in
      129|130|143) exit "$bolt_status" ;;
    esac
    printf '%%s\n' "$bolt_output" | python3 -B %{SOURCE1201} disk-diagnose "$bolt_stage" /dev/stdin || bolt_status_exit $?
    exit 1
  fi
}
bolt_optional() {
  if "$@"; then
    return 0
  else
    bolt_optional_rc=$?
    case $bolt_optional_rc in
      129|130|143) exit "$bolt_optional_rc" ;;
      *) return 0 ;;
    esac
  fi
}
bolt_step() {
  bolt_stage=$1
  shift
  bolt_checked "$bolt_stage" "$BOLT_WORK/$bolt_stage.log" python3 -B %{SOURCE1201} run-step "$bolt_stage" "$BOLT_WORK/$bolt_stage.log" -- "$@"
}
bolt_optional python3 -B %{SOURCE1201} disk-report begin
echo "BOLT_BUILDROOT_OK %{buildroot}"
python3 -B %{SOURCE1201} preflight || bolt_status_exit $?
python3 -B %{SOURCE1201} certified || bolt_status_exit $?
if [ -r /proc/self/stat ]; then echo BOLT_PROC_OK; else echo BOLT_PROC_MISSING; fi
# One relink: emit-relocs, then LLVM strip-debug, BOLT and full strip.
# The handed-off build owns its original ThinLTO cache; do not duplicate it.
mkdir -p "$BOLT_WORK" || exit 1
# File-list baseline is the actual ordinary CMake install, not a name whitelist.
python3 -B %{SOURCE1201} installed-baseline "%{buildroot}" "$BOLT_WORK/installed-baseline.json" || bolt_status_exit $?
python3 -B %{SOURCE1201} snapshot "%{buildroot}" "$BOLT_WORK/install-before.json" || bolt_status_exit $?
bolt_step manifest-copy cp install_manifest.txt "$BOLT_WORK/install-manifest-before.txt"
bolt_step ordinary-copy cp -p bin/clang-22 "$BOLT_WORK/ordinary-clang-22"
bolt_checked link-command "$BOLT_WORK/link-command.log" python3 -B %{SOURCE1201} run-step link-command "$BOLT_WORK/link-command.log" --output "$BOLT_WORK/link.original" -- ninja -t commands -s bin/clang-22
%if %{llvm_pgo_enabled}
cp "$PWD/pgo-profiles/clang.fdata" "$BOLT_WORK/profile.fdata" || bolt_status_exit $?
%else
python3 -B %{SOURCE1201} unpack %{SOURCE1200} "$BOLT_WORK/profile.fdata" || bolt_status_exit $?
%endif
bolt_step configure cmake -S ../llvm -B . \
  '-DLLVM_ENABLE_PROJECTS=clang;lldb;clang-tools-extra;lld;compiler-rt;openmp;bolt' \
  -DBOLT_BUILD_TOOLS=OFF -DBOLT_ENABLE_RUNTIME=OFF \
  -DBOLT_INCLUDE_TESTS=OFF -DBOLT_TARGETS_TO_BUILD=X86
# Only certified BOLT tasks and the paired configure-refreshed TF anchor.
bolt_step dry-run-begin /bin/echo BOLT_TOOL_DRY_RUN_BEGIN
# LC_ALL=C applies only to this ninja invocation.
bolt_checked tool-dry-run "$BOLT_WORK/tool-dry-run.log" python3 -B %{SOURCE1201} run-step tool-dry-run "$BOLT_WORK/tool-dry-run.log" --output "$BOLT_WORK/tool-dry-run.txt" -- env LC_ALL=C NINJA_STATUS='[%%f/%%t] ' ninja -n llvm-bolt
bolt_step dry-run-end /bin/echo BOLT_TOOL_DRY_RUN_END
python3 -B %{SOURCE1201} tool-plan "$BOLT_WORK/tool-dry-run.txt" > "$BOLT_WORK/tool-plan.json" || bolt_status_exit $?
cat "$BOLT_WORK/tool-plan.json"
python3 -B %{SOURCE1201} tool-prepare "$PWD" "$BOLT_WORK/tool-plan.json" "$BOLT_WORK/tool-before.json" || bolt_status_exit $?
# LC_ALL=C applies only to this ninja invocation.
bolt_checked tool-build "$BOLT_WORK/tool-build.txt" python3 -B %{SOURCE1201} run-step tool-build "$BOLT_WORK/tool-build.txt" --success-marker BOLT_NINJA_EXIT_0 -- env LC_ALL=C NINJA_STATUS='[%%f/%%t] ' ninja -j %{mlgo_build_jobs} llvm-bolt
python3 -B %{SOURCE1201} tool-verify "$PWD" "$BOLT_WORK/tool-plan.json" "$BOLT_WORK/tool-build.txt" \
  "$BOLT_WORK/tool-before.json" "$BOLT_WORK/tool-build-verification.json" || bolt_status_exit $?
cat "$BOLT_WORK/tool-build-verification.json"
bolt_optional python3 -B %{SOURCE1201} disk-report tool-built
%if %{llvm_release_build}
python3 -B %{SOURCE1201} pipeline "$PWD" "$BOLT_WORK" "$PWD/bin/llvm-bolt" || bolt_status_exit $?
%else
python3 -B %{SOURCE1201} pipeline "$PWD" "$BOLT_WORK" "$PWD/bin/llvm-bolt" --debug-symbols || bolt_status_exit $?
%endif
echo BOLT_PIPELINE_PASS
bolt_optional python3 -B %{SOURCE1201} disk-report pipeline
# BOLT configuration/build/rewrite must not change the ordinary installation.
# Do not reinstall: that would add BOLT libraries, unregistered aliases and exports.
python3 -B %{SOURCE1201} compare-root "%{buildroot}" "$BOLT_WORK/install-before.json" \
  "$BOLT_WORK/install-after-pipeline.json" || bolt_status_exit $?
echo BOLT_COMPARE_ROOT_PASS
# No subsequent step consumes this ThinLTO cache.
# Release it only inside the enabled x86_64 BOLT block.
bolt_optional python3 -B %{SOURCE1201} cache-release "$PWD" "$BOLT_WORK"
# Any subsequent buildroot mutation (including native archive conversion) must follow this gate.
%endif
%endif

ln -sf %{_prefix}/bin/clang++ %{buildroot}%{_prefix}/bin/clang++-%{llvm_version}

ln -sf clang %{buildroot}%{_prefix}/bin/%{_host}-clang
ln -sf clang++ %{buildroot}%{_prefix}/bin/%{_host}-clang++
# Use host triple and resource dir by default via <lang>.cfg
cat >> %{buildroot}/%{_prefix}/bin/clang.cfg << EOF
-target %{_host}
-resource-dir %{_prefix}/%{_lib}/clang/%{llvm_version}
EOF
%if %{_tizen_clang_default_lld}
# Match the default linker selected for this project; preserve Base-Dev configuration.
# -z nostart-stop-gc: keep sections referenced only through __start_/__stop_ under --gc-sections, as GNU ld does.
cat >> %{buildroot}/%{_prefix}/bin/clang.cfg << EOF
-Wl,-z,nostart-stop-gc
EOF
%endif
ln -sf clang.cfg %{buildroot}/%{_prefix}/bin/clang++.cfg

# copy lldb for sdk
mkdir -p %{buildroot}%{sdk_bin_dir}
mkdir -p %{buildroot}%{sdk_lib_dir}

mv %{buildroot}%{_prefix}/bin/lldb %{buildroot}%{sdk_bin_dir}
mv %{buildroot}%{_prefix}/bin/lldb-argdumper %{buildroot}%{sdk_bin_dir}
mv %{buildroot}%{_prefix}/bin/lldb-server %{buildroot}%{sdk_bin_dir}

ln -sf %{sdk_bin_dir}/lldb %{buildroot}%{_prefix}/bin/

cp -P %{buildroot}%{_libdir}/liblldb.so* %{buildroot}%{sdk_lib_dir}/

# Install the clang python bits
mkdir -p %{buildroot}%{python3_sitelib}
cp -a ../clang/bindings/python/clang %{buildroot}%{python3_sitelib}/

rm -rf %{buildroot}%{_libdir}/debug/*

%ifarch x86_64
# Run after compilation has finished; these workers do not overlap build jobs.
# Preserve the standard RPM post-processing, including archive strip -g.
rm -rf "%{_builddir}/%{buildsubdir}/build/native-archive-conversion"
python3 %{SOURCE1005} --root "%{buildroot}" \
    --build "%{_builddir}/%{buildsubdir}/build" \
    --evidence "%{_builddir}/%{buildsubdir}/build/native-archive-conversion" \
    --arch x86_64 \
%if %{llvm_release_build}
    --debug-info no \
%else
    --debug-info yes \
%endif
    --compiler "%{_builddir}/%{buildsubdir}/build/bin/clang-22" \
    --disassembler "%{_builddir}/%{buildsubdir}/build/bin/llvm-dis" \
    --nm "%{_builddir}/%{buildsubdir}/build/bin/llvm-nm" \
%if %{llvm_bolt_enabled}
    --jobs 4 --address-space-bytes 4294967296 --retry-address-space-bytes 8589934592 || bolt_status_exit $?
%else
    --jobs 4 --address-space-bytes 4294967296 --retry-address-space-bytes 8589934592 || exit 1
%endif
%endif

%ifarch x86_64
%if %{llvm_bolt_enabled}
# Candidate is fully stripped before the one unchanged platform post-processing chain.
python3 -B %{SOURCE1201} install "%{buildroot}" "$BOLT_WORK/clang.candidate" \
  "$BOLT_WORK/install-state.json" "$BOLT_WORK/identity.json" || bolt_status_exit $?

%endif
%endif
sed -i '1s|^#!/usr/bin/env python$|#!/usr/bin/env python3|' "%{buildroot}/usr/bin/scan-view"
sed -i '1s|^#!/usr/bin/env python$|#!/usr/bin/env python3|' "%{buildroot}/usr/share/clang/run-find-all-symbols.py"
sed -i '1s|^#!/usr/bin/env python$|#!/usr/bin/env python3|' "%{buildroot}/usr/share/opt-viewer/opt-diff.py"
sed -i '1s|^#!/usr/bin/env python$|#!/usr/bin/env python3|' "%{buildroot}/usr/share/opt-viewer/opt-stats.py"
sed -i '1s|^#!/usr/bin/env python$|#!/usr/bin/env python3|' "%{buildroot}/usr/share/opt-viewer/opt-viewer.py"
sed -i '1s|^#!/usr/bin/env python$|#!/usr/bin/env python3|' "%{buildroot}/usr/share/opt-viewer/optrecord.py"
for f in usr/bin/scan-view usr/share/clang/run-find-all-symbols.py \
         usr/share/opt-viewer/opt-diff.py usr/share/opt-viewer/opt-stats.py \
         usr/share/opt-viewer/opt-viewer.py usr/share/opt-viewer/optrecord.py; do
    test "$(head -n 1 "%{buildroot}/$f")" = '#!/usr/bin/env python3' ||
        { echo "Unexpected interpreter in $f" >&2; exit 1; }
done

%post -n clang -p /sbin/ldconfig
%postun -n clang -p /sbin/ldconfig

%post -n lldb
echo "plugin load /usr/share/dotnet.tizen/netcoreapp/SOS/libsosplugin.so" > /root/.lldbinit

%files
%manifest %{name}.manifest
%defattr(-,root,root,-)
%{_prefix}/bin/bugpoint
%{_prefix}/bin/clang-linker-wrapper
%{_prefix}/bin/clang-offload-packager
%{_prefix}/bin/clang-repl
%{_prefix}/bin/llc
%{_prefix}/bin/lld
%{_prefix}/bin/ld.lld
%{_prefix}/bin/ld64.lld
%{_prefix}/bin/lld-link
%{_prefix}/bin/wasm-ld
%{_prefix}/bin/lli
%{_prefix}/bin/llvm-ar
%{_prefix}/bin/llvm-as
%{_prefix}/bin/llvm-bcanalyzer
%{_prefix}/bin/llvm-bitcode-strip
%{_prefix}/bin/llvm-c-test
%{_prefix}/bin/llvm-cat
%{_prefix}/bin/llvm-cgdata
%{_prefix}/bin/llvm-ctxprof-util
%{_prefix}/bin/llvm-config
%{_prefix}/bin/llvm-cov
%{_prefix}/bin/llvm-cvtres
%{_prefix}/bin/llvm-cxxdump
%{_prefix}/bin/llvm-cxxfilt
%{_prefix}/bin/llvm-debuginfo-analyzer
%{_prefix}/bin/llvm-debuginfod
%{_prefix}/bin/llvm-debuginfod-find
%{_prefix}/bin/llvm-diff
%{_prefix}/bin/llvm-dis
%{_prefix}/bin/llvm-dlltool
%{_prefix}/bin/llvm-dwarfdump
%{_prefix}/bin/llvm-dwarfutil
%{_prefix}/bin/llvm-dwp
%{_prefix}/bin/llvm-extract
%{_prefix}/bin/llvm-gsymutil
%{_prefix}/bin/llvm-lib
%{_prefix}/bin/llvm-libtool-darwin
%{_prefix}/bin/llvm-link
%{_prefix}/bin/llvm-lto
%{_prefix}/bin/llvm-lto2
%{_prefix}/bin/llvm-mc
%{_prefix}/bin/llvm-ml
%{_prefix}/bin/llvm-ml64
%{_prefix}/bin/llvm-modextract
%{_prefix}/bin/llvm-mt
%{_prefix}/bin/llvm-nm
%{_prefix}/bin/llvm-objdump
%{_prefix}/bin/llvm-opt-report
%{_prefix}/bin/llvm-otool
%{_prefix}/bin/llvm-remarkutil
%{_prefix}/bin/llvm-pdbutil
%{_prefix}/bin/llvm-profdata
%{_prefix}/bin/llvm-profgen
%{_prefix}/bin/llvm-ranlib
%{_prefix}/bin/llvm-readelf
%{_prefix}/bin/llvm-readobj
%{_prefix}/bin/llvm-readtapi
%{_prefix}/bin/llvm-rtdyld
%{_prefix}/bin/llvm-sim
%{_prefix}/bin/llvm-size
%{_prefix}/bin/llvm-split
%{_prefix}/bin/llvm-stress
%{_prefix}/bin/llvm-strings
%{_prefix}/bin/llvm-symbolizer
%{_prefix}/bin/llvm-tblgen
%{_prefix}/bin/llvm-tli-checker
%{_prefix}/bin/llvm-windres
%{_prefix}/bin/llvm-xray
%{_prefix}/bin/offload-arch
%{_prefix}/bin/opt
%{_prefix}/bin/run-clang-tidy
%{_prefix}/bin/sancov
%{_prefix}/bin/sanstats
%{_prefix}/bin/scan-view
%{_datadir}/scan-view
%{_prefix}/bin/verify-uselistorder
%{_prefix}/bin/diagtool
%{_prefix}/bin/dsymutil
%{_prefix}/bin/hmaptool
%{_prefix}/bin/lldb-dap
%{_prefix}/bin/lldb-instr
%{_prefix}/bin/llvm-addr2line
%{_prefix}/bin/llvm-cfi-verify
%{_prefix}/bin/llvm-cxxmap
%{_prefix}/bin/llvm-exegesis
%{_prefix}/bin/llvm-ifs
%{_prefix}/bin/llvm-install-name-tool
%{_prefix}/bin/llvm-jitlink
%{_prefix}/bin/llvm-lipo
%{_prefix}/bin/llvm-mca
%{_prefix}/bin/llvm-objcopy
%{_prefix}/bin/llvm-rc
%{_prefix}/bin/llvm-reduce
%{_prefix}/bin/llvm-strip
%{_prefix}/bin/llvm-undname
%{_prefix}/bin/pp-trace
%{_prefix}/bin/reduce-chunk-list
%{_prefix}/bin/llvm-cas
%{_prefix}/bin/llvm-ir2vec
%{_prefix}/bin/llvm-offload-binary
%{_prefix}/bin/llvm-offload-wrapper
%{_prefix}/bin/yaml2macho-core

%files devel
%manifest %{name}.manifest
%defattr(-,root,root,-)
%{_prefix}/include/lld/*
%{_prefix}/include/llvm/*
%{_prefix}/include/llvm-c/*
%{_prefix}/share/*
%exclude %{_datadir}/scan-build
%exclude %{_datadir}/scan-view
%exclude %{_mandir}/man1/scan-build.1*
%{_libdir}/cmake/lld/*
%{_libdir}/cmake/llvm/*
%{_libdir}/libLTO*.so*
%{_libdir}/LLVMgold.so
%{_libdir}/libRemarks.so*
%{_prefix}/bin/amdgpu-arch
%{_prefix}/bin/nvptx-arch

%files static-devel
%manifest %{name}.manifest
%defattr(-,root,root,-)
%{_libdir}/lib*.a

%files -n libllvm
%manifest %{name}.manifest
%defattr(-,root,root,-)
%{_libdir}/libLLVM*.so*

%files -n clang
%manifest %{name}.manifest
%defattr(-,root,root,-)
%{_prefix}/bin/analyze-build
%{_prefix}/bin/intercept-build
%{_prefix}/bin/scan-build
%{_prefix}/bin/scan-build-py
%{_datadir}/scan-build
%{_mandir}/man1/scan-build.1*
%{_prefix}/bin/clang
%{_prefix}/bin/clang++
%{_prefix}/bin/%{_host}-clang
%{_prefix}/bin/%{_host}-clang++
%{_prefix}/bin/clang-%{llvm_version}
%{_prefix}/bin/clang++-%{llvm_version}
%{_prefix}/bin/clang-apply-replacements
%{_prefix}/bin/clang-change-namespace
%{_prefix}/bin/clang-check
%{_prefix}/bin/clang-cl
%{_prefix}/bin/clang-cpp
%{_prefix}/bin/clang-doc
%{_prefix}/bin/clang-extdef-mapping
%{_prefix}/bin/clang-move
%{_prefix}/bin/clang-refactor
%{_prefix}/bin/clang-scan-deps
%{_prefix}/bin/clang-format
%{_prefix}/libexec/analyze-c++
%{_prefix}/libexec/analyze-cc
%{_prefix}/libexec/c++-analyzer
%{_prefix}/libexec/ccc-analyzer
%{_prefix}/libexec/intercept-c++
%{_prefix}/libexec/intercept-cc
%{_prefix}/lib/libscanbuild
%{_prefix}/lib/libear
%{_prefix}/bin/clang-include-cleaner
%{_prefix}/bin/clang-include-fixer
%{_prefix}/bin/clang-offload-bundler
%{_prefix}/bin/clang-query
%{_prefix}/bin/clang-sycl-linker
%{_prefix}/bin/clang-reorder-fields
%{_prefix}/bin/clang-tidy
%{_prefix}/bin/clang-installapi
%{_prefix}/bin/clang-nvlink-wrapper
%{_prefix}/bin/clangd
%{_prefix}/bin/git-clang-format
%{_prefix}/bin/find-all-symbols
%{_prefix}/bin/modularize
%{_libdir}/clang/%{llvm_version}/include/*
%{_libdir}/libclang*.so*
%{_libdir}/cmake/clang/*
%{_prefix}/bin/clang.cfg
%{_prefix}/bin/clang++.cfg

%files -n clang-devel
%manifest %{name}.manifest
%defattr(-,root,root,-)
%{_prefix}/bin/clang-tblgen
%{_prefix}/include/clang/*
%{_prefix}/include/clang-c/*
%{_prefix}/include/clang-tidy/*

%files -n lldb
%manifest %{name}.manifest
%defattr(-,root,root,-)
%{sdk_bin_dir}/lldb
%{_prefix}/bin/lldb
%{sdk_bin_dir}/lldb-argdumper
%{sdk_bin_dir}/lldb-server
%{sdk_lib_dir}/liblldb*.so*
%{_prefix}/bin/lldb-mcp

%files -n lldb-devel
%manifest %{name}.manifest
%defattr(-,root,root,-)
%{_prefix}/include/lldb/*
%{_libdir}/liblldb*.so*
%{_prefix}/bin/lldb-tblgen

%files -n compiler-rt
%manifest %{name}.manifest
%defattr(-,root,root,-)
%{_libdir}/clang/%{llvm_version}/include/sanitizer/*
%{_libdir}/clang/%{llvm_version}/*

%files -n libomp
%{_libdir}/libomp.so
%ifnarch %arm
%{_libdir}/libompd.so
%{_libdir}/libarcher.so
%endif

%files -n libomp-devel
%ifnarch %arm
%{_libdir}/libarcher_static.a
%endif
%{_libdir}/cmake/openmp/FindOpenMPTarget.cmake

%files -n python-clang
%{python3_sitelib}/clang
%ifarch x86_64
%if %{llvm_bolt_enabled}

%global __bolt_original_spec_install_post %{__spec_install_post}
%define __spec_install_post \
    %{__bolt_original_spec_install_post} \
    python3 -B %{SOURCE1201} post "%{buildroot}" "%{_builddir}/%{buildsubdir}/build/clang-bolt/install-state.json" "%{_builddir}/%{buildsubdir}/build/clang-bolt/ordinary-clang-22" "%{_builddir}/%{buildsubdir}/build/clang-bolt/post-gate" --resource-dir "%{buildroot}%{_libdir}/clang/%{llvm_version}" --debugfiles-list "%{_builddir}/%{buildsubdir}/debugfiles.list" || bolt_status_exit $? \
    echo BOLT_POST_GATE_PASS \
    bolt_optional python3 -B %{SOURCE1201} disk-report post
%else
%global __pgo_original_spec_install_post %{__spec_install_post}
%define __spec_install_post \
    %{__pgo_original_spec_install_post} \
    python3 -B %{SOURCE1201} pgo-post "%{buildroot}" "%{_builddir}/%{buildsubdir}/build" %{?llvm_pgo_post_enabled} || exit 1
%endif
%endif
