#!/usr/bin/env bash
# Собирает Linux tar.gz и, если доступен rpmbuild, RPM-пакет.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
VERSION="${VERSION:-1.1.5}"
NAME="PhotoSorter-$VERSION"
BUILD="$ROOT/build/$NAME"
RELEASE="$ROOT/release"
rm -rf "$BUILD"
mkdir -p "$BUILD" "$RELEASE"

cd "$ROOT"
cp -a *.py README.md LICENSE CHANGELOG.md SECURITY.md CONTRIBUTING.md CODE_OF_CONDUCT.md requirements.txt pyproject.toml assets "$BUILD/"
cp -a packaging/photo-sorter packaging/photo-sorter.desktop "$BUILD/"
find "$BUILD" -type f -exec chmod 644 {} +
chmod 755 "$BUILD/photo-sorter"

TAR="$RELEASE/$NAME-linux-x64.tar.gz"
tar --owner=0 --group=0 --numeric-owner -czf "$TAR" -C "$ROOT/build" "$NAME"
echo "Linux tar: $TAR"

if command -v rpmbuild >/dev/null 2>&1; then
    build_rpm() {
        local top="$1"; shift
        rm -rf "$top"
        mkdir -p "$top"/{BUILD,BUILDROOT,RPMS,SOURCES,SPECS,SRPMS}
        cp "$TAR" "$top/SOURCES/"
        sed "s/^Version:.*/Version: $VERSION/" \
            "$ROOT/packaging/rpm/photo-sorter.spec" \
            > "$top/SPECS/photo-sorter.spec"
        rpmbuild -bb "$top/SPECS/photo-sorter.spec" --define "_topdir $top" "$@"
        local rpm
        rpm=$(find "$top/RPMS" -name '*.rpm' -type f | head -n 1)
        if [ -n "$rpm" ]; then
            cp "$rpm" "$RELEASE/"
            echo "RPM: $RELEASE/$(basename "$rpm")"
        fi
    }
    # Основной пакет (Fedora/openSUSE) и отдельный вариант для ALT Linux
    # с зависимостями python3-module-*.
    build_rpm "$ROOT/build/rpm"
    build_rpm "$ROOT/build/rpm-alt" --define "alt_deps 1" --define "dist .alt"
else
    echo "rpmbuild not found: RPM skipped (install rpm and rerun)" >&2
fi

cd "$RELEASE"
sha256sum "PhotoSorter-$VERSION-linux-x64.tar.gz" > "PhotoSorter-$VERSION-linux-x64.tar.gz.sha256"
for f in *.rpm; do
    [ -e "$f" ] && sha256sum "$f" > "$f.sha256"
done
ls -lh "$RELEASE"
