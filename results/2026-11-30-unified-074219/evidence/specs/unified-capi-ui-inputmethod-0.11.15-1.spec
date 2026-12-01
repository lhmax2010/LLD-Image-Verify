Name:       capi-ui-inputmethod
VCS:        platform/core/api/inputmethod#1bdcdd6084111845b2b7ef29b5a3c00560730815
Summary:    Input Method Library
Version:    0.11.15
Release:    1
Group:      Graphics & UI Framework/Input
License:    Apache-2.0
Source0:    %{name}-%{version}.tar.gz

# BUILD_EFL_DISABLE: 0 (default) = build with EFL,
#                    1 = do not build capi-ui-inputmethod, which needs EFL
#                        (evas, eina, ecore-imf, ecore-wl2). Only
#                        capi-ui-inputmethod-core and capi-ui-remote-input
#                        (no EFL dependency) are built.
# Example: gbs build ... --define "BUILD_EFL_DISABLE 1"
%{!?BUILD_EFL_DISABLE:%global BUILD_EFL_DISABLE 0}
%if "%{BUILD_EFL_DISABLE}" != "0" && "%{BUILD_EFL_DISABLE}" != "1"
%{error:BUILD_EFL_DISABLE must be 0 or 1}
%endif

BuildRequires:  cmake
BuildRequires:  pkgconfig(capi-base-common)
BuildRequires:  pkgconfig(dlog)
%if "%{BUILD_EFL_DISABLE}" == "0"
BuildRequires:  pkgconfig(evas)
BuildRequires:  pkgconfig(eina)
BuildRequires:  pkgconfig(ecore-imf)
BuildRequires:  pkgconfig(ecore-wl2)
%endif
BuildRequires:  pkgconfig(libscl-core)
BuildRequires:  pkgconfig(isf)
BuildRequires:  pkgconfig(tizen-core-imf)
BuildRequires:  pkgconfig(cynara-client)
BuildRequires:  pkgconfig(cynara-session)
BuildRequires:  pkgconfig(cynara-creds-self)
BuildRequires:  pkgconfig(gmock)
BuildRequires:  pkgconfig(glib-2.0)
Requires(post): /sbin/ldconfig
Requires(postun): /sbin/ldconfig

%if 0%{?gcov:1}
BuildRequires:  lcov
BuildRequires:  zip
%endif

%description
Input Method Library

%if "%{BUILD_EFL_DISABLE}" == "0"
%package devel
Summary:  Input Method Library (Development)
Group:    Development/Libraries
Requires: %{name} = %{version}-%{release}

%description devel
Input Method Library (Development)
%endif

%package core
Summary:  Input Method Core Library
Group:    Graphics & UI Framework/Input
Requires(post): /sbin/ldconfig
Requires(postun): /sbin/ldconfig

%description core
Input Method Core Library

%package core-devel
Summary:  Input Method Core Library (Development)
Group:    Development/Libraries
Requires: %{name}-core = %{version}-%{release}

%description core-devel
Input Method Core Library (Development)

%package -n capi-ui-remote-input
Summary:    Remote Input Library
Group:      Graphics & UI Framework/Input
Requires(post): /sbin/ldconfig
Requires(postun): /sbin/ldconfig

%description -n capi-ui-remote-input
Remote Input Library

%package -n capi-ui-remote-input-devel
Summary:    Remote Input Library (Development)
Group:      Development/Libraries
Requires: capi-ui-remote-input = %{version}-%{release}

%description -n capi-ui-remote-input-devel
Remote Input Library (Development)

%if 0%{?gcov:1}
%package gcov
Summary:  Input Method (gcov)
Group:    Graphics & UI Framework/Input
%description gcov
Input Method gcov objects
%endif

%package unittests
Summary:    inputmethod tests
Group:      Development/Libraries
Requires:   %{name} = %{version}-%{release}
Requires:   %{name}-core = %{version}-%{release}
Requires:   capi-ui-remote-input = %{version}-%{release}

%description unittests
GTest for inputmethod manager

%prep
%setup -q


%build

export CFLAGS="$CFLAGS -DTIZEN_DEBUG_ENABLE -fPIC -fvisibility=hidden -Werror"
export CXXFLAGS="$CXXFLAGS -DTIZEN_DEBUG_ENABLE -fPIC -fvisibility=hidden -Werror"
export FFLAGS="$FFLAGS -DTIZEN_DEBUG_ENABLE -fPIC -fvisibility=hidden"

%if 0%{?gcov:1}
export CFLAGS="$CFLAGS -fprofile-arcs -ftest-coverage"
export CXXFLAGS="$CXXFLAGS -fprofile-arcs -ftest-coverage"
export FFLAGS="$FFLAGS -fprofile-arcs -ftest-coverage"
export LDFLAGS="$LDFLAGS -lgcov"
%endif

