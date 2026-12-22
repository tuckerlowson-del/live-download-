#!/bin/sh
set -eu

project_dir=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
output_dir="$project_dir/dist"
stage_dir=$(mktemp -d)
package_dir="$stage_dir/package"
trap 'rm -rf "$stage_dir"' EXIT HUP INT TERM

mkdir -p "$output_dir"
install -d "$package_dir/opt/live-download" \
  "$package_dir/usr/bin" \
  "$package_dir/usr/share/applications" \
  "$package_dir/usr/share/icons/hicolor/scalable/apps" \
  "$package_dir/DEBIAN"
install -m 0644 "$project_dir/server.py" "$project_dir/download_manager.py" "$project_dir/desktop.py" \
  "$project_dir/index.html" "$project_dir/app.js" "$project_dir/style.css" \
  "$package_dir/opt/live-download/"
install -m 0644 "$project_dir/packaging/live-download.desktop" \
  "$package_dir/usr/share/applications/live-download.desktop"
install -m 0644 "$project_dir/packaging/live-download.svg" \
  "$package_dir/usr/share/icons/hicolor/scalable/apps/live-download.svg"
cat > "$package_dir/usr/bin/live-download" <<'LAUNCHER'
#!/bin/sh
exec python3 /opt/live-download/desktop.py "$@"
LAUNCHER
chmod 0755 "$package_dir/usr/bin/live-download"
cat > "$package_dir/DEBIAN/control" <<'CONTROL'
Package: live-download
Version: 0.2.0
Section: net
Priority: optional
Architecture: all
Depends: python3, python3-tk, xdg-utils
Maintainer: Live Download contributors
Description: Native Linux download app with Android companion
 Monitor Steam and resumable HTTP downloads in a desktop window, with
 optional Android pairing over a private local network.
CONTROL
dpkg-deb --build --root-owner-group "$package_dir" "$output_dir/live-download_0.2.0_all.deb"
printf 'Built %s\n' "$output_dir/live-download_0.2.0_all.deb"
