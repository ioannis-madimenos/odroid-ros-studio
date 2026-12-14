#!/usr/bin/env bash
# Installs ODROID ROS Studio as a desktop app on this computer:
#   * a private Python environment (.venv) with everything it needs
#   * an entry in your application menu ("ODROID ROS Studio")
#   * the command  odroid-ros-studio
#
#   ./install.sh               install / update
#   ./install.sh --no-desktop  skip the native window (~400 MB); the app then opens in your browser
#   ./install.sh --uninstall   remove the menu entry and command (your files and settings stay)
set -euo pipefail
cd "$(dirname "$0")"
APP="$PWD"
BIN="$HOME/.local/bin/odroid-ros-studio"
DESKTOP="$HOME/.local/share/applications/odroid-ros-studio.desktop"
ICONS="$HOME/.local/share/icons/hicolor"
ICON="$ICONS/scalable/apps/odroid-ros-studio.svg"
SIZES="16 24 32 48 64 128 256 512"

refresh_menu() {
  update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
  # --ignore-theme-index: the per-user hicolor folder has no index.theme, without it the cache isn't rebuilt
  # and a stale cache hides the icon from the taskbar
  gtk-update-icon-cache -f -t -q "$ICONS" >/dev/null 2>&1 || rm -f "$ICONS/icon-theme.cache"
  if command -v kbuildsycoca6 >/dev/null; then kbuildsycoca6 >/dev/null 2>&1 || true
  elif command -v kbuildsycoca5 >/dev/null; then kbuildsycoca5 >/dev/null 2>&1 || true; fi
}

if [ "${1:-}" = "--uninstall" ]; then
  rm -f "$BIN" "$DESKTOP" "$ICON"
  for s in $SIZES; do rm -f "$ICONS/${s}x${s}/apps/odroid-ros-studio.png"; done
  refresh_menu
  echo "Removed the menu entry and the odroid-ros-studio command."
  echo "Saved boards are in ~/.config/odroid-ros-studio (delete it to forget them)."
  exit 0
fi

PY="${PYTHON:-python3}"
command -v "$PY" >/dev/null || { echo "python3 is required (Arch/CachyOS: sudo pacman -S python)"; exit 1; }

echo "==> Preparing the Python environment (.venv)"
if ! .venv/bin/python -c "import sys" >/dev/null 2>&1; then
  rm -rf .venv
  "$PY" -m venv .venv
fi
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -r requirements.txt
if [ "${1:-}" != "--no-desktop" ]; then
  echo "==> Installing the desktop window (Qt WebEngine, one-time download)"
  .venv/bin/python -m pip install --quiet -r requirements-desktop.txt \
    || echo "    Could not install it; the app will open in your web browser instead."
fi

echo "==> Adding the menu entry and the odroid-ros-studio command"
mkdir -p "$(dirname "$BIN")" "$(dirname "$DESKTOP")" "$(dirname "$ICON")"
cat > "$BIN" <<LAUNCH
#!/bin/sh
exec "$APP/.venv/bin/python" "$APP/studio.py" "\$@"
LAUNCH
chmod +x "$BIN"
cp static/icon.svg "$ICON"
for s in $SIZES; do
  mkdir -p "$ICONS/${s}x${s}/apps"
  cp "static/icons/odroid-ros-studio-$s.png" "$ICONS/${s}x${s}/apps/odroid-ros-studio.png"
done
cat > "$DESKTOP" <<ENTRY
[Desktop Entry]
Type=Application
Name=ODROID ROS Studio
GenericName=ROS 2 IDE
Comment=Write, build and run ROS 2 code on your ODROID
Exec="$BIN"
Icon=$ICONS/256x256/apps/odroid-ros-studio.png
Terminal=false
Categories=Development;IDE;
Keywords=ROS;ROS2;robot;odroid;ssh;colcon;
StartupWMClass=odroid-ros-studio
StartupNotify=true
ENTRY
refresh_menu

echo
echo "Done. Start it from your application menu (ODROID ROS Studio) or run:  odroid-ros-studio"
case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) echo "(~/.local/bin is not on your PATH; the menu entry works anyway)";; esac
