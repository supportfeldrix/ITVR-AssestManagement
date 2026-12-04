#!/bin/bash
# Builds dist/itvr-assets-<ver>-1.x86_64.rpm and dist/itvr-assets_<ver>_amd64.deb from dist/itvr-assets.
# Needs: rpmbuild and dpkg-deb (on Ubuntu: sudo apt install rpm).
set -euo pipefail
cd "$(dirname "$0")/../.."
VER=$(python3 installer/version.py)
L=installer/linux
S=$PWD/build/stage
rm -rf "$S" && mkdir -p "$S/opt/itvr-assets" "$S/usr/lib/systemd/system" "$S/etc/itvr-assets" "$S/usr/bin"
install -m 755 dist/itvr-assets "$S/opt/itvr-assets/itvr-assets"
install -m 644 $L/itvr-assets.service "$S/usr/lib/systemd/system/itvr-assets.service"
install -m 600 $L/itvr-assets.conf "$S/etc/itvr-assets/itvr-assets.conf"
install -m 755 $L/itvr-assets-manage "$S/usr/bin/itvr-assets-manage"

# ---- rpm
rm -rf build/rpm && mkdir -p build/rpm
rpmbuild -bb $L/rpm/itvr-assets.spec --define "_topdir $PWD/build/rpm" --define "version $VER" \
  --define "stage $S" --define "_rpmdir $PWD/build/rpm/out" >/dev/null
cp build/rpm/out/x86_64/*.rpm dist/

# ---- deb
D=$PWD/build/deb && rm -rf "$D" && mkdir -p "$D/DEBIAN"
cp -a "$S/." "$D/"
sed "s/@VERSION@/$VER/" $L/deb/control > "$D/DEBIAN/control"
cp $L/deb/postinst $L/deb/prerm $L/deb/postrm "$D/DEBIAN/"
echo /etc/itvr-assets/itvr-assets.conf > "$D/DEBIAN/conffiles"
dpkg-deb --root-owner-group --build "$D" "dist/itvr-assets_${VER}_amd64.deb" >/dev/null
ls -l dist/*.rpm dist/*.deb
