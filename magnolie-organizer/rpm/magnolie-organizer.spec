%global magnolie_distro @MAGNOLIE_DISTRO@

%if "%{magnolie_distro}" == "fedora"
%global magnolie_deps gtk3 python3-gobject python3-cryptography python3-phonenumbers python3-pyOpenSSL python3-qrcode python3-zeroconf webkit2gtk4.1 libnotify
%global magnolie_build_deps python3-pytest
%else
%if "%{magnolie_distro}" == "opensuse"
%global magnolie_deps gtk3 python3-gobject python3-gobject-Gdk python3-cryptography python3-phonenumbers python3-pyOpenSSL python3-qrcode python3-zeroconf typelib-1_0-WebKit2-4_1 typelib-1_0-Notify-0_7
%global magnolie_build_deps python3-pytest
%else
%if "%{magnolie_distro}" == "mageia"
%global magnolie_deps gtk+3.0 python3-gobject python3-cryptography python3-phonenumbers python3-openssl python3-qrcode python3-zeroconf webkit2gtk4.1 %{_lib}notify-gir0.7
%global magnolie_build_deps python3-pytest
%else
%if "%{magnolie_distro}" == "openmandriva"
%global magnolie_deps gtk+3.0 python-gobject3 python-cryptography python-phonenumbers python-pyopenssl python-qrcode python-zeroconf %{_lib}webkit2gtk4.1_0 %{_lib}webkit2gtk-gir4.1 %{_lib}notify-gir0.7
%global magnolie_build_deps python-pytest
%else
%if "%{magnolie_distro}" == "pclinuxos"
%global magnolie_deps gtk+3.0 python3-gobject python3-cryptography python3-phonenumbers python3-openssl python3-qrcode python3-zeroconf webkit2gtk4.1 %{_lib}notify-gir0.7
%global magnolie_build_deps python3-pytest
%else
%if "%{magnolie_distro}" == "rosa"
%global magnolie_deps gtk+3.0 python3-gobject python3-cryptography python3-phonenumbers python3-OpenSSL python3-qrcode python3-zeroconf webkit2gtk4.1 %{_lib}webkit2-gir4.1 %{_lib}notify-gir0.7
%global magnolie_build_deps python3-pytest
%else
%{error:Unpinned or unsupported Magnolie RPM distro profile}
%endif
%endif
%endif
%endif
%endif
%endif

Name:           magnolie-organizer
Version:        2.0.30
Release:        1%{?dist}
Summary:        Personal organizer with a classic paper appearance

License:        GPL-3.0-or-later AND CC0-1.0 AND Apache-2.0 AND LicenseRef-Magnolie-protected-assets
URL:            https://gitlab.com/maik3531/mint-forgs
Source0:        %{name}-%{version}.tar.xz
BuildArch:      noarch
Provides:       magnolie-rpm-profile(%{magnolie_distro}) = %{version}-%{release}

BuildRequires:  /usr/bin/appstreamcli
BuildRequires:  /usr/bin/desktop-file-validate
BuildRequires:  /usr/bin/msgfmt
BuildRequires:  /usr/bin/node
BuildRequires:  /usr/bin/python3
BuildRequires:  python(abi) >= 3.9
BuildRequires:  /usr/share/zoneinfo/Europe/Berlin
BuildRequires:  /usr/bin/xdg-open
BuildRequires:  %{magnolie_build_deps}
BuildRequires:  %{magnolie_deps}
Requires:       /usr/bin/python3
Requires:       /usr/bin/xgettext
Requires:       python(abi) >= 3.9
Requires:       /usr/share/zoneinfo/Europe/Berlin
Requires:       /usr/bin/xdg-open
Requires:       %{magnolie_deps}
Requires:       libfakekey.so.0()(64bit)
Suggests:       magnolie-organizer-kde
Recommends:     /usr/bin/sshfs
Recommends:     /usr/bin/pactl

%description
Magnolie Organizer combines a calendar, contacts, tasks, notes,
anniversaries, and printable planners in an interface styled like a classic
paper organizer. Data is stored locally. Optional Evolution Data Server
integration and encrypted Magnolienbaum sharing are available.

%prep
%autosetup

%build
set -eu
/usr/bin/python3 -I -B werkzeuge/zeitzonen_erzeugen.py
while read -r language; do
    test -n "$language" || continue
    mkdir -p "locale/$language/LC_MESSAGES" web/i18n
    msgfmt --check --check-format \
        -o "locale/$language/LC_MESSAGES/%{name}.mo" "po/$language.po"
    /usr/bin/python3 werkzeuge/po_zu_js.py \
        "$language" "po/$language.po" "web/i18n/$language.js"
