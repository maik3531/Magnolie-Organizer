%global magnolie_distro @MAGNOLIE_DISTRO@

%if "%{magnolie_distro}" == "fedora"
%global magnolie_deps gtk3 python3-gobject python3-cryptography webkit2gtk4.1
%global magnolie_build_deps python3-pytest
%else
%if "%{magnolie_distro}" == "opensuse"
%global magnolie_deps gtk3 python3-gobject python3-gobject-Gdk python3-cryptography typelib-1_0-WebKit2-4_1
%global magnolie_build_deps python3-pytest
%else
%if "%{magnolie_distro}" == "mageia"
%global magnolie_deps gtk+3.0 python3-gobject python3-cryptography webkit2gtk4.1
%global magnolie_build_deps python3-pytest
%else
%if "%{magnolie_distro}" == "openmandriva"
%global magnolie_deps gtk+3.0 python-gobject3 python-cryptography %{_lib}webkit2gtk4.1_0 %{_lib}webkit2gtk-gir4.1
%global magnolie_build_deps python-pytest
%else
%if "%{magnolie_distro}" == "pclinuxos"
%global magnolie_deps gtk+3.0 python3-gobject python3-cryptography webkit2gtk4.1
%global magnolie_build_deps python3-pytest
%else
%if "%{magnolie_distro}" == "rosa"
%global magnolie_deps gtk+3.0 python3-gobject python3-cryptography webkit2gtk4.1 %{_lib}webkit2-gir4.1
%global magnolie_build_deps python3-pytest
%else
%{error:Unpinned or unsupported Magnolie RPM distro profile}
%endif
%endif
%endif
%endif
%endif
%endif

Name:           magnolie-handbuch
Version:        2.0.30
Release:        1%{?dist}
Summary:        Illustrated user handbook for Magnolie Organizer

License:        GPL-3.0-or-later AND OFL-1.1 AND BSD-3-Clause AND MIT AND Apache-2.0 AND LGPL-2.1-or-later AND PSF-2.0 AND LicenseRef-Bitstream-Vera AND LicenseRef-Magnolie-protected-assets
URL:            https://github.com/maik3531/Magnolie-Organizer
Source0:        %{name}-%{version}.tar.xz
BuildArch:      noarch
Provides:       magnolie-rpm-profile(%{magnolie_distro}) = %{version}-%{release}

BuildRequires:  /usr/bin/desktop-file-validate
BuildRequires:  /usr/bin/msgfmt
BuildRequires:  /usr/bin/node
BuildRequires:  /usr/bin/python3
BuildRequires:  /usr/bin/pdftotext
BuildRequires:  /usr/bin/pdftoppm
BuildRequires:  %{magnolie_build_deps}
BuildRequires:  %{magnolie_deps}
BuildRequires:  python3dist(cffi)
BuildRequires:  python3dist(pillow) >= 9.0.1
Requires:       /usr/bin/python3
Requires:       python(abi) >= 3.10
Requires:       python3dist(cffi)
Requires:       python3dist(pillow) >= 9.0.1
Requires:       python3dist(brotli)
Requires:       /usr/bin/xgettext
Requires:       %{magnolie_deps}
Recommends:     magnolie-organizer >= 2.0.0

%description
Magnolie Handbook is the illustrated, searchable and printable user guide for
Magnolie Organizer. It includes nineteen translated editions and can also be
used independently from the organizer package.

%prep
%autosetup

%build
set -eu
/usr/bin/python3 -B werkzeuge/kataloge_bauen.py --check-languages
test -f bin/pdf-runtime/runtime-manifest.json
while read -r language; do
    test -n "$language" || continue
    mkdir -p "locale/$language/LC_MESSAGES" web/i18n
    /usr/bin/python3 werkzeuge/katalog_pruefen.py \
        po/magnolie-handbuch.pot "po/$language.po"
    msgfmt --check --check-format \
        -o "locale/$language/LC_MESSAGES/%{name}.mo" "po/$language.po"
    /usr/bin/python3 werkzeuge/po_zu_js.py \
        "$language" "po/$language.po" "web/i18n/$language.js"
done < po/LINGUAS
/usr/bin/python3 werkzeuge/po_zu_js.py en po/english/protected.po web/i18n/en.js

