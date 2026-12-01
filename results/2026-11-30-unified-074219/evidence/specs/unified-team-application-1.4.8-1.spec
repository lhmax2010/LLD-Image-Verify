Name:       team-application
VCS:        platform/core/appfw/team-application#2c866469f17edd1e3419e77963d70e49afce7792
Summary:    Tizen team application
Version:    1.4.8
Release:    1
Group:      Application Framework/Core
License:    Apache-2.0
Source0:    %{name}-%{version}.tar.gz

# The headless runtime deliberately carries the SONAME of libteam-application
# so member .so files load into it unchanged; keep rpm from advertising it as a
# second provider of libteam-application.so.1.
%global __provides_exclude_from ^%{_libdir}/team-application/headless/.*$

Requires(post):   /sbin/ldconfig
Requires(postun): /sbin/ldconfig

BuildRequires: cmake
BuildRequires: hash-signer
BuildRequires: zip
BuildRequires: pkgconfig(glib-2.0)
BuildRequires: pkgconfig(bundle)
BuildRequires: pkgconfig(dlog)
BuildRequires: pkgconfig(vconf)
BuildRequires: pkgconfig(gmock)
BuildRequires: pkgconfig(app-core-multi-context-cpp)
BuildRequires: pkgconfig(app-core-multi-window-tcore-cpp)
BuildRequires: pkgconfig(tizen-core)
BuildRequires: pkgconfig(tizen-core-wl)
BuildRequires: pkgconfig(capi-appfw-app-control)
BuildRequires: pkgconfig(aul)
BuildRequires: pkgconfig(capi-appfw-app-common)
BuildRequires: pkgconfig(widget_service)
BuildRequires: pkgconfig(screen_connector_provider)
BuildRequires: pkgconfig(parcel)
BuildRequires: pkgconfig(cynara-client)
BuildRequires: pkgconfig(cynara-creds-socket)
BuildRequires: pkgconfig(pkgmgr-info)
BuildRequires: pkgconfig(libtzplatform-config)
BuildRequires: pkgconfig(dali2-core)
BuildRequires: pkgconfig(dali2-adaptor)
BuildRequires: pkgconfig(dali2-ui-foundation)
BuildRequires: pkgconfig(dali2-adaptor-integration)

%if 0%{?asan} == 1
BuildRequires: asan-force-options
BuildRequires: asan-build-env
BuildRequires: libasan
%endif

%if 0%{?gcov:1}
BuildRequires:  lcov
BuildRequires:  zip
%endif

%description
Tizen Team Application Core

%package tests
Summary:    Unit tests for team application core base
Requires:   %{name} = %{version}

%description tests
Unit tests for team application core base

%package devel
Summary:  Team Application library (Development, meta package)
Group:    Application Framework/Core
Requires: %{name}-core-devel = %{version}-%{release}
Requires: team-engine-dali-devel = %{version}-%{release}

%description devel
Meta package for the Team Application development. It pulls in the core and
the DALi engine devel packages and keeps the old package name for existing
consumers; it ships the compat pkg-config file team-application.pc.

%package core-devel
Summary:  Team Application core headers (UI engine independent)
Group:    Application Framework/Core
Requires: %{name}
Requires: pkgconfig(bundle)
Requires: pkgconfig(tizen-core-wl)
Requires: pkgconfig(app-core-multi-window-tcore-cpp)
Requires: pkgconfig(capi-appfw-app-control)

%description core-devel
Headers and development links of the UI engine independent part of the team
application runtime, including the engine implementer headers installed under
team_app/engine/.

#################################################
# DALi UI engine
#################################################
%package -n team-engine-dali
Summary:  DALi UI engine for the Tizen team application
Group:    Application Framework/Core
Supplements: %{name} = %{version}-%{release}

%description -n team-engine-dali
The DALi UI engine shared object of the team application runtime. The runtime
loads an engine with dlopen() and has no hard dependency on any engine, so no
runtime package Requires this package. The packages of the DALi engine development
and scenario tests Require it.

%package -n team-engine-dali-devel
Summary:  Team Application DALi engine headers (Development)
Group:    Application Framework/Core
Requires: %{name}-core-devel
Requires: team-engine-dali
Requires: pkgconfig(dali2-core)
Requires: pkgconfig(dali2-adaptor)
Requires: pkgconfig(dali2-ui-foundation)

%description -n team-engine-dali-devel
The DALi member class headers, the engine development link and the
pkg-config metadata of the DALi UI engine.

#################################################
# unittests
#################################################
%package unittests
Summary:    GTest for Team-Application library
Group:      Development/Libraries
Requires:   %{name}

%description unittests
GTest for Team-Application library

%package -n team-engine-dali-unittests
Summary:    GTest for the DALi UI engine of Team-Application
Group:      Development/Libraries
Requires:   team-engine-dali = %{version}-%{release}

