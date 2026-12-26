"""Source-only KDE package presentation and legacy upgrade contract."""

import importlib.util
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("kde_profiles", ROOT / "werkzeuge/kde_profiles.py")
profiles = importlib.util.module_from_spec(spec)
spec.loader.exec_module(profiles)


def test_kde_downloads_match_target_artifacts_not_transition_packages():
    # The published release can be newer than the changelog of this source tree.
    changelog = (ROOT.parent / "CHANGELOG.md").read_text(encoding="utf-8")
    release = re.search(r"^## (\d+\.\d+\.\d+) / Notes ", changelog, re.MULTILINE)
    assert release, "Missing published Organizer release in CHANGELOG.md"
    version = release[1]
    names = profiles.artifacts(version)
    release_url = (
        "https://github.com/maik3531/Magnolie-Organizer/releases/download/"
        f"v{version}/"
    )
    deb = f"magnolie-organizer-kde_{version}_amd64.deb"
    rpm = rf"magnolie-organizer-kde-{re.escape(version)}-\d+\.fc42\.x86_64\.rpm"
    assert deb in names
    for filename in ("README.md", "README.DE.md"):
        text = (ROOT.parent / filename).read_text(encoding="utf-8")
        links = re.findall(r"\[([^]]+)\]\(([^)]*/magnolie-organizer-(?:kde|akonadi)[^/)]+)\)", text)
        assert len(links) == 2
        assert all("KDE" in label and url.startswith(release_url) for label, url in links)
        artifacts = [url.removeprefix(release_url) for _, url in links]
        assert deb in artifacts
        assert any(re.fullmatch(rpm, artifact) for artifact in artifacts)
        assert "24.04" in text and "Linux Mint 22" in text
        assert "Debian 13" in text and "Fedora 42" in text
        assert "Ubuntu / Kubuntu" in text and "26.04" in text


def test_kde_descriptions_preserve_technical_upgrade_contract():
    control = (ROOT / "native/akonadi-helper/debian/control").read_text()
    assert control.count("\nPackage:") == 1
    assert "Description: KDE integration add-on for Magnolie Organizer (main application required)\n" in control
    assert "Akonadi" not in control.split("Description:", 1)[1]
    for relation in ("Provides", "Breaks", "Replaces"):
        assert f"{relation}: magnolie-organizer-akonadi (" in control
    assert "Suggests: akonadi-server, kdepim-runtime" in control
    assert "Recommends:" not in control
    depends = next(line for line in control.splitlines() if line.startswith("Depends:"))
    assert "akonadi" not in depends
    assert re.search(r"(?:^Depends:\s*|,\s*)magnolie-organizer(?:\s*\([^)]*\))?(?:,|$)", depends)
    organizer = (ROOT / "debian/control").read_text()
    assert "KDE integration uses existing KDE" in organizer
    assert "Akonadi bridge" not in organizer
    install = (ROOT / "native/akonadi-helper/debian/magnolie-organizer-kde.install").read_text()
    assert "magnolie-akonadi-helper" in install
