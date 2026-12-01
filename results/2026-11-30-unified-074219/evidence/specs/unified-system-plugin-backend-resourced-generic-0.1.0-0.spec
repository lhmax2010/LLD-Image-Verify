%define SYSTEM_PLUGIN_LIBDIR %{_libdir}/system/plugin
%{!?plugin_resourced_cpu_boosting: %define plugin_resourced_cpu_boosting 0}

Name:       system-plugin-backend-resourced-generic
VCS:        platform/core/system/plugin/resourced-generic#c0663ea15ff9212814b4da60bd737dde8cd3c43b
Summary:    System plugin backend for resourced and generic profile
Version:    0.1.0
Release:    0
Group:      System/Libraries
License:    Apache-2.0
Source0:    %{name}-%{version}.tar.gz
Source1:    %{name}.manifest

Requires(post): /sbin/ldconfig
Requires(postun): /sbin/ldconfig

BuildRequires:  cmake
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(libsyscommon)
BuildRequires:  pkgconfig(libsyscommon-plugin-api-resourced)
BuildRequires:  pkgconfig(capi-system-resource)
%if %{plugin_resourced_cpu_boosting}
BuildRequires:  pkgconfig(capi-system-resource-monitor)
%endif

%description
System plugin backend for resourced and generic profile

%prep
%setup -q
cp %{SOURCE1} .

%build
%cmake . -DPLUGIN_BACKEND_NAME=%{name} \
	-DPLUGIN_LIB_DIR=%{SYSTEM_PLUGIN_LIBDIR} \
	-DPLUGIN_RESOURCED_MEMORY_LMK_ENABLE_DLOG=1 \
	-DPLUGIN_RESOURCED_CPU_BOOSTING=%{plugin_resourced_cpu_boosting} \
	-DPLUGIN_RESOURCED_CPU_BOOSTING_ENABLE_DLOG=%{plugin_resourced_cpu_boosting}

make %{?jobs:-j%jobs}

%install
%make_install

%post
/sbin/ldconfig

%postun
/sbin/ldconfig

%files
%defattr(-,root,root,-)
%manifest %{name}.manifest
%license LICENSE.Apache-2.0
%{SYSTEM_PLUGIN_LIBDIR}/libplugin-backend-resourced-memory-lmk.so
%if %{plugin_resourced_cpu_boosting}
%{SYSTEM_PLUGIN_LIBDIR}/libplugin-backend-resourced-cpu-boosting.so
%endif
