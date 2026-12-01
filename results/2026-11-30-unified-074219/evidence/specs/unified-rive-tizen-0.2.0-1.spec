Name:       rive-tizen
VCS:        platform/core/uifw/rive-tizen#f97735a9d6f5f92e8cba3d419dd7156051ca3c0c
Summary:    Rive Animation Tizen Runtime Engine
Version:    0.2.0
Release:    1
Group:      Graphics System/Rendering Engine
License:    MIT
URL:        https://github.com/rive-app/rive-tizen
Source0:    %{name}-%{version}.tar.gz

BuildRequires:  pkgconfig
BuildRequires:  gn
BuildRequires:  pkgconfig(dlog)
BuildRequires:  meson
BuildRequires:  ninja
BuildRequires:  pkgconfig(dlog)
Requires(post): /sbin/ldconfig

%description
Rive Animation Tizen Runtime Engine


%package devel
Summary:    Rive Animation Tizen Runtime Engine
Group:      Development/Libraries
Requires:   %{name} = %{version}-%{release}


%description devel
Rive Animation Tizen Runtime Engine (devel)


%prep
%setup -q


%build

export DESTDIR=%{buildroot}

./make_skia.sh cpu tizen

meson setup \
      --prefix /usr \
      --libdir %{_libdir} \
      builddir 2>&1
ninja \
      -C builddir \
      -j %(echo "`/usr/bin/getconf _NPROCESSORS_ONLN`")

%install

export DESTDIR=%{buildroot}
ninja -C builddir install

%files
%defattr(-,root,root,-)
%{_libdir}/librive_tizen.so.*
%manifest packaging/rive-tizen.manifest

%files devel
%defattr(-,root,root,-)
# Rive-cpp related
%{_includedir}/skia/*
%{_includedir}/rive/*
%{_includedir}/*.hpp
%{_libdir}/librive_tizen.so
%{_libdir}/pkgconfig/rive_tizen.pc
