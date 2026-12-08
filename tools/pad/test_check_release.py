#!/usr/bin/env python3
"""Regression tests for the Windows PAD release freshness guard (Refs #595)."""
import contextlib
import copy
import datetime as dt
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_release
import maintain


def release(version="2.0.34", size=177094691,
            published_at="2026-12-05T10:18:36Z"):
    """Minimal independent GitHub release fixture, with no network access."""
    tag = "v" + version
    name = f"Magnolie-Organizer-Windows-{version}-Setup-x64.exe"
    return {
        "tag_name": tag,
        "html_url": maintain.REPO + "/releases/tag/" + tag,
        "draft": False,
        "prerelease": False,
        "created_at": "2026-12-03T08:00:00Z",
        "published_at": published_at,
        "assets": [{
            "name": name,
            "state": "uploaded",
            "size": size,
            "browser_download_url": maintain.REPO + "/releases/download/" + tag + "/" + name,
        }],
    }


class ReleaseSelectionTests(unittest.TestCase):
    def test_numeric_version_order_does_not_depend_on_list_or_publish_order(self):
        newest = release("2.0.100", published_at="2026-12-01T10:00:00Z")
        candidates = [release("2.0.9"), newest, release("2.0.34")]
        for ordering in (candidates, list(reversed(candidates))):
            with self.subTest(order=[r["tag_name"] for r in ordering]):
                self.assertEqual(check_release.select_release(ordering), newest)

    def test_ignores_notes_linux_drafts_and_prereleases(self):
        stable = release()
        ignored = []
        for tag in ("notes-v99.0.0", "v99.0.0-linux", "v99.0.0-beta.1"):
            item = release("99.0.0")
            item["tag_name"] = tag
            item["html_url"] = maintain.REPO + "/releases/tag/" + tag
            ignored.append(item)
        draft = release("100.0.0")
        draft["draft"] = True
        preview = release("101.0.0")
        preview["prerelease"] = True
        self.assertEqual(check_release.select_release(ignored + [draft, stable, preview]), stable)

    def test_empty_or_unusable_release_list_is_not_success(self):
        draft = release()
        draft["draft"] = True
        for candidates in ([], [draft]):
            with self.subTest(candidates=candidates), self.assertRaises(ValueError):
                check_release.select_release(candidates)

    def test_malformed_release_collection_is_rejected(self):
        for candidates in ({}, None, [None], ["v2.0.34"]):
            with self.subTest(candidates=candidates), self.assertRaises(ValueError):
                check_release.select_release(candidates)

    def test_missing_latest_installer_does_not_fall_back_to_old_release(self):
        newest = release("2.0.35")
        newest["assets"] = []
        with self.assertRaises(ValueError):
            check_release.select_release([release(), newest])

    def test_duplicate_latest_installer_is_not_accepted(self):
        newest = release("2.0.35")
        newest["assets"].append(copy.deepcopy(newest["assets"][0]))
        with self.assertRaises(ValueError):
            check_release.select_release([release(), newest])

    def test_unready_latest_installer_is_not_hidden_by_older_release(self):
        newest = release("2.0.35")
        newest["assets"][0]["state"] = "starter"
        with self.assertRaises(ValueError):
            check_release.select_release([newest, release()])

    def test_foreign_release_repository_is_rejected(self):
        newest = release("2.0.35")
        newest["html_url"] = "https://github.com/someone/other/releases/tag/v2.0.35"
        with self.assertRaises(ValueError):
            check_release.select_release([release(), newest])

    def test_foreign_installer_url_is_rejected(self):
        newest = release("2.0.35")
        newest["assets"][0]["browser_download_url"] = "https://example.org/setup.exe"
        with self.assertRaises(ValueError):
            check_release.select_release([release(), newest])

    def test_invalid_installer_sizes_are_rejected(self):
        for size in (True, False, 0, -1, "177094691", 177094691.0, None):
            with self.subTest(size=size), self.assertRaises(ValueError):
                check_release.select_release([release(size=size)])

    def test_missing_or_mistyped_release_metadata_is_rejected(self):
        mutations = [
            ("published_at", None),
            ("published_at", "not-a-date"),
            ("published_at", "2026-12-05T10:18:36"),
            ("draft", "false"),
            ("prerelease", 0),
            ("assets", {}),
            ("assets", [None]),
        ]
        for key, value in mutations:
            item = release()
            item[key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                check_release.select_release([item])
        item = release()
        del item["published_at"]
        with self.assertRaises(ValueError):
            check_release.select_release([item])

    def test_release_date_is_utc_publication_not_commit_creation(self):
        item = release(published_at="2026-12-06T00:15:00+02:00")
        self.assertEqual(maintain.facts(item)[2], dt.date(2026, 12, 5))
        item["published_at"] = "2026-12-05T23:15:00-02:00"
        self.assertEqual(maintain.facts(item)[2], dt.date(2026, 12, 6))


class ReleaseTransportTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(urllib.request, "build_opener")
        self.addCleanup(patcher.stop)
        self.builder = patcher.start()
        self.open = self.builder.return_value.open

    @staticmethod
    def response(data, status=200, raw=False):
        payload = data if raw else json.dumps(data).encode("utf-8")
        response = io.BytesIO(payload)
        response.status = status
        return response

    def test_reads_later_pages_even_when_first_page_contains_stable_releases(self):
        first = [release(f"2.0.{number}") for number in range(100)]
        later = release("3.0.0")
        self.open.side_effect = [self.response(first), self.response([later])]
        result = check_release.fetch_releases("test-token")
        self.assertEqual(result, first + [later])
        self.assertEqual(check_release.select_release(result), later)
        self.assertEqual(self.open.call_count, 2)
        for page, call in enumerate(self.open.call_args_list, start=1):
            request = call.args[0]
            self.assertEqual(request.full_url,
                             f"{check_release.API}?per_page=100&page={page}")
            self.assertEqual(request.get_header("Authorization"), "Bearer test-token")
            self.assertGreater(call.kwargs["timeout"], 0)
            self.assertLessEqual(call.kwargs["timeout"], 20)

    def test_exactly_full_last_page_requires_an_additional_empty_page(self):
        first = [release(f"2.0.{number}") for number in range(100)]
        self.open.side_effect = [self.response(first), self.response([])]
        self.assertEqual(check_release.fetch_releases(), first)
        self.assertEqual(self.open.call_count, 2)
        self.assertIsNone(self.open.call_args.args[0].get_header("Authorization"))

    def test_second_page_failure_cannot_return_partial_first_page(self):
        first = [release(f"2.0.{number}") for number in range(100)]
        self.open.side_effect = [self.response(first), urllib.error.URLError("unavailable")]
        with self.assertRaisesRegex(ValueError, "page 2"):
            check_release.fetch_releases()

    def test_http_and_timeout_errors_are_failures(self):
        errors = [
            urllib.error.HTTPError(check_release.API, 403, "rate limited", {}, None),
            urllib.error.HTTPError(check_release.API, 500, "server failed", {}, None),
            urllib.error.URLError("connection failed"),
            TimeoutError("read timed out"),
        ]
        for error in errors:
            self.open.side_effect = error
            with self.subTest(error=type(error).__name__), self.assertRaises(ValueError):
                check_release.fetch_releases()

    def test_non_success_status_is_rejected(self):
        self.open.return_value = self.response([], status=304)
        with self.assertRaisesRegex(ValueError, "HTTP 304"):
            check_release.fetch_releases()

    def test_invalid_json_and_non_list_api_responses_are_rejected(self):
        payloads = [b"{broken", b"\xff", b"null", b'{"message":"rate limited"}',
                    json.dumps([release()] * 101).encode("utf-8")]
        for payload in payloads:
            self.open.return_value = self.response(payload, raw=True)
            with self.subTest(payload=payload[:35]), self.assertRaises(ValueError):
                check_release.fetch_releases()

    def test_oversized_response_is_rejected_before_json_is_used(self):
        with mock.patch.object(check_release, "MAX_RESPONSE_BYTES", 8):
            self.open.return_value = self.response(b"[        ]", raw=True)
            with self.assertRaisesRegex(ValueError, "size limit"):
                check_release.fetch_releases()

    def test_page_limit_does_not_make_an_incomplete_list_successful(self):
        full = [release(f"2.0.{number}") for number in range(100)]
        self.open.side_effect = [self.response(full), self.response(full)]
        with mock.patch.object(check_release, "MAX_PAGES", 2):
            with self.assertRaisesRegex(ValueError, "incomplete"):
                check_release.fetch_releases()
        self.assertEqual(self.open.call_count, 2)

    def test_elapsed_total_time_stops_before_requesting_another_page(self):
        full = [release(f"2.0.{number}") for number in range(100)]
        self.open.return_value = self.response(full)
        with mock.patch.object(check_release.time, "monotonic", side_effect=[0, 0, 1, 121]):
            with self.assertRaisesRegex(ValueError, "total time"):
                check_release.fetch_releases()
        self.assertEqual(self.open.call_count, 1)

    def test_final_response_after_total_deadline_is_not_accepted(self):
        self.open.return_value = self.response([release()])
        with mock.patch.object(check_release.time, "monotonic", side_effect=[0, 0, 121]):
            with self.assertRaisesRegex(ValueError, "total time"):
                check_release.fetch_releases()

    def test_redirect_handler_does_not_forward_authorization(self):
        request = urllib.request.Request(check_release.API,
                                         headers={"Authorization": "Bearer test-token"})
        result = check_release.NoRedirect().redirect_request(
            request, None, 302, "Found", {}, "https://example.org/capture")
        self.assertIsNone(result)


class FreshnessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.feed = self.folder / "pad.xml"
        self.snapshot = self.folder / "release.json"
        self.reference = self.folder / "releases.json"
        self.current = release()
        self.write_pair(self.current)

    def write_pair(self, item):
        root = ET.fromstring(maintain.FEED.read_bytes())
        version = item["tag_name"][1:]
        date = dt.datetime.fromisoformat(item["published_at"].replace("Z", "+00:00"))
        date = date.astimezone(dt.timezone.utc).date()
        asset = item["assets"][0]
        fields = {
            "Program_Info/Program_Version": version,
            "Program_Info/Program_Release_Year": date.strftime("%Y"),
            "Program_Info/Program_Release_Month": date.strftime("%m"),
            "Program_Info/Program_Release_Day": date.strftime("%d"),
            "Program_Info/File_Info/File_Size_Bytes": str(asset["size"]),
            "Program_Info/File_Info/File_Size_K": f'{asset["size"] / 1024:.2f}',
            "Program_Info/File_Info/File_Size_MB": f'{asset["size"] / 1048576:.2f}',
            "Web_Info/Download_URLs/Primary_Download_URL": asset["browser_download_url"],
        }
        for path, value in fields.items():
            root.find(path).text = value
        self.feed.write_bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True))
        self.snapshot.write_text(json.dumps(item), encoding="utf-8")

    def check(self, releases=None):
        return check_release.check_release(self.feed, self.snapshot,
                                           releases if releases is not None else [self.current])

    def test_current_feed_and_snapshot_pass_without_modification(self):
        before = (self.feed.read_bytes(), self.snapshot.read_bytes())
        self.assertEqual(self.check(), self.current)
        self.assertEqual((self.feed.read_bytes(), self.snapshot.read_bytes()), before)

    def test_stale_feed_and_stale_snapshot_do_not_validate_each_other_as_current(self):
        old = release("2.0.30", 174431464, "2026-10-31T22:04:17Z")
        self.write_pair(old)
        # This was the old success condition even after a newer publication.
        maintain.validate(ET.fromstring(self.feed.read_bytes()), old, quiet=True)
        before = (self.feed.read_bytes(), self.snapshot.read_bytes())
        with self.assertRaises(ValueError) as error:
            self.check([old, self.current])
        self.assertIn("Program_Version", str(error.exception))
        self.assertEqual((self.feed.read_bytes(), self.snapshot.read_bytes()), before)

    def test_fresh_feed_with_stale_saved_metadata_fails(self):
        self.snapshot.write_text(json.dumps(release("2.0.30")), encoding="utf-8")
        with self.assertRaises(ValueError):
            self.check()

    def test_same_version_replaced_installer_size_is_detected(self):
        changed = release(size=177094692)
        with self.assertRaises(ValueError) as error:
            self.check([changed])
        self.assertIn("File_Size_Bytes", str(error.exception))

    def test_same_version_changed_publication_date_is_detected(self):
        changed = release(published_at="2026-12-06T10:18:36Z")
        with self.assertRaises(ValueError) as error:
            self.check([changed])
        self.assertIn("Program_Release_Day", str(error.exception))

    def test_all_release_dependent_pad_fields_are_checked(self):
        changed_fields = {
            "Program_Info/Program_Version": "2.0.30",
            "Program_Info/Program_Release_Year": "2025",
            "Program_Info/Program_Release_Month": "11",
            "Program_Info/Program_Release_Day": "04",
            "Program_Info/File_Info/File_Size_Bytes": "177094690",
            "Program_Info/File_Info/File_Size_K": "172944.04",
            "Program_Info/File_Info/File_Size_MB": "168.90",
            "Web_Info/Download_URLs/Primary_Download_URL": maintain.REPO + "/releases/download/v2.0.30/old.exe",
            "Web_Info/Application_URLs/Application_XML_File_URL": "https://example.org/other.xml",
        }
        original = self.feed.read_bytes()
        for path, value in changed_fields.items():
            root = ET.fromstring(original)
            root.find(path).text = value
            self.feed.write_bytes(ET.tostring(root, encoding="utf-8"))
            with self.subTest(path=path), self.assertRaises(ValueError) as error:
                self.check()
            self.assertIn(path, str(error.exception))

    def test_malformed_xml_and_dtd_are_rejected(self):
        for data in (
            b"<XML_DIZ_INFO>",
            b'<!DOCTYPE XML_DIZ_INFO [<!ENTITY injected "test">]>' + self.feed.read_bytes().split(b"?>", 1)[1],
        ):
            self.feed.write_bytes(data)
            with self.subTest(data=data[:50]), self.assertRaises((ValueError, ET.ParseError)):
                self.check()

    def test_missing_description_section_is_a_validation_error(self):
        root = ET.fromstring(self.feed.read_bytes())
        root.remove(root.find("Program_Descriptions"))
        self.feed.write_bytes(ET.tostring(root, encoding="utf-8"))
        with self.assertRaises(ValueError):
            self.check()

    def run_cli(self, releases=None):
        self.reference.write_text(json.dumps(releases or [self.current]), encoding="utf-8")
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            status = check_release.main([
                "--feed", str(self.feed), "--snapshot", str(self.snapshot),
                "--releases-json", str(self.reference),
            ])
        return status, output.getvalue()

    def test_cli_offline_pass_is_explicit_and_never_uses_network(self):
        before = (self.feed.read_bytes(), self.snapshot.read_bytes())
        with mock.patch.object(check_release, "fetch_releases", side_effect=AssertionError("network")):
            status, output = self.run_cli()
        self.assertEqual(status, 0, output)
        self.assertIn("offline", output.lower())
        self.assertEqual((self.feed.read_bytes(), self.snapshot.read_bytes()), before)

    def test_cli_stale_input_returns_failure_and_changes_no_files(self):
        before = (self.feed.read_bytes(), self.snapshot.read_bytes())
        status, output = self.run_cli([release("2.0.35")])
        self.assertNotEqual(status, 0, output)
        self.assertIn("2.0.35", output)
        self.assertNotIn("Traceback", output)
        self.assertEqual((self.feed.read_bytes(), self.snapshot.read_bytes()), before)

    def test_cli_invalid_json_is_a_failure(self):
        self.reference.write_text("{broken", encoding="utf-8")
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            status = check_release.main([
                "--feed", str(self.feed), "--snapshot", str(self.snapshot),
                "--releases-json", str(self.reference),
            ])
        self.assertNotEqual(status, 0)
        self.assertNotIn("Traceback", output.getvalue())

    def test_network_failure_does_not_fall_back_to_saved_snapshot(self):
        before = (self.feed.read_bytes(), self.snapshot.read_bytes())
        output = io.StringIO()
        with mock.patch.object(check_release, "fetch_releases", side_effect=OSError("API unavailable")):
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                status = check_release.main(["--feed", str(self.feed), "--snapshot", str(self.snapshot)])
        self.assertNotEqual(status, 0)
        self.assertIn("API unavailable", output.getvalue())
        self.assertNotIn("Traceback", output.getvalue())
        self.assertEqual((self.feed.read_bytes(), self.snapshot.read_bytes()), before)


if __name__ == "__main__":
    unittest.main()
