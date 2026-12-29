import importlib.machinery
import importlib.util
from pathlib import Path
import time
from unittest.mock import Mock, call

import pytest


PFAD = Path(__file__).resolve().parents[1] / "bin" / "magnolie-organizer"
lader = importlib.machinery.SourceFileLoader("magnolie_eds_test", str(PFAD))
spec = importlib.util.spec_from_loader("magnolie_eds_test", lader)
m = importlib.util.module_from_spec(spec)
lader.exec_module(m)


def vcard(uid="remote-1", name="Remote", rev="20260812T120000Z", birthday=""):
    uid_zeile = "UID:%s\r\n" % uid if uid is not None else ""
    birthday_line = "BDAY:%s\r\n" % birthday if birthday else ""
    return ("BEGIN:VCARD\r\nVERSION:3.0\r\n" + uid_zeile +
             "N:%s;;;;\r\nFN:%s\r\nREV:%s\r\n" %
             (name, name, rev) + birthday_line + "END:VCARD\r\n")


def test_contact_upload_uses_only_current_snapshot_etag_and_preserves_content():
    original = vcard(name="Jürgen", birthday="1980-05-06").replace("END:VCARD",
        'EMAIL;TYPE=HOME:one@example.test\r\nEMAIL;TYPE=WORK:two@example.test\r\n'
        'PHOTO;ENCODING=b;TYPE=JPEG:YWJj\r\nX-GENDER:unspecified\r\n'
        'X-EVOLUTION-WEBDAV-ETAG:old\r\nX-EVOLUTION-WEBDAV-ETAG:current\r\n'
        'X-EVOLUTION-WEBDAV-ETAG:other-source\r\nEND:VCARD')
    remote = {"vcardRoundtrip": ['X-EVOLUTION-WEBDAV-ETAG:current']}
    result = m._eds_vcard_transportstand(original, remote)
    assert result.count('X-EVOLUTION-WEBDAV-ETAG:') == 1
    assert 'X-EVOLUTION-WEBDAV-ETAG:current\r\n' in result
    assert 'old' not in result and 'other-source' not in result
    without_etags = lambda text: [line for line in m._entfalte_zeilen(text)
        if not line.startswith('X-EVOLUTION-WEBDAV-ETAG:')]
    assert without_etags(result) == without_etags(original)
    assert remote == {"vcardRoundtrip": ['X-EVOLUTION-WEBDAV-ETAG:current']}


def test_new_or_local_contact_never_inherits_foreign_transport_etags():
    text = vcard().replace('END:VCARD', 'X-EVOLUTION-WEBDAV-ETAG:foreign\r\nEND:VCARD')
    assert 'X-EVOLUTION-WEBDAV-ETAG' not in m._eds_vcard_transportstand(text)
    assert m._eds_vcard_transportstand(vcard()) == vcard()


def test_conflicting_remote_etags_are_not_silently_overwritten():
    with pytest.raises(ValueError, match='conflicting ETags'):
        m._eds_vcard_transportstand(vcard(), {"vcardRoundtrip": [
            'X-EVOLUTION-WEBDAV-ETAG:first', 'X-EVOLUTION-WEBDAV-ETAG:second']})


def test_unchanged_eds_photo_retains_native_provider_representation():
    photo = 'data:image/jpeg;base64,YWJj'
    text = vcard().replace('END:VCARD', 'PHOTO;ENCODING=b;TYPE=JPEG:YWJj\r\nEND:VCARD')
    original = ['PHOTO;VALUE=uri;X-EVOLUTION-WEBDAV-IMG-URL="https://example.test/photo":file:///synthetic-cache/photo.jpg']
    remote = {'foto': photo, 'vcardRoundtrip': []}
    result = m._eds_vcard_transportstand(text, remote, original)
    assert m._entfalte_zeilen(result)[-2] == original[0]
    assert 'ENCODING=b' not in result
    # Replacing or removing the image remains an explicit real photo change.
    changed = text.replace('YWJj', 'ZGVm')
    assert 'ENCODING=b' in m._eds_vcard_transportstand(changed, remote, original)
    assert 'PHOTO' not in m._eds_vcard_transportstand(vcard(), remote, original)


