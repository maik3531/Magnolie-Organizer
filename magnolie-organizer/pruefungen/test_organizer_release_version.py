import json
from pathlib import Path
import plistlib
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "werkzeuge"))
from organizer_release_version import verify_organizer_release_version


@pytest.fixture
def release_sources(tmp_path):
    write_release_sources(tmp_path, "2.1.0")
    return tmp_path


def write_release_sources(root, version):
    sources = {
        "magnolie-organizer/debian/changelog": "magnolie-organizer (2.1.0) stable; urgency=medium\n",
        "magnolie-organizer/bin/magnolie-organizer": 'PROGRAMM_FASSUNG = "2.1.0"\n',
        "magnolie-organizer/web/anwendung.js": 'const FASSUNG = "2.1.0";\n',
        "magnolie-organizer-windows/Directory.Build.props":
            "<Project><PropertyGroup><Version>2.1.0</Version></PropertyGroup></Project>",
        "magnolie-organizer-windows/app/web/anwendung.js": 'const FASSUNG = "2.1.0";\n',
        "magnolie-handbuch/bin/magnolie-handbuch": 'PROGRAMM_FASSUNG = "2.1.0"\n',
        "magnolie-handbuch/debian/changelog": "magnolie-handbuch (2.1.0) stable; urgency=medium\n",
        "magnolie-handbuch/web/version.json": '{"version": "2.1.0"}',
    }
    for name, content in sources.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content.replace("2.1.0", version), encoding="utf-8")


def macos_identity(root, identity_build, plist_build, version="2.1.0"):
    resources = root / "magnolie-organizer-macos/Resources"
    resources.mkdir(parents=True)
    (resources / "BetaIdentity.json").write_text(json.dumps({
        "version": version, "bundleShortVersion": version, "bundleVersion": identity_build,
    }))
    (resources / "Info.plist").write_bytes(plistlib.dumps({
        "MagnolieBetaVersion": version, "CFBundleShortVersionString": version,
        "CFBundleVersion": plist_build,
    }))


def test_source_check_can_use_the_previous_build_number(release_sources):
    macos_identity(release_sources, "2034.1", "2034.1")
    assert verify_organizer_release_version(release_sources, "2.1.0") == "2.1.0"


@pytest.mark.parametrize(("path", "label"), [
    ("magnolie-handbuch/bin/magnolie-handbuch", "Linux handbook launcher"),
    ("magnolie-handbuch/debian/changelog", "Linux handbook package"),
])
def test_official_release_rejects_stale_linux_handbook_version(release_sources, path, label):
    macos_identity(release_sources, "2035", "2035")
    file = release_sources / path
    file.write_text(file.read_text().replace("2.1.0", "2.0.30"))
    with pytest.raises(ValueError, match=label):
        verify_organizer_release_version(release_sources, "2.1.0", require_macos_upgrade=True,
                                         require_new_release=True)


def test_matching_visible_versions_cannot_hide_a_mac_build_mismatch(release_sources):
    macos_identity(release_sources, "2034.2", "2034.1")
    with pytest.raises(ValueError, match="CFBundleVersion differs"):
        verify_organizer_release_version(release_sources, "2.1.0")


@pytest.mark.parametrize("build", ["2033.99", "2034", "2034.1", "2034.1.0"])
def test_release_requires_a_strictly_newer_mac_build(release_sources, build):
    macos_identity(release_sources, build, build)
    with pytest.raises(ValueError, match="newer than the published build"):
        verify_organizer_release_version(release_sources, "2.1.0", require_macos_upgrade=True)


@pytest.mark.parametrize("build", ["2034.1.1", "2034.10", "2035"])
def test_mac_build_is_compared_numerically_and_independently(release_sources, build):
    macos_identity(release_sources, build, build)
    assert verify_organizer_release_version(release_sources, "2.1.0", require_macos_upgrade=True) == "2.1.0"


@pytest.mark.parametrize("build", ["0.9", "2034.1b1", 2035])
def test_mac_build_must_be_a_numeric_string(release_sources, build):
    macos_identity(release_sources, build, build)
    with pytest.raises(ValueError, match="CFBundleVersion must"):
        verify_organizer_release_version(release_sources)


@pytest.mark.parametrize("version", ["2.0.9", "2.0.30", "2.0.34"])
def test_official_release_requires_a_newer_visible_version(tmp_path, version):
    write_release_sources(tmp_path, version)
    macos_identity(tmp_path, "2035", "2035", version)
    assert verify_organizer_release_version(tmp_path, version) == version
    with pytest.raises(ValueError, match="newer than the published version 2.0.34"):
        verify_organizer_release_version(tmp_path, version, require_macos_upgrade=True, require_new_release=True)


@pytest.mark.parametrize("version", ["2.0.35", "2.1.0"])
def test_visible_version_and_native_build_can_advance_independently(tmp_path, version):
    write_release_sources(tmp_path, version)
    macos_identity(tmp_path, "2034.2", "2034.2", version)
    assert verify_organizer_release_version(tmp_path, version, require_macos_upgrade=True,
                                            require_new_release=True) == version