%check
set -eu
/usr/bin/python3 -m py_compile bin/%{name} bin/magnolie_crash.py bin/magnolie_asset.py bin/magnolie_print_*.py werkzeuge/*.py pruefungen/*.py
test "$(find locale -name '%{name}.mo' -type f | wc -l)" -eq 19
test "$(find web/i18n -name '*.js' -type f | wc -l)" -eq 20
for script in web/*.js web/i18n/*.js; do
    node --check "$script"
done
/usr/bin/python3 pruefungen/druck_test.py --cli-only
/usr/bin/python3 -m pytest -q pruefungen/test_asset_container.py pruefungen/test_source_packaging.py pruefungen/test_package_catalogs.py
PYTHONPATH=bin/pdf-runtime PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 -B -m pytest -q pruefungen/test_print_pdf.py pruefungen/test_pdf_runtime.py pruefungen/test_pillow_compat.py
desktop-file-validate magnolie-handbuch.desktop
# The real binary/SRPM readback runs after rpmbuild in rpm_bauen.sh.
# Never nest a second RPM build within the spec's check phase.
/usr/bin/python3 -m pytest -q pruefungen/test_rpm_package_catalogs.py -k 'not test_real_synthetic_rpm_pairs'

%install
install -Dpm 0755 bin/%{name} %{buildroot}%{_bindir}/%{name}
install -Dpm 0644 bin/magnolie_crash.py %{buildroot}%{_prefix}/lib/%{name}/magnolie_crash.py
install -Dpm 0644 bin/magnolie_asset.py %{buildroot}%{_prefix}/lib/%{name}/magnolie_asset.py
install -pm 0644 bin/magnolie_print_*.py bin/pdf-runtime-lock.json %{buildroot}%{_prefix}/lib/%{name}/
cp -a bin/pdf-runtime %{buildroot}%{_prefix}/lib/%{name}/
install -d %{buildroot}%{_datadir}/%{name}/web/i18n
install -pm 0644 web/index.html web/stil.css web/inhalt.js web/platform.js web/handbuch.js \
    web/qr-dialog.css web/qr-dialog.js web/qr-decoder.js web/qr-decoder-LICENSE.txt \
    web/i18n.js web/i18n-start.js web/i18n-markers.js web/mobile-downloads.js web/mobile-downloads.json web/version.json \
    web/*.png web/*.jpg web/*.mga web/maik-walter-FOTO-NUTZUNG.txt \
    %{buildroot}%{_datadir}/%{name}/web/
cp -a web/schriften %{buildroot}%{_datadir}/%{name}/web/
install -pm 0644 web/i18n/*.js %{buildroot}%{_datadir}/%{name}/web/i18n/
install -Dpm 0644 werkzeuge/pot_erzeugen.py \
    %{buildroot}%{_datadir}/%{name}/werkzeuge/pot_erzeugen.py
install -Dpm 0644 werkzeuge/handbook_data.js \
    %{buildroot}%{_datadir}/%{name}/werkzeuge/handbook_data.js
while read -r language; do
    test -n "$language" || continue
    install -Dpm 0644 "locale/$language/LC_MESSAGES/%{name}.mo" \
        "%{buildroot}%{_datadir}/locale/$language/LC_MESSAGES/%{name}.mo"
done < po/LINGUAS
install -Dpm 0644 magnolie-handbuch.desktop \
    %{buildroot}%{_datadir}/applications/magnolie-handbuch.desktop
install -Dpm 0644 symbole/magnolie-handbuch.svg \
    %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/magnolie-handbuch.svg
for size in 48 64 128 256; do
    install -Dpm 0644 "symbole/${size}x${size}/magnolie-handbuch.png" \
        "%{buildroot}%{_datadir}/icons/hicolor/${size}x${size}/apps/magnolie-handbuch.png"
done
install -Dpm 0644 man/magnolie-handbuch.1 \
    %{buildroot}%{_mandir}/man1/magnolie-handbuch.1
while read -r language; do
    test ! -f "man/$language/magnolie-handbuch.1" || \
        install -Dpm 0644 "man/$language/magnolie-handbuch.1" \
            "%{buildroot}%{_mandir}/$language/man1/magnolie-handbuch.1"
done < po/LINGUAS
%find_lang %{name}

%files -f %{name}.lang
%license debian/copyright web/maik-walter-FOTO-NUTZUNG.txt PROTECTED-ASSETS-LICENSE.txt
%doc LIESMICH.md
%{_bindir}/%{name}
%dir %{_prefix}/lib/%{name}
%{_prefix}/lib/%{name}/magnolie_crash.py
%{_prefix}/lib/%{name}/magnolie_asset.py
%{_prefix}/lib/%{name}/magnolie_print_*.py
%{_prefix}/lib/%{name}/pdf-runtime-lock.json
%{_prefix}/lib/%{name}/pdf-runtime/
%{_datadir}/%{name}/
%{_datadir}/applications/magnolie-handbuch.desktop
%{_datadir}/icons/hicolor/*/apps/magnolie-handbuch.*
%{_mandir}/man1/magnolie-handbuch.1*
%{_mandir}/*/man1/magnolie-handbuch.1*

%changelog
* Mon Sep 07 2026 Maik Walter <maik3531@gmail.com> - 2.0.18-1
- Update the complete multilingual handbook for Organizer 2.0.18.
- Keep Magnolie Notes unchanged at 1.0.13.

* Wed Sep 02 2026 Maik Walter <maik3531@gmail.com> - 2.0.17-1
- Update release and format information for Organizer 2.0.17 and Notes 1.0.13.

* Tue Sep 01 2026 Maik Walter <maik3531@gmail.com> - 2.0.16-1
- Update release information for Organizer 2.0.16 and Notes 1.0.12.

* Tue Sep 01 2026 Maik Walter <maik3531@gmail.com> - 2.0.15-1
- Update release information for Organizer 2.0.15 and Notes 1.0.11.

* Mon Aug 31 2026 Maik Walter <maik3531@gmail.com> - 2.0.14-1
- Update and protect the complete multilingual handbook for Organizer 2.0.14.

* Sun Aug 30 2026 Maik Walter <maik3531@gmail.com> - 2.0.13-1
- Update release metadata for Magnolie Organizer 2.0.13.

* Sat Aug 29 2026 Maik Walter <maik3531@gmail.com> - 2.0.11-1
- Update the complete multilingual handbook for Organizer 2.0.11 and Notes 1.0.9.
- Cover the complete package and 2.0.10 upgrade validation.

* Sat Aug 29 2026 Maik Walter <maik3531@gmail.com> - 2.0.10-1
- Installiert den Absturzmelder in einem privaten Handbuchpfad.

* Sat Aug 29 2026 Maik Walter <maik3531@gmail.com> - 2.0.9-1
- Update the complete manually maintained multilingual handbook for Organizer
  2.0.9 and Notes 1.0.9, including all new features.

* Thu Aug 27 2026 Maik Walter <maik3531@gmail.com> - 2.0.8-1
- Update the multilingual handbook for Organizer 2.0.8 and Notes 1.0.8.

* Thu Aug 27 2026 Maik Walter <maik3531@gmail.com> - 2.0.7-1
- Update the multilingual handbook for Organizer 2.0.7 and Notes 1.0.7.

* Wed Aug 26 2026 Maik Walter <maik3531@gmail.com> - 2.0.6-1
- Update the complete multilingual handbook and platform copies for Organizer 2.0.6.

* Wed Aug 26 2026 Maik Walter <maik3531@gmail.com> - 2.0.5-1
- Update the complete multilingual handbook for Magnolie Organizer 2.0.5.
- Add standalone localized Windows handbook variants.

* Mon Aug 24 2026 Maik Walter <maik3531@gmail.com> - 2.0.4-1
- Ship the complete handbook for Organizer 2.0.4
- Update all localized package examples, catalogs and platform copies

* Mon Aug 24 2026 Maik Walter <maik3531@gmail.com> - 2.0.3-1
- Ship the complete 154-page handbook for Organizer 2.0.3
- Update all localized package examples and platform copies

* Sat Aug 22 2026 Maik Walter <maik3531@gmail.com> - 2.0.2-1
- Keep resizing responsive while repaginating the handbook
- Build and verify the handbook as an independent Fedora package

* Fri Aug 21 2026 Maik Walter <maik3531@gmail.com> - 2.0.1-1
- Package the illustrated handbook separately for Fedora
