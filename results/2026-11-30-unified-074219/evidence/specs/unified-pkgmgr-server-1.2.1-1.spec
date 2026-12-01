Name:       pkgmgr-server
VCS:        platform/core/appfw/pkgmgr-server#a93fecdcd7019beb538e7449d3b1525d6536263a
Summary:    Packager Manager server package
Version:    1.2.1
Release:    1
Group:      Application Framework/Package Management
License:    Apache-2.0
Source0:    %{name}-%{version}.tar.gz
Source1001: %{name}.manifest
BuildRequires:  binutils
BuildRequires:  cmake
BuildRequires:  gcc-c++
BuildRequires:  pkgconfig(gtest_main)
BuildRequires:  pkgconfig(gmock)
BuildRequires:  pkgconfig(glib-2.0)
BuildRequires:  pkgconfig(gio-2.0)
BuildRequires:  pkgconfig(dlog)
BuildRequires:  pkgconfig(aul)
BuildRequires:  pkgconfig(bundle)
BuildRequires:  pkgconfig(pkgmgr-info)
BuildRequires:  pkgconfig(libtzplatform-config)
BuildRequires:  pkgconfig(pkgmgr-installer)
BuildRequires:  pkgconfig(pkgmgr-parser)
BuildRequires:  pkgconfig(libgum)
BuildRequires:  pkgconfig(libsystemd)
BuildRequires:  pkgconfig(rpc-port)
BuildRequires:  fdupes
BuildRequires:  tidl

%description
Packager Manager server package for packaging

%prep
%setup -q
cp %{SOURCE1001} .
mkdir -p generated-cxx
tidlc -s -l C++ -e -i ./tidl_pkgmgr_server/PkgMgr.tidl \
  -o generated-cxx/pkgmgr_stub

%build
export CFLAGS="$CFLAGS -DTIZEN_DEBUG_ENABLE"
export CXXFLAGS="$CXXFLAGS -DTIZEN_DEBUG_ENABLE"

%cmake . -DUNITDIR=%{_unitdir}
make %{?jobs:-j%jobs}

%check
sh ./test/check-package-contract.sh ./src/pkgmgr-server %{buildroot}
./test/unit_tests/unit_tests
./test/process_tests/process_tests
./test/server_tests/server_tests

%install
%make_install

mkdir -p %{buildroot}%{_unitdir}/sockets.target.wants
ln -sf ../package-manager.socket %{buildroot}%{_unitdir}/sockets.target.wants/package-manager.socket

mkdir -p %{buildroot}%{_sysconfdir}/package-manager/server

%fdupes %{buildroot}

%files
%manifest %{name}.manifest
%license LICENSE
%defattr(-,root,root,-)
%{_unitdir}/package-manager.service
%{_unitdir}/package-manager.socket
%{_unitdir}/sockets.target.wants/package-manager.socket
%{_sysconfdir}/package-manager/server

%{_bindir}/%{name}
