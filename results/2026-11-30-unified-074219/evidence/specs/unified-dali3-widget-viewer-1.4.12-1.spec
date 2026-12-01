%bcond_without wayland
%bcond_with x
# This source builds the DALi 3 widget viewer (dali3-widget-viewer). On Tizen
# 10.1 and 11, where applications are still moving from DALi 2.x, it also
# produces the DALi 2.x package names (libwidget_viewer_dali and its
# sub-packages) as alias packages: links to the dali3 files plus the Provides
# that 2.x binaries and specs depend on. On Tizen 10.0 and below the real DALi
# 2.x is installed from its own source, so the aliases must never be built
# there. --with/--without dali2_aliases overrides the default for a local
# build.
#
# Nested %if, not %elif: Tizen's rpm (4.14) predates %elif and silently
# skips such a branch.
%define legacy_tizen (0%{?tizen_version_major} < 10 || (0%{?tizen_version_major} == 10 && 0%{?tizen_version_minor} == 0))
%if %{legacy_tizen}
%bcond_with    dali2_aliases
%else
%bcond_without dali2_aliases
%endif
%if %{with dali2_aliases} && %{legacy_tizen}
%{error:Tizen <= 10.0 ships the real DALi 2.x; dali2 aliases must not be built there}
%endif

# rpm derives no Provides from a symbolic link, so the alias packages declare
# the ELF ones themselves. 64-bit ELF provides carry a suffix.
%if "%{__isa_bits}" == "64"
%define elf_suffix ()(64bit)
%else
%define elf_suffix %{nil}
%endif

# BUILD_TCORE_ENABLE: 0 (default) = ECORE, 1 = TCORE, for Tizen 11 only.
# Example: gbs build ... --define "BUILD_TCORE_ENABLE 1"
# Resolve the backend here for both dependencies and build options.
%{!?BUILD_TCORE_ENABLE:%global BUILD_TCORE_ENABLE 0}
%global tizen_wayland_backend ECORE
%if 0%{?tizen_version_major} == 11
%if "%{BUILD_TCORE_ENABLE}" != "0" && "%{BUILD_TCORE_ENABLE}" != "1"
%{error:BUILD_TCORE_ENABLE must be 0 or 1}
%endif
%if "%{BUILD_TCORE_ENABLE}" == "1"
%global tizen_wayland_backend TCORE
%endif
%endif

Name:    dali3-widget-viewer
VCS:     platform/core/uifw/widget-viewer-dali#bac869b561b28c11d187374a117f7d14555e9105
Summary: Library for developing the application
Version: 1.4.12
Release: 1
Group:   System/Libraries
License: Flora-1.1
Source0: %{name}-%{version}.tar.gz
Requires: %{name}-resources = %{version}-%{release}
BuildRequires: cmake
BuildRequires: gettext-tools
BuildRequires: pkgconfig
BuildRequires: pkgconfig(dlog)
BuildRequires: pkgconfig(widget_service)
BuildRequires: pkgconfig(capi-appfw-application)
BuildRequires: pkgconfig(capi-system-info)
BuildRequires: pkgconfig(libtbm)
BuildRequires: pkgconfig(dali3-core)
BuildRequires: pkgconfig(dali3-adaptor)
BuildRequires: pkgconfig(dali3-toolkit)
BuildRequires: dali3-integration-devel
BuildRequires: dali3-adaptor-integration-devel
BuildRequires: dali3-adaptor-devel
BuildRequires: dali3-toolkit-integration-devel
BuildRequires: pkgconfig(cynara-client)
BuildRequires: pkgconfig(cynara-creds-self)
BuildRequires: pkgconfig(tizen-remote-surface-client)
BuildRequires: pkgconfig(wayland-tbm-client)
%if "%{?tizen_wayland_backend}" == "TCORE"
BuildRequires: pkgconfig(screen_connector_watcher_tcore)
%else
BuildRequires: pkgconfig(screen_connector_watcher)
%endif

# For ASAN test
%if "%{vd_asan}" == "1" || "%{asan}" == "1"
BuildRequires: asan-force-options
BuildRequires: asan-build-env
BuildRequires: libasan
%endif

%description
API for creating a new instance of the widget and managing its life-cycle.

##############################
# devel
##############################
%package devel
Summary: Development Library for widget Viewer Dali Application
Group: Development/Building
Requires: %{name} = %{version}-%{release}

%description devel
Header and package configuration files for the widget viewer development

##############################
# widget engine runtime
##############################
%package engine
Summary: Platform backend plugin for the DALi 3 widget engine
Group: System/Libraries
Requires: %{name}-resources = %{version}-%{release}

%description engine
UI-framework-neutral Tizen backend used by DALi 3 adaptor's widget engine.

%package resources
Summary: Shared widget viewer resources
Group: System/Libraries

%description resources
Translation catalogs and the default preview image used by both the Toolkit
widget viewer and DALI UI WidgetView.

%if %{with dali2_aliases}
##############################
# DALi 2.x names (aliases)
##############################
%package -n libwidget_viewer_dali
Summary: DALi 2.x library name for the widget viewer
Group:   System/Libraries
Requires: %{name} = %{version}-%{release}
Requires: %{name}-resources = %{version}-%{release}
Requires(post): /sbin/ldconfig
Requires(postun): /sbin/ldconfig
Provides: libwidget_viewer_dali.so.1%{elf_suffix}

%description -n libwidget_viewer_dali
libwidget_viewer_dali.so.1 and share/widget_viewer_dali as links to their dali3 counterparts, for binaries built against DALi 2.x. Goes away once the applications have moved to dali3.

%package -n libwidget_viewer_dali-devel
Summary: DALi 2.x development names for the widget viewer
Group: Development/Building
Requires: libwidget_viewer_dali = %{version}-%{release}
Requires: %{name}-devel = %{version}-%{release}