rm -rf CMakeFiles
rm -rf CMakeCache.txt
MAJORVER=`echo %{version} | awk 'BEGIN {FS="."}{print $1}'`
EFL_DISABLE_FLAG=""
%if "%{BUILD_EFL_DISABLE}" == "1"
EFL_DISABLE_FLAG="-DBUILD_EFL_DISABLE=ON"
%endif
%cmake . -DCMAKE_INSTALL_PREFIX=/usr -DFULLVER=%{version} -DMAJORVER=${MAJORVER} -DLIB_INSTALL_DIR:PATH=%{_libdir} ${EFL_DISABLE_FLAG} \
%if %{defined _test_type}
    -DTEST_TYPE="%{_test_type}" \
%else
    -DTEST_TYPE="none" \
%endif

make %{?jobs:-j%jobs}

%install
rm -rf %{buildroot}
%make_install

%if 0%{?gcov:1}
builddir=$(basename $PWD)
gcno_obj_dir=%{buildroot}%{_datadir}/gcov/obj/%{name}/"$builddir"
mkdir -p "$gcno_obj_dir"
find . -name '*.gcno' -exec cp --parents '{}' "$gcno_obj_dir" ';'
%endif

cat << EOF > run-unittest.sh
#!/bin/sh
setup() {
	echo "setup start"
}

test_main() {
	echo "test_main start"
	rc=0
	# capi-ui-inputmethod-core_unittest has no EFL dependency: always built and run.
	/usr/bin/capi-ui-inputmethod-core_unittest || rc=\$?
%if "%{BUILD_EFL_DISABLE}" != "1"
	# capi-ui-inputmethod_unittest uses Evas/Ecore_IMF directly: only built with EFL.
	/usr/bin/capi-ui-inputmethod_unittest || rc=\$?
%endif
	/usr/bin/capi-ui-remote-input_unittest || rc=\$?
	return \$rc
}

teardown() {
	echo "teardown start"
}

main() {
	setup
	test_main
	teardown
}

main "\$*"
EOF

mkdir -p %{buildroot}%{_bindir}/tizen-unittests/%{name}
install -m 0755 run-unittest.sh %{buildroot}%{_bindir}/tizen-unittests/%{name}

%check
%if 0%{?gcov:1}
ctest --output-on-failure %{?_smp_mflags}
lcov -c --ignore-errors mismatch,graph,unused --no-external -q -d . -o %{name}.info
genhtml %{name}.info -o %{name}.out
zip -r %{name}.zip %{name}.out %{name}.info
install -m 0644 %{name}.zip %{buildroot}%{_datadir}/gcov/
%endif

%post -p /sbin/ldconfig

%postun -p /sbin/ldconfig

%post core -p /sbin/ldconfig

%postun core -p /sbin/ldconfig

%post -n capi-ui-remote-input -p /sbin/ldconfig

%postun -n capi-ui-remote-input -p /sbin/ldconfig


%files
%manifest capi-ui-inputmethod.manifest
%if "%{BUILD_EFL_DISABLE}" == "0"
%{_libdir}/libcapi-ui-inputmethod.so.*
%endif
%license LICENSE

%files core
%manifest capi-ui-inputmethod.manifest
%{_libdir}/libcapi-ui-inputmethod-core.so.*
%license LICENSE

%if "%{BUILD_EFL_DISABLE}" == "0"
%files devel
%{_includedir}/inputmethod.h
%{_includedir}/inputmethod_device_event.h
%{_includedir}/inputmethod_internal.h
%{_includedir}/inputmethod_keydef.h
%{_libdir}/pkgconfig/capi-ui-inputmethod.pc
%{_libdir}/libcapi-ui-inputmethod.so
%endif

%files core-devel
%{_includedir}/inputmethod_core*.h
%{_libdir}/pkgconfig/capi-ui-inputmethod-core.pc
%{_libdir}/libcapi-ui-inputmethod-core.so

%files -n capi-ui-remote-input
%manifest capi-ui-inputmethod.manifest
%{_libdir}/libcapi-ui-remote-input.so.*
%license LICENSE

%files -n capi-ui-remote-input-devel
%{_includedir}/remote_input*.h
%{_libdir}/pkgconfig/capi-ui-remote-input.pc
%{_libdir}/libcapi-ui-remote-input.so

%if 0%{?gcov:1}
%files gcov
%{_datadir}/gcov/*
%endif

%files unittests
%{_bindir}/*
%{_bindir}/tizen-unittests/%{name}/run-unittest.sh