class Kontakt:
    def __init__(self, text=None, fehler=None):
        self.text = text
        self.fehler = fehler

    def inline_local_photos(self):
        return None

    def to_string(self, _format):
        if self.fehler:
            raise RuntimeError(self.fehler)
        return self.text


class Client:
    def __init__(self, kontakte=None, ergebnis=True, ausnahme=None,
                 refresh=True, capabilities=()):
        self.kontakte = kontakte or []
        self.ergebnis = ergebnis
        self.ausnahme = ausnahme
        self.refresh_ergebnis = refresh
        self.capabilities = list(capabilities)
        self.refreshes = 0

    def get_contacts_sync(self, _abfrage, _abbruch):
        if self.ausnahme:
            raise self.ausnahme
        return self.ergebnis, self.kontakte

    def get_capabilities(self):
        return self.capabilities

    def refresh_sync(self, _abbruch):
        self.refreshes += 1
        return self.refresh_ergebnis


class Probe:
    def __init__(self):
        self.snapshots = []

    def antwort(self, funktion, nutzlast):
        self.funktion = funktion
        self.nutzlast = nutzlast

    def _journal_snapshot(self, grund):
        self.snapshots.append(grund)


def test_addressbook_connect_wait_is_shorter_than_outer_timeout(monkeypatch):
    calls = []

    class Source:
        def get_enabled(self): return True

    class Registry:
        def ref_source(self, _uid): return Source()

    class Connected:
        def is_online(self): return True

    book = type("BookClient", (), {"connect_sync": staticmethod(
        lambda *args: calls.append(args) or Connected())})
    monkeypatch.setitem(m._EDS, "EBook", type("EBook", (), {"BookClient": book}))

    client = m.eds_buch_client(Registry(), "local")

    assert isinstance(client, Connected)
    assert calls[0][1] == 5 and calls[0][1] < m.EDS_OPERATION_TIMEOUT


@pytest.fixture(autouse=True)
def econtact_format(monkeypatch):
    klasse = type("EBookContacts", (), {
        "VCardFormat": type("VCardFormat", (), {"VCARD_30": 1}),
        "Contact": type("Contact", (), {
            "new_from_vcard": staticmethod(lambda value: value)})})
    monkeypatch.setitem(m._EDS, "EBookContacts", klasse)
    monkeypatch.setitem(m._EDS, "buch_ok", True)


def test_strukturierter_vollstaendiger_read():
    gelesen = m.eds_kontakte_lesen(Client([Kontakt(vcard())]))
    assert gelesen["vollstaendig"]
    assert (gelesen["remoteGesamt"], gelesen["serialisiert"],
            gelesen["geparst"], gelesen["gueltigeUids"]) == (1, 1, 1, 1)
    assert gelesen["kontakte"][0]["uid"] == "remote-1"


@pytest.mark.parametrize("client", [
    Client(ausnahme=RuntimeError("get failed")),
    Client(ergebnis=False),
])
def test_get_failure_oder_false_bricht_ab(client):
    with pytest.raises(RuntimeError):
        m.eds_kontakte_lesen(client)


@pytest.mark.parametrize("kontakte", [
    [Kontakt(fehler="to-string")],
    [Kontakt("not a vcard")],
    [Kontakt(vcard(None))],
    [Kontakt(vcard("doppelt")), Kontakt(vcard("doppelt"))],
])
def test_partielle_reads_sind_unvollstaendig(kontakte):
    gelesen = m.eds_kontakte_lesen(Client(kontakte))
    assert not gelesen["vollstaendig"]
    assert gelesen["fehler"]