done < po/LINGUAS
/usr/bin/python3 werkzeuge/klang.py klang/erinnerung.wav

%check
set -eu
/usr/bin/python3 -B -m pytest -q -p no:cacheprovider pruefungen/test_normative_timezone_recipe.py
/usr/bin/python3 -m py_compile bin/magnolie_places.py bin/magnolie_place_preferences.py bin/magnolie_place_host.py bin/magnolie_place_bridge.py
/usr/bin/python3 -m py_compile bin/%{name} bin/magnolie_telefon.py bin/magnolie_phone_region.py bin/magnolie_phone_contacts.py bin/magnolie_kdeconnect.py bin/magnolie_hintergrund.py bin/magnolie_personal_sync.py bin/magnolie_nextcloud.py bin/magnolie_cloud_backup.py bin/magnolie_akonadi.py bin/magnolie_crash.py bin/magnolie_asset.py bin/magnolie_setup_state.py bin/magnolie_setup_ui.py bin/magnolie_holiday_catalog.py bin/magnolie_holiday_catalog_data.py bin/magnolie_recurrence.py werkzeuge/*.py pruefungen/*.py
while read -r language; do
    test -n "$language" || continue
    /usr/bin/python3 werkzeuge/katalog_pruefen.py \
        po/magnolie-organizer.pot "po/$language.po"
    test -s "locale/$language/LC_MESSAGES/%{name}.mo"
    test -s "web/i18n/$language.js"
done < po/LINGUAS
/usr/bin/python3 -m pytest -q pruefungen/test_locale_completeness.py
/usr/bin/python3 -B -m pytest -q -p no:cacheprovider pruefungen/test_organizer_resource_inventory.py pruefungen/test_rpm_start_scripts.py
test "$(wc -l < po/LINGUAS)" -eq 19
test "$(find locale -name '%{name}.mo' -type f | wc -l)" -eq 19
test "$(find web/i18n -name '*.js' -type f | wc -l)" -eq 19
test -s klang/erinnerung.wav

test_root="$(pwd)/.rpm-check"
rm -rf "$test_root"
mkdir -p "$test_root/data" "$test_root/config" "$test_root/cache"
trap 'rm -rf "$test_root"' EXIT
export DISPLAY= WAYLAND_DISPLAY= TZ=Europe/Berlin
export XDG_DATA_HOME="$test_root/data" XDG_CONFIG_HOME="$test_root/config"
export XDG_CACHE_HOME="$test_root/cache"
/usr/bin/python3 pruefungen/test_parser.py
/usr/bin/python3 pruefungen/test_import_export_vertrag.py
/usr/bin/python3 pruefungen/test_gesamtarchiv.py
/usr/bin/python3 pruefungen/test_telefon.py
/usr/bin/python3 -m pytest -q pruefungen/test_kdeconnect.py pruefungen/test_kde_digitizer_reconnect.py
/usr/bin/python3 -m pytest -q pruefungen/test_eds_adressbuch_sync.py
/usr/bin/python3 pruefungen/test_wiederherstellungsjournal.py
/usr/bin/python3 -I -B pruefungen/test_places.py
/usr/bin/python3 -I -B pruefungen/test_places_process.py
/usr/bin/python3 -I -B pruefungen/test_place_preferences.py
/usr/bin/python3 -I -B pruefungen/test_place_host.py
/usr/bin/python3 -I -B pruefungen/test_place_bridge.py
/usr/bin/python3 pruefungen/test_paketinhalt.py
/usr/bin/python3 -m pytest -q pruefungen/test_personal_sync.py
/usr/bin/python3 -m pytest -q pruefungen/test_nextcloud.py
/usr/bin/python3 -m pytest -q pruefungen/test_crash_reports.py
/usr/bin/python3 -m pytest -q pruefungen/test_hintergrunddienst.py
/usr/bin/python3 pruefungen/test_asset_container.py
/usr/bin/python3 -m pytest -q pruefungen/test_ersteinrichtung.py
/usr/bin/python3 -m pytest -q pruefungen/test_optionale_kontaktquellen.py
/usr/bin/python3 -m pytest -q pruefungen/test_phone_region.py
/usr/bin/python3 -m pytest -q pruefungen/test_thunderbird_contacts.py pruefungen/test_release_signatur.py pruefungen/test_release_packaging.py pruefungen/test_feature_packaging.py
/usr/bin/python3 -m pytest -q pruefungen/test_recurrence.py pruefungen/test_recurrence_oracle.py pruefungen/test_recurrence_integration.py pruefungen/test_recurrence_timezones.py pruefungen/test_runtime_packaging.py
/usr/bin/python3 -B pruefungen/run_background_reliability.py
/usr/bin/python3 -B -m pytest -q pruefungen/test_letter_layout.py pruefungen/test_pot_source_coverage.py

desktop-file-validate magnolie-organizer.desktop
appstreamcli validate --no-net \
    magnolie-organizer.appdata.xml

for script in web/*.js web/i18n/*.js; do
    node --check "$script"
done

%install
install -Dpm 0755 bin/%{name} %{buildroot}%{_bindir}/%{name}
install -Dpm 0644 bin/magnolie_telefon.py %{buildroot}%{_bindir}/magnolie_telefon.py
install -Dpm 0644 bin/magnolie_anruf_audio.py %{buildroot}%{_bindir}/magnolie_anruf_audio.py
install -Dpm 0644 bin/magnolie_kdeconnect.py %{buildroot}%{_bindir}/magnolie_kdeconnect.py
install -Dpm 0644 bin/magnolie_digitizer.py %{buildroot}%{_bindir}/magnolie_digitizer.py
install -Dpm 0644 bin/magnolie_hintergrund.py %{buildroot}%{_bindir}/magnolie_hintergrund.py
install -Dpm 0644 bin/magnolie_personal_sync.py %{buildroot}%{_bindir}/magnolie_personal_sync.py
install -Dpm 0644 bin/magnolie_time_sync.py %{buildroot}%{_bindir}/magnolie_time_sync.py
install -Dpm 0644 bin/magnolie_time_control.py %{buildroot}%{_bindir}/magnolie_time_control.py
install -Dpm 0644 bin/magnolie_call_actors.py %{buildroot}%{_bindir}/magnolie_call_actors.py
install -Dpm 0644 bin/magnolie_cycle.py %{buildroot}%{_bindir}/magnolie_cycle.py
install -Dpm 0644 bin/magnolie_nextcloud.py %{buildroot}%{_bindir}/magnolie_nextcloud.py
install -Dpm 0644 bin/magnolie_cloud_backup.py %{buildroot}%{_bindir}/magnolie_cloud_backup.py
install -Dpm 0644 bin/magnolie_akonadi.py %{buildroot}%{_bindir}/magnolie_akonadi.py
install -Dpm 0644 bin/magnolie_crash.py %{buildroot}%{_bindir}/magnolie_crash.py
install -Dpm 0644 bin/magnolie_asset.py %{buildroot}%{_bindir}/magnolie_asset.py
install -Dpm 0644 bin/magnolie_mcp.py %{buildroot}%{_bindir}/magnolie_mcp.py
install -Dpm 0644 bin/magnolie_calendar_dedup.py %{buildroot}%{_bindir}/magnolie_calendar_dedup.py
install -Dpm 0644 bin/magnolie_content_scope.py %{buildroot}%{_bindir}/magnolie_content_scope.py
install -Dpm 0644 bin/magnolie_personal_actor.py %{buildroot}%{_bindir}/magnolie_personal_actor.py
install -Dpm 0644 bin/magnolie_personal_actor_store.py %{buildroot}%{_bindir}/magnolie_personal_actor_store.py
install -Dpm 0644 bin/magnolie_personal_actor_completion.py %{buildroot}%{_bindir}/magnolie_personal_actor_completion.py
install -Dpm 0644 bin/magnolie_native_book_json.py %{buildroot}%{_bindir}/magnolie_native_book_json.py
install -Dpm 0644 bin/magnolie_contact_source_book.py %{buildroot}%{_bindir}/magnolie_contact_source_book.py
install -Dpm 0644 bin/magnolie_contact_source_dav.py %{buildroot}%{_bindir}/magnolie_contact_source_dav.py
install -Dpm 0644 bin/magnolie_contact_source_authority.py %{buildroot}%{_bindir}/magnolie_contact_source_authority.py
install -Dpm 0644 bin/magnolie_contact_book_save_chain.py %{buildroot}%{_bindir}/magnolie_contact_book_save_chain.py
install -Dpm 0644 bin/magnolie_contact_notes_return.py %{buildroot}%{_bindir}/magnolie_contact_notes_return.py
install -Dpm 0644 bin/magnolie_contact_notes_consent.py %{buildroot}%{_bindir}/magnolie_contact_notes_consent.py
install -Dpm 0644 bin/magnolie_contact_notes_controller.py %{buildroot}%{_bindir}/magnolie_contact_notes_controller.py
install -Dpm 0644 bin/magnolie_contact_notes_setup.py %{buildroot}%{_bindir}/magnolie_contact_notes_setup.py
install -Dpm 0644 bin/magnolie_contact_notes_key.py %{buildroot}%{_bindir}/magnolie_contact_notes_key.py
install -Dpm 0644 bin/magnolie_contact_notes_ui.py %{buildroot}%{_bindir}/magnolie_contact_notes_ui.py
install -Dpm 0644 bin/magnolie_phone_screen_window.py %{buildroot}%{_bindir}/magnolie_phone_screen_window.py
install -Dpm 0644 bin/magnolie_phone_screen_transport.py %{buildroot}%{_bindir}/magnolie_phone_screen_transport.py
install -Dpm 0644 bin/magnolie_phone_screen_control.py %{buildroot}%{_bindir}/magnolie_phone_screen_control.py
install -Dpm 0644 bin/magnolie_phone_screen_local.py %{buildroot}%{_bindir}/magnolie_phone_screen_local.py
install -Dpm 0644 bin/magnolie_desktop_screen_admission.py %{buildroot}%{_bindir}/magnolie_desktop_screen_admission.py
install -Dpm 0644 bin/magnolie_desktop_screen_attempt.py %{buildroot}%{_bindir}/magnolie_desktop_screen_attempt.py
install -Dpm 0644 bin/magnolie_desktop_screen_capture.py %{buildroot}%{_bindir}/magnolie_desktop_screen_capture.py
install -Dpm 0644 bin/magnolie_desktop_screen_cast.py %{buildroot}%{_bindir}/magnolie_desktop_screen_cast.py
install -Dpm 0644 bin/magnolie_desktop_screen_control.py %{buildroot}%{_bindir}/magnolie_desktop_screen_control.py
install -Dpm 0644 bin/magnolie_desktop_screen_dispatch.py %{buildroot}%{_bindir}/magnolie_desktop_screen_dispatch.py
install -Dpm 0644 bin/magnolie_desktop_screen_encode.py %{buildroot}%{_bindir}/magnolie_desktop_screen_encode.py
install -Dpm 0644 bin/magnolie_desktop_screen_observer.py %{buildroot}%{_bindir}/magnolie_desktop_screen_observer.py
install -Dpm 0644 bin/magnolie_desktop_screen_output.py %{buildroot}%{_bindir}/magnolie_desktop_screen_output.py
install -Dpm 0644 bin/magnolie_desktop_screen_portal.py %{buildroot}%{_bindir}/magnolie_desktop_screen_portal.py
install -Dpm 0644 bin/magnolie_desktop_screen_preflight.py %{buildroot}%{_bindir}/magnolie_desktop_screen_preflight.py
install -Dpm 0644 bin/magnolie_desktop_screen_run.py %{buildroot}%{_bindir}/magnolie_desktop_screen_run.py
install -Dpm 0644 bin/magnolie_desktop_screen_send.py %{buildroot}%{_bindir}/magnolie_desktop_screen_send.py
install -Dpm 0644 bin/magnolie_contact_notes_session.py %{buildroot}%{_bindir}/magnolie_contact_notes_session.py
install -Dpm 0644 bin/magnolie_contact_notes_setup_run.py %{buildroot}%{_bindir}/magnolie_contact_notes_setup_run.py
install -Dpm 0644 bin/magnolie_contact_notes_requests.py %{buildroot}%{_bindir}/magnolie_contact_notes_requests.py
install -Dpm 0644 bin/magnolie_personal_actor_decision_review.py %{buildroot}%{_bindir}/magnolie_personal_actor_decision_review.py
install -Dpm 0644 bin/magnolie_personal_actor_producer.py %{buildroot}%{_bindir}/magnolie_personal_actor_producer.py
install -Dpm 0644 bin/magnolie_personal_actor_projection.py %{buildroot}%{_bindir}/magnolie_personal_actor_projection.py
install -Dpm 0644 bin/magnolie_personal_actor_report_owner.py %{buildroot}%{_bindir}/magnolie_personal_actor_report_owner.py
install -Dpm 0644 bin/magnolie_personal_actor_restore_candidate.py %{buildroot}%{_bindir}/magnolie_personal_actor_restore_candidate.py
install -Dpm 0644 bin/magnolie_personal_actor_restore_source.py %{buildroot}%{_bindir}/magnolie_personal_actor_restore_source.py
install -Dpm 0644 bin/magnolie_personal_actor_target_evidence.py %{buildroot}%{_bindir}/magnolie_personal_actor_target_evidence.py
install -Dpm 0644 bin/magnolie_personal_actor_target_review.py %{buildroot}%{_bindir}/magnolie_personal_actor_target_review.py
install -Dpm 0644 bin/magnolie_personal_actor_writer.py %{buildroot}%{_bindir}/magnolie_personal_actor_writer.py
install -Dpm 0644 bin/magnolie_phone_ack.py %{buildroot}%{_bindir}/magnolie_phone_ack.py
install -Dpm 0644 bin/magnolie_drawing_svg.py %{buildroot}%{_bindir}/magnolie_drawing_svg.py
install -Dpm 0644 bin/magnolie_versand.py %{buildroot}%{_bindir}/magnolie_versand.py
install -Dpm 0644 bin/magnolie_kde_filesystem.py %{buildroot}%{_bindir}/magnolie_kde_filesystem.py
install -Dpm 0644 bin/magnolie_kde_transfer.py %{buildroot}%{_bindir}/magnolie_kde_transfer.py
install -Dpm 0644 bin/magnolie_optional_phone.py %{buildroot}%{_bindir}/magnolie_optional_phone.py
install -Dpm 0644 bin/magnolie_kde_input.py %{buildroot}%{_bindir}/magnolie_kde_input.py
install -Dpm 0644 bin/magnolie_kde_input_x11.py %{buildroot}%{_bindir}/magnolie_kde_input_x11.py
install -Dpm 0644 bin/magnolie_kde_media.py %{buildroot}%{_bindir}/magnolie_kde_media.py
install -Dpm 0644 bin/magnolie_kde_mpris.py %{buildroot}%{_bindir}/magnolie_kde_mpris.py
install -Dpm 0644 bin/magnolie_kde_volume.py %{buildroot}%{_bindir}/magnolie_kde_volume.py
install -Dpm 0644 bin/magnolie_timezone.py %{buildroot}%{_bindir}/magnolie_timezone.py
install -Dpm 0644 bin/magnolie_places.py %{buildroot}%{_bindir}/magnolie_places.py
install -Dpm 0644 bin/magnolie_place_preferences.py %{buildroot}%{_bindir}/magnolie_place_preferences.py
install -Dpm 0644 bin/magnolie_place_host.py %{buildroot}%{_bindir}/magnolie_place_host.py
install -Dpm 0644 bin/magnolie_place_bridge.py %{buildroot}%{_bindir}/magnolie_place_bridge.py
install -Dpm 0644 bin/magnolie_appimage_lifecycle.py %{buildroot}%{_bindir}/magnolie_appimage_lifecycle.py
install -Dpm 0644 bin/magnolie_office_profile.py %{buildroot}%{_bindir}/magnolie_office_profile.py
install -Dpm 0644 bin/magnolie_own_profile.py %{buildroot}%{_bindir}/magnolie_own_profile.py
install -Dpm 0644 bin/magnolie_pdf.py %{buildroot}%{_bindir}/magnolie_pdf.py
install -Dpm 0644 bin/magnolie_shared_sync.py %{buildroot}%{_bindir}/magnolie_shared_sync.py
install -Dpm 0644 bin/magnolie_social_profiles.py %{buildroot}%{_bindir}/magnolie_social_profiles.py
install -Dpm 0644 bin/magnolie_setup_state.py %{buildroot}%{_bindir}/magnolie_setup_state.py
install -Dpm 0644 bin/magnolie_setup_ui.py %{buildroot}%{_bindir}/magnolie_setup_ui.py
install -Dpm 0644 bin/magnolie_holiday_catalog.py %{buildroot}%{_bindir}/magnolie_holiday_catalog.py
install -Dpm 0644 bin/magnolie_holiday_catalog_data.py %{buildroot}%{_bindir}/magnolie_holiday_catalog_data.py
install -Dpm 0644 bin/magnolie_phone_region.py %{buildroot}%{_bindir}/magnolie_phone_region.py
install -Dpm 0644 bin/magnolie_phone_contacts.py %{buildroot}%{_bindir}/magnolie_phone_contacts.py
install -Dpm 0644 bin/magnolie_recurrence.py %{buildroot}%{_bindir}/magnolie_recurrence.py
install -Dpm 0644 bin/magnolie_country_flags.py %{buildroot}%{_bindir}/magnolie_country_flags.py
install -Dpm 0644 bin/magnolie_or6.py %{buildroot}%{_bindir}/magnolie_or6.py

install -d %{buildroot}%{_datadir}/%{name}/web/i18n
install -d %{buildroot}%{_datadir}/%{name}/web/timezones
install -pm 0644 web/timezones/tzdb-2026egtz.json web/timezones/provenance.json web/timezones/LICENSE-tzdb.txt %{buildroot}%{_datadir}/%{name}/web/timezones/
printf '{"version":"%{version}"}\n' > %{buildroot}%{_datadir}/%{name}/version.json
install -d %{buildroot}%{_datadir}/%{name}/web/schriften
install -pm 0644 web/schriften/Z003-MediumItalic.otf web/schriften/Z003-LIZENZ.txt %{buildroot}%{_datadir}/%{name}/web/schriften/
install -pm 0644 web/index.html web/stil.css web/anwendung.js web/zeichenblatt.js web/mcp-protocol.js \
    web/appearance.js web/contact-group-aliases.js \
    web/qr-dialog.css web/qr-dialog.js web/qr-decoder.js web/qr-decoder-LICENSE.txt \
    web/country-flags.png web/country-flags-LICENSE.txt \
    web/i18n.js web/i18n-start.js web/i18n-markers.js web/normative-timezones.js \
    web/i18n-en.js web/phone-metadata-LICENSE.txt web/phone-metadata-NOTICE.txt \
    web/places-NOTICE.txt \
    %{buildroot}%{_datadir}/%{name}/web/
install -pm 0644 web/kaffee-qr.mga \
    %{buildroot}%{_datadir}/%{name}/web/kaffee-qr.mga
install -pm 0644 web/i18n/*.js %{buildroot}%{_datadir}/%{name}/web/i18n/
hash="${MAGNOLIE_CONTRIBUTOR_HASH:-}"
if test -n "$hash"; then
    test "${#hash}" -eq 64 || { echo 'MAGNOLIE_CONTRIBUTOR_HASH ist ungueltig.' >&2; exit 2; }
    case "$hash" in *[!0-9a-fA-F]*) echo 'MAGNOLIE_CONTRIBUTOR_HASH ist ungueltig.' >&2; exit 2;; esac
    hash=$(printf '%s' "$hash" | tr A-F a-f)
    printf '{"contributorHash":"%s"}\n' "$hash" > \
        %{buildroot}%{_datadir}/%{name}/build-config.json
fi
install -Dpm 0644 werkzeuge/pot_erzeugen.py \
    %{buildroot}%{_datadir}/%{name}/werkzeuge/pot_erzeugen.py
install -Dpm 0644 klang/erinnerung.wav \
    %{buildroot}%{_datadir}/%{name}/klang/erinnerung.wav

while read -r language; do
    test -n "$language" || continue
    install -Dpm 0644 "locale/$language/LC_MESSAGES/%{name}.mo" \
        "%{buildroot}%{_datadir}/locale/$language/LC_MESSAGES/%{name}.mo"
done < po/LINGUAS

install -Dpm 0644 magnolie-organizer.desktop \
    %{buildroot}%{_datadir}/applications/io.gitlab.maik3531.MagnolieOrganizer.desktop
install -Dpm 0644 magnolie-organizer.appdata.xml \
    %{buildroot}%{_datadir}/metainfo/io.gitlab.maik3531.MagnolieOrganizer.metainfo.xml
install -Dpm 0644 symbole/magnolie-organizer.svg \
    %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/magnolie-organizer.svg
for size in 48 64 128 256; do
    install -Dpm 0644 "symbole/${size}x${size}/magnolie-organizer.png" \
        "%{buildroot}%{_datadir}/icons/hicolor/${size}x${size}/apps/magnolie-organizer.png"
done
install -Dpm 0644 rpm/magnolie-organizer.xml \
    %{buildroot}%{_prefix}/lib/firewalld/services/magnolie-organizer.xml
install -Dpm 0644 man/magnolie-organizer.1 \
    %{buildroot}%{_mandir}/man1/magnolie-organizer.1
while read -r language; do
    test -n "$language" || continue
    test ! -f "man/$language/magnolie-organizer.1" || \
        install -Dpm 0644 "man/$language/magnolie-organizer.1" \
            "%{buildroot}%{_mandir}/$language/man1/magnolie-organizer.1"
done < po/LINGUAS

%find_lang %{name}
/usr/bin/python3 -I -B werkzeuge/phone_features.py %{buildroot}%{_bindir} %{buildroot}%{_datadir}/%{name}
/usr/bin/python3 -I -B werkzeuge/web_startskripte_pruefen.py %{buildroot}%{_datadir}/%{name}/web
/usr/bin/python3 werkzeuge/release_sources.py binary %{buildroot}%{_datadir}/%{name}

# %check runs before %install. Validate the installed product here while the
# buildroot exists, without starting the graphical application.
test -x %{buildroot}%{_bindir}/%{name}
/usr/bin/python3 -I -B werkzeuge/runtime_pruefen.py %{buildroot}%{_bindir}
PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 - <<'PY'
import ast
import pathlib
import sys

root = pathlib.Path(r"%{buildroot}")
bindir = root / "usr/share/magnolie-organizer/python"
for name in ("magnolie-organizer", "magnolie_telefon.py",
              "magnolie_places.py", "magnolie_place_preferences.py", "magnolie_place_host.py", "magnolie_place_bridge.py",
              "magnolie_kdeconnect.py", "magnolie_hintergrund.py", "magnolie_personal_sync.py",
              "magnolie_time_sync.py", "magnolie_time_control.py", "magnolie_call_actors.py", "magnolie_cycle.py",
              "magnolie_nextcloud.py", "magnolie_cloud_backup.py", "magnolie_akonadi.py",
              "magnolie_setup_state.py", "magnolie_setup_ui.py", "magnolie_holiday_catalog.py", "magnolie_holiday_catalog_data.py", "magnolie_phone_region.py", "magnolie_phone_contacts.py"):
    ast.parse((bindir / name).read_text(encoding="utf-8"), filename=name)
sys.path.insert(0, str(bindir))
import magnolie_personal_sync
import magnolie_places
import magnolie_place_preferences
import magnolie_place_host
import magnolie_place_bridge
import magnolie_nextcloud
import magnolie_cloud_backup
import magnolie_telefon
assert pathlib.Path(magnolie_personal_sync.__file__) == bindir / "magnolie_personal_sync.py"
assert pathlib.Path(magnolie_places.__file__) == bindir / "magnolie_places.py"
assert pathlib.Path(magnolie_place_preferences.__file__) == bindir / "magnolie_place_preferences.py"
assert pathlib.Path(magnolie_place_host.__file__) == bindir / "magnolie_place_host.py"
assert pathlib.Path(magnolie_place_bridge.__file__) == bindir / "magnolie_place_bridge.py"
assert magnolie_telefon.validate_personal_sync_body is magnolie_personal_sync.validate_body
PY
test -s %{buildroot}%{_datadir}/%{name}/web/kaffee-qr.mga
for path in \
    %{buildroot}%{_datadir}/%{name}/web/index.html \
    %{buildroot}%{_datadir}/%{name}/web/anwendung.js \
    %{buildroot}%{_datadir}/%{name}/web/i18n/de.js \
    %{buildroot}%{_datadir}/%{name}/klang/erinnerung.wav \
    %{buildroot}%{_datadir}/applications/io.gitlab.maik3531.MagnolieOrganizer.desktop \
    %{buildroot}%{_datadir}/metainfo/io.gitlab.maik3531.MagnolieOrganizer.metainfo.xml \
    %{buildroot}%{_prefix}/lib/firewalld/services/magnolie-organizer.xml \
    %{buildroot}%{_mandir}/man1/magnolie-organizer.1; do
    test -s "$path"
done

%files -f %{name}.lang
%license debian/copyright PROTECTED-ASSETS-LICENSE.txt
%doc LIESMICH.md INTERNATIONALISIERUNG.md
%{_bindir}/%{name}
%{_datadir}/%{name}/
%{_datadir}/applications/io.gitlab.maik3531.MagnolieOrganizer.desktop
%{_datadir}/metainfo/io.gitlab.maik3531.MagnolieOrganizer.metainfo.xml
%{_datadir}/icons/hicolor/*/apps/magnolie-organizer.*
%{_prefix}/lib/firewalld/services/magnolie-organizer.xml
%{_mandir}/man1/magnolie-organizer.1*
%{_mandir}/*/man1/magnolie-organizer.1*

%changelog
* Mon Sep 07 2026 Maik Walter <maik3531@gmail.com> - 2.0.18-1
- Fix protected Windows WebView2 images and add real image decoding checks.
- Complete translation metadata and include all Thunderbird and DAV fixes.

* Wed Sep 02 2026 Maik Walter <maik3531@gmail.com> - 2.0.17-1
- Add the native setup assistant, task hierarchy and generic CalDAV/CardDAV.
- Bound address-book completion and add safe contact import and call origin.

* Tue Sep 01 2026 Maik Walter <maik3531@gmail.com> - 2.0.16-1
- Use existing GNOME and KDE system accounts without another login.
- Harden synchronization, SMS ownership, recovery retention and AppImage startup.

* Tue Sep 01 2026 Maik Walter <maik3531@gmail.com> - 2.0.15-1
- Align day pages across tab changes and optional weather.
- Refine anniversary scrolling and month-boundary navigation.

* Mon Aug 31 2026 Maik Walter <maik3531@gmail.com> - 2.0.14-1
- Protect personal assets and harden package and VM release validation.
- Add localized CLI aliases and isolated distribution profiles.

* Sun Aug 30 2026 Maik Walter <maik3531@gmail.com> - 2.0.13-1
- Correct notebook line alignment under system font scaling.
- Improve background-service notifications and harden synchronization.

* Sat Aug 29 2026 Maik Walter <maik3531@gmail.com> - 2.0.11-1
- Improve background-service controls, symlink startup and reminder scheduling.
- Harden Debian/RPM packaging and the real 2.0.10 upgrade gate.

* Sat Aug 29 2026 Maik Walter <maik3531@gmail.com> - 2.0.10-1
- Behebt den Paketdateikonflikt mit dem Handbuch-Absturzmelder.

* Sat Aug 29 2026 Maik Walter <maik3531@gmail.com> - 2.0.9-1
- Add the optional secure background service and local crash reporting.
- Correct calendar, contact and Android connected-device service handling.
- Improve AppImage compatibility and complete translations and handbook.

* Thu Aug 27 2026 Maik Walter <maik3531@gmail.com> - 2.0.8-1
- Harden Thunderbird imports, settings and KDE Connect receive folders.
- Add safe Android call proximity and service lifecycle handling.

* Thu Aug 27 2026 Maik Walter <maik3531@gmail.com> - 2.0.7-1
- Add independent hands-free selection and secure opt-in KDE Connect reception.
- Extend phone status with the backward-compatible Magnolie Notes version.

* Wed Aug 26 2026 Maik Walter <maik3531@gmail.com> - 2.0.6-1
- Store unknown-year birthdays and anniversaries without a placeholder year.
- Preserve genuine 1604, 1900 and 2000 dates and lossless vCard/ICS round trips.
- Keep restored Google birthday calendar imports working.

* Wed Aug 26 2026 Maik Walter <maik3531@gmail.com> - 2.0.5-1
- Add secure QR pairing and harden cross-platform phone communication.
- Preserve complex sync data and strengthen recovery and release checks.

* Mon Aug 24 2026 Maik Walter <maik3531@gmail.com> - 2.0.4-1
- Restore WebKit compositing, page-turn animation and responsive startup
- Run the AppImage through XWayland while retaining the GLIBC 2.35 ceiling
- Keep automatic locale selection without the visible Language & region tab
- Deduplicate matching recurring all-day EDS and ICS events with clearer labels

* Mon Aug 24 2026 Maik Walter <maik3531@gmail.com> - 2.0.3-1
- Keep PulseAudio and PipeWire integrations optional and conflict-free
- Disable affected WebKitGTK accelerated rendering paths by default
- Add a sandboxed GNOME 49 Flatpak build

* Sat Aug 22 2026 Maik Walter <maik3531@gmail.com> - 2.0.2-1
- Load only the active language catalog during startup
- Build against a pinned native Fedora 42 environment
- Verify portable AppImage runtime compatibility on Arch Linux

* Fri Aug 21 2026 Maik Walter <maik3531@gmail.com> - 2.0.1-1
- Scale startup normalization linearly for large data sets
- Add visible search navigation and a bundled cross-platform handwriting font
- Extend startup timing diagnostics

* Wed Aug 12 2026 Maik Walter <maik3531@gmail.com> - 2.0.0-1
- Align all desktop packages and handbooks on version 2.0.0
- Exclude internal working notes from source packages

* Tue Aug 11 2026 Maik Walter <maik3531@gmail.com> - 1.31.95-1
- Align the compact shared-note status without increasing editor height

* Tue Aug 11 2026 Maik Walter <maik3531@gmail.com> - 1.31.94-1
- Place the shared-note status below the unchanged toolbar controls

* Tue Aug 11 2026 Maik Walter <maik3531@gmail.com> - 1.31.93-1
- Align all health notices on the left in the neutral reference style

* Tue Aug 11 2026 Maik Walter <maik3531@gmail.com> - 1.31.92-1
- Add subtle health reference colors and reposition the medical notice

* Tue Aug 11 2026 Maik Walter <maik3531@gmail.com> - 1.31.91-1
- Add trusted full synchronization and direct remote partner endpoints

* Tue Aug 11 2026 Maik Walter <maik3531@gmail.com> - 1.31.90-1
- Restore page-filling medication rows and verify their full-page geometry

* Tue Aug 11 2026 Maik Walter <maik3531@gmail.com> - 1.31.89-1
- Restore the full-width health layout and add real ODS history charts

* Mon Aug 10 2026 Maik Walter <maik3531@gmail.com> - 1.31.88-1
- Add initial Fedora package
