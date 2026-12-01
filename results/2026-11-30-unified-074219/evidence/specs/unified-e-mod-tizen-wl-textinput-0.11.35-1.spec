%bcond_with wayland
Name:       e-mod-tizen-wl-textinput
VCS:        platform/core/uifw/e-mod-tizen-wl-textinput#494160d0e3249e51c3379058201e7c68c7360bd6
Summary:    The Enlightenment WM Wayland Text Input Module for Tizen
Version:    0.11.35
Release:    1
Group:      Graphics & UI Framework/Other
License:    BSD-2-Clause
Source0:    %{name}-%{version}.tar.bz2
BuildRequires: pkgconfig(wayland-server)
BuildRequires: pkgconfig(wayland-client)
BuildRequires: pkgconfig(text-input-unstable-v3-client)
BuildRequires: pkgconfig(text-client)
BuildRequires: pkgconfig(xdg-shell-unstable-v6-client)
BuildRequires: pkgconfig(text-server)
BuildRequires: pkgconfig(input-method-server)
BuildRequires: pkgconfig(text-input-unstable-v3-server)
BuildRequires: pkgconfig(tizen-text-input-server)
BuildRequires: pkgconfig(enlightenment)
BuildRequires: pkgconfig(vconf)
BuildRequires: pkgconfig(dlog)
BuildRequires: pkgconfig(capi-system-info)
BuildRequires: pkgconfig(xkbcommon)
BuildRequires: pkgconfig(glib-2.0)
BuildRequires: pkgconfig(gtest)
BuildRequires: gcc-c++
BuildRequires: meson
BuildRequires: ninja
%if !%{with wayland}
ExclusiveArch:
%endif

%package -n %{name}-test
Summary:    Target-side GoogleTest for text-input v3
Requires:   %{name} = %{version}-%{release}

%description -n %{name}-test
A target-side GoogleTest suite for checking the text-input v3 protocol against
a running Enlightenment compositor with the e-mod-tizen-wl-textinput module loaded.

%description
The Enlightenment WM Wayland Text Input Module for Tizen

%prep
%setup -q -n %{name}-%{version}

%build
CFLAGS="$CFLAGS -fvisibility=hidden -Werror"
CXXFLAGS="$CXXFLAGS -fvisibility=hidden -fvisibility-inlines-hidden -Werror"

meson setup build \
  --prefix=%{_prefix} \
  --libdir=%{_libdir} \
  -Dtests=true
ninja -C build %{?_smp_mflags}

%check
meson test -C build --no-rebuild -v

%install
DESTDIR=%{buildroot} ninja -C build install

%files
%defattr(-,root,root,-)
%{_libdir}/enlightenment/modules/e-mod-tizen-wl-textinput
%license COPYING

%files -n %{name}-test
%{_bindir}/e-mod-tizen-wl-textinput-v3-test

%define _unpackaged_files_terminate_build 0
