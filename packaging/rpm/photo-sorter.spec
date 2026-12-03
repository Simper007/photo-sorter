Name:           photo-sorter
Version:        1.1.0
Release:        1%{?dist}
Summary:        Photo archive reviewer with quarantine and undo
License:        MIT
URL:            https://github.com/your-org/photo-sorter
Source0:        PhotoSorter-%{version}-linux-x64.tar.gz
BuildArch:      x86_64
%global debug_package %{nil}

# Имена зависимостей различаются в дистрибутивах. Для ALT Linux пакет
# собирается с --define "alt_deps 1" --define "dist .alt"
# (см. packaging/build_linux.sh). При сборке на самом ALT Linux достаточно
# макроса altlinux или vendor == altlinux.
%global is_alt 0
%if 0%{?alt_deps}
%global is_alt 1
%endif
%if 0%{?altlinux_deps}
%global is_alt 1
%endif
%if 0%{?altlinux}
%global is_alt 1
%endif
%if "%{?_vendor}" == "altlinux"
%global is_alt 1
%endif

%if 0%{?suse_version}
Requires:       python3 >= 3.10
Requires:       python3-Pillow
Requires:       python3-numpy
Recommends:     python3-pillow-heif
Recommends:     ffmpeg
%else
%if %{is_alt}
Requires:       python3 >= 3.10
Requires:       python3-module-Pillow
Requires:       python3-module-numpy
Recommends:     python3-module-pi-heif
Recommends:     python3-module-pillow-heif
Recommends:     ffmpeg
%else
Requires:       python3 >= 3.10
Requires:       python3-pillow
Requires:       python3-numpy
Recommends:     python3-pillow-heif
Recommends:     python3-imageio-ffmpeg
Recommends:     ffmpeg
%endif
%endif

%description
Photo Sorter is a local browser application for reviewing a photo archive.
It finds duplicates, bursts, blurry, dark and corrupted shots, old screenshots,
artwork and photos of documents. Selected files are moved to a reversible
quarantine; nothing is deleted automatically. The UI supports Russian and
English, per-section selection, autosave, TXT import/export, sorting and undo.

%prep
%setup -q -n PhotoSorter-%{version}

%build
# Python source package: nothing to compile.

%install
rm -rf %{buildroot}
install -d %{buildroot}/opt/photo-sorter
cp -a *.py README.md LICENSE CHANGELOG.md SECURITY.md CONTRIBUTING.md \
      CODE_OF_CONDUCT.md requirements.txt pyproject.toml assets \
      %{buildroot}/opt/photo-sorter/
install -Dm755 photo-sorter %{buildroot}/opt/photo-sorter/photo-sorter
install -Dm644 photo-sorter.desktop \
      %{buildroot}%{_datadir}/applications/photo-sorter.desktop
install -Dm644 assets/icon.png \
      %{buildroot}%{_datadir}/icons/hicolor/512x512/apps/photo-sorter.png
install -d %{buildroot}%{_bindir}
ln -s ../../opt/photo-sorter/photo-sorter %{buildroot}%{_bindir}/photo-sorter

%post
update-desktop-database %{_datadir}/applications >/dev/null 2>&1 || :

%files
/opt/photo-sorter
%{_bindir}/photo-sorter
%{_datadir}/applications/photo-sorter.desktop
%{_datadir}/icons/hicolor/512x512/apps/photo-sorter.png

%changelog
* Thu Dec 03 2026 Photo Sorter contributors - 1.1.5-1
- Security policy, contribution guide and code of conduct.
- Reject cross-origin requests to the local API.
* Wed Dec 02 2026 Photo Sorter contributors - 1.1.4-1
- Photo viewer: quarantine toggle, rotate buttons, redo-copy modes, hotkeys.
- Video viewer: prev/next navigation and quarantine toggle.
* Tue Dec 01 2026 Photo Sorter contributors - 1.1.3-1
- Photo viewer compare actions, paged remaining photos, video dedupe.
- ALT Linux RPM variant with python3-module-* dependencies.
* Tue Dec 01 2026 Photo Sorter contributors - 1.1.2-2
- Separate ALT Linux RPM with python3-module-* dependency names.
* Thu Nov 26 2026 Photo Sorter contributors - 1.1.0-1
- Text presets, auto quarantine, empty folders, permanent purge.
- Artwork/text categories, photo enhancement, RU/EN UI.
- Faster thumbnail generation and manifest caching.
