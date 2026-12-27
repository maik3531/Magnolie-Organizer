"""Read-only contact protocol and live-request authorization; no real phone."""
import copy
import json
import uuid

import pytest
from test_background_reliability import app, bg, phone, private


class Channel:
    def __init__(self): self.sent = []
    def send(self, message): self.sent.append(copy.deepcopy(message))


@pytest.mark.parametrize("version", [7, 8])
@pytest.mark.parametrize("proxy", [False, True])
@pytest.mark.parametrize("event", ["same", "revoke_at_parse", "lock_at_parse", "disconnected", "reconnected", "key_changed", "version_removed", "remote_revision", "local_revision", "capability_revision", "switched_service", "disabled"])
def test_own_profile_source(private, version, event, proxy, monkeypatch):
    service = phone.PhoneService(str(private / "phone"), "Fixture")
    service.enabled = True
    peer_id = "22222222-2222-4222-8222-222222222222"
    peer = {"device_id": peer_id, "display_name": "Fixture", "static_public": phone.b64(b"p" * 32), "state": "paired",
            "grants": phone.desktop_grants(), "local_grants": phone.desktop_grants(), "capabilities": phone.desktop_capabilities(),
            "last_contact_ms": 0, "bluetooth": {"enabled": False, "address": ""},
            "personal_sync": {"own_device": True, "remote_own_device": True, "auto_wifi": False, "last_report": {}}}
    if version == 7:
        peer["capabilities"]["items"]["device_status"]["versions"].remove(8)
    service.store.peers.append(peer); service.store.save_peers()
    callback_errors = []
    def checked(callback):
        def invoke(*args, **kwargs):
            try:
                return callback(*args, **kwargs)
            except Exception as exc:
                callback_errors.append(exc)
                raise
        return invoke
    report_ids = []
    class ProfileChannel(Channel):
        @checked
        def send(self, message):
            super().send(message)
            if message.get("kind") == "device_status.request":
                body = message["body"]
                assert body["version"] == version and body["action"] == "profile" and body["uids"] == []
                report = {key: value for key, value in body.items() if key != "uids"}
                report.update(total=1, contacts=[], profile={"state": "available", "vcard": "BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Own fixture\r\nEND:VCARD\r\n"})
                if version == 8:
                    report["diagnostics"] = [{"stage": "canonical_header", "rows": 1, "outcome": "ok"}]
                now = phone.now_ms()
                report_ids.append(str(uuid.uuid4()))
                service._receive_contacts(peer, self, {"type": "message", "v": 1, "kind": "device_status.report",
                    "message_id": report_ids[-1], "created_ms": now, "expires_ms": now + 60000, "body": report})
    channel = ProfileChannel(); service.connections[peer_id] = channel
    service.note_controls[channel] = copy.deepcopy({"capabilities.update": peer["capabilities"], "grants.update": peer["grants"],
        "personal_sync.settings": {"format": 1, "own_device": True}})

    channel.reader_nonce = b"x"*32
    from types import SimpleNamespace
    replies=[]
    window=SimpleNamespace(_gesperrt=False,_telefon=service,antwort=lambda name,value:replies.append((name,value)))
    calls = []
    if proxy:
        server = SimpleNamespace(phone_backend=service)

        @checked
        def dispatch(operation, args, path, timeout):
            assert timeout == 30
            calls.append(operation)
            args = json.loads(json.dumps(args))
            bg._request_shape(operation, args)
            value = bg.IPCServer._phone_operation(server, operation, args)
            return json.loads(json.dumps(value))

        monkeypatch.setattr(bg, "ipc_request", dispatch)
        window._telefon = bg.PhoneServiceProxy(path=str(private / "unused"))
    parse=app.vcf_lesen
    parsed=[]
    @checked
    def convert(text):
        decoded=parse(text)
        assert len(decoded["kontakte"])==1
        if event=="revoke_at_parse":
            assert service.contacts_available(peer_id)
            assert service.contact_source_current(peer_id, source_key)
            assert len(channel.sent) == 2
            with service.lock:
                active = service.store.sole_peer(peer_id)
                assert active is peer and service.connections[peer_id] is channel
                local = active["local_grants"]["grants"]
                assert local["device_status"] is True
                local["device_status"] = False
                current = service.store.sole_peer(peer_id)
                assert current["local_grants"]["grants"]["device_status"] is False
                assert current["grants"]["grants"]["device_status"] is True
            assert not service.contacts_available(peer_id)
            assert not service.contact_source_current(peer_id, source_key)
        with service.lock:
            if event == "lock_at_parse":
                window._gesperrt = True
            elif event == "disconnected":
                del service.connections[peer_id]
            elif event == "reconnected":
                other = ProfileChannel()
                other.reader_nonce = b"y"*32
                service.connections[peer_id] = other
                service.note_controls[other] = copy.deepcopy(service.note_controls[channel])
                assert service.contact_source_current(peer_id, source_key)
            elif event == "key_changed":
                peer["static_public"] = phone.b64(b"q"*32)
                assert service.contacts_available(peer_id)
            elif event == "switched_service":
                window._telefon = None
            elif event == "disabled":
                service.enabled = False
            elif event in ("version_removed", "capability_revision", "remote_revision", "local_revision"):
                if event == "version_removed":
                    peer["capabilities"]["items"]["device_status"]["versions"].remove(version)
                else:
                    section = {"capability_revision":"capabilities", "remote_revision":"grants",
                               "local_revision":"local_grants"}[event]
                    peer[section]["revision"] += 1
                service.note_controls[channel]["capabilities.update"] = copy.deepcopy(peer["capabilities"])
                service.note_controls[channel]["grants.update"] = copy.deepcopy(peer["grants"])
                assert service.contact_source_current(peer_id, source_key)
        parsed.append(True)
        return decoded
    monkeypatch.setattr(app,"vcf_lesen",convert)
    import hashlib
    source_key = hashlib.sha256(b"p"*32).hexdigest()
    assert service.contact_source_current(peer_id, source_key)
    request=str(uuid.uuid4())
    app.Fenster._eigenes_profil_telefon(window,{"requestId":request,"kennung":peer_id})
    if callback_errors:
        raise callback_errors[0]
    if proxy:
        assert calls == ["phone_read_own_profile"] + ([] if event == "lock_at_parse" else ["phone_own_profile_source_current"])
    (name,result),=replies
    assert name=="App.eigenesProfilTelefon" and result["requestId"]==request and result["device_id"]==peer_id
    assert parsed == [True]
    report_id, = report_ids
    outgoing, ack = channel.sent
    assert outgoing["type"] == "message" and outgoing["kind"] == "device_status.request"
    assert outgoing["message_id"] != report_id
    request_id = outgoing["body"]["request_id"]
    for identifier in (request_id, outgoing["message_id"], report_id):
        assert str(uuid.UUID(identifier, version=4)) == identifier
    assert outgoing == {
        "type":"message", "v":1, "message_id":outgoing["message_id"],
        "kind":"device_status.request", "created_ms":outgoing["created_ms"],
        "expires_ms":outgoing["created_ms"] + 8000,
        "body":{"version":version, "request_id":request_id, "action":"profile", "offset":0, "uids":[]},
    }
    assert ack == {"type":"ack", "message_id":report_id, "status":"accepted", "error":"none"}
    assert type(result["ok"]) is bool
    if event == "revoke_at_parse":
        assert not service.contacts_available(peer_id)
        assert not service.contact_source_current(peer_id, source_key)
    assert result["ok"]==("data" in result)
    if event=="same":
        assert result["ok"] and service.contacts_available(peer_id)
        assert result["fingerprint"]==phone.fingerprint(b"p"*32)
        assert not service.contact_source_current(peer_id,result["fingerprint"])
        assert not set(result["data"]) & {"id","uid","sync","importBindungen","baumKontakt"}
        assert set(result) == {"requestId","device_id","ok","state","fingerprint","data"}
    else:
        assert result == {"requestId": request, "device_id": peer_id, "ok": False}


@pytest.mark.parametrize("source", [None, [], [7], [7, "a"*64, 0], [True, "a"*64], [7.0, "a"*64],
                                    [9, "a"*64], [7, "A"*64], [8, "0"*63], [7, 42]])
def test_own_profile_source_shape(source):
    peer_id = "22222222-2222-4222-8222-222222222222"
    with pytest.raises(bg.IPCError):
        bg._request_shape("phone_own_profile_source_current", {"peer_id": peer_id, "source": source})


def test_own_profile_legacy():
    peer_id = "22222222-2222-4222-8222-222222222222"
    bg._request_shape("phone_read_own_profile", {"peer_id": peer_id})
    for bad in (False, None, 1, "true", {}):
        with pytest.raises(bg.IPCError):
            bg._request_shape("phone_read_own_profile", {"peer_id": peer_id, "with_source": bad})
