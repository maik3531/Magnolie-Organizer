"""Exercise the calendar write boundary when a provider can ACK readonly writes."""
from types import SimpleNamespace

import pytest

from test_eds_calendar_dedup import m


OPERATIONS = ("create", "modify", "remove", "strict_remove")


class AcceptingClient:
    def __init__(self, readonly=False):
        self.readonly = readonly
        self.writes = []

    def is_online(self):
        return True

    def is_readonly(self):
        if isinstance(self.readonly, Exception):
            raise self.readonly
        return self.readonly

    def create_object_sync(self, *args):
        self.writes.append("create")
        return True, "native-uid"

    def modify_object_sync(self, *args):
        self.writes.append("modify")
        return True

    def remove_object_sync(self, *args):
        self.writes.append("remove")
        return True


@pytest.fixture(autouse=True)
def native_signature(monkeypatch):
    monkeypatch.setitem(m._EDS, "ECal", SimpleNamespace(
        OperationFlags=SimpleNamespace(NONE=0, CONFLICT_FAIL=8, DISABLE_ITIP_MESSAGE=16),
        ObjModType=SimpleNamespace(ALL=3)))
    monkeypatch.setattr(m, "_icomp_aus_text", lambda text: text)


def write(client, operation):
    if operation == "create":
        return m.eds_event_anlegen(client, "owned fixture")
    if operation == "modify":
        return m.eds_event_aendern(client, "owned fixture")
    if operation == "strict_remove":
        return m.eds_event_loeschen_abgesichert(client, "owned-uid")
    return m.eds_event_loeschen(client, "owned-uid")


@pytest.mark.parametrize("operation", OPERATIONS)
def test_readonly_prevents_an_otherwise_accepting_native_write(operation):
    client = AcceptingClient(True)
    with pytest.raises(PermissionError) as rejected:
        write(client, operation)
    assert str(rejected.value) == m._nur_lesen_text()
    assert client.writes == []


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("unknown", [None, 0])
def test_unknown_native_rights_do_not_grant_write_permission(operation, unknown):
    client = AcceptingClient(unknown)
    with pytest.raises(RuntimeError):
        write(client, operation)
    assert client.writes == []


@pytest.mark.parametrize("operation", OPERATIONS)
def test_unavailable_native_rights_do_not_grant_write_permission(operation):
    client = AcceptingClient(RuntimeError("rights unavailable"))
    with pytest.raises(RuntimeError):
        write(client, operation)
    assert client.writes == []


@pytest.mark.parametrize("operation", OPERATIONS)
def test_missing_native_rights_method_does_not_grant_write_permission(operation):
    client = AcceptingClient()
    client.is_readonly = None
    with pytest.raises(RuntimeError):
        write(client, operation)
    assert client.writes == []


@pytest.mark.parametrize("operation", OPERATIONS)
def test_confirmed_native_write_permission_keeps_existing_ack_path(operation):
    client = AcceptingClient(False)
    result = write(client, operation)
    assert result == ("native-uid" if operation == "create" else None)
    assert client.writes == ["remove" if operation == "strict_remove" else operation]


def test_permission_is_checked_again_after_a_successful_write():
    client = AcceptingClient(False)
    assert write(client, "create") == "native-uid"
    client.readonly = True
    with pytest.raises(PermissionError):
        write(client, "modify")
    assert client.writes == ["create"]


@pytest.mark.parametrize("operation", ("create", "modify", "remove"))
def test_akonadi_retains_its_separate_write_path(monkeypatch, operation):
    class Akonadi:
        def __init__(self):
            self.writes = []

        def create(self, text):
            self.writes.append("create")
            return "akonadi-uid"

        def modify_content(self, text):
            self.writes.append("modify")

        def delete(self, uid):
            self.writes.append("remove")

    monkeypatch.setattr(m, "AkonadiClient", Akonadi)
    client = Akonadi()
    result = write(client, operation)
    assert result == ("akonadi-uid" if operation == "create" else None)
    assert client.writes == [operation]