def sync_lauf(monkeypatch, client, lokale=None, tombstones=None, basis=None,
              anlegen_fehler=False, altbestand=None, buch_uid="google"):
    erstellt, geaendert, geloescht = [], [], []
    monkeypatch.setattr(m, "eds_laden", lambda: True)
    monkeypatch.setattr(m, "eds_registry", lambda: object())
    monkeypatch.setattr(m, "eds_buch_client", lambda _registry, _uid: client)
    def anlegen(_client, text):
        if anlegen_fehler:
            raise RuntimeError("write failed")
        erstellt.append(text)
        _client.kontakte.append(Kontakt(text))
    monkeypatch.setattr(m, "eds_kontakt_anlegen", anlegen)
    def aendern(_client, text):
        uid = m.vcf_lesen(text)["kontakte"][0]["uid"]
        for index, previous in enumerate(_client.kontakte):
            if m.vcf_lesen(previous.text)["kontakte"][0]["uid"] == uid:
                _client.kontakte[index] = Kontakt(text)
                geaendert.append(text)
                return
        raise RuntimeError("fixture contact missing")
    monkeypatch.setattr(m, "eds_kontakt_aendern", aendern)
    monkeypatch.setattr(m, "eds_kontakt_loeschen", lambda _client, uid:
                        geloescht.append(uid))
    probe = Probe()
    letzte = {"kalender": {}, "adressbuecher": {}}
    if altbestand is not None:
        letzte["adressbuecher"][buch_uid] = altbestand
    sync_meta = {"eds": {"adressbuecher": {}}}
    if basis is not None:
        sync_meta["eds"]["adressbuecher"][buch_uid] = basis
    m.Fenster._sync_ausfuehren(probe, {
        "wahl": {"adressbuchUid": buch_uid},
        "daten": {"termine": [], "kontakte": lokale or [], "jahrestage": [],
                  "geloescht": {"termine": [], "kontakte": tombstones or []},
                  "letzterSync": 0, "letzteSyncs": letzte,
                  "syncMetadaten": sync_meta}})
    return probe, erstellt, geaendert, geloescht


def test_group_add_remove_converges_across_two_bound_eds_books_without_resurrection(monkeypatch):
    import copy
    original = vcard("group-contact", "Synthetic").replace("END:VCARD", "CATEGORIES:Colleagues\r\nEND:VCARD")
    baseline = m.vcf_lesen(original)["kontakte"][0]
    local = dict(copy.deepcopy(baseline), sync=True, id="synthetic-local")
    clients = {name: Client([Kontakt(original)]) for name in ("google", "second-book")}
    cursors = {name: {"initialisiert": True, "letzterSync": 100, "remoteAnzahl": 1, "snapshotHash": "a" * 64}
               for name in clients}
    for name in clients:
        m._kontakt_eds_baseline(local, "eds:" + name, baseline)
        local["syncQuellen"]["eds:" + name]["lokalInhaltSha256"] = m._sync_inhalt_hash(baseline, m.KONTAKT_FELDER)
    for groups in (["Colleagues", "Work"], ["Work"], []):
        local["vcardRoundtrip"] = [line for line in local.get("vcardRoundtrip", []) if not line.startswith("CATEGORIES:")]
        if groups:
            local["vcardRoundtrip"].append("CATEGORIES:" + ",".join(groups))
        for name, client in clients.items():
            probe, created, changed, deleted = sync_lauf(monkeypatch, client, [local], basis=cursors[name], buch_uid=name)
            assert not created and not deleted and len(changed) == 1, (groups, name, probe.nutzlast.get("kontaktVorschau"),
                probe.nutzlast.get("bericht"), probe.nutzlast.get("fehler"))
            local = probe.nutzlast["kontakte"][0]
            assert local["id"] == "synthetic-local" and len(local["syncQuellen"]) == 2
            cursors[name] = probe.nutzlast["syncMetadaten"]["eds"]["adressbuecher"][name]
            remote = m.vcf_lesen(client.kontakte[0].text)["kontakte"][0]
            categories = [line for line in remote.get("vcardRoundtrip", []) if line.startswith("CATEGORIES:")]
            assert categories == (["CATEGORIES:" + ",".join(groups)] if groups else [])
        for name, client in clients.items():
            probe, created, changed, deleted = sync_lauf(monkeypatch, client, [local], basis=cursors[name], buch_uid=name)
            assert not created and not changed and not deleted
            local = probe.nutzlast["kontakte"][0]
            categories = [line for line in local.get("vcardRoundtrip", []) if line.startswith("CATEGORIES:")]
            assert categories == (["CATEGORIES:" + ",".join(groups)] if groups else [])


