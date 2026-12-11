%global ablestackdir %{_datadir}/ablestack
%global appdir %{ablestackdir}/capture-report
%global debug_package %{nil}
%global _build_id_links none
%global _binary_payload w3.zstdio
%global __requires_exclude_from ^%{appdir}/browser/.*$
%global __provides_exclude_from ^%{appdir}/browser/.*$
%global __strip /usr/bin/true

Name:           ablestack-capture-report
Version:        %{capture_version}
Release:        1%{?dist}
Summary:        ABLESTACK capture reports for offline Rocky Linux 9 systems
License:        LicenseRef-CaptureReport AND LicenseRef-Bundled-RPMs
URL:            https://github.com/mincheol-jeong/ablestack-capture-report
Source0:        capture-report-payload.tar
ExclusiveArch:  x86_64
%if 0%{?capture_rocky98}
Requires:       rocky-release >= 9.8
Requires:       rocky-release < 9.9
%else
Requires:       rocky-release >= 9
Requires:       rocky-release < 10
%endif
Requires:       dnf
Requires:       rpm
Requires(pre):  shadow-utils
Requires(pre):  /usr/bin/getent

%description
Installs the ABLESTACK capture report launcher and a signed-package RPM
repository on disk. CaptureReport.sh prepares the capture dependencies
from that repository on its first run and then starts the report tool.
Bundled RPM licenses are listed in rpm-manifest.tsv. Chrome for Testing's
headless shell and ChromeDriver are installed in the CaptureReport directory.

%prep
%setup -q -c

%install
install -d %{buildroot}%{appdir} %{buildroot}%{_bindir}
cp -a app/. %{buildroot}%{appdir}/
cp -a browser keys rpms %{buildroot}%{appdir}/
%if 0%{?capture_rocky98}
cp -a dnf-plugins %{buildroot}%{appdir}/
%endif
install -m 0644 packages.txt rpm-manifest.tsv rocky-target %{buildroot}%{appdir}/
install -m 0755 launcher CaptureReport.sh %{buildroot}%{appdir}/
ln -s capture-report/CaptureReport.sh %{buildroot}%{ablestackdir}/CaptureReport.sh
ln -s %{ablestackdir}/CaptureReport.sh %{buildroot}%{_bindir}/ablestack-capture-report

%pre
if ! /usr/bin/getent passwd ablestack-capture >/dev/null; then
    /usr/sbin/useradd --system --user-group --no-create-home \
        --home-dir /nonexistent --shell /sbin/nologin ablestack-capture
fi

%files
%dir %{ablestackdir}
%{ablestackdir}/CaptureReport.sh
%{appdir}
%{_bindir}/ablestack-capture-report