%description -n team-engine-dali-unittests
GTest for the DALi UI engine of Team-Application. The tests that need the DALi
engine; the engine independent runtime is tested by %{name}-unittests.

%if 0%{?scenariotests:1}
%package scenariotests
Summary:    On-device scenario test harness for Team-Application
Group:      Development/Libraries
Requires:   %{name} = %{version}-%{release}

%description scenariotests
Shell-based on-device scenario tests (install/launch/lifecycle) for
team-application. Run with: sdb shell /root/team-application-test/test.sh
This package is the harness and the scenes of the team application (0000-0999);
the UI engines add their scenes (1000-1999 for DALi, ...) with their own
scenariotests packages, which test.sh runs in ascending scene number order.

%package -n team-engine-dali-scenariotests
Summary:    On-device scenario tests of the DALi engine for Team-Application
Group:      Development/Libraries
Requires:   %{name}-scenariotests = %{version}-%{release}
Requires:   team-engine-dali = %{version}-%{release}

%description -n team-engine-dali-scenariotests
The DALi engine scenes (1000-1999) and fixtures of the on-device scenario tests
of team-application. Installed next to the harness of %{name}-scenariotests.
%endif


#################################################
# gcov
#################################################
%if 0%{?gcov:1}
%package gcov
Summary:    Team-Application library (gcov)
Group:      Application Framework/Testing

%description gcov
Team-Application library gcov objects
%endif

