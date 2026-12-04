%global debug_package %{nil}
%global __os_install_post %{nil}
%global _build_id_links none
Name:           itvr-assets
Version:        %{version}
Release:        1
Summary:        ITVR Asset Management - IT asset register
License:        Proprietary
URL:            https://itvrtechnology.co.za
BuildArch:      x86_64
AutoReqProv:    no
Requires:       systemd

%description
ITVR Asset Management is a self-hosted IT asset management application.
Installs as a systemd service. No Python needed.

%install
mkdir -p %{buildroot}
cp -a %{stage}/. %{buildroot}/

%pre
getent group itvr-assets >/dev/null || groupadd -r itvr-assets
getent passwd itvr-assets >/dev/null || useradd -r -g itvr-assets -d /var/lib/itvr-assets -s /sbin/nologin itvr-assets
exit 0

%post
install -d -m 700 -o itvr-assets -g itvr-assets /var/lib/itvr-assets
if [ -d /run/systemd/system ]; then
  systemctl daemon-reload
  if [ "$1" -eq 1 ]; then
    systemctl enable --now itvr-assets.service || true
  else
    systemctl try-restart itvr-assets.service || true
  fi
fi
exit 0

%preun
if [ "$1" -eq 0 ] && [ -d /run/systemd/system ]; then
  systemctl disable --now itvr-assets.service || true
fi
exit 0

%postun
[ -d /run/systemd/system ] && systemctl daemon-reload || true
exit 0

%files
%attr(0755,root,root) /opt/itvr-assets/itvr-assets
%attr(0644,root,root) /usr/lib/systemd/system/itvr-assets.service
%config(noreplace) %attr(0600,root,root) /etc/itvr-assets/itvr-assets.conf
%attr(0755,root,root) /usr/bin/itvr-assets-manage
