#!/usr/bin/env python3
"""Render static legal pages and language links from reviewed UTF-8 translations.

Python 3.9+, standard library only. Run normally after editing a translation or
operator details, or use --check to reject stale generated files without edits.
"""

import argparse
from collections import Counter
from html import escape
from html.parser import HTMLParser
import json
from pathlib import Path, PurePosixPath
import posixpath
import re
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "assets/legal-locales"
TOKEN = re.compile(r"\{\{([a-z_]+)\}\}")


class Fragment(HTMLParser):
    """Translations may contain only the original small inline markup set."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.stack = []

    def handle_starttag(self, tag, attrs):
        if tag not in {"a", "strong", "em", "bdi", "br"}:
            raise ValueError(f"Unsupported translation markup: {tag}")
        if tag == "a":
            if len(attrs) != 1 or attrs[0][0] != "href":
                raise ValueError("Translation anchors must contain only href")
            self.links.append(attrs[0][1])
        elif attrs:
            raise ValueError(f"Unexpected attributes in {tag}")
        if tag != "br":
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack.pop() != tag:
            raise ValueError(f"Unbalanced translation markup: {tag}")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag != "br":
            self.handle_endtag(tag)


def inline_links(value):
    parser = Fragment()
    parser.feed(value)
    parser.close()
    if parser.stack:
        raise ValueError("Unclosed translation markup")
    return Counter(parser.links)


def check_translation(source, translated, path=""):
    if type(source) is not type(translated):
        raise ValueError(f"Translation type mismatch: {path}")
    if isinstance(source, dict):
        if source.keys() != translated.keys():
            raise ValueError(f"Translation keys differ: {path}")
        for key in source:
            check_translation(source[key], translated[key], f"{path}.{key}")
    elif isinstance(source, list):
        if len(source) != len(translated):
            raise ValueError(f"Translation list length differs: {path}")
        for index, item in enumerate(source):
            check_translation(item, translated[index], f"{path}[{index}]")
    elif isinstance(source, str):
        if not translated.strip():
            raise ValueError(f"Empty translation: {path}")
        if path.endswith((".id", ".kind")) and source != translated:
            raise ValueError(f"Structural translation value changed: {path}")
        if Counter(TOKEN.findall(source)) != Counter(TOKEN.findall(translated)):
            raise ValueError(f"Translation placeholders differ: {path}")
        if inline_links(source) != inline_links(translated):
            raise ValueError(f"Translation link targets differ: {path}")


def load_data():
    config = json.loads((DATA / "languages.json").read_text(encoding="utf-8"))
    source = json.loads((DATA / "de.json").read_text(encoding="utf-8"))
    operator = json.loads((DATA / "operator.json").read_text(encoding="utf-8"))
    translations = {}
    for entry in config["languages"]:
        code = entry["code"]
        translated = json.loads((DATA / f"{code}.json").read_text(encoding="utf-8"))
        check_translation(source, translated, code)
        if translated["locale"] != code:
            raise ValueError(f"Unexpected locale in {code}.json")
        if translated["direction"] != ("rtl" if code == "ar" else "ltr"):
            raise ValueError(f"Unexpected writing direction in {code}.json")
        translations[code] = translated
    if len(translations) != 20:
        raise ValueError("Exactly 20 distinct language sources are required")
    return config, operator, translations


def page_path(code, kind):
    prefix = "" if code == "de" else "en/" if code == "en" else f"intl/{code}/"
    return PurePosixPath(prefix + ("impressum" if kind == "imprint" else "datenschutz") + "/index.html")


def relative(page, destination, directory=False):
    value = posixpath.relpath(str(destination), str(PurePosixPath(page).parent))
    if directory:
        return "./" if value == "." else value + "/"
    return value


def directory_url(page, target):
    return relative(page, PurePosixPath(target).parent, directory=True)


def fragment(value, context):
    def replace(match):
        key = match.group(1)
        if key not in context:
            raise ValueError(f"Unknown legal text placeholder: {key}")
        return context[key]
    rendered = TOKEN.sub(replace, value)
    rendered = re.sub(r'<a href="(mailto:[^"]+)">', r'<a href="\1" dir="ltr">', rendered)
    if context.get('_rtl'):
        addresses = [
            'GitHub B.V., Prins Bernhardplein 200, 1097 JB Amsterdam, Niederlande',
            'GitHub, Inc., 88 Colin P. Kelly Jr. St., San Francisco, CA 94107, USA',
            'Google Ireland Limited, Gordon House, Barrow Street, Dublin 4, Irland',
            'GPL-3.0-or-later',
        ]
        for address in addresses:
            rendered = rendered.replace(address, '<bdi dir="ltr">' + escape(address) + '</bdi>')
        law = r'Art\.\s*\d+(?:[–-]\d+)?(?:\s+Abs\.\s*\d+)?(?:\s+Buchst\.\s*[a-z])?\s+DSGVO|§\s*\d+\s*Abs\.\s*\d+\s*MStV'
        rendered = re.sub(law, lambda m: '<bdi dir="ltr">' + escape(m.group(0)) + '</bdi>', rendered)
    return rendered


def alternates(config, kind=None):
    links = []
    for entry in config["languages"]:
        target = str(page_path(entry["code"], kind).parent) + "/" if kind else entry["home"]
        links.append(f'<link rel="alternate" hreflang="{entry["code"]}" href="{config["source_url"]}/{target}">')
    default = str(page_path("de", kind).parent) + "/" if kind else ""
    links.append(f'<link rel="alternate" hreflang="x-default" href="{config["source_url"]}/{default}">')
    return "\n".join(links)


def legal_page(config, operator, translations, code, kind):
    text = translations[code]
    labels = text["labels"]
    page = page_path(code, kind)
    home = next(item["home"] for item in config["languages"] if item["code"] == code)
    home_url = relative(page, home.rstrip("/"), directory=True)
    imprint_url = directory_url(page, page_path(code, "imprint"))
    privacy_url = directory_url(page, page_path(code, "privacy"))
    context = {"operator_name": "<bdi>" + escape(operator["name"]) + "</bdi>",
               "email": escape(operator["email"], quote=True),
               "project_notice": escape(text["project_notice"]),
               "_rtl": code == "ar",
               "imprint_url": imprint_url, "privacy_url": privacy_url,
               "source_notices_url": relative(page, "SOURCE-NOTICES.txt")}
    sections = []
    article = text[kind]
    for section in article["sections"]:
        sid = section["id"]
        parts = [f'<section id="{sid}" aria-labelledby="{sid}-title">',
                 f'<h2 id="{sid}-title">{escape(section["title"])}</h2>']
        if section.get("kind") == "provider":
            parts.append('<address><strong><bdi>' + escape(operator["name"]) + '</bdi></strong><br>'
                         '<bdi>' + escape(operator["street"]) + '</bdi><br>'
                         '<bdi>' + escape(operator["postal_city"]) + '</bdi><br>'
                         + escape(labels["country"]) + '</address>')
            parts.append('<p>' + escape(labels["email"]) + ': <a dir="ltr" href="mailto:'
                         + escape(operator["email"], quote=True) + '">' + escape(operator["email"]) + '</a></p>')
        else:
            parts.extend('<p>' + fragment(value, context) + '</p>' for value in section["paragraphs"])
        parts.append('</section>')
        sections.append("\n".join(parts))
    choices = []
    for entry in config["languages"]:
        current = ' aria-current="page"' if entry["code"] == code else ''
        choices.append(f'<a href="{directory_url(page, page_path(entry["code"], kind))}" '
                       f'hreflang="{entry["code"]}" lang="{entry["code"]}"{current}>'
                       f'<bdi>{escape(entry["name"])}</bdi></a>')
    source_link = '' if code == "de" else '<p class="language-note"><a lang="de" hreflang="de" href="' + directory_url(page, page_path("de", kind)) + '">' + escape(labels["german_original"]) + '</a></p>'
    contents = '<nav class="contents" aria-label="' + escape(labels["contents"], quote=True) + '">' + ''.join('<a href="#' + section["id"] + '">' + escape(section["title"]) + '</a>' for section in article["sections"]) + '</nav>'
    imprint_current = ' aria-current="page"' if kind == "imprint" else ''
    privacy_current = ' aria-current="page"' if kind == "privacy" else ''
    return f'''<!doctype html>
<html lang="{code}" dir="{text['direction']}">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(article['title'])} · Magnolie Organizer</title>
<meta name="description" content="{escape(article['description'], quote=True)}">
<meta name="theme-color" content="#304d3b"><meta name="robots" content="noindex,follow">
<link rel="canonical" href="{config['source_url']}/{page.parent}/">
{alternates(config, kind)}
<link rel="icon" href="{relative(page, 'assets/favicon-tray.svg')}" type="image/svg+xml">
<link rel="stylesheet" href="{relative(page, 'assets/legal.css')}">
</head>
<body>
<a class="skip" href="#inhalt">{escape(labels['skip'])}</a>
<header class="top"><nav class="nav wrap" aria-label="{escape(labels['main_navigation'], quote=True)}">
<a class="brand" href="{home_url}"><bdi>magnolie</bdi><small>Organizer</small></a>
<div class="nav-links"><a href="{home_url}">{escape(labels['home'])}</a><a href="{relative(page, 'presse', directory=True)}" hreflang="de">{escape(labels['press'])}</a><a href="{home_url}#{'download' if code in ('de', 'en') else 'downloads'}">{escape(labels['downloads'])}</a></div>
<details class="language-picker"><summary>{escape(labels['language'])}: <bdi>{escape(text['language_name'])}</bdi></summary><nav class="language-options" aria-label="{escape(labels['language'], quote=True)}">{''.join(choices)}</nav></details>
</nav></header>
<main id="inhalt" class="legal wrap">
<p class="eyebrow"><bdi>Magnolie Organizer</bdi></p>
<h1>{escape(article['title'])}</h1><p class="lead">{escape(article['lead'])}</p>
{source_link}
{contents}
{chr(10).join(sections)}
<p class="date">{escape(labels['updated'])}</p>
</main>
<footer class="foot wrap"><p><bdi>Magnolie Organizer · {escape(operator['name'])}</bdi><br>{escape(labels['footer_project'])}</p><nav class="foot-links" aria-label="{escape(labels['more_information'], quote=True)}"><a href="{home_url}">{escape(labels['home'])}</a><a href="{imprint_url}"{imprint_current}>{escape(labels['imprint'])}</a><a href="{privacy_url}"{privacy_current}>{escape(labels['privacy'])}</a></nav></footer>
</body></html>
'''


def replace_language_metadata(text, config):
    text = re.sub(r'<link rel="alternate" hreflang="[^"]+" href="[^"]+">\s*', '', text)
    text = text.replace('</head>', alternates(config) + '\n</head>')
    text = re.sub(r'\s*<small lang="en">English guide</small>', '', text)
    # German now has a fixed URL too, so manual choices never restart detection.
    def german_link(match):
        tag = match.group(0)
        if re.search(r'(?:hreflang|lang)="de"', tag):
            href = re.search(r'href="([^"]+)"', tag)
            if href and href[1] in {'./', '../', '../../'}:
                tag = tag.replace('href="' + href[1] + '"', 'href="' + href[1] + 'de/"', 1)
        return tag
    return re.sub(r'<a\b[^>]*>', german_link, text)


def homepage(config, translations, code, path, text):
    labels = translations[code]["labels"]
    text = replace_language_metadata(text, config)
    imprint_url = directory_url(path, page_path(code, "imprint"))
    privacy_url = directory_url(path, page_path(code, "privacy"))
    press_url = relative(path, "presse", directory=True)
    prefix = [('imprint', imprint_url), ('privacy', privacy_url), ('press', press_url),
              ('project', 'https://github.com/maik3531/Magnolie-Organizer'),
              ('product_information', 'https://github.com/maik3531/Magnolie-Organizer/blob/main/' + ('README.DE.md' if code == 'de' else 'README.md')),
              ('license', 'https://github.com/maik3531/Magnolie-Organizer/blob/main/LICENSE')]
    if code in {'de', 'en'}:
        prefix.append(('feedback', 'https://github.com/maik3531/Magnolie-Organizer/issues'))
    links = ''.join('<a href="' + href + '">' + escape(labels[key]) + '</a>' for key, href in prefix)
    link_class = 'foot-links' if code in {'de', 'en'} else 'footer-links'
    text, count = re.subn(r'<div class="' + link_class + r'">.*?</div>', '<div class="' + link_class + '">' + links + '</div>', text, count=1, flags=re.S)
    if count != 1:
        raise ValueError(f"Missing home footer links: {path}")
    note = '<span data-project-notice>' + escape(translations[code]["project_notice"]) + '</span> ' + escape(labels["source_note"])
    if code in {'de', 'en'}:
        text, count = re.subn(r'<div class="foot-fine">.*?</div>', '<div class="foot-fine"><p>' + note + '</p><p>' + escape(labels['downloads_note']) + '</p></div>', text, count=1, flags=re.S)
    else:
        text, count = re.subn(r'<p class="source-note"[^>]*>.*?</p>', '<p class="source-note" lang="' + code + '">' + note + '</p>', text, count=1, flags=re.S)
    if count != 1:
        raise ValueError(f"Missing home source note: {path}")
    return text


def german_home(text, config):
    text = re.sub(r'<script\b[^>]*data-browser-language[^>]*>\s*</script>\s*', '', text)
    def prefix(match):
        attribute, value = match.group(1), match.group(2)
        parsed = urlsplit(value)
        if parsed.scheme or parsed.netloc or not parsed.path:
            return match.group(0)
        if value == './':
            return match.group(0)
        return attribute + '="../' + value + '"'
    text = re.sub(r'(href|src|poster)="([^"]+)"', prefix, text)
    text = re.sub(r'(<link rel="canonical" href=")[^"]+(">)', lambda m: m.group(1) + config['source_url'] + '/de/' + m.group(2), text)
    return text


RELEASE = "https://github.com/maik3531/Magnolie-Organizer/releases"


def release_port_assets(downloads, macos_notarized):
    if "port_assets" not in downloads:
        if macos_notarized:
            raise ValueError("Verified macOS notarization requires both Mac downloads")
        return {}
    assets = downloads["port_assets"]
    if not isinstance(assets, dict) or set(assets) != {"arm64", "x86_64", "tablet"}:
        raise ValueError("Port downloads require both Mac architectures and the Tablet APK")
    suffix = "" if macos_notarized else "-not-notarized"
    versions = set()
    for arch in ("arm64", "x86_64"):
        pattern = rf"Magnolie-Organizer-macOS-([0-9][A-Za-z0-9.-]*)-{arch}{suffix}\.dmg"
        match = re.fullmatch(pattern, assets[arch]) if isinstance(assets[arch], str) else None
        if not match:
            raise ValueError(f"Invalid macOS {arch} download")
        versions.add(match[1])
    if len(versions) != 1:
        raise ValueError("Mac downloads must have the same version on both architectures")
    tablet = assets["tablet"]
    if (not isinstance(tablet, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*\.apk", tablet)
            or tablet.startswith("Magnolie-Notes")):
        raise ValueError("Invalid standalone Tablet download")
    return assets


def package_button(url, label, handbook_label=""):
    caption = f"<bdi>{escape(label)}</bdi>"
    if handbook_label:
        caption = f'<span>{caption} <span class="download-handbook">· {escape(handbook_label)}</span></span>'
    return f'<a class="btn" href="{url}">{caption}</a>'


def release_handbook_labels(downloads, version, languages):
    labels = downloads["handbook_labels"]
    package_states = {"included", "optional", "mostly_english"}
    fields = package_states | {"standalone"}
    if set(labels) != set(languages) or any(
        set(messages) != fields or any(not isinstance(text, str) or not text.strip() for text in messages.values())
        for messages in labels.values()
    ):
        raise ValueError("Handbook download labels must cover every homepage language")
    checked = downloads["handbook_assets"]
    status = checked["assets"]
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", checked["release"]) or any(
        not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name) or state not in package_states
        for name, state in status.items()
    ):
        raise ValueError("Invalid handbook package verification")
    store = checked.get("store_product")
    if "store_product" in checked and (not isinstance(store, str) or not re.fullmatch(r"[A-Z0-9]{12}", store)):
        raise ValueError("Invalid verified Windows Store product ID")
    return labels, checked if checked["release"] == version else {}


def direct_package_buttons(assets_url, version, handbook_status, labels):
    formats = {
        "linux": (("AppImage · x86_64", f"Magnolie-Organizer-{version}-x86_64.AppImage"),
                  ("Flatpak · x86_64", f"Magnolie-Organizer-{version}-x86_64.flatpak"),
                  ("RPM", f"magnolie-organizer-{version}-1.fc42.noarch.rpm")),
        "windows": (("Setup · EXE x64", f"Magnolie-Organizer-Windows-{version}-Setup-x64.exe"),
                    ("ZIP · x64", f"Magnolie-Organizer-Windows-{version}-x64.zip")),
    }
    return {
        platform: " ".join(
            package_button(f"{assets_url}/{asset}", label, labels[handbook_status[asset]])
            for label, asset in packages if asset in handbook_status
        )
        for platform, packages in formats.items()
    }


def port_buttons(assets_url, port_assets, tablet_label, handbook_status, labels):
    if not port_assets:
        return {}
    links = {
        key: package_button(f"{assets_url}/{port_assets[key]}", label, labels.get(handbook_status.get(port_assets[key]), ""))
        for key, label in (("arm64", "Apple Silicon · DMG"), ("x86_64", "Intel · DMG"), ("tablet", tablet_label))
    }
    return {"mac": links["arm64"] + " " + links["x86_64"], "tablet": links["tablet"]}


def primary_port_links(text, version, port_assets, mac_draft, tablet_draft, tablet_final, handbook_status, labels,
                       mac_note):
    release = f"{RELEASE}/tag/v{version}"
    links = port_buttons(f"{RELEASE}/download/v{version}", port_assets, tablet_final, handbook_status, labels)
    for port, draft_label in (("mac", mac_draft), ("tablet", tablet_draft)):
        start, end = f"<!-- release-port:{port} -->", f"<!-- /release-port:{port} -->"
        anchor = links.get(port, f'<a class="btn" href="{release}">{escape(draft_label)}</a>')
        text, count = re.subn(start + ".*?" + end, lambda match: start + anchor + end, text, flags=re.S)
        if count != 1:
            raise ValueError(f"Missing or repeated primary download marker for {port}")
    start, end = "<!-- release-mac-note -->", "<!-- /release-mac-note -->"
    note = f"<p>{escape(mac_note)}</p>" if mac_note else ""
    text, count = re.subn(start + ".*?" + end, lambda match: start + note + end, text, flags=re.S)
    if count != 1:
        raise ValueError("Missing or repeated primary Mac download note marker")
    return text


def linux_deb_button(version, organizer_version, handbook_status, labels):
    if not version:
        return ""
    tag = f"v{version}" if version == organizer_version else f"v{version}-linux"
    asset = f"magnolie-organizer_{version}_all.deb"
    badge = labels.get(handbook_status.get(asset), "") if version == organizer_version else ""
    return package_button(f"{RELEASE}/download/{tag}/{asset}", f"DEB {version}", badge)


def primary_linux_deb_link(text, version, organizer_version, handbook_status, labels):
    return re.sub(r"(<!-- release-linux-deb -->).*?(<!-- /release-linux-deb -->)",
                  lambda match: match[1] + linux_deb_button(version, organizer_version, handbook_status, labels)
                  + match[2], text, flags=re.S)


def primary_handbook_links(text, version, handbook_status, labels, standalone_caption):
    assets_url = f"{RELEASE}/download/v{version}"
    links = direct_package_buttons(assets_url, version, handbook_status, labels)
    links["handbook"] = package_button(f"{assets_url}/magnolie-handbuch_{version}_all.deb",
                                       standalone_caption, labels["standalone"])
    for platform, buttons in links.items():
        start, end = f"<!-- release-packages:{platform} -->", f"<!-- /release-packages:{platform} -->"
        text, count = re.subn(start + ".*?" + end, lambda match: start + buttons + end, text, flags=re.S)
        if count != 1:
            raise ValueError(f"Missing or repeated primary package marker for {platform}")
    return text


def store_download_button(product, checked_handbooks, labels):
    if not product:
        return ""
    badge = labels["included"] if checked_handbooks.get("store_product") == product else ""
    return package_button(f"https://apps.microsoft.com/detail/{product}", "Microsoft Store", badge)


def primary_store_link(text, store_button):
    start, end = "<!-- release-store:windows -->", "<!-- /release-store:windows -->"
    text, count = re.subn(start + ".*?" + end, lambda match: start + store_button + end, text, flags=re.S)
    if count != 1 and (count or store_button):
        raise ValueError("Missing or repeated primary Windows Store marker")
    return text


def release_downloads(text, locale, labels, organizer_version, notes_version, notes_url, port_assets, linux_deb,
                      store_button, handbook_status, handbook_labels, macos_notarized):
    release = f"{RELEASE}/tag/v{organizer_version}"
    assets = f"{RELEASE}/download/v{organizer_version}"
    download = labels["downloads"]
    ports = port_buttons(assets, port_assets, f"APK · {download}", handbook_status, handbook_labels)
    direct = direct_package_buttons(assets, organizer_version, handbook_status, handbook_labels)
    cards = (
        ("Linux", organizer_version, "linux", release),
        ("Windows", organizer_version, "windows", release),
        ("macOS", "DMG · Intel · Apple Silicon", "mac", release),
        ("Magnolie Notes", f"{notes_version} · APK", "notes", notes_url),
        (locale["tablet"], "Magnolie Organizer · APK", "tablet_info", release),
        (locale["handbook"], organizer_version + " · DEB", "handbook_info",
         f"{assets}/magnolie-handbuch_{organizer_version}_all.deb"),
    )
    rendered = []
    for name, version, detail, link in cards:
        note = f'<p>{escape(locale["mac_note"])}</p>' if detail == "mac" and not macos_notarized else ""
        fdroid = ('<a class="text-link" href="https://f-droid.org/en/packages/io.gitlab.maik3531.magnolienotes/"'
                  ' aria-label="Magnolie Notes · F-Droid">F-Droid</a>') if detail == "notes" else ""
        default = (f'<a class="btn" href="{link}" aria-label="{escape(name + " · " + download, quote=True)}">'
                   f'{escape(download)}</a>')
        buttons = ports.get("tablet" if detail == "tablet_info" else detail, default)
        if detail == "linux" and linux_deb:
            buttons = linux_deb_button(linux_deb, organizer_version, handbook_status, handbook_labels) + " " + buttons
        if direct.get(detail):
            buttons = direct[detail] + " " + buttons
        if detail == "windows" and store_button:
            buttons += " " + store_button
        if detail == "handbook_info":
            buttons = package_button(link, download, handbook_labels["standalone"])
        rendered.append(
            f'   <article class="download"><h3><bdi>{escape(name)}</bdi></h3>'
            f'<p class="platform-detail"><bdi>{escape(version)}</bdi></p>'
            f'<p>{escape(locale[detail])}</p>{note}'
            f'{buttons}{fdroid}</article>'
        )
    intro = escape(locale["intro"].format(organizer=organizer_version, notes=notes_version))
    linux_note = escape(locale["linux_note"])
    section = (f'\n  <p>{intro}</p>\n  <div class="downloads">\n'
               + "\n".join(rendered) + f'\n  </div>\n  <p>{linux_note}</p>\n ')
    pattern = r'(<section id="downloads"[^>]*>\s*<h2 id="downloads-title">.*?</h2>).*?(</section>)'
    result, count = re.subn(pattern, lambda match: match[1] + section + match[2], text, flags=re.S)
    if count != 1:
        raise ValueError("Missing or repeated localized homepage download section")
    return result


def outputs():
    config, operator, translations = load_data()
    downloads = json.loads((DATA / "release-downloads.json").read_text(encoding="utf-8"))
    organizer_version, notes_version = downloads["organizer_version"], downloads["notes_version"]
    notes_release = downloads.get("notes_release_version", organizer_version)
    if not all(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version)
               for version in (organizer_version, notes_version, notes_release)):
        raise ValueError("Invalid version in the release downloads")
    notes_url = f"{RELEASE}/download/v{notes_release}/Magnolie-Notes-{notes_version}.apk"
    linux_deb = downloads.get("linux_deb_hotfix", "")
    if linux_deb and not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", linux_deb):
        raise ValueError("Invalid version for the Linux DEB hotfix")
    macos_notarized = downloads.get("macos_notarized", False)
    if not isinstance(macos_notarized, bool):
        raise ValueError("Verified macOS notarization must be a boolean")
    port_assets = release_port_assets(downloads, macos_notarized)
    handbook_labels, checked_handbooks = release_handbook_labels(downloads, organizer_version, translations)
    handbook_status = checked_handbooks.get("assets", {})
    product = downloads.get("windows_store_product")
    if product is not None and (not isinstance(product, str) or not re.fullmatch(r"[A-Z0-9]{12}", product)):
        raise ValueError("Invalid Windows Store product ID")
    result = {}
    for code in translations:
        for kind in ("imprint", "privacy"):
            result[str(page_path(code, kind))] = legal_page(config, operator, translations, code, kind)

    root_text = (ROOT / 'index.html').read_text(encoding='utf-8')
    mac_note_de = ("Für Magnolie gibt es kein Apple-Entwicklerkonto. Deshalb hat die App keine Apple-Developer-ID-Signatur "
                   "und ist nicht von Apple notarisiert. macOS kann beim ersten Start warnen oder den Start blockieren.")
    root_text = primary_port_links(root_text, organizer_version, port_assets,
                                   "Mac-DMGs ansehen", "Tablet-APK ansehen", "Tablet-APK herunterladen",
                                   handbook_status, handbook_labels["de"], "" if macos_notarized else mac_note_de)
    root_text = primary_linux_deb_link(root_text, linux_deb, organizer_version, handbook_status, handbook_labels["de"])
    root_text = primary_handbook_links(root_text, organizer_version, handbook_status, handbook_labels["de"],
                                       "Handbuch-DEB herunterladen")
    root_text = primary_store_link(root_text, store_download_button(product, checked_handbooks, handbook_labels["de"]))
    root_text = homepage(config, translations, 'de', 'index.html', root_text)
    if 'data-browser-language' not in root_text:
        root_text = root_text.replace('<head>', '<head>\n<script src="assets/language.js" data-browser-language></script>', 1)
    result['index.html'] = root_text
    result['de/index.html'] = german_home(root_text, config)
    english = (ROOT / 'en/index.html').read_text(encoding='utf-8')
    mac_note_en = ("Magnolie does not have an Apple Developer account. The app therefore has no Apple Developer ID "
                   "signature and has not been notarized by Apple. macOS may show a warning or block the first launch.")
    english = primary_port_links(english, organizer_version, port_assets,
                                 "View Mac DMGs", "View the tablet APK", "Download the tablet APK",
                                 handbook_status, handbook_labels["en"], "" if macos_notarized else mac_note_en)
    english = primary_linux_deb_link(english, linux_deb, organizer_version, handbook_status, handbook_labels["en"])
    english = primary_handbook_links(english, organizer_version, handbook_status, handbook_labels["en"],
                                    "Download the handbook DEB")
    english = primary_store_link(english, store_download_button(product, checked_handbooks, handbook_labels["en"]))
    result['en/index.html'] = homepage(config, translations, 'en', 'en/index.html', english)

    sorbian = json.loads((DATA / 'hsb-home.json').read_text(encoding='utf-8'))
    sorbian_template = (ROOT / 'tools/templates/hsb-home.html').read_text(encoding='utf-8')
    download_locales = downloads["languages"]
    if set(download_locales) != set(translations) - {"de", "en"}:
        raise ValueError("Localized release downloads must cover every international homepage")
    fields = {"tablet", "handbook", "intro", "linux", "windows", "mac", "mac_note", "notes",
              "tablet_info", "handbook_info", "linux_note"}
    for code, locale in download_locales.items():
        if (set(locale) != fields or
                any(not isinstance(value, str) or not value.strip() for value in locale.values())):
            raise ValueError(f"Incomplete release downloads for {code}")
        if locale["intro"].count("{organizer}") != 1 or locale["intro"].count("{notes}") != 1:
            raise ValueError(f"Missing release versions in the download introduction for {code}")
    for entry in config['languages']:
        code = entry['code']
        if code in {'de', 'en'}:
            continue
        path = f'intl/{code}/index.html'
        if code == 'hsb':
            text = re.sub(r'\{\{home\.([a-z_]+)\}\}', lambda m: escape(sorbian[m.group(1)], quote=True), sorbian_template)
            if '{{home.' in text:
                raise ValueError('Unresolved Sorbian homepage text')
        else:
            text = (ROOT / path).read_text(encoding='utf-8')
        store_button = store_download_button(product, checked_handbooks, handbook_labels[code])
        text = release_downloads(text, download_locales[code], translations[code]["labels"],
                                  organizer_version, notes_version, notes_url, port_assets, linux_deb, store_button,
                                  handbook_status, handbook_labels[code], macos_notarized)
        result[path] = homepage(config, translations, code, path, text)

    press = (ROOT / 'presse/index.html').read_text(encoding='utf-8')
    press = re.sub(r'(<footer>.*?<span>).*?(</span>)', lambda m: m.group(1) + 'Gesammelt mit Dank. Verlinkt im Original.<br>' + escape(translations['de']['project_notice']) + m.group(2), press, count=1, flags=re.S)
    result['presse/index.html'] = press

    routes = {entry['code']: entry['home'] for entry in config['languages']}
    language_template = (ROOT / 'tools/templates/language.js').read_text(encoding='utf-8')
    result['assets/language.js'] = language_template.replace('{{language_routes}}', json.dumps(routes, ensure_ascii=False, separators=(',', ':')))

    urls = [config['source_url'] + '/']
    urls.extend(config['source_url'] + '/' + entry['home'] for entry in config['languages'])
    urls.append(config['source_url'] + '/presse/')
    urls.extend(config['source_url'] + '/' + str(page_path(code, kind).parent) + '/' for code in translations for kind in ('imprint', 'privacy'))
    ET.register_namespace('', 'http://www.sitemaps.org/schemas/sitemap/0.9')
    sitemap = ET.Element('{http://www.sitemaps.org/schemas/sitemap/0.9}urlset')
    for url in urls:
        item = ET.SubElement(sitemap, '{http://www.sitemaps.org/schemas/sitemap/0.9}url')
        ET.SubElement(item, '{http://www.sitemaps.org/schemas/sitemap/0.9}loc').text = url
    result['sitemap.xml'] = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(sitemap, encoding='unicode') + '\n'
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='report stale generated files without writing')
    args = parser.parse_args()
    try:
        generated = outputs()
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))
    stale = []
    for name, content in generated.items():
        path = ROOT / name
        if not path.exists() or path.read_text(encoding='utf-8') != content:
            stale.append(name)
            if not args.check:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding='utf-8')
    if args.check and stale:
        parser.error('Run python tools/render-legal-pages.py; stale outputs: ' + ', '.join(stale))
    print(f'Validated 20 legal translations; {len(generated)} static outputs ' + ('checked.' if args.check else f'rendered ({len(stale)} updated).'))


if __name__ == '__main__':
    main()
