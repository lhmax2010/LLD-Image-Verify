Name:       libscl-core
VCS:        platform/core/uifw/libscl-core#fc25e3bf5ec1b9501f899a47b9645a9670144f98
Summary:    A library for developing software keyboards
Version:    0.11.5
Release:    1
Group:      Graphics & UI Framework/Input
License:    Apache-2.0
Source0:    %{name}-%{version}.tar.gz

# BUILD_EFL_DISABLE: 0 (default) = build with EFL backend,
#                    1 = exclude EFL dependencies (headless/TCORE build).
# Example: gbs build ... --define "BUILD_EFL_DISABLE 1"
%{!?BUILD_EFL_DISABLE:%global BUILD_EFL_DISABLE 0}
%if "%{BUILD_EFL_DISABLE}" != "0" && "%{BUILD_EFL_DISABLE}" != "1"
%{error:BUILD_EFL_DISABLE must be 0 or 1}
%endif

BuildRequires:  cmake
BuildRequires:  pkgconfig(vconf)
BuildRequires:  pkgconfig(dlog)
BuildRequires:  pkgconfig(isf)
BuildRequires:  pkgconfig(libscl-common)
BuildRequires:  pkgconfig(capi-appfw-app-common)
BuildRequires:  pkgconfig(wayland-client)
BuildRequires:  pkgconfig(input-method-client)

%if "%{BUILD_EFL_DISABLE}" == "0"
BuildRequires:  pkgconfig(elementary)
BuildRequires:  pkgconfig(ecore-wl2)
BuildRequires:  pkgconfig(appcore-efl)
%endif

Provides:	%{name}-profile_common = %{version}-%{release}
Provides:	%{name}-profile_mobile = %{version}-%{release}
Provides:	%{name}-profile_tv = %{version}-%{release}
Provides:	%{name}-profile_ivi = %{version}-%{release}

%define PURE_NAME libscl-core-pure

%description
A library that helps developing S/W Keyboard

%package pure-devel
Summary:    SCL-Core-Pure header file
Group:      Development/Libraries
Requires:   %{name} = %{version}-%{release}
%description pure-devel
A devel package of libscl-core-pure library that helps developing S/W Keyboard

%package devel
Summary:    SCL-Core header file
Group:      Development/Libraries
Requires:   %{name} = %{version}-%{release}
%description devel
A devel package of libscl-core library that helps developing EFL S/W Keyboard

%prep
%setup -q

%build
export CFLAGS="${CFLAGS} -fvisibility=hidden -DTIZEN_DEBUG_ENABLE -Werror"
export CXXFLAGS="${CXXFLAGS}  -fvisibility=hidden -fvisibility-inlines-hidden -DTIZEN_DEBUG_ENABLE -Werror"
export FFLAGS="${FFLAGS} -DTIZEN_DEBUG_ENABLE"

rm -rf CMakeFiles
rm -rf CMakeCache.txt

# common
cmake_flags="-DCMAKE_INSTALL_PREFIX=%{_prefix} -DLIB_INSTALL_DIR:PATH=%{_libdir}"
%if "%{BUILD_EFL_DISABLE}" == "1"
cmake_flags="$cmake_flags -DBUILD_EFL_DISABLE=ON"
%endif
cmake . $cmake_flags
make %{?_smp_mflags}

%install
rm -rf %{buildroot}
%make_install

%post -p /sbin/ldconfig
%postun -p /sbin/ldconfig

%files
%manifest %{name}.manifest
%defattr(-,root,root,-)
%{_libdir}/%{PURE_NAME}.so
%{_libdir}/%{name}.so
%license LICENSE

%files pure-devel
%defattr(-,root,root,-)
%{_includedir}/%{PURE_NAME}/*
%{_libdir}/pkgconfig/%{PURE_NAME}.pc

%files devel
%defattr(-,root,root,-)
%{_libdir}/pkgconfig/%{name}.pc