@pytest.mark.parametrize("concurrent", [False, True])
def test_remote_group_removal_is_authoritative_and_competing_local_memberships_require_review(monkeypatch, concurrent):
    import copy
    original = vcard("group-contact", "Synthetic").replace("END:VCARD", "CATEGORIES:Colleagues,Work\r\nEND:VCARD")
    baseline = m.vcf_lesen(original)["kontakte"][0]
    local = dict(copy.deepcopy(baseline), sync=True, id="synthetic-local")
    m._kontakt_eds_baseline(local, "eds:google", baseline)
    if concurrent:
        local["vcardRoundtrip"] = [line.replace("CATEGORIES:Colleagues,Work", "CATEGORIES:Colleagues") for line in local["vcardRoundtrip"]]
    remote = original.replace("CATEGORIES:Colleagues,Work", "CATEGORIES:Work")
    basis = {"initialisiert": True, "letzterSync": 100, "remoteAnzahl": 1, "snapshotHash": "a" * 64}
    probe, created, changed, deleted = sync_lauf(monkeypatch, Client([Kontakt(remote)]), [local], basis=basis)
    assert not created and not changed and not deleted
    actual = probe.nutzlast["kontakte"][0]
    assert actual["id"] == "synthetic-local"
    assert [line for line in actual["vcardRoundtrip"] if line.startswith("CATEGORIES:")] == [
        "CATEGORIES:Colleagues" if concurrent else "CATEGORIES:Work"]
    assert bool(actual.get("kontaktProviderKonflikte")) is concurrent


def test_erster_sync_leer_lokal_remote_voll(monkeypatch):
    client = Client([Kontakt(vcard("r1")), Kontakt(vcard("r2", "Zwei"))],
                    capabilities=["refresh-supported"])
    probe, erstellt, geaendert, geloescht = sync_lauf(monkeypatch, client)
    assert client.refreshes == 0 and probe.snapshots == ["pre-sync"]
    assert {k["uid"] for k in probe.nutzlast["kontakte"]} == {"r1", "r2"}
    assert not erstellt and not geaendert and not geloescht
    assert probe.nutzlast["kontaktVorschau"]["lokalNeu"] == 2
    assert "2 " in probe.nutzlast["bericht"] and "keine Änderungen" not in probe.nutzlast["bericht"]
    assert probe.nutzlast["adressbuchBaselineKandidat"]["initialisiert"]
    assert "google" not in probe.nutzlast["syncMetadaten"]["eds"]["adressbuecher"]


def test_erster_sync_remote_leer_lokal_voll_und_tombstone_blockiert(monkeypatch):
    lokal = [{"uid": "lokal", "nachname": "Lokal", "geaendert": 100,
              "sync": True}]
    probe, erstellt, geaendert, geloescht = sync_lauf(
        monkeypatch, Client([]), lokal, [{"uid": "remote-alt", "zeit": 200}])
    assert [k["uid"] for k in probe.nutzlast["kontakte"]] == ["lokal"]
    assert probe.nutzlast["kontakte"][0]["sync"] is False
    assert not erstellt and not geaendert and not geloescht
    assert probe.nutzlast["kontaktVorschau"]["remoteGemeldet"] == 0
    assert probe.nutzlast["kontaktVorschau"]["modus"] == "erstimport"
    assert "google" not in probe.nutzlast["syncMetadaten"]["eds"]["adressbuecher"]


def test_erster_sync_beide_voll_reichert_eindeutig_an(monkeypatch):
    lokal = [{"uid": "lokal", "nachname": "Remote", "geaendert": 10,
              "sync": False}]
    probe, erstellt, geaendert, geloescht = sync_lauf(
        monkeypatch, Client([Kontakt(vcard("remote-1", "Remote"))]), lokal)
    assert len(probe.nutzlast["kontakte"]) == 1
    assert probe.nutzlast["kontakte"][0]["uid"] == "remote-1"
    assert not erstellt and not geaendert and not geloescht


