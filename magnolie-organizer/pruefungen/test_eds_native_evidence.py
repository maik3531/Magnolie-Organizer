"""Reject incomplete independent disk evidence before claiming remote deletion."""
import pytest

from eds_native_provider_probe import disk_events


@pytest.mark.parametrize("text", [
    "",
    "BEGIN:VCALENDAR\nVERSION:2.0\n",
    "BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nUID:guard\nEND:VCALENDAR\n",
    "BEGIN:VEVENT\nUID:guard\nEND:VEVENT\n",
    "BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nSUMMARY:no uid\nEND:VEVENT\nEND:VCALENDAR\n",
    "BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nUID:guard\nEND:VEVENT\n"
    "BEGIN:VEVENT\nUID:guard\nEND:VEVENT\nEND:VCALENDAR\n",
])
def test_incomplete_or_ambiguous_disk_calendar_cannot_confirm_absence(tmp_path, text):
    path = tmp_path / "owned.ics"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(AssertionError):
        disk_events(path)


def test_complete_disk_calendar_keeps_guard_and_unfolds_content(tmp_path):
    path = tmp_path / "owned.ics"
    path.write_bytes(b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\n"
                     b"UID:guard\r\nSUMMARY:Owned write\r\n guard\r\n"
                     b"END:VEVENT\r\nEND:VCALENDAR\r\n")
    assert disk_events(path) == {"guard": {"UID": ["guard"],
                                         "SUMMARY": ["Owned writeguard"]}}


def test_complete_empty_disk_calendar_is_distinct_from_truncation(tmp_path):
    path = tmp_path / "empty.ics"
    path.write_text("BEGIN:VCALENDAR\nVERSION:2.0\nEND:VCALENDAR\n", encoding="utf-8")
    assert disk_events(path) == {}
