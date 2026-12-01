%bcond_with wayland
%bcond_with x

# BUILD_TCORE_ENABLE: 1 = build the TCORE backend (tizen-core), 0 (default) = do not.
# BUILD_EFL_DISABLE:  1 = do not build the EFL backend (ecore/ecore-wl2), 0 (default) = build it.
# Building neither backend (BUILD_TCORE_ENABLE=0 and BUILD_EFL_DISABLE=1) is an error.
# Examples:
#   gbs build ... --define "BUILD_TCORE_ENABLE 1"                      # EFL + TCORE
#   gbs build ... --define "BUILD_TCORE_ENABLE 1" --define "BUILD_EFL_DISABLE 1"   # TCORE only
%{!?BUILD_TCORE_ENABLE:%global BUILD_TCORE_ENABLE 0}
%{!?BUILD_EFL_DISABLE:%global BUILD_EFL_DISABLE 0}
%if "%{BUILD_TCORE_ENABLE}" != "0" && "%{BUILD_TCORE_ENABLE}" != "1"
%{error:BUILD_TCORE_ENABLE must be 0 or 1}
%endif
%if "%{BUILD_EFL_DISABLE}" != "0" && "%{BUILD_EFL_DISABLE}" != "1"
%{error:BUILD_EFL_DISABLE must be 0 or 1}
%endif
%if "%{BUILD_TCORE_ENABLE}" != "1" && "%{BUILD_EFL_DISABLE}" == "1"
%{error:no toolkit backend selected: set BUILD_TCORE_ENABLE=1 or remove BUILD_EFL_DISABLE}
%endif

# toolkit backends (built as plugins, dlopen()ed by tzsh_create() according to toolkit type)
#   efl   : libtzsh_backend_efl.so   (ecore, ecore-wl2)   -- unless BUILD_EFL_DISABLE=1
#   tcore : libtzsh_backend_tcore.so (tizen-core, tizen-core-wl) -- unless BUILD_TCORE_ENABLE=0

# to build examples
%define with_tests 0

Name:           tzsh
VCS:            platform/core/uifw/tizen-ws-shell#dc1518a123151b1b1fde806cebeff34258418637
Version:        1.6.5
Release:        0
Summary:        Tizen Window System Shell
License:        MIT
Group:          Graphics & UI Framework/Wayland Window System
Url:            http://www.samsung.com
Source0:        %name-%version.tar.gz
Source1001:     %name.manifest
BuildRequires:  pkgconfig(wayland-client)
BuildRequires:  pkgconfig(capi-base-common)
BuildRequires:  pkgconfig(dlog)
BuildRequires:  pkgconfig(capi-system-info)
BuildRequires:  pkgconfig(tizen-extension-client)
%if "%{BUILD_EFL_DISABLE}" != "1"
BuildRequires:  pkgconfig(ecore)
BuildRequires:  pkgconfig(ecore-wl2)
# to include backend packages
Requires:       tzsh-backend-efl
%endif
%if "%{BUILD_TCORE_ENABLE}" == "1"
BuildRequires:  pkgconfig(tizen-core)
BuildRequires:  pkgconfig(tizen-core-wl)
# to include backend packages
Requires:       tzsh-backend-tcore
%endif

%description
Description: %{summary}

%package devel
Summary: Development files for package %{name}
Group:   Graphics & UI Framework/Development
Requires: %{name} = %{version}-%{release}
Requires: pkgconfig(capi-base-common)

%description devel
This package provides header files and other developer releated files
for package %{name}.

%if "%{BUILD_EFL_DISABLE}" != "1"
%package backend-efl
Summary:  EFL backend for tzsh package
Group:    Graphics & UI Framework/Wayland Window System
Requires: %{name} = %{version}-%{release}

%description backend-efl
EFL backend plugin for tzsh
%endif

%if "%{BUILD_TCORE_ENABLE}" == "1"
%package backend-tcore
Summary:  TCore backend for tzsh package
Group:    Graphics & UI Framework/Wayland Window System
Requires: %{name} = %{version}-%{release}

%description backend-tcore
TCore backend plugin for tzsh
%endif

%if "%{BUILD_EFL_DISABLE}" != "1"
%package examples-efl
Summary:  EFL examples for the tzsh package
Group:    Graphics & UI Framework/Testing
Requires: %{name} = %{version}-%{release}
Requires: %{name}-backend-efl = %{version}-%{release}
BuildRequires: pkgconfig(evas)
BuildRequires: pkgconfig(elementary)
BuildRequires: pkgconfig(tizen-remote-surface-client)

%description examples-efl
EFL Example files for the tzsh
%endif

%if "%{BUILD_TCORE_ENABLE}" == "1"
%package examples-tcore
Summary:  TCore examples for the tzsh package
Group:    Graphics & UI Framework/Testing
Requires: %{name} = %{version}-%{release}
Requires: %{name}-backend-tcore = %{version}-%{release}
BuildRequires:  pkgconfig(tizen-core)
BuildRequires:  pkgconfig(tizen-core-wl)