def test_etablierter_bidirektionaler_sync_und_erfolgszaehler(monkeypatch):
    lokal = [{"uid": "lokal-neu", "nachname": "Lokal", "geaendert": 300,
              "sync": False},
             {"uid": "gemeinsam", "nachname": "Lokal neu", "geaendert": 2000000000000,
              "sync": True}]
    baseline = m.vcf_lesen(vcard("gemeinsam", "Remote alt", "20200101T000000Z"))["kontakte"][0]
    m._kontakt_eds_baseline(lokal[1], "eds:google", baseline)
    lokal[1]["syncQuellen"]["eds:google"]["lokalInhaltSha256"] = m._sync_inhalt_hash(baseline, m.KONTAKT_FELDER)
    client = Client([Kontakt(vcard("remote-neu", "Remote", "20260812T120000Z")),
                     Kontakt(vcard("gemeinsam", "Remote alt", "20200101T000000Z"))])
    basis = {"initialisiert": True, "letzterSync": 100,
             "remoteAnzahl": 1, "snapshotHash": "a" * 64}
    probe, erstellt, geaendert, geloescht = sync_lauf(
        monkeypatch, client, lokal, basis=basis)
    assert {k["uid"] for k in probe.nutzlast["kontakte"]} == {
        "lokal-neu", "gemeinsam", "remote-neu"}
    assert len(erstellt) == 1 and len(geaendert) == 1 and not geloescht
    vorschau = probe.nutzlast["kontaktVorschau"]
    assert vorschau["remoteGeplant"] == {"anlegen": 1, "aendern": 1, "loeschen": 0}
    assert vorschau["remoteErfolgreich"] == vorschau["remoteGeplant"]
    neuer_cursor = probe.nutzlast["syncMetadaten"]["eds"]["adressbuecher"]["google"]
    assert neuer_cursor["initialisiert"] and neuer_cursor["letzterSync"] > basis["letzterSync"]


def test_fehlendes_ruecklesen_nach_schreiben_bestaetigt_keine_baseline(monkeypatch):
    class VerzoegerteSicht(Client):
        def get_contacts_sync(self, _abfrage, _abbruch):
            return True, []
    basis = {"initialisiert": True, "letzterSync": 100, "remoteAnzahl": 0, "snapshotHash": "a" * 64}
    probe, erstellt, _, _ = sync_lauf(monkeypatch, VerzoegerteSicht(),
        [{"uid": "neu", "nachname": "Keep", "geaendert": 200, "sync": False}], basis=basis)
    assert len(erstellt) == 1
    # An uncertain source acknowledgment is not a global contact opt-out (#581).
    assert probe.nutzlast["kontakte"][0]["sync"] is True
    assert not (probe.nutzlast["kontakte"][0].get("syncQuellen") or {}).get("eds:google")
    assert probe.nutzlast["kontakte"][0]["nachname"] == "Keep"
    assert probe.nutzlast["kontaktVorschau"]["fehler"] == 1
    assert probe.nutzlast["syncMetadaten"]["eds"]["adressbuecher"]["google"] == basis


def test_leeres_remote_geburtsdatum_loescht_lokales_nicht(monkeypatch):
    lokal = [{"uid": "gemeinsam", "nachname": "Remote",
              "geburtstag": "1980-04-03", "geburtstagJahrUnbekannt": False,
              "geaendert": 10, "sync": True}]
    baseline = m.vcf_lesen(vcard("gemeinsam", "Remote", birthday="1980-04-03"))["kontakte"][0]
    lokal[0] = dict(baseline, sync=True)
    m._kontakt_eds_baseline(lokal[0], "eds:google", baseline)
    basis = {"initialisiert": True, "letzterSync": 100,
             "remoteAnzahl": 1, "snapshotHash": "e" * 64}
    probe, _erstellt, geaendert, _geloescht = sync_lauf(
        monkeypatch, Client([Kontakt(vcard("gemeinsam", "Remote"))]),
        lokal, basis=basis)
    kontakt = probe.nutzlast["kontakte"][0]
    assert kontakt["geburtstag"] == "1980-04-03"
    assert len(geaendert) == 1
    assert "BDAY:1980-04-03" in geaendert[0]


