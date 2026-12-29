"""Real GTK controls/loop and offline provider contracts, no host services."""
import gettext
import json
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
import magnolie_setup_ui as ui
import magnolie_setup_state as state_store

QUESTION = "Show school holidays for %(state)s in the calendar?"
UNAVAILABLE = "School holidays are not available for this region."
NOTICE = "Calendar data is kept in the organizer. Available sources and years depend on the country."
LANGUAGES = [code for code, _ in ui.LANGUAGES if code != "system"]


def descendants(widget):
    yield widget
    if hasattr(widget, "get_children"):
        for child in widget.get_children():
            yield from descendants(child)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("ending", ["finish", "cancel", "skip"])
def test_actual_gtk_region_consent(tmp_path, monkeypatch, language, ending):
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk, Gdk, GLib
    assert Gtk.init_check()[0], "Run with xvfb-run for actual GTK setup"
    for key in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
        monkeypatch.setenv(key, str(tmp_path))
    monkeypatch.setattr(ui, "_read_language", lambda: language)
    monkeypatch.setattr(ui, "_play_welcome_chime", lambda *_: None)
    monkeypatch.setattr(ui, "_persist_language", lambda *_: None)
    tr = ui._translation(language, str(ROOT / "bin"))
    calls, failures = [], []
    marker = tmp_path / "setup-state.json"
    separate = {"fr": ("FR", "FR-ZB"), "be": ("BE", "BE-DE"), "nl": ("NL", "NL-NO")}.get(language)
    if language == "fr" and ending == "finish":
        separate = ("FR", "FR-GE-MO")

    def save(status, selections):
        calls.append((status, selections))
        state_store.write_state(status, selections, str(marker))

    def drive():
        dialog = next(w for w in Gtk.Window.list_toplevels() if isinstance(w, Gtk.Dialog))
        try:
            widgets = list(descendants(dialog))
            country = next(w for w in widgets if w.get_name() == "setup-country")
            region = next(w for w in widgets if w.get_name() == "setup-state")
            check = next(w for w in widgets if w.get_name() == "setup-school-holidays")
            school_area = next(w for w in widgets if w.get_name() == "setup-school-holiday-area")
            assert not check.get_active() and not check.get_visible()
            country.set_active(-1)
            country.get_child().set_text("ZZ")
            assert country.get_child().get_icon_pixbuf(Gtk.EntryIconPosition.PRIMARY) is None
            country.set_active_id("DE")
            german_flag = country.get_child().get_icon_pixbuf(Gtk.EntryIconPosition.PRIMARY)
            assert german_flag is not None and german_flag.get_width() > 0
            assert region.set_active_id("DE-SN")
            assert check.get_visible() and not check.get_active()
            assert check.get_label() == tr(QUESTION) % {"state": tr("Saxony")}
            assert "%(state)s" not in check.get_label()
            check.set_active(True)
            region.set_active_id("DE-BY")
            assert not check.get_active() and tr("Bavaria") in check.get_label()
            region.set_active_id("DE-SN")
            assert not check.get_active(), "Returning to old state needs fresh consent"
            for territory, code, name in (("AT", "AT-9", "Vienna"), ("CH", "CH-ZH", "Zurich")):
                check.set_active(True)
                country.set_active_id(territory)
                current_flag = country.get_child().get_icon_pixbuf(Gtk.EntryIconPosition.PRIMARY)
                assert current_flag is not None and current_flag.get_pixels() != german_flag.get_pixels()
                assert not check.get_active() and not check.get_visible()
                region.set_active_id(code)
                assert check.get_visible() and check.get_label() == tr(QUESTION) % {"state": tr(name)}
            for territory, typed in (("AT", "DE-SN"), ("DE", "Unknown region"), ("FR", "Paris")):
                country.set_active_id(territory)
                region.set_active(-1)
                region.get_child().set_text(typed)
                assert not check.get_visible() and not check.get_active()
                assert any(isinstance(w, Gtk.Label) and w.get_visible() and w.get_text() == tr(UNAVAILABLE) for w in widgets) is (territory != "FR")
            country.set_active_id("DE")
            region.set_active_id("DE-SN")
            check.set_active(True)
            languages = next(w for w in widgets if w.get_name() == "setup-language")
            alternate = "de" if language != "de" else "en"
            languages.set_active_id(alternate)
            assert check.get_active(), "A language-only refresh must retain consent to the same code"
            other_tr = ui._translation(alternate, str(ROOT / "bin"))
            assert check.get_label() == other_tr(QUESTION) % {"state": other_tr("Saxony")}
            languages.set_active_id(language)
            assert check.get_label() == tr(QUESTION) % {"state": tr("Saxony")}
            if separate:
                territory, code = separate
                country.set_active_id(territory)
                if territory == "FR":
                    for area, label in (("FR-GE-BR", "Bas-Rhin (67) · Zone B"),
                                        ("FR-GE-HR", "Haut-Rhin (68) · Zone B"),
                                        ("FR-GE-MO", "Moselle (57) · Zone B")):
                        assert school_area.set_active_id(area)
                        assert check.get_visible() and not check.get_active()
                        assert check.get_label() == tr(QUESTION) % {"state": label}
                        check.set_active(True)
                    assert school_area.set_active_id("")
                    assert not check.get_active()
                region.get_child().set_text(code)
                assert not check.get_visible() and not check.get_active()
                assert school_area.get_parent().get_visible() and (school_area.get_active_id() or "") == ""
                assert school_area.set_active_id(code)
                assert check.get_visible() and not check.get_active()
                name = dict(ui.SCHOOL_HOLIDAY_AREAS[territory])[code]
                assert check.get_label() == tr(QUESTION) % {"state": name}
                check.set_active(True)
                languages.set_active_id(alternate)
                assert check.get_active() and school_area.get_active_id() == code
                school_area.set_active_id(next(key for key, _name in ui.SCHOOL_HOLIDAY_AREAS[territory] if key != code))
                assert not check.get_active()
                school_area.set_active_id(code)
                check.set_active(True)
                country.set_active_id("DE")
                country.set_active_id(territory)
                assert (school_area.get_active_id() or "") == "" and not check.get_active()
                school_area.set_active_id(code)
                check.set_active(True)
            assert not calls and not marker.exists(), "Consent is only staged"
            if ending == "cancel": dialog.response(Gtk.ResponseType.CANCEL)
            elif ending == "skip":
                dialog.response(1)
                GLib.idle_add(lambda: (dialog.response(3), False)[1])
            else:
                steps = [0]
                def next_page():
                    steps[0] += 1
                    dialog.response(2)
                    return steps[0] < 6
                GLib.timeout_add(10, next_page)
        except BaseException as error:
            failures.append(error)
            dialog.response(Gtk.ResponseType.CANCEL)
        return False

    def address_page():
        dialog = next(w for w in Gtk.Window.list_toplevels() if isinstance(w, Gtk.Dialog))
        dialog.response(2)
        GLib.idle_add(drive)
        return False
    GLib.idle_add(address_page)
    result = ui.run_setup(Gtk, Gdk, tr, save, str(ROOT / "bin"))
    if failures: raise failures[0]
    if ending == "cancel":
        assert result is None and not calls and not marker.exists()
    else:
        persisted = json.loads(marker.read_text())["selections"]
        assert len(calls) == 1
        assert persisted["schoolHolidays"] is (ending == "finish")
        expected = separate[1] if separate else "DE-SN"
        assert persisted["schoolHolidayRegion"] == (expected if ending == "finish" else "")
        assert persisted["schoolHolidayAreaExplicit"] is bool(separate and ending == "finish")
        if ending == "skip": assert persisted["setupSkipped"] is True