%description examples-tcore
TCore Example files for the tzsh
%endif

%package -n tzsh-extension-devel
Group:		Graphics & UI Framework/Wayland Window System
Summary:	Development files for package tzsh-extension
Requires:		%{name}-devel

%description -n tzsh-extension-devel
Tizen-Shell extesion support more APIs for extend specific modules.

%if 0%{?gcov:1}
%package gcov
Summary: tzsh-quickpanel gcov data package
Group: Graphics & UI Framework/Testing

%description gcov
tzsh-quickpanel gcno data for gcov
%endif

%prep
%setup -q
cp %{SOURCE1001} .

%build
export CFLAGS="$CFLAGS -DEFL_BETA_API_SUPPORT "
export CFLAGS="$CFLAGS -fvisibility=hidden -fPIC -Werror-implicit-function-declaration "
export LDFLAGS="$LDFLAGS -fvisibility=hidden -Wl,--hash-style=both -Wl,--as-needed"
%if 0%{?gcov:1}
CFLAGS="$CFLAGS -fprofile-arcs -ftest-coverage"
LDFLAGS="$LDFLAGS -lgcov"
%endif

# backend build switches for configure
%if "%{BUILD_TCORE_ENABLE}" == "1"
%define _tcore_flag --enable-tcore
%else
%define _tcore_flag --disable-tcore
%endif
%if "%{BUILD_EFL_DISABLE}" == "1"
%define _efl_flag --disable-efl
%else
%define _efl_flag %{nil}
%endif

%if "%{with_tests}" == "1" && "%{BUILD_EFL_DISABLE}" != "1"
   %autogen %{_tcore_flag} %{_efl_flag} --enable-build-examples --with-tests=regular
%else
   %autogen %{_tcore_flag} %{_efl_flag} --enable-build-examples
%endif
make %{?jobs:-j%jobs}

%install
%if "%{with_tests}" == "1"
make check
%make_install
%else
%make_install
%endif

%if 0%{?gcov:1}
#builddir=$(basename $PWD)
#gcno_obj_dir=%{buildroot}%{_datadir}/gcov/obj/%{name}/"$builddir"
gcno_obj_dir=%{buildroot}%{_datadir}/gcov/obj/%{name}/src/lib/quickpanel/.libs/
mkdir -p "$gcno_obj_dir"
#find src/lib/quickpanel/.libs/ -name '*.gcno' -exec cp --parents '{}' "$gcno_obj_dir" ';'
cp src/lib/quickpanel/.libs/libtzsh_quickpanel_la-tzsh_quickpanel.gcno "$gcno_obj_dir"
cp src/lib/quickpanel/.libs/libtzsh_quickpanel_service_la-tzsh_quickpanel_service.gcno "$gcno_obj_dir"
%endif

%clean
rm -rf %{buildroot}

%post -p /sbin/ldconfig
%postun -p /sbin/ldconfig

%files
%manifest %{name}.manifest
%defattr(-,root,root)
%license COPYING
%{_libdir}/*.so.*

%files devel
%manifest %{name}.manifest
%{_libdir}/*.so
%if "%{BUILD_TCORE_ENABLE}" == "1"
%exclude %{_libdir}/libtzsh_backend_tcore.so
%endif
%if "%{BUILD_EFL_DISABLE}" != "1"
%exclude %{_libdir}/libtzsh_backend_efl.so
%endif
%{_libdir}/pkgconfig/*.pc
%{_includedir}/%{name}/*
%exclude %{_includedir}/%{name}/tzsh_protocol.h
%exclude %{_includedir}/%{name}/tzsh_extension.h

%if "%{BUILD_EFL_DISABLE}" != "1"
%files backend-efl
%manifest %{name}.manifest
%defattr(-,root,root)
%{_libdir}/libtzsh_backend_efl.so
%endif

%if "%{BUILD_TCORE_ENABLE}" == "1"
%files backend-tcore
%manifest %{name}.manifest
%defattr(-,root,root)
%{_libdir}/libtzsh_backend_tcore.so
%endif

%if "%{BUILD_EFL_DISABLE}" != "1"
%files examples-efl
%manifest %{name}.manifest
%defattr(-,root,root)
%{_bindir}/*
%exclude %{_bindir}/kvm-service-tcore
%endif

%if "%{BUILD_TCORE_ENABLE}" == "1"
%files examples-tcore
%manifest %{name}.manifest
%defattr(-,root,root)
%{_bindir}/kvm-service-tcore
%endif

%files -n tzsh-extension-devel
%manifest %{name}.manifest
%{_includedir}/%{name}/tzsh_protocol.h
%{_includedir}/%{name}/tzsh_extension.h

%if 0%{?gcov:1}
%files gcov
%{_datadir}/gcov/obj/*
%endif