def test_anderes_remote_geburtsdatum_bleibt_echte_aenderung(monkeypatch):
    lokal = [{"uid": "gemeinsam", "nachname": "Remote",
              "geburtstag": "1980-04-03", "geburtstagJahrUnbekannt": False,
              "geaendert": 10, "sync": True}]
    baseline = m.vcf_lesen(vcard("gemeinsam", "Remote", birthday="1980-04-03"))["kontakte"][0]
    lokal[0] = dict(baseline, sync=True)
    m._kontakt_eds_baseline(lokal[0], "eds:google", baseline)
    basis = {"initialisiert": True, "letzterSync": 100,
             "remoteAnzahl": 1, "snapshotHash": "f" * 64}
    probe, _erstellt, _geaendert, _geloescht = sync_lauf(
        monkeypatch, Client([Kontakt(vcard(
            "gemeinsam", "Remote", birthday="1981-05-04"))]),
        lokal, basis=basis)
    assert probe.nutzlast["kontakte"][0]["geburtstag"] == "1981-05-04"


def test_etabliert_remote_leer_uebernimmt_remote_loeschung(monkeypatch):
    lokal = [{"uid": "weg", "nachname": "Weg", "geaendert": 10, "sync": True}]
    basis = {"initialisiert": True, "letzterSync": 100,
             "remoteAnzahl": 1, "snapshotHash": "b" * 64}
    probe, _erstellt, _geaendert, _geloescht = sync_lauf(
        monkeypatch, Client([]), lokal, basis=basis)
    assert probe.nutzlast["kontakte"] == []
    assert (probe.nutzlast["syncMetadaten"]["eds"]["adressbuecher"]["google"]
            ["letzterSync"] > basis["letzterSync"])


def test_remote_fehler_zaehlt_nicht_als_erfolg_und_schreibt_basis_nicht_fort(
        monkeypatch):
    lokal = [{"uid": "lokal-neu", "nachname": "Lokal", "geaendert": 300,
              "sync": False}]
    basis = {"initialisiert": True, "letzterSync": 100,
             "remoteAnzahl": 0, "snapshotHash": "c" * 64}
    probe, _erstellt, _geaendert, _geloescht = sync_lauf(
        monkeypatch, Client([]), lokal, basis=basis, anlegen_fehler=True)
    vorschau = probe.nutzlast["kontaktVorschau"]
    assert vorschau["remoteGeplant"]["anlegen"] == 1
    assert vorschau["remoteErfolgreich"]["anlegen"] == 0
    assert vorschau["fehler"] == 1
    assert probe.nutzlast["syncMetadaten"]["eds"]["adressbuecher"]["google"] == basis


def test_ausgelieferter_letzte_syncs_altbestand_wird_migriert(monkeypatch):
    altbestand = {"initialisiert": True, "letzterSync": 100,
                  "remoteAnzahl": 1, "snapshotHash": "d" * 64}
    lokal = [{"uid": "weg", "nachname": "Weg", "geaendert": 10, "sync": True}]
    probe, _erstellt, _geaendert, _geloescht = sync_lauf(
        monkeypatch, Client([]), lokal, altbestand=altbestand)
    assert probe.nutzlast["kontakte"] == []
    assert "google" not in probe.nutzlast["letzteSyncs"]["adressbuecher"]
    cursor = probe.nutzlast["syncMetadaten"]["eds"]["adressbuecher"]["google"]
    assert cursor["initialisiert"] and cursor["letzterSync"] > altbestand["letzterSync"]


def test_unvollstaendiger_sync_mutiert_keinen_stand(monkeypatch):
    lokal = [{"uid": "bleibt", "nachname": "Bleibt", "sync": True}]
    client = Client([Kontakt(fehler="kaputt")])
    with pytest.raises(RuntimeError):
        sync_lauf(monkeypatch, client, lokal)
    assert lokal == [{"uid": "bleibt", "nachname": "Bleibt", "sync": True}]


def test_blockierter_eds_aufruf_wird_abgebrochen(monkeypatch):
    class Abbruch:
        def __init__(self):
            self.abgebrochen = False

        def cancel(self):
            self.abgebrochen = True

        def is_cancelled(self):
            return self.abgebrochen

    class GioProbe:
        Cancellable = Abbruch

    monkeypatch.setattr(m, "Gio", GioProbe)

    def blockiert(abbruch):
        while not abbruch.is_cancelled():
            time.sleep(0.001)
        raise RuntimeError("cancelled")

    start = time.monotonic()
    with pytest.raises(RuntimeError) as fehler:
        m._eds_mit_frist(blockiert, 0.02)
    assert str(fehler.value) == m._("The online account operation timed out.")
    assert time.monotonic() - start < 0.5