def test_all_catalog_artifacts_and_placeholders():
    windows = ROOT.parent / "magnolie-organizer-windows"
    native = json.loads((windows / "app/native-i18n.json").read_text())["locales"]
    assert len(LANGUAGES) == 20 and len(native) == 19
    sys.path.insert(0, str(ROOT / "werkzeuge"))
    from po_zu_js import katalog_lesen
    for project, app in ((ROOT, ROOT), (windows, windows / "app")):
        pot = (app / "po/magnolie-organizer.pot").read_text()
        assert QUESTION in pot and UNAVAILABLE in pot
        for language in LANGUAGES:
            if language == "en": continue
            catalog = katalog_lesen(str(app / "po" / (language + ".po")))["messages"]
            web = (app / "web/i18n" / (language + ".js")).read_text()
            for key in (QUESTION, UNAVAILABLE, NOTICE, "The holidays were imported.",
                        "The service returned no entries for this selection."):
                assert catalog[key] and catalog[key] != key, (project, language, key)
                assert re.findall(r"%\([^)]+\)s", catalog[key]) == re.findall(r"%\([^)]+\)s", key)
                assert json.dumps(catalog[key], ensure_ascii=False) in web
                assert native[language][key] == catalog[key]
            with (ROOT / "locale" / language / "LC_MESSAGES/magnolie-organizer.mo").open("rb") as stream:
                mo = gettext.GNUTranslations(stream)
            assert mo.gettext(QUESTION) == catalog[QUESTION]
            for country, regions in ui.REGIONS_BY_COUNTRY.items():
                for code, name in regions:
                    assert ui.school_holiday_region(country, code, mo.gettext) == (code, mo.gettext(name))
                    assert ui.school_holiday_region(country, mo.gettext(name), mo.gettext)[0] == code


@pytest.mark.parametrize("country,region", [("DE", "DE-SN"), ("AT", "AT-9"), ("CH", "CH-ZH")])
def test_actual_provider_url_and_empty_availability(country, region):
    # Share the maintained AST host; do not import the running GTK application.
    from test_holiday_fetch_coverage import product_functions

    scope = product_functions()
    urls = []
    def fetch(url):
        urls.append(urlsplit(url))
        return "[]"  # Empty/unavailable is not verified coverage.
    provider_region = "AT-WI" if region == "AT-9" else region
    expected = {"countryIsoCode": [country], "subdivisionCode": [provider_region],
                "languageIsoCode": ["EN"], "validFrom": ["2026-01-01"],
                "validTo": ["2026-12-31"]}

    def check_requests(paths):
        assert [url.path for url in urls] == paths
        assert all(url.scheme == "https" and url.netloc == "openholidaysapi.org"
                   and parse_qs(url.query) == expected for url in urls)

    result = scope["feiertage_abrufen"](country, region, [2026], True, fetch)
    assert result["feiertage"] == []
    assert result["abrufbereiche"] == []
    assert result["bericht"] == "The service returned no entries for this selection."
    check_requests(["/PublicHolidays", "/SchoolHolidays"])
    urls.clear()
    result = scope["feiertage_abrufen"](country, region, [2026], False, fetch)
    assert result["feiertage"] == [] and result["abrufbereiche"] == []
    check_requests(["/PublicHolidays"])
    urls.clear()
    with pytest.raises(RuntimeError, match="not available"):
        scope["feiertage_abrufen"](country, "US-XX", [2026], True, fetch)
    assert not urls
