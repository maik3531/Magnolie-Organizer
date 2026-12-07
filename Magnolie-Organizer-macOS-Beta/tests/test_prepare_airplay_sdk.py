#!/usr/bin/env python3
"""Real tar/sha256 staging tests; Mach-O inspection is a labelled portable fixture."""
import io
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

BETA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BETA / "tools"))
import prepare_airplay_sdk as prepare


class ImageFixture:
    """Synthetic Mach-O payloads, not an Apple binary execution or native result."""
    def __init__(self, architecture="arm64"):
        self.architecture = architecture
        self.inspected = []

    def inspect(self, path):
        self.inspected.append(path)
        values = json.loads(path.read_bytes()[4:])
        if self.architecture not in values["architectures"] or values["minimum"] != "12.7":
            raise ValueError("Synthetic incompatible image")


class SDKArchive(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.sdk = self.root / "input-sdk"
        self.sdk.mkdir()
        self.apple = ImageFixture()
        self.archive = self.root / "sdk.tar.xz"
        self.output = self.root / "staged"
        self.components = []
        for name, relative, version in (("gstreamer", "GStreamer.framework", "1.28.9"),
                                        ("openssl", "openssl", "3.6.0"),
                                        ("libplist", "libplist", "2.7.0")):
            component = self.sdk / relative
            component.mkdir()
            provenance = {}
            for field, suffix in (("sourceArchives", "source.tar"), ("licenseFiles", "LICENSE.txt")):
                auxiliary = self.sdk / "notices-and-sources" / (name + "-" + suffix)
                auxiliary.parent.mkdir(exist_ok=True)
                auxiliary.write_bytes(b"Synthetic fixture: not corresponding production source")
                provenance[field] = [{"path": auxiliary.relative_to(self.sdk).as_posix(),
                                      "sha256": prepare.sha256(auxiliary)}]
            self.components.append(dict(name=name, root=relative, version=version,
                                        license="synthetic-test", **provenance))
        self.framework = self.sdk / "GStreamer.framework"
        self.framework_version = self.framework / "Versions/1.0"
        for relative in ("lib/gstreamer-1.0", "lib/gio/modules", "lib/pkgconfig", "libexec/gstreamer-1.0"):
            (self.framework_version / relative).mkdir(parents=True, exist_ok=True)
        (self.framework / "Versions/Current").symlink_to("1.0", target_is_directory=True)
        self.framework.joinpath("Headers").symlink_to("Versions/Current/include", target_is_directory=True)
        (self.framework_version / "include").mkdir()
        (self.framework_version / "include/gst.h").write_text("synthetic header")
        self.scanner = self.framework_version / "libexec/gstreamer-1.0/gst-plugin-scanner"
        self.image(self.scanner)
        self.image(self.framework_version / "lib/gstreamer-1.0/libgstlibav.dylib")
        self.image(self.sdk / "openssl/lib/libcrypto.3.dylib")
        self.image(self.sdk / "libplist/lib/libplist-2.0.dylib")
        modules = {
            self.framework_version / "lib/pkgconfig":
                ("gstreamer-1.0", "gstreamer-sdp-1.0", "gstreamer-video-1.0", "gstreamer-app-1.0", "glib-2.0"),
            self.sdk / "openssl/lib/pkgconfig": ("openssl",),
            self.sdk / "libplist/lib/pkgconfig": ("libplist-2.0",),
        }
        for directory, names in modules.items():
            directory.mkdir(parents=True, exist_ok=True)
            for name in names:
                (directory / (name + ".pc")).write_text("prefix=" + str(directory.parent.parent) + "\n")
        self.manifest = {"schemaVersion": 1, "components": self.components}
        self.save_manifest()

    def image(self, path, *, architecture="arm64", minimum="12.7"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"\xcf\xfa\xed\xfe" + json.dumps({
            "architectures": [architecture], "minimum": minimum,
        }).encode())
        path.chmod(0o755)

    def save_manifest(self):
        (self.sdk / "sdk.json").write_text(json.dumps(self.manifest))

    def pack(self):
        return prepare.pack(self.sdk, self.archive, "arm64", apple=self.apple)

    def stage(self, **kwargs):
        return prepare.stage(self.archive, prepare.sha256(self.archive), self.output,
                             "arm64", apple=self.apple, **kwargs)

    def raw_archive(self, entries):
        with tarfile.open(self.archive, "w:xz") as output:
            for name, kind, value in entries:
                info = tarfile.TarInfo(name)
                info.type = kind
                if kind in {tarfile.REGTYPE, tarfile.AREGTYPE}:
                    info.size = len(value)
                    output.addfile(info, io.BytesIO(value))
                elif kind in {tarfile.SYMTYPE, tarfile.LNKTYPE}:
                    info.linkname = value
                    output.addfile(info)
                else:
                    output.addfile(info)

    def rewrite_archive(self, edit):
        replacement = self.root / "replacement.tar.xz"
        with tarfile.open(self.archive, "r:xz") as source, tarfile.open(replacement, "w:xz") as output:
            for member in source:
                content = source.extractfile(member).read() if member.isfile() else None
                if member.name == "sdk.json":
                    value = json.loads(content)
                    edit(value)
                    content = json.dumps(value).encode()
                    member.size = len(content)
                output.addfile(member, io.BytesIO(content) if content is not None else None)
        replacement.replace(self.archive)

    def test_roundtrip_preserves_complete_declared_sdk_with_sources_and_empty_runtime_directory(self):
        before = prepare.SDK(self.sdk).inventory()
        (self.sdk / "unrelated-private-data").write_text("must not enter the archive")
        packaged = self.pack()
        self.assertEqual(prepare.SDK(self.sdk).inventory(), before)
        record = self.stage()
        self.assertEqual(record, packaged)
        self.assertEqual(json.loads((self.output / "sdk-stage.json").read_text()), record)
        self.assertFalse(record["nativeDeviceValidated"])
        self.assertTrue((self.output / "GStreamer.framework/Versions/Current/lib/gio/modules").is_dir())
        self.assertTrue((self.output / "GStreamer.framework/Headers/gst.h").is_file())
        self.assertFalse((self.output / "unrelated-private-data").exists())
        staged = prepare.SDK(self.output)
        self.assertEqual(staged.manifest["target"], prepare.target("arm64"))
        for component in self.components:
            self.assertEqual(staged.manifest["loadPrefixMappings"][str(self.sdk / component["root"])], component["root"])
            for field in ("sourceArchives", "licenseFiles"):
                for entry in component[field]:
                    self.assertEqual(prepare.sha256(self.output / entry["path"]), entry["sha256"])
        self.assertGreaterEqual(len(self.apple.inspected), 8)

    def test_private_umask_does_not_make_framework_directories_owner_only(self):
        self.pack()
        copied = self.root / "bundled-framework"
        previous = os.umask(0o077)
        try:
            self.stage()
            shutil.copytree(self.output / "GStreamer.framework", copied, symlinks=True)
        finally:
            os.umask(previous)
        self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o700)
        for path in self.output.rglob("*"):
            if not path.is_symlink() and path.is_dir():
                with self.subTest(staged=path.relative_to(self.output)):
                    self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o755)
        for relative in (".", "Versions", "Versions/1.0", "Versions/1.0/lib",
                         "Versions/1.0/lib/gstreamer-1.0", "Versions/1.0/lib/gio",
                         "Versions/1.0/lib/gio/modules", "Versions/1.0/include"):
            with self.subTest(copied=relative):
                self.assertEqual(stat.S_IMODE((copied / relative).stat().st_mode), 0o755)
        for relative, mode in (("Versions/1.0/include/gst.h", 0o644),
                               ("Versions/1.0/lib/pkgconfig/gstreamer-1.0.pc", 0o644),
                               ("Versions/1.0/libexec/gstreamer-1.0/gst-plugin-scanner", 0o755)):
            with self.subTest(file=relative):
                self.assertEqual(stat.S_IMODE((copied / relative).stat().st_mode), mode)

    def test_directory_mode_normalization_does_not_follow_symlink_to_sdk_root(self):
        self.raw_archive([("ordinary", tarfile.DIRTYPE, b""),
                          ("root-link", tarfile.SYMTYPE, ".")])
        self.output.mkdir(mode=0o700)
        previous = os.umask(0o077)
        try:
            prepare.extract_archive(self.archive, self.output)
        finally:
            os.umask(previous)
        self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((self.output / "ordinary").stat().st_mode), 0o755)
        self.assertTrue((self.output / "root-link").is_symlink())

    def test_archive_is_deterministic_and_does_not_modify_original_metadata(self):
        original = (self.sdk / "sdk.json").read_bytes()
        first = self.pack()
        other = self.root / "another.tar.xz"
        second = prepare.pack(self.sdk, other, "arm64", apple=self.apple)
        self.assertEqual(self.archive.read_bytes(), other.read_bytes())
        self.assertEqual(first, second)
        self.assertEqual((self.sdk / "sdk.json").read_bytes(), original)

    def test_internal_absolute_framework_link_is_relocated(self):
        current = self.framework / "Versions/Current"
        current.unlink()
        current.symlink_to(self.framework_version, target_is_directory=True)
        self.pack()
        self.stage()
        link = self.output / "GStreamer.framework/Versions/Current"
        self.assertEqual(os.readlink(link), "1.0")
        self.assertTrue(link.resolve().is_relative_to(self.output))

    def test_source_hardlinks_are_stored_as_independent_files(self):
        source = self.framework_version / "include/gst.h"
        os.link(source, source.with_name("other.h"))
        self.pack()
        with tarfile.open(self.archive, "r:xz") as archive:
            self.assertFalse(any(member.islnk() for member in archive))
        self.stage()

    def test_digest_mismatch_precedes_extraction_or_native_inspection(self):
        self.pack()
        self.apple.inspected.clear()
        with patch.object(prepare, "extract_archive") as extraction:
            with self.assertRaisesRegex(ValueError, "checksum"):
                prepare.stage(self.archive, "0" * 64, self.output, "arm64", apple=self.apple)
            extraction.assert_not_called()
        self.assertEqual(self.apple.inspected, [])
        self.assertFalse(self.output.exists())

    def test_missing_and_wrong_target_architecture_never_publish(self):
        for declaration in (None, prepare.target("x86_64"), {"architecture": "arm64", "minimumSystemVersion": "13.0"}):
            with self.subTest(target=declaration):
                self.archive.unlink(missing_ok=True)
                self.pack()
                self.rewrite_archive(lambda value: value.update(target=declaration))
                with self.assertRaisesRegex(ValueError, "target"):
                    self.stage()
                self.assertFalse(self.output.exists())

    def test_bad_library_architecture_and_newer_minimum_are_rejected(self):
        library = self.sdk / "libplist/lib/libplist-2.0.dylib"
        for arch, minimum in (("x86_64", "12.7"), ("arm64", "13.0")):
            with self.subTest(architecture=arch, minimum=minimum):
                self.image(library, architecture=arch, minimum=minimum)
                with self.assertRaisesRegex(ValueError, "incompatible"):
                    self.pack()
                self.assertFalse(self.archive.exists())

    def test_missing_or_changed_corresponding_source_is_rejected(self):
        source = self.sdk / self.components[0]["sourceArchives"][0]["path"]
        source.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.pack()
        source.unlink()
        with self.assertRaisesRegex(ValueError, "Missing"):
            self.pack()
        self.assertFalse(self.archive.exists())

    def test_missing_scanner_and_pkgconfig_module_are_rejected(self):
        self.scanner.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "scanner"):
            self.pack()
        self.scanner.chmod(0o755)
        (self.sdk / "openssl/lib/pkgconfig/openssl.pc").unlink()
        with self.assertRaisesRegex(ValueError, "Missing"):
            self.pack()
        self.assertFalse(self.archive.exists())

    def test_existing_archive_and_existing_output_are_preserved(self):
        self.archive.write_bytes(b"existing archive")
        with self.assertRaisesRegex(ValueError, "retained"):
            self.pack()
        self.assertEqual(self.archive.read_bytes(), b"existing archive")
        self.archive.unlink()
        self.pack()
        self.output.mkdir()
        (self.output / "keep").write_bytes(b"existing output")
        with self.assertRaisesRegex(ValueError, "retained"):
            self.stage()
        self.assertEqual((self.output / "keep").read_bytes(), b"existing output")

    def test_concurrent_output_is_not_replaced_by_publication(self):
        self.pack()
        original = prepare.publish_directory

        def publish(source, destination):
            destination.mkdir()
            (destination / "keep").write_text("other producer")
            return original(source, destination)

        with patch.object(prepare, "publish_directory", side_effect=publish):
            with self.assertRaisesRegex(ValueError, "retained"):
                self.stage()
        self.assertEqual([path.name for path in self.output.iterdir()], ["keep"])

    def test_native_inspection_failure_leaves_no_stage_or_success_record(self):
        self.pack()
        with patch.object(self.apple, "inspect", side_effect=ValueError("binary rejected")):
            with self.assertRaisesRegex(ValueError, "binary rejected"):
                self.stage()
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.root.glob("airplay-sdk-stage-*")), [])

    def test_unsafe_tar_members_and_links_are_rejected_before_publication(self):
        examples = [
            [("../escape", tarfile.REGTYPE, b"bad")],
            [("/absolute", tarfile.REGTYPE, b"bad")],
            [("a/./b", tarfile.REGTYPE, b"bad")],
            [("a\\b", tarfile.REGTYPE, b"bad")],
            [("same", tarfile.REGTYPE, b"a"), ("same", tarfile.REGTYPE, b"b")],
            [("One/a", tarfile.REGTYPE, b"a"), ("one/b", tarfile.REGTYPE, b"b")],
            [("link", tarfile.SYMTYPE, "../escape")],
            [("link", tarfile.SYMTYPE, "/absolute")],
            [("file", tarfile.REGTYPE, b"a"), ("hard", tarfile.LNKTYPE, "file")],
            [("fifo", tarfile.FIFOTYPE, b"")],
            [("a", tarfile.SYMTYPE, "target"), ("a/file", tarfile.REGTYPE, b"bad")],
            [("a", tarfile.REGTYPE, b"a"), ("a/file", tarfile.REGTYPE, b"bad")],
            [("a", tarfile.SYMTYPE, "b"), ("b", tarfile.SYMTYPE, "a")],
            [("a", tarfile.SYMTYPE, "missing")],
        ]
        for entries in examples:
            with self.subTest(entries=entries):
                self.raw_archive(entries)
                with self.assertRaises(ValueError):
                    self.stage()
                self.assertFalse(self.output.exists())
                self.assertFalse((self.root / "escape").exists())

    def test_expansion_and_member_count_bounds_are_enforced(self):
        self.raw_archive([("large", tarfile.REGTYPE, b"12345")])
        with patch.object(prepare, "MAXIMUM_EXPANDED", 4):
            with self.assertRaisesRegex(ValueError, "expansion"):
                self.stage()
        self.raw_archive([("one", tarfile.REGTYPE, b"1"), ("two", tarfile.REGTYPE, b"2")])
        with patch.object(prepare, "MAXIMUM_MEMBERS", 1):
            with self.assertRaisesRegex(ValueError, "Too many"):
                self.stage()
        self.assertFalse(self.output.exists())

    def test_extra_undeclared_file_is_rejected(self):
        self.pack()
        expanded = self.root / "edit"
        expanded.mkdir()
        prepare.extract_archive(self.archive, expanded)
        (expanded / "unlisted").write_text("not a declared SDK input")
        with tarfile.open(self.archive, "w:xz") as archive:
            for path in sorted(expanded.rglob("*")):
                archive.add(path, path.relative_to(expanded).as_posix(), recursive=False)
        with self.assertRaisesRegex(ValueError, "undeclared"):
            self.stage()
        self.assertFalse(self.output.exists())

    def test_packer_refuses_an_archive_that_its_stager_would_reject(self):
        with patch.object(prepare, "MAXIMUM_EXPANDED", 1):
            with self.assertRaisesRegex(ValueError, "expansion"):
                self.pack()
        with patch.object(prepare, "MAXIMUM_MEMBERS", 1):
            with self.assertRaisesRegex(ValueError, "Too many"):
                self.pack()
        alias = self.framework_version / "include/GST.h"
        # A case-insensitive macOS volume cannot store this invalid input pair;
        # hostile archive aliases are tested independently on every filesystem.
        if alias.exists():
            self.assertFalse(self.archive.exists())
            return
        alias.write_text("case alias")
        with self.assertRaisesRegex(ValueError, "case-aliased"):
            self.pack()
        self.assertFalse(self.archive.exists())

    def test_sources_cannot_be_substituted_by_auxiliary_symlinks(self):
        source = self.sdk / self.components[0]["sourceArchives"][0]["path"]
        original = source.read_bytes()
        source.unlink()
        elsewhere = self.sdk / "elsewhere"
        elsewhere.write_bytes(original)
        source.symlink_to("../elsewhere")
        with self.assertRaisesRegex(ValueError, "must not use symlinks"):
            self.pack()
        self.assertFalse(self.archive.exists())

    def test_local_archive_symlink_is_refused(self):
        self.pack()
        link = self.root / "archive-link"
        link.symlink_to(self.archive)
        with self.assertRaises(OSError):
            prepare.stage(link, prepare.sha256(self.archive), self.output, "arm64", apple=self.apple)
        self.assertFalse(self.output.exists())

    def test_url_credentials_plain_http_and_insecure_redirects_are_refused(self):
        for url in ("http://example.test/sdk.tar.xz", "https://user:pass@example.test/sdk.tar.xz",
                    "https://example.test:444/sdk.tar.xz", "https://example.test/sdk.tar.xz#fragment",
                    "https://example.test/\nsdk.tar.xz"):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    prepare.checked_url(url)
        redirect = prepare.HTTPSRedirects()
        with self.assertRaises(ValueError):
            redirect.redirect_request(None, None, 302, "Found", {}, "http://example.test/sdk")

    def test_download_errors_do_not_echo_secret_redirect_urls(self):
        with patch.object(prepare.urllib.request, "build_opener") as opener:
            opener.return_value.open.side_effect = OSError("https://example.test/?secret=hidden")
            with self.assertRaises(RuntimeError) as raised:
                prepare.download_archive("https://example.test/sdk", self.root / "download", "a" * 64)
        self.assertNotIn("hidden", str(raised.exception))
        self.assertNotIn("example.test", str(raised.exception))

    def test_cli_refuses_non_native_host_before_download_or_files(self):
        with patch.object(prepare.platform, "system", return_value="Linux"), \
                patch.object(prepare, "download_archive") as download:
            with self.assertRaisesRegex(RuntimeError, "macOS"):
                prepare.main(["stage", "--url", "https://example.test/sdk", "--sha256", "a" * 64,
                              "--output", str(self.output), "--architecture", "arm64"])
        download.assert_not_called()
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