def test_lesender_eds_aufruf_wird_einmal_wiederholt(monkeypatch):
    monkeypatch.setattr(m, "Gio", None)
    aufrufe = []

    def instabil(_abbruch):
        aufrufe.append(True)
        if len(aufrufe) == 1:
            raise RuntimeError("temporary")
        return "ok"

    assert m._eds_mit_frist(instabil, 0.1, schritt="probe") == "ok"
    assert len(aufrufe) == 2


def test_schreibende_eds_aufrufe_werden_nicht_wiederholt(monkeypatch):
    aufrufe = []

    def mit_frist(_aufruf, **optionen):
        aufrufe.append(optionen)
        return (True, "created-uid") if len(aufrufe) == 1 else True

    monkeypatch.setattr(m, "_eds_mit_frist", mit_frist)
    client = object()
    m.eds_kontakt_anlegen(client, vcard())
    m.eds_kontakt_aendern(client, vcard())
    m.eds_kontakt_loeschen(client, "uid")
    assert [optionen["versuche"] for optionen in aufrufe] == [1, 1, 1]
    assert [optionen["schritt"] for optionen in aufrufe] == [
        "addressbook-write", "addressbook-write", "addressbook-delete"]


@pytest.fixture
def schreibclient(monkeypatch):
    # Den echten Wrapper bis zum Client ausführen, ohne Timer oder GI-Objekte.
    def mit_frist(aufruf, *, versuche, schritt):
        assert versuche == 1
        return aufruf(None)

    monkeypatch.setattr(m, "_eds_mit_frist", mit_frist)
    monkeypatch.setitem(m._EDS, "EBook", None)
    return Mock(spec=["add_contact_sync", "modify_contact_sync", "remove_contact_by_uid_sync"])


@pytest.mark.parametrize("antwort", [
    None, False, True, 1, "", " \t", b"uid-2", (), (True,), (False, "uid-2"),
    (1, "uid-2"), ("ok", "uid-2"), (True, None), (True, ""), (True, " \t"),
    (True, 1), (True, b"uid-2"), (True, "uid-2", "uid-3"), [True, "uid-2"],
])
def test_anlegen_ohne_eindeutige_uid_bricht_nach_einem_aufruf_ab(schreibclient, antwort):
    schreibclient.add_contact_sync.return_value = antwort
    with pytest.raises(RuntimeError):
        m.eds_kontakt_anlegen(schreibclient, vcard())
    assert schreibclient.mock_calls == [call.add_contact_sync(vcard(), 0, None)]


@pytest.mark.parametrize("antwort", ["uid-2", (True, "uid-2")])
def test_anlegen_liefert_bestaetigte_server_uid(schreibclient, antwort):
    schreibclient.add_contact_sync.return_value = antwort
    assert m.eds_kontakt_anlegen(schreibclient, vcard()) == "uid-2"
    assert schreibclient.mock_calls == [call.add_contact_sync(vcard(), 0, None)]


@pytest.mark.parametrize("wrapper, methode, wert", [
    (m.eds_kontakt_aendern, "modify_contact_sync", vcard()),
    (m.eds_kontakt_loeschen, "remove_contact_by_uid_sync", "remote-1"),
])
@pytest.mark.parametrize("antwort", [
    None, False, 0, 1, "ok", (), (False,), (True,), (True, "uid-2"), [True],
])
def test_aendern_und_loeschen_ohne_bestaetigung_brechen_ab(
        schreibclient, wrapper, methode, wert, antwort):
    getattr(schreibclient, methode).return_value = antwort
    with pytest.raises(RuntimeError):
        wrapper(schreibclient, wert)
    assert schreibclient.mock_calls == [getattr(call, methode)(wert, 0, None)]