%prep
%setup -q
cp packaging/*.manifest .

%build
%if 0%{?gcov:1}
export CFLAGS="$CFLAGS -fprofile-arcs -ftest-coverage"
export CXXFLAGS="$CXXFLAGS -fprofile-arcs -ftest-coverage"
export FFLAGS="$FFLAGS -fprofile-arcs -ftest-coverage"
export LDFLAGS="$LDFLAGS -lgcov"
%endif

export CFLAGS="$CFLAGS -DEFL_BETA_API_SUPPORT "
export CXXFLAGS="$CXXFLAGS -DEFL_BETA_API_SUPPORT "

MAJORVER=`echo %{version} | awk 'BEGIN {FS="."}{print $1}'`
%cmake . -DFULLVER=%{version} -DMAJORVER=${MAJORVER} -DCMAKE_EXPORT_COMPILE_COMMANDS=ON \
%if 0%{?asan} != 1
    -DASAN_ENABLED=FALSE \
%else
    -DASAN_ENABLED=TRUE \
%endif
%if 0%{?scenariotests:1}
    -DBUILD_SCENARIO_TESTS=TRUE
%else
    -DBUILD_SCENARIO_TESTS=FALSE
%endif
%__make %{?_smp_mflags}

%check
ctest -V
%if 0%{?gcov:1}
lcov -c --ignore-errors mismatch,graph,unused --no-external -b . -d . -o %{name}.info
genhtml %{name}.info -o %{name}.out --legend --show-details
zip -r %{name}.zip %{name}.out
install -m 0644 %{name}.zip %{buildroot}%{_datadir}/gcov/
%endif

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
    /usr/bin/team-application-headed-unittest || rc=1
    /usr/bin/team-application-headless-unittest || rc=1
    /usr/bin/team-application-engine-unittest || rc=1
    return \$rc
}

teardown() {
    echo "teardown start"
}

main() {
    setup
    if ! test_main; then
        teardown
        return 1
    fi
    teardown
}

main "\$*"
EOF

mkdir -p %{buildroot}%{_bindir}/tizen-unittests/%{name}
install -m 0755 run-unittest.sh %{buildroot}%{_bindir}/tizen-unittests/%{name}/

cat << EOF > run-unittest-dali-engine.sh
#!/bin/sh
setup() {
    echo "setup start"
}

test_main() {
    echo "test_main start"
    /usr/bin/team-engine-dali-unittest
}

teardown() {
    echo "teardown start"
}

main() {
    setup
    if ! test_main; then
        teardown
        return 1
    fi
    teardown
}

main "\$*"
EOF

mkdir -p %{buildroot}%{_bindir}/tizen-unittests/team-engine-dali
install -m 0755 run-unittest-dali-engine.sh \
  %{buildroot}%{_bindir}/tizen-unittests/team-engine-dali/run-unittest.sh

%preun

%post -p /sbin/ldconfig
%postun -p /sbin/ldconfig

%post unittests
%if 0%{?gcov:1}
%{_bindir}/team-application-headed-unittest
%endif

#################################################
# team-application
#################################################
%files -n %{name}
%manifest %{name}.manifest
%license LICENSE
%defattr(-,root,root,-)
%dir %{_libdir}/team-application
%dir %{_libdir}/team-application/headed
%{_libdir}/team-application/headed/libteam-application-headed.so.*
%{_libdir}/team-application/headed/libteam-application.so.1
%dir %{_libdir}/team-application/headless
%{_libdir}/team-application/headless/libteam-application-headless.so.*
%{_libdir}/team-application/headless/libteam-application.so.1
%{_bindir}/team-launcher

#################################################
# team-application-devel (meta devel)
# Deps 1: team-application-core-devel
# Deps 2: team-engine-dali-devel
# The compat pc (old name of this package) lives here.
#################################################
%files devel
%license LICENSE
%defattr(-,root,root,-)
%{_libdir}/pkgconfig/%{name}.pc

#################################################
# DALi UI engine
#################################################
%files -n team-engine-dali
%manifest team-engine-dali.manifest
%license LICENSE
%defattr(-,root,root,-)
%dir %{_libdir}/team-application/headed
%{_libdir}/team-application/headed/libteam-engine-dali.so.*

#################################################
# core devel (UI engine independent)
#################################################
%files -n %{name}-core-devel
%license LICENSE
%defattr(-,root,root,-)
# DO NOT GLOB headers: other packages (engine) will use the directory, also.
%{_includedir}/team_app/team_app.h
%{_includedir}/team_app/team_common.h
%{_includedir}/team_app/team_service_app.h
%{_includedir}/team_app/team_ui_app.h
%{_includedir}/team_app/team_view_app.h
%{_includedir}/team_app/caller_identity.hpp
%{_includedir}/team_app/team_app_control.hpp
%{_includedir}/team_app/team_application.hpp
%{_includedir}/team_app/team_application_info.hpp
%{_includedir}/team_app/team_application_types.hpp
%{_includedir}/team_app/team_core_application.hpp
%{_includedir}/team_app/team_directory_info.hpp
%{_includedir}/team_app/team_exception.hpp
%{_includedir}/team_app/team_manager.hpp
%{_includedir}/team_app/team_received_app_control.hpp
%{_includedir}/team_app/team_service_application.hpp
%{_includedir}/team_app/team_synchronization_context.hpp
%{_includedir}/team_app/engine/
%{_libdir}/team-application/headed/libteam-application-headed.so
%{_libdir}/team-application/headless/libteam-application-headless.so
%{_libdir}/libteam-application.so
%{_libdir}/pkgconfig/%{name}-core.pc

#################################################
# DALi engine devel
#################################################
%files -n team-engine-dali-devel
%license LICENSE
%defattr(-,root,root,-)
# DO NOT GLOB headers: other packages (engine) will use the directory, also.
%{_includedir}/team_app/team_ui_application.hpp
%{_includedir}/team_app/team_view_application.hpp
%{_includedir}/team_app/team_view_manager.hpp
%{_libdir}/team-application/headed/libteam-engine-dali.so
%{_libdir}/libteam-engine-dali.so
%{_libdir}/pkgconfig/team-engine-dali.pc

#################################################
# unittests
#################################################
%files unittests
%{_libdir}/team-application/tests/
%attr(0755,root,root) %{_bindir}/team-application-headed-unittest
%attr(0755,root,root) %{_bindir}/team-application-headless-unittest
%attr(0755,root,root) %{_bindir}/team-application-engine-unittest
# unittest should run without dependency on team-engine-dali or others.
# unittest-engine is only for testing engine
%dir %{_libdir}/team-application/unittest
%{_libdir}/team-application/unittest/libteam-engine-unittest*.so
%attr(0755,root,root) %{_bindir}/tizen-unittests/%{name}/run-unittest.sh

%files -n team-engine-dali-unittests
%attr(0755,root,root) %{_bindir}/team-engine-dali-unittest
%attr(0755,root,root) %{_bindir}/tizen-unittests/team-engine-dali/run-unittest.sh

#################################################
# scenariotests
#################################################
%if 0%{?scenariotests:1}
%files scenariotests
%defattr(-,root,root,-)
%dir /root/team-application-test
%attr(0755,root,root) /root/team-application-test/test.sh
/root/team-application-test/common/
%dir /root/team-application-test/suite.d
/root/team-application-test/suite.d/0000-core
%dir /root/team-application-test/list
/root/team-application-test/list/0*.sh
%dir /root/team-application-test/artifact
%dir /root/team-application-test/artifact/readonly
/root/team-application-test/artifact/readonly/bin/
/root/team-application-test/artifact/readonly/core/

%files -n team-engine-dali-scenariotests
%defattr(-,root,root,-)
%dir /root/team-application-test
%dir /root/team-application-test/suite.d
/root/team-application-test/suite.d/1000-dali
%dir /root/team-application-test/list
/root/team-application-test/list/1*.sh
%dir /root/team-application-test/artifact
%dir /root/team-application-test/artifact/readonly
/root/team-application-test/artifact/readonly/dali/
%endif

#################################################
# gcov
#################################################
%if 0%{?gcov:1}
%files gcov
%{_datadir}/gcov/*
%endif