%description -n libwidget_viewer_dali-devel
include/widget_viewer_dali, widget_viewer_dali.pc and libwidget_viewer_dali.so as links to their dali3 counterparts.

%package -n libwidget_viewer_dali-engine
Summary: DALi 2.x name for the widget engine plugin
Group: System/Libraries
Requires: libwidget_viewer_dali = %{version}-%{release}
Requires: %{name}-engine = %{version}-%{release}

%description -n libwidget_viewer_dali-engine
libdali2-widget-engine-plugin.so as a link to the dali3 plugin.
%endif

##############################
# Preparation
##############################
%prep
%setup -q

##############################
# Build
##############################
%build
# Keep shadow diagnostics enabled independently of the build server policy.
export CFLAGS="${CFLAGS:-%optflags} -Werror=shadow"
export CXXFLAGS="${CXXFLAGS:-%optflags} -Werror=shadow"


PREFIX="/usr"
CXXFLAGS="$CXXFLAGS -Wall -g -O2 -fPIC -Wl,-z,relro,-z,now -fstack-protector-strong -D_FORTIFY_SOURCE=2"
LDFLAGS="$LDFLAGS -Wl,--rpath=$PREFIX/lib -Wl,--as-needed -Wl,-z,relro,-z,now"

%ifarch %{arm}
CXXFLAGS="$CXXFLAGS -D_ARCH_ARM_"
%endif

%if 0%{?tizen_version_major} >= 7
CXXFLAGS="$CXXFLAGS -DOVER_TIZEN_VERSION_7"
%endif

%if "%{vd_asan}" == "1" || "%{asan}" == "1"
CFLAGS="$CFLAGS -fsanitize=address"
CXXFLAGS="$CXXFLAGS -fsanitize=address"
LDFLAGS="$LDFLAGS -fsanitize=address"
%endif

cd %{_builddir}/%{name}-%{version}/build/tizen

MAJORVER=`echo %{version} | awk 'BEGIN {FS="."}{print $1}'`

%cmake -DWIDGET_ENABLED=On \
       -DTZ_SYS_SHARE=/usr/share \
       -DFULLVER=%{version} \
       -DMAJORVER=${MAJORVER} \
       -DTIZEN_WAYLAND_BACKEND=%{?tizen_wayland_backend} \
       -DDALI_LEGACY_ALIASES=%{?with_dali2_aliases:ON}%{!?with_dali2_aliases:OFF} \
       -DBUILD_WIDGET_VIEWER_DALI=ON \
       -DBUILD_WIDGET_ENGINE_PLUGIN=ON \
%if 0%{?enable_debug}
       -DCMAKE_BUILD_TYPE=Debug \
%endif
       .
make %{?jobs:-j%jobs}

##############################
# Installation
##############################

%install
rm -rf %{buildroot}
cd build/tizen
%make_install

##############################
# Scriptlets
##############################
%post
/sbin/ldconfig
exit 0

%postun
/sbin/ldconfig
exit 0

%post engine
/sbin/ldconfig
exit 0

%postun engine
/sbin/ldconfig
exit 0

%if %{with dali2_aliases}
%post -n libwidget_viewer_dali
/sbin/ldconfig
exit 0

%postun -n libwidget_viewer_dali
/sbin/ldconfig
exit 0

%post -n libwidget_viewer_dali-engine
/sbin/ldconfig
exit 0

%postun -n libwidget_viewer_dali-engine
/sbin/ldconfig
exit 0
%endif

##############################
# Files in Binary Packages
##############################
# The Lua scriptlets run up to the next section, so nothing but another
# scriptlet or %files may follow them. Every earlier package installed
# share/widget_viewer_dali and include/widget_viewer_dali as real
# directories; rpm cannot replace a directory with a link, so the alias
# packages clear them before the transaction unpacks.
%if %{with dali2_aliases}
%pretrans -n libwidget_viewer_dali -p <lua>
local path = "/usr/share/widget_viewer_dali"
if posix.stat(path, "type") == "directory" then
  os.execute("rm -rf '" .. path .. "'")
end
%pretrans -n libwidget_viewer_dali-devel -p <lua>
local path = "%{_includedir}/widget_viewer_dali"
if posix.stat(path, "type") == "directory" then
  os.execute("rm -rf '" .. path .. "'")
end
%endif
%files
%manifest %{name}.manifest
%defattr(-,root,root,-)
%{_libdir}/lib%{name}.so*
%license LICENSE

%files resources
%manifest %{name}.manifest
%defattr(-,root,root,-)
/usr/share/%{name}/images/*.png
/usr/share/%{name}/locale/*/LC_MESSAGES/*
%license LICENSE

%files devel
%defattr(-,root,root,-)
%{_includedir}/dali3/widget_viewer_dali/*
%{_libdir}/pkgconfig/%{name}.pc

%files engine
%manifest %{name}.manifest
%defattr(-,root,root,-)
%{_libdir}/libdali3-widget-engine-plugin.so
%license LICENSE

%if %{with dali2_aliases}
%files -n libwidget_viewer_dali
%manifest %{name}.manifest
%defattr(-,root,root,-)
%{_libdir}/libwidget_viewer_dali.so.1
/usr/share/widget_viewer_dali
%license LICENSE

%files -n libwidget_viewer_dali-devel
%defattr(-,root,root,-)
%{_includedir}/widget_viewer_dali
%{_libdir}/libwidget_viewer_dali.so
%{_libdir}/pkgconfig/widget_viewer_dali.pc

%files -n libwidget_viewer_dali-engine
%manifest %{name}.manifest
%defattr(-,root,root,-)
%{_libdir}/libdali2-widget-engine-plugin.so
%license LICENSE
%endif

# End of a file
