%if "%{_with_da_profile}" == "1"
%define WITH_DA 1
%else
%define WITH_DA 0
%endif

%if "%{?_with_emulator}" == "1"
%define WITH_EMULATOR 1
%else
%define WITH_EMULATOR 0
%endif

%define plt_ext_support_dir %{_libexecdir}/platform-extension-support
Name:           platform-extension
VCS:            platform/core/system/platform-extension#9c7779791cdb65ad4996cc45171e59927017d593
Version:        1.0.0
Release:        0
License:        Apache-2.0
Group:          System/Base
Summary:        Platform extension script for RW data migrations
Requires:       sqlite3
Source0:        %{name}-%{version}.tar.gz
Source1:        210.%{name}-migration.sh
Source2:        platform-extension-post-backup.sh
Source1001:     %{name}.manifest
BuildRequires:  pkgconfig(libtzplatform-config)
BuildRequires:  sqlite-devel
BuildRequires:  cmake

%description
Platform extension script for RW data migrations.

%package proxy
Version:        0.2.0
Summary:        hal access limitter

%description proxy
This package provides a prelodable library to check if hal modules don't
access file system resources outside the /hal directory (and a few
others).

The library does nothing until a configuration (policy, enforce and
permissive files and /etc/ld.so.preload) is installed. See
platform-extension-proxy-config.

%package proxy-config
Version:        0.2.0
Summary:        default configuration of the hal access limitter
Requires:       platform-extension-proxy
# Only one package can own /etc/ld.so.preload. Other vendors' configuration
# packages should provide and conflict with the same capability.
Provides:       platform-extension-proxy-config

%description proxy-config
This package preloads platform-extension-proxy into every process and
provides the default policy, the list of checked functions and the
permissive mode switch. It can be replaced by a configuration package of
another vendor.

%prep
%setup -q
cp %{SOURCE1001} .

%build
cd src
mkdir -p build
cd build
%cmake .. -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=%{_prefix}
make
cd ../..

cd proxy
%ifarch armv7l aarch64
export CFLAGS="$CFLAGS -U_FILE_OFFSET_BITS"
%endif
# Disable warning and errors due to invalid signatures of some wrappers.
# libc header files define some arguments as arrays, but it's impossible
# to generate wrappers with such signatures with macros.
CFLAGS="$CFLAGS -Wno-error=array-parameter"
%autogen \
    --docdir=%{_docdir}/platform-extension-proxy/
%__make %{?_smp_mflags}
cd ..

%install
cd src/build
%make_install DESTDIR=%{buildroot}
cd ../..
mkdir -p %{buildroot}%{_bindir}
mkdir -p %{buildroot}%{_unitdir}
mkdir -p %{buildroot}%{_datadir}/platform-extension
mkdir -p %{buildroot}%{_sysconfdir}/platform-extension
mkdir -p %{buildroot}%{plt_ext_support_dir}

cp %{SOURCE1} %{buildroot}%{_datadir}/platform-extension/210.%{name}-migration.sh

install -m 755 src/platform-extension-migration.sh %{buildroot}%{_bindir}/platform-extension-migration.sh
install -m 755 src/platform-extension-run-with-timeout.sh %{buildroot}%{_bindir}/platform-extension-run-with-timeout.sh
mkdir -p %{buildroot}%{_unitdir}/local-fs.target.wants
%if "%{WITH_EMULATOR}" != "1"
cp service/platform-extension-migration.service %{buildroot}%{_unitdir}/platform-extension-migration.service
%if "%{WITH_DA}" == "1"
mkdir -p %{buildroot}%{_unitdir}/security-manager.socket.d
cat <<EOF > %{buildroot}%{_unitdir}/security-manager.socket.d/platform-extension-migration-deps.conf
[Unit]
DefaultDependencies=no
EOF
%endif
ln -s ../platform-extension-migration.service %{buildroot}%{_unitdir}/local-fs.target.wants/platform-extension-migration.service
%endif
install -m 644 src/timeout.conf %{buildroot}%{_sysconfdir}/platform-extension/timeout.conf

install -m 755 src/platform-extension-config.sh %{buildroot}%{_bindir}/platform-extension-config.sh
mkdir -p %{buildroot}%{_unitdir}/sysinit.target.wants
cp service/platform-extension-config.service %{buildroot}%{_unitdir}/platform-extension-config.service
ln -s ../platform-extension-config.service %{buildroot}%{_unitdir}/local-fs.target.wants/platform-extension-config.service
ln -s ../platform-extension-config.service %{buildroot}%{_unitdir}/sysinit.target.wants/platform-extension-config.service

install -m 755 src/platform-extension-common.inc %{buildroot}%{plt_ext_support_dir}/platform-extension-common.inc
install -m 755 %{SOURCE2} %{buildroot}%{_sysconfdir}

cd proxy
%make_install DESTDIR=%{buildroot}
cd ..
mkdir -p %{buildroot}/%{_sysconfdir}
# the soname is the contract with the library, not the exact version
echo "%{_libdir}/libplatform-extension-proxy.so.0" > %{buildroot}/%{_sysconfdir}/ld.so.preload
# check but do not enforce policy by default
echo 1 > %{buildroot}/%{_sysconfdir}/platform-extension/proxy/permissive

%files
%manifest %{name}.manifest
%license LICENSE
%{_bindir}/platform-extension-migration.sh
%{_bindir}/platform-extension-run-with-timeout.sh
%attr(0755,-,-) %{_bindir}/platform-extension-merge-generic-db
%if "%{WITH_EMULATOR}" != "1"
%{_unitdir}/platform-extension-migration.service
%{_unitdir}/local-fs.target.wants/platform-extension-migration.service
%if "%{WITH_DA}" == "1"
%{_unitdir}/security-manager.socket.d/platform-extension-migration-deps.conf
%endif
%endif
%dir %{_datadir}/platform-extension
%attr(0755,-,-) %{_datadir}/platform-extension/210.platform-extension-migration.sh
%config %{_sysconfdir}/platform-extension/timeout.conf
%{_bindir}/platform-extension-config.sh
%{_unitdir}/platform-extension-config.service
%{_unitdir}/local-fs.target.wants/platform-extension-config.service
%{_unitdir}/sysinit.target.wants/platform-extension-config.service
%{plt_ext_support_dir}/platform-extension-common.inc
%attr(0755,-,-) %{_sysconfdir}/platform-extension-post-backup.sh

%files proxy
%manifest %{name}.manifest
%exclude %{_libdir}/libplatform-extension-proxy.so
%{_libdir}/libplatform-extension-proxy.so.0
%{_libdir}/libplatform-extension-proxy.so.0.0.0
%{_prefix}/lib/tmpfiles.d/platform-extension-proxy.conf
%doc %{_docdir}/platform-extension-proxy/README

%files proxy-config
%manifest %{name}.manifest
%{_sysconfdir}/ld.so.preload
%dir %{_sysconfdir}/platform-extension/proxy
%config(noreplace) %{_sysconfdir}/platform-extension/proxy/policy
%config(noreplace) %{_sysconfdir}/platform-extension/proxy/enforce
%config(noreplace) %{_sysconfdir}/platform-extension/proxy/permissive
