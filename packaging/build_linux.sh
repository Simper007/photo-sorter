#!/usr/bin/env bash
# Собирает Linux tar.gz и, если доступен rpmbuild, RPM-пакет.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
VERSION="${VERSION:-1.1.2}"
NAME="PhotoSorter-$VERSION"
BUILD="$ROOT/build/$NAME"
RELEASE="$ROOT/release"
rm -rf "$BUILD"
mkdir -p "$BUILD" "$RELEASE"

cd "$ROOT"
cp -a *.py README.md LICENSE CHANGELOG.md requirements.txt pyproject.toml assets "$BUILD/"
cp -a packaging/photo-sorter packaging/photo-sorter.desktop "$BUILD/"
chmod +x "$BUILD/photo-sorter"

TAR="$RELEASE/$NAME-linux-x64.tar.gz"
tar --owner=0 --group=0 --numeric-owner -czf "$TAR" -C "$ROOT/build" "$NAME"
echo "Linux tar: $TAR"

if command -v rpmbuild >/dev/null 2>&1; then
    TOP="$ROOT/build/rpm"
    rm -rf "$TOP"
    mkdir -p "$TOP"/{BUILD,BUILDROOT,RPMS,SOURCES,SPECS,SRPMS}
    cp "$TAR" "$TOP/SOURCES/"
    sed "s/^Version:.*/Version: $VERSION/" packaging/rpm/photo-sorter.spec > "$TOP/SPECS/photo-sorter.spec"
    rpmbuild -bb "$TOP/SPECS/photo-sorter.spec" --define "_topdir $TOP"
    RPM=$(find "$TOP/RPMS" -name '*.rpm' -type f | head -n 1)
    if [ -n "$RPM" ]; then
        cp "$RPM" "$RELEASE/"
        echo "RPM: $RELEASE/$(basename "$RPM")"
    fi
else
    echo "rpmbuild not found: RPM skipped (install rpm and rerun)" >&2
fi

cd "$RELEASE"
sha256sum "PhotoSorter-$VERSION-linux-x64.tar.gz" > "PhotoSorter-$VERSION-linux-x64.tar.gz.sha256"
for f in *.rpm; do
    [ -e "$f" ] && sha256sum "$f" > "$f.sha256"
done
ls -lh "$RELEASE"
