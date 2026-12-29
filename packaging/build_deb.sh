#!/usr/bin/env bash
# Builds dist/odroid-ros-studio_<version>_all.deb for Ubuntu/Debian.
# Needs dpkg-deb (run it on Ubuntu/Debian; GitHub Actions does this for every release).
#   packaging/build_deb.sh            version from the VERSION file
#   packaging/build_deb.sh v2.1.0     explicit version (a leading "v" is dropped)
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION="${1:-$(cat VERSION)}"
VERSION="${VERSION#v}"
PKG=odroid-ros-studio
STAGE="$(mktemp -d)"
ROOT="$STAGE/${PKG}_${VERSION}_all"
LIB="$ROOT/usr/lib/$PKG"
SHARE="$ROOT/usr/share"

mkdir -p "$LIB" "$ROOT/usr/bin" "$SHARE/applications" "$SHARE/doc/$PKG" "$ROOT/DEBIAN"

# application files
cp studio.py server.py computer.py examples.py hardware.py blocks_api.py blocks_runtime.py "$LIB/"
echo "$VERSION" > "$LIB/VERSION"
cp -r static "$LIB/"
touch "$LIB/.packaged"          # tells studio.py to use the system's Python packages
find "$LIB" -type d -exec chmod 755 {} +
find "$LIB" -type f -exec chmod 644 {} +

# launcher
cat > "$ROOT/usr/bin/$PKG" <<'LAUNCH'
#!/bin/sh
exec /usr/bin/python3 /usr/lib/odroid-ros-studio/studio.py "$@"
LAUNCH
chmod 755 "$ROOT/usr/bin/$PKG"

# menu entry and icons
cat > "$SHARE/applications/$PKG.desktop" <<'ENTRY'
[Desktop Entry]
Type=Application
Name=ODROID ROS Studio
GenericName=ROS 2 IDE
Comment=Program your robot with building blocks
Exec=odroid-ros-studio
Icon=odroid-ros-studio
Terminal=false
Categories=Development;IDE;
Keywords=ROS;ROS2;robot;odroid;ssh;colcon;
StartupWMClass=odroid-ros-studio
StartupNotify=true
ENTRY
for s in 16 24 32 48 64 128 256 512; do
  install -Dm644 "static/icons/$PKG-$s.png" "$SHARE/icons/hicolor/${s}x${s}/apps/$PKG.png"
done
install -Dm644 static/icon.svg "$SHARE/icons/hicolor/scalable/apps/$PKG.svg"

# docs
install -m644 README.md "$SHARE/doc/$PKG/README.md"
cat > "$SHARE/doc/$PKG/copyright" <<'COPY'
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: odroid-ros-studio
Source: https://github.com/ioannis-madimenos/odroid-ros-studio

Files: *
Copyright: ioannis-madimenos
License: see https://github.com/ioannis-madimenos/odroid-ros-studio

Files: usr/lib/odroid-ros-studio/static/vendor/monaco/*
Copyright: Microsoft Corporation
License: MIT

Files: usr/lib/odroid-ros-studio/static/vendor/blockly/*
Copyright: The Blockly authors
License: Apache-2.0

Files: usr/lib/odroid-ros-studio/static/vendor/xterm/*
Copyright: The xterm.js authors
License: MIT
COPY

SIZE=$(du -sk "$ROOT/usr" | cut -f1)
cat > "$ROOT/DEBIAN/control" <<CONTROL
Package: $PKG
Version: $VERSION
Section: devel
Priority: optional
Architecture: all
Installed-Size: $SIZE
Depends: python3 (>= 3.10), python3-aiohttp, python3-asyncssh, openssh-client
Recommends: python3-pyqt6.qtwebengine | python3-pyqt5.qtwebengine, python3-venv, libxcb-cursor0, iproute2, xdg-utils
Suggests: avahi-utils
Maintainer: ioannis-madimenos <214000718+ioannis-madimenos@users.noreply.github.com>
Homepage: https://github.com/ioannis-madimenos/odroid-ros-studio
Description: program a robot on an ODROID board with building blocks
 Snap blocks together (or type plain sentences) and run them on an ODROID N2
 or any Linux board over SSH. Recognizes connected sensors, cameras and pins,
 has a practice robot on the screen, and includes a code editor, terminals
 and ROS 2 tools for advanced use.
CONTROL

mkdir -p dist
dpkg-deb --root-owner-group -Zxz --build "$ROOT" "dist/${PKG}_${VERSION}_all.deb"
rm -rf "$STAGE"
echo "Built dist/${PKG}_${VERSION}_all.deb"