@pytest.mark.parametrize("wrapper, methode, wert", [
    (m.eds_kontakt_aendern, "modify_contact_sync", vcard()),
    (m.eds_kontakt_loeschen, "remove_contact_by_uid_sync", "remote-1"),
])
def test_aendern_und_loeschen_akzeptieren_true(schreibclient, wrapper, methode, wert):
    getattr(schreibclient, methode).return_value = True
    assert wrapper(schreibclient, wert) is None
    assert schreibclient.mock_calls == [getattr(call, methode)(wert, 0, None)]


def test_erster_sync_retry_erzeugt_keine_dubletten(monkeypatch):
    client = Client([Kontakt(vcard("r1"))])
    erster, *_ = sync_lauf(monkeypatch, client)
    zweiter, erstellt, geaendert, geloescht = sync_lauf(
        monkeypatch, client, erster.nutzlast["kontakte"])
    assert len(zweiter.nutzlast["kontakte"]) == 1
    assert not erstellt and not geaendert and not geloescht


@pytest.mark.parametrize("operation", ["anlegen", "aendern", "loeschen"])
@pytest.mark.parametrize("accepted", [False, True])
def test_schreibquittung_steuert_synczaehler_und_fortschreibung(monkeypatch, operation, accepted):
    # Anders als in sync_lauf bleiben die drei EBook-Wrapper hier aktiv.
    calls = []

    class Schreibbuch(Client):
        def add_contact_sync(self, text, flags, cancellable):
            calls.append("anlegen")
            if accepted:
                self.kontakte.append(Kontakt(text))
            return accepted, "karte"

        def modify_contact_sync(self, text, flags, cancellable):
            calls.append("aendern")
            if accepted:
                self.kontakte[:] = [Kontakt(text)]
            return accepted

        def remove_contact_by_uid_sync(self, uid, flags, cancellable):
            calls.append("loeschen")
            if accepted:
                self.kontakte.clear()
            return accepted

    old = vcard("karte", "Alt", "20200101T000000Z")
    client = Schreibbuch([] if operation == "anlegen" else [Kontakt(old)])
    monkeypatch.setattr(m, "eds_laden", lambda: True)
    monkeypatch.setattr(m, "eds_registry", lambda: object())
    monkeypatch.setattr(m, "eds_buch_client", lambda registry, uid: client)
    local = {"uid": "karte", "nachname": "Neu", "geaendert": 2000000000000,
             "sync": operation != "anlegen"}
    if operation == "aendern":
        remote = m.vcf_lesen(old)["kontakte"][0]
        m._kontakt_eds_baseline(local, "eds:google", remote)
        local["syncQuellen"]["eds:google"]["lokalInhaltSha256"] = m._sync_inhalt_hash(
            remote, m.KONTAKT_FELDER)
    # Abgelaufene Schonfrist: Nur eine bestätigte Löschung darf die Marke entfernen.
    marker = {"uid": "karte", "zeit": 1600000000000}
    monkeypatch.setattr(m, "jetzt_ms", lambda: 2000000000001)
    basis = {"initialisiert": True, "letzterSync": 100,
             "remoteAnzahl": len(client.kontakte), "snapshotHash": "a" * 64}
    probe = Probe()
    m.Fenster._sync_ausfuehren(probe, {
        "wahl": {"adressbuchUid": "google"},
        "daten": {"termine": [], "jahrestage": [], "letzterSync": 100,
                  "kontakte": [] if operation == "loeschen" else [local],
                  "geloescht": {"kontakte": [marker] if operation == "loeschen" else []},
                  "syncMetadaten": {"eds": {"adressbuecher": {"google": dict(basis)}}}}})
    result = probe.nutzlast
    counts = result["kontaktVorschau"]
    assert calls == [operation]
    assert counts["remoteGeplant"][operation] == 1
    assert counts["remoteErfolgreich"][operation] == int(accepted)
    assert counts["fehler"] == int(not accepted)
    assert result["ok"] is accepted
    cursor = result["syncMetadaten"]["eds"]["adressbuecher"]["google"]
    if accepted:
        assert cursor["letzterSync"] > basis["letzterSync"]
    else:
        assert cursor == basis
        assert result["letzterSync"] == 100
    if operation == "loeschen":
        assert result["geloescht"]["kontakte"] == ([] if accepted else [marker])
    else:
        assert result["kontakte"][0]["nachname"] == "Neu"
