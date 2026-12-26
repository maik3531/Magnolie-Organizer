"""Actual Linux stores/crypto/worker; synthetic private profiles, no application startup."""
import copy
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import queue
import stat
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]


class Probe:
    def __init__(self, data, password="fixture-password"):
        self._kennwort = password
        self._aktuelle_daten = copy.deepcopy(data)
        self._daten_sperre = threading.RLock()
        self._speicher_auftraege = queue.Queue()
        self.responses = []
        stored, self._daten_dek, self._daten_dek_kennung, self._daten_umschlag = m.daten_huelle_anlegen(json.dumps(data), password)
        m.speichere_text(stored)
        m.erinnerungsdaten_schreiben(kennwort=password)

    def _journal_snapshot(self, reason):
        return m.journal_snapshot_erzeugen(self._aktuelle_daten, reason, kennwort=self._kennwort)

    def antwort(self, callback, value):
        self.responses.append((callback, value))

    def save(self, data):
        self.responses.clear()
        self._speicher_auftraege.put((42, json.dumps(data)))
        self._speicher_auftraege.put(None)
        m.Fenster._speicher_lauf(self)
        return next(value for name, value in self.responses if name == "App.gespeichert")


def data(label="old", consent=True):
    return {"syncEpoch": "fixture-epoch", "termine": [{"id": "appointment", "titel": label,
        "datum": "2026-09-14", "zeit": "12:00", "standardErinnerung": True}],
        "notizen": [{"id": "note", "text": "PRIVATE-NOTE-NEVER-IN-PROJECTION"}],
        "einstellungen": {"sicherheit": {"erinnernTrotzKennwort": consent}, "erinnerung": {"an": True}}}


class ProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Do not alter the surrounding pytest process's HOME, bus or RLIMIT at
        # collection time. Every test uses the actual stores under its own root.
        global WORK, m
        WORK = tempfile.TemporaryDirectory(prefix="asr03-", dir="/tmp/opencode")
        values = {"DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent-asr03-bus"}
        for key in ("HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_RUNTIME_DIR"):
            target = Path(WORK.name) / key
            target.mkdir(mode=0o700)
            values[key] = str(target)
        cls.environment = patch.dict(os.environ, values)
        cls.environment.start()
        loader = importlib.machinery.SourceFileLoader("asr03_native", str(ROOT / "magnolie-organizer/bin/magnolie-organizer"))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        m = importlib.util.module_from_spec(spec)
        loader.exec_module(m)
        Probe._vielleicht_verschluesseln = m.Fenster._vielleicht_verschluesseln
        Probe._erinnerungsprojektion_aktualisieren = m.Fenster._erinnerungsprojektion_aktualisieren

    @classmethod
    def tearDownClass(cls):
        cls.environment.stop()
        WORK.cleanup()

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="case-", dir=WORK.name))
        self.profile = self.root / "daten.json"
        self.projection = self.root / "erinnerungsdaten.json"
        self.patches = [patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.root)}),
                         patch.object(m, "daten_verzeichnis", lambda: str(self.root)),
                        patch.object(m, "daten_datei", lambda: str(self.profile)),
                        patch.object(m, "erinnerungsdaten_datei", lambda: str(self.projection))]
        for p in self.patches: p.start()
        self.probe = Probe(data())
        # Actual snapshot writer, with its explicit fixture root; no GUI method stub.
        self.probe._journal_snapshot = lambda reason: m.journal_snapshot_erzeugen(
            self.probe._aktuelle_daten, reason, kennwort=self.probe._kennwort, basis=str(self.root))

    def tearDown(self):
        for p in reversed(self.patches): p.stop()

    def stored(self):
        return json.loads(m.entschluesseln(self.profile.read_text(), self.probe._kennwort))

    def assert_warning(self, ack):
        self.assertTrue(ack["ok"])
        self.assertTrue(ack["committed"])
        self.assertTrue(ack["repairPending"])
        self.assertTrue(any(name == "App.erinnerungStand" and not value["ok"] and value["fehler"]
                            for name, value in self.probe.responses))

    def test_committed_source_not_argument_and_explicit_binding(self):
        m.erinnerungsdaten_schreiben(data("UNCOMMITTED"), kennwort=self.probe._kennwort)
        actual = m.erinnerungsdaten_lesen(str(self.projection), profil_pfad=str(self.profile))
        self.assertEqual(actual["termine"][0]["titel"], "old")
        self.assertNotIn("PRIVATE-NOTE", self.projection.read_text())
        self.assertEqual(stat.S_IMODE(self.projection.stat().st_mode), 0o600)
        with self.assertRaises(RuntimeError):
            m.erinnerungsdaten_schreiben(kennwort="wrong-fixture-password")
        self.assertIsNone(m.erinnerungsdaten_lesen(str(self.projection), profil_pfad=str(self.root / "missing.json")))

    def test_exact_detached_absolute_alarms_keep_both_receipts(self):
        book = data()
        appointment = {
            "id": "first", "uid": "stored-occurrence", "icsQuelleId": "fixture-source",
            "icsSerienUid": "wire-series", "titel": "Detached appointment",
            "datum": "2030-05-10", "zeit": "12:00", "notiz": "FIXTURE-PRIVATE-NOTE",
            "icsRoundtrip": ["RECURRENCE-ID:20300507T100000Z", "DTSTART:20300510T120000Z",
                             "BEGIN:VALARM", "ACTION:DISPLAY", "TRIGGER;VALUE=DATE-TIME:20300510T103017Z",
                             "END:VALARM"],
        }
        book["termine"] = [appointment, dict(copy.deepcopy(appointment), id="second")]
        self.assertTrue(self.probe.save(book)["ok"])
        snapshot = m.erinnerungsdaten_lesen(str(self.projection), profil_pfad=str(self.profile))
        self.assertNotIn(appointment["notiz"], self.projection.read_text())
        self.assertEqual(self.stored()["termine"], book["termine"])
        now = datetime(2030, 5, 10, 10, 30, 17)
        with patch.object(m, "_zeitzonenname", return_value="UTC"):
            for source in (book, snapshot):
                result = m.faellige_erinnerungen(source, now, {}, vorlauf=0)
                self.assertEqual(len(result["faellig"]), 1)
                delivered = result["zustand"]["gemeldet"]
                self.assertEqual(set(delivered), {
                    result["faellig"][0]["id"], *result["faellig"][0]["quittungsaliase"]})
                self.assertEqual(len(delivered), 2)
                for key, stamp in delivered.items():
                    # Either old local receipt must survive an upgrade and a reordered book.
                    reversed_source = dict(source, termine=list(reversed(source["termine"])))
                    replay = m.faellige_erinnerungen(reversed_source, now, {"gemeldet": {key: stamp}}, vorlauf=0)
                    self.assertFalse(replay["faellig"])
                    self.assertEqual(replay["zustand"]["gemeldet"], delivered)
                for survivor in source["termine"]:
                    self.assertFalse(m.faellige_erinnerungen(
                        dict(source, termine=[survivor]), now, result["zustand"], vorlauf=0)["faellig"])

            for change in (
                {"icsQuelleId": "another-source"}, {"notiz": "Different local content"},
                {"icsRoundtrip": ["RECURRENCE-ID:20300508T100000Z", *appointment["icsRoundtrip"][1:]]},
                {"icsRoundtrip": [*appointment["icsRoundtrip"][:-2],
                                  "TRIGGER;VALUE=DATE-TIME:20300510T103042Z", "END:VALARM"]},
            ):
                pair = dict(book, termine=[appointment, dict(book["termine"][1], **change)])
                later = now.replace(second=42)
                for source in (pair, m.erinnerungsdaten_auswaehlen(pair)):
                    result = m.faellige_erinnerungen(source, later, {}, vorlauf=0)
                    self.assertEqual(len(result["faellig"]), 2)
                    self.assertFalse(any("quittungsaliase" in item for item in result["faellig"]))
            later_pair = m.faellige_erinnerungen(pair, now, {}, vorlauf=0)
            self.assertEqual(len(later_pair["faellig"]), 1)

            malformed = copy.deepcopy(book)
            for row in malformed["termine"]:
                row["icsRoundtrip"][0] = "RECURRENCE-ID;VALUE=DATE-TIME;VALUE=DATE-TIME:20300507T100000Z"
            for source in (malformed, m.erinnerungsdaten_auswaehlen(malformed)):
                self.assertEqual(len(m.faellige_erinnerungen(source, now, {}, vorlauf=0)["faellig"]), 2)

            old_snapshot = copy.deepcopy(snapshot)
            for row in old_snapshot["termine"]:
                row.pop("icsAusnahmekopie")
            self.assertEqual(len(m.faellige_erinnerungen(old_snapshot, now, {}, vorlauf=0)["faellig"]), 2)

            receipt = self.root / "erinnerungszustand.json"
            with patch.object(m, "erinnerung_zustand_datei", lambda: str(receipt)), \
                 patch.object(m, "wecker_notiz"), patch.object(m, "ton_abspielen"), \
                 patch.object(m, "melden", side_effect=["", "system"]) as notification:
                options = {"vorlauf": 0, "aufgaben": False}
                self.assertEqual(m._erinnerungslauf_aus_daten(snapshot, now, options)["gemeldet"], 0)
                self.assertEqual(m.erinnerung_zustand_lesen()["gemeldet"], {})
                self.assertEqual(m._erinnerungslauf_aus_daten(snapshot, now, options)["gemeldet"], 1)
                self.assertEqual(len(m.erinnerung_zustand_lesen()["gemeldet"]), 2)
                self.assertEqual(stat.S_IMODE(receipt.stat().st_mode), 0o600)
                self.assertEqual(m._erinnerungslauf_aus_daten(snapshot, now, options)["gemeldet"], 0)
                self.assertEqual(notification.call_count, 2)

    def test_detached_relative_and_standard_alarms_keep_trigger_and_occurrence_identity(self):
        book = data()
        appointment = {
            "id": "first", "uid": "stored-occurrence", "icsQuelleId": "fixture-source",
            "icsSerienUid": "wire-series", "titel": "Detached appointment",
            "datum": "2030-05-10", "zeit": "12:00", "endDatum": "2030-05-10", "endZeit": "13:00",
            "icsRoundtrip": ["RECURRENCE-ID:20300507T100000Z", "DTSTART:20300510T120000Z", "DTEND:20300510T130000Z"],
            "alarme": [
                {"offsetMinuten": 15, "related": "START", "aktiviert": True, "aktion": "display"},
                {"offsetMinuten": 60, "related": "END", "aktiviert": True, "aktion": "display"},
            ],
        }
        book["termine"] = [appointment, dict(copy.deepcopy(appointment), id="second")]
        before_start = datetime(2030, 5, 10, 11, 45, tzinfo=timezone.utc)
        at_start = datetime(2030, 5, 10, 12, 0, tzinfo=timezone.utc)
        with patch.object(m, "_zeitzonenname", return_value="UTC"):
            for source in (book, m.erinnerungsdaten_auswaehlen(book)):
                early = m.faellige_erinnerungen(source, before_start, {}, vorlauf=0)
                self.assertEqual(len(early["faellig"]), 1)
                self.assertIn("alarm-START-15", early["faellig"][0]["id"])
                self.assertEqual(len(early["zustand"]["gemeldet"]), 2)
                early_receipt = next(iter(early["zustand"]["gemeldet"].items()))
                at_start_result = m.faellige_erinnerungen(
                    source, at_start, {"gemeldet": dict([early_receipt])}, vorlauf=0)
                self.assertEqual(len(at_start_result["faellig"]), 2)
                self.assertEqual({row["id"].split(":v2:")[1] for row in at_start_result["faellig"]},
                                 {"standard", "alarm-END-60"})
                self.assertEqual(len(at_start_result["zustand"]["gemeldet"]), 6)

            distinct = copy.deepcopy(book)
            distinct["termine"][1]["alarme"].append(
                {"offsetMinuten": 5, "related": "START", "aktiviert": True, "aktion": "display"})
            for source in (distinct, m.erinnerungsdaten_auswaehlen(distinct)):
                separate = m.faellige_erinnerungen(source, at_start, {}, vorlauf=0)["faellig"]
                self.assertEqual(len(separate), 7)
                self.assertEqual(sum("alarm-START-5" in row["id"] for row in separate), 1)
                self.assertFalse(any("quittungsaliase" in row for row in separate))

        fold = dict(copy.deepcopy(appointment), datum="2026-10-25", zeit="02:30", endDatum="", endZeit="", alarme=[])
        fold["icsRoundtrip"] = ["RECURRENCE-ID:20261024T003000Z", "DTSTART:20261025T003000Z"]
        second_fold = dict(copy.deepcopy(fold), id="second",
                           icsRoundtrip=["RECURRENCE-ID:20261024T003000Z", "DTSTART:20261025T013000Z"])
        book["termine"] = [fold, second_fold]
        book["einstellungen"]["regional"] = {"timeZone": "Europe/Berlin"}
        with patch.object(m, "_zeitzonenname", return_value="Europe/Berlin"):
            for source in (book, m.erinnerungsdaten_auswaehlen(book)):
                first = m.faellige_erinnerungen(source, datetime(2026, 10, 25, 0, 30, tzinfo=timezone.utc),
                                                {}, vorlauf=0)
                self.assertEqual(len(first["faellig"]), 1)
                self.assertTrue(first["faellig"][0]["id"].startswith("first@"))
                second = m.faellige_erinnerungen(source, datetime(2026, 10, 25, 1, 30, tzinfo=timezone.utc),
                                                 first["zustand"], vorlauf=0)
                self.assertEqual(len(second["faellig"]), 1)
                self.assertTrue(second["faellig"][0]["id"].startswith("second@"))

    def test_profile_rename_failure_keeps_old_generation(self):
        replace = m.os.replace
        def fail(src, dst):
            if str(dst) == str(self.profile): raise OSError("fixture profile rename")
            return replace(src, dst)
        with patch.object(m.os, "replace", fail): ack = self.probe.save(data("new"))
        self.assertFalse(ack["ok"])
        self.assertEqual(self.stored(), data())
        self.assertEqual(m.erinnerungsdaten_lesen()["termine"][0]["titel"], "old")

    def test_profile_file_fsync_failure_keeps_old_generation(self):
        sync = m.os.fsync
        def fail(fd):
            path = os.readlink(f"/proc/self/fd/{fd}")
            if str(self.root / ".magnolie-") in path: raise OSError("fixture file fsync")
            return sync(fd)
        with patch.object(m.os, "fsync", fail): ack = self.probe.save(data("new"))
        self.assertFalse(ack["ok"])
        self.assertEqual(self.stored(), data())

    def test_profile_directory_fsync_failure_reports_actual_new_primary(self):
        sync = m.os.fsync
        def fail(fd):
            if os.readlink(f"/proc/self/fd/{fd}") == str(self.root): raise OSError("fixture directory fsync")
            return sync(fd)
        with patch.object(m.os, "fsync", fail): ack = self.probe.save(data("new"))
        self.assert_warning(ack)
        self.assertEqual(self.stored(), data("new"))
        self.assertEqual(self.probe._aktuelle_daten, data("new"))
        self.assertIsNone(m.erinnerungsdaten_lesen())
        self.assertTrue(self.probe._erinnerungsprojektion_aktualisieren()["ok"])
        self.assertEqual(m.erinnerungsdaten_lesen()["termine"][0]["titel"], "new")

    def test_projection_phase_failures(self):
        for phase in ("source-fsync", "mirror-delete", "withdrawal-fsync", "temp-fsync", "rename", "directory-fsync"):
            with self.subTest(phase=phase):
                source = data("new-" + phase)
                sync, replace, unlink = m.os.fsync, m.os.replace, m.os.unlink
                after_profile = False
                after_projection = False
                def ren(src, dst):
                    nonlocal after_profile, after_projection
                    if str(dst) == str(self.projection) and phase == "rename": raise OSError("fixture projection rename")
                    result = replace(src, dst)
                    if str(dst) == str(self.profile): after_profile = True
                    if str(dst) == str(self.projection): after_projection = True
                    return result
                def fs(fd):
                    path = os.readlink(f"/proc/self/fd/{fd}")
                    if after_profile:
                        if phase == "source-fsync" and path == str(self.profile): raise OSError("fixture source fsync")
                        if phase == "temp-fsync" and str(self.root / ".magnolie-") in path: raise OSError("fixture projection temp fsync")
                        if phase == "withdrawal-fsync" and path == str(self.root):
                            # The first root sync is the profile commit; fail the second.
                            fs.count += 1
                            if fs.count == 3: raise OSError("fixture projection withdrawal fsync")
                        if phase == "directory-fsync" and after_projection and path == str(self.root): raise OSError("fixture projection directory fsync")
                    return sync(fd)
                fs.count = 0
                def delete(path, *args, **kwargs):
                    if phase == "mirror-delete" and str(path) == str(self.projection) + ".bak": raise OSError("fixture mirror deletion")
                    return unlink(path, *args, **kwargs)
                with patch.object(m.os, "replace", ren), patch.object(m.os, "fsync", fs), patch.object(m.os, "unlink", delete):
                    ack = self.probe.save(source)
                self.assert_warning(ack)
                self.assertEqual(self.stored(), source)
                projected = m.erinnerungsdaten_lesen()
                if projected is not None: self.assertEqual(projected["termine"][0]["titel"], source["termine"][0]["titel"])
                self.assertTrue(self.probe._erinnerungsprojektion_aktualisieren()["ok"])

    def test_withdrawal_delete_failures_never_authorize_old_consent(self):
        for suffix in ("", ".bak"):
            with self.subTest(suffix=suffix):
                self.probe.save(data())
                mirror = Path(str(self.projection) + ".bak")
                mirror.write_bytes(self.projection.read_bytes())
                unlink = m.os.unlink
                def fail(path, *args, **kwargs):
                    if str(path) == str(self.projection) + suffix: raise PermissionError("fixture locked projection")
                    return unlink(path, *args, **kwargs)
                with patch.object(m.os, "unlink", fail): ack = self.probe.save(data("withdrawn", False))
                self.assert_warning(ack)
                self.assertEqual(self.stored(), data("withdrawn", False))
                self.assertIsNone(m.erinnerungsdaten_lesen())
                self.assertTrue(Path(str(self.projection) + suffix).exists(), "privacy residue must be honestly observed")
                self.assertTrue(self.probe._erinnerungsprojektion_aktualisieren()["ok"])
                self.assertFalse(self.projection.exists())
                self.assertFalse(mirror.exists())

    def test_actual_reader_requires_primary_even_with_cached_encrypted_sentinel(self):
        real_open = open
        def inaccessible(path, *args, **kwargs):
            if str(path) == str(self.profile): raise PermissionError("fixture primary inaccessible")
            return real_open(path, *args, **kwargs)
        with patch("builtins.open", inaccessible):
            with self.assertRaises(PermissionError):
                m.erinnerungsdaten_lesen(str(self.projection), profil_pfad=str(self.profile))
            with patch.object(m, "daten_lesen_gepuffert", lambda pfad=None: "verschluesselt"), \
                 patch.object(m, "sitzungsumgebung_uebernehmen", lambda: None), patch.object(m, "wecker_notiz", lambda text: None):
                result = m.erinnerungslauf(als_wecker=True)
                self.assertEqual(result["gemeldet"], 0)
                self.assertTrue(result["fehler"])

    def test_book_read_waits_for_the_receipt_lock(self):
        import fcntl
        path = m.erinnerung_zustand_datei() + ".lock"
        with patch.object(m, "daten_lesen_gepuffert", return_value="verschluesselt") as read, \
             patch.object(m, "sitzungsumgebung_uebernehmen"), \
             patch.object(m, "_erinnerungslauf_aus_daten", return_value={"gemeldet": 0, "fehler": ""}) as scan:
            with open(path, "a", encoding="utf-8") as lock:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.assertEqual(m.erinnerungslauf(als_wecker=True), {"gemeldet": 0, "fehler": ""})
                read.assert_not_called()
                scan.assert_not_called()
                self.assertTrue(self.probe.save(data("new calendar revision"))["committed"])
            self.assertEqual(m.erinnerungslauf(als_wecker=True), {"gemeldet": 0, "fehler": ""})
            read.assert_called_once()
            scan.assert_called_once()
            self.assertEqual(scan.call_args.args[0]["termine"][0]["titel"], "new calendar revision")
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)

    def test_book_cache_rejects_replaced_bytes_with_unchanged_size_and_mtime(self):
        primary = self.root / "synthetic-plain-book.json"
        replacement = self.root / "synthetic-plain-stage.json"
        first, second = json.dumps(data("copy A")), json.dumps(data("copy B"))
        self.assertEqual(len(first.encode()), len(second.encode()))
        primary.write_text(first, encoding="utf-8")
        previous = primary.stat()
        self.assertEqual(m.daten_lesen_gepuffert(primary)["termine"][0]["titel"], "copy A")
        replacement.write_text(second, encoding="utf-8")
        os.utime(replacement, ns=(previous.st_atime_ns, previous.st_mtime_ns))
        os.replace(replacement, primary)
        current = primary.stat()
        self.assertEqual((current.st_size, current.st_mtime_ns), (previous.st_size, previous.st_mtime_ns))
        self.assertEqual(m.daten_lesen_gepuffert(primary)["termine"][0]["titel"], "copy B")

    def test_book_cache_does_not_publish_a_superseded_open_file(self):
        primary = self.root / "synthetic-racing-book.json"
        replacement = self.root / "synthetic-racing-stage.json"
        primary.write_text(json.dumps(data("copy A")), encoding="utf-8")
        replacement.write_text(json.dumps(data("copy B")), encoding="utf-8")
        real_open = open

        def replaced_on_open(path, *args, **kwargs):
            file = real_open(path, *args, **kwargs)
            if path == primary:
                os.replace(replacement, primary)
            return file

        with patch("builtins.open", replaced_on_open):
            self.assertIsNone(m.daten_lesen_gepuffert(primary))
        self.assertEqual(m.daten_lesen_gepuffert(primary)["termine"][0]["titel"], "copy B")

    def calendar_pair(self):
        appointment = {
            "id": "retained-local-appointment", "uid": "stored-occurrence", "icsQuelleId": "fixture-source",
            "icsSerienUid": "wire-series", "titel": "Detached appointment", "datum": "2030-05-10", "zeit": "12:00",
            "opaque": {"stored": ["same", 1]},
            "icsRoundtrip": ["RECURRENCE-ID:20300507T100000Z", "DTSTART:20300510T120000Z",
                             "BEGIN:VALARM", "ACTION:DISPLAY", "TRIGGER;VALUE=DATE-TIME:20300510T103017Z",
                             "END:VALARM"],
        }
        source = data()
        source.update(version=6, termine=[
            dict(appointment, aufgaben=["linked-task-a"]),
            dict(copy.deepcopy(appointment), id="removed-local-appointment", aufgaben=["linked-task-b"]),
        ], aufgaben=[
            {"id": "linked-task-a", "vonTermin": "retained-local-appointment"},
            {"id": "linked-task-b", "vonTermin": "removed-local-appointment", "opaque": 7},
        ])
        self.probe = Probe(source)
        return source

    def offer_calendar_repair(self, source, answer, observed):
        class Dialog:
            def __init__(self, **_):
                pass
            def set_title(self, title):
                observed.append(title)
            def format_secondary_text(self, text):
                observed.append(text)
            def add_button(self, *_):
                pass
            def set_default_response(self, value):
                assert value == 0
            def run(self):
                return answer
            def destroy(self):
                observed.append("destroyed")
        gtk = SimpleNamespace(MessageDialog=Dialog, MessageType=SimpleNamespace(QUESTION=0),
                              ButtonsType=SimpleNamespace(NONE=0), ResponseType=SimpleNamespace(CANCEL=0, OK=1))
        with patch.object(m, "Gtk", gtk):
            return m.Fenster._kalender_reparatur_anbieten(self.probe, source, observed.append)

    def finish_calendar_repair(self):
        glib = SimpleNamespace(idle_add=lambda callback, *args: callback(*args))
        with patch.object(m, "GLib", glib), patch.object(m, "_zeitzonenname", return_value="UTC"):
            self.probe._speicher_auftraege.put(None)
            m.Fenster._speicher_lauf(self.probe)

    def test_calendar_repair_native_decline_keeps_exact_ciphertext(self):
        source = self.calendar_pair()
        before = self.profile.read_bytes()
        observed = []
        self.assertFalse(self.offer_calendar_repair(source, answer=0, observed=observed))
        self.assertIn("Detached appointment", observed[1])
        self.assertEqual(observed[-1], "destroyed")
        self.assertTrue(self.probe._speicher_auftraege.empty())
        self.assertEqual(self.profile.read_bytes(), before)
        self.assertEqual(m.journal_liste(), [])

    def test_calendar_repair_does_not_open_a_dialog_on_a_hidden_tray_start(self):
        source = self.calendar_pair()
        self.probe._speicher_text_verwerfen = lambda: None
        self.probe._tray_einstellungen = {"aktiv": True, "startMinimiert": True}
        self.probe._tray_indikator = object()
        with patch.object(m, "lade_daten", return_value=(source, False, False)), \
                patch.object(m.Fenster, "_start_buch_initialisieren") as initialize, \
                patch.object(m.Fenster, "_kalender_reparatur_anbieten") as offer:
            m.Fenster._oeffnen_oder_sperren(self.probe)
        offer.assert_not_called()
        self.assertIs(initialize.call_args.args[1], source)
        self.assertTrue(self.probe._speicher_auftraege.empty())

    def test_calendar_repair_native_approval_keeps_checkpoint_links_and_receipt(self):
        source = self.calendar_pair()
        before = self.profile.read_bytes()
        periodic = m.journal_snapshot_erzeugen(source, "weekly", self.probe._kennwort)
        self.assertFalse(periodic.get("exactBook"))
        stamp = "2030-05-10 10:30"
        removed = "removed-local-appointment@2030-05-10T10:30:17+00:00:v2:alarm-absolut"
        retained = "retained-local-appointment@2030-05-10T10:30:17+00:00:v2:alarm-absolut"
        self.assertTrue(m.erinnerung_zustand_schreiben({"gemeldet": {removed: stamp}}))
        observed = []
        self.assertTrue(self.offer_calendar_repair(source, answer=1, observed=observed))
        self.assertEqual(self.profile.read_bytes(), before, "approval only queues the worker")
        self.finish_calendar_repair()
        restored = self.stored()
        self.assertEqual(observed[-1], restored)
        self.assertEqual(restored["syncEpoch"], source["syncEpoch"])
        self.assertEqual(len(restored["termine"]), 1)
        self.assertEqual(restored["termine"][0]["aufgaben"], ["linked-task-a", "linked-task-b"])
        self.assertEqual(restored["termine"][0]["opaque"], source["termine"][0]["opaque"])
        self.assertEqual(restored["aufgaben"][1], {"id": "linked-task-b", "vonTermin": "retained-local-appointment", "opaque": 7})
        checkpoint = next(snapshot for snapshot in m.journal_liste()
                          if snapshot["snapshotId"] != periodic["snapshotId"])
        self.assertTrue(checkpoint["exactBook"])
        _, archived = m.journal_snapshot_lesen(checkpoint["snapshotId"], self.probe._kennwort, exakt=True)
        self.assertEqual(archived["daten"], source)
        self.assertEqual(m.erinnerung_zustand_lesen()["gemeldet"], {removed: stamp, retained: stamp})
        self.assertFalse(Path(m._kalender_reparatur_zwischenstand()).exists())

    def test_calendar_repair_worker_rejects_a_changed_primary_after_confirmation(self):
        source = self.calendar_pair()
        observed = []
        self.assertTrue(self.offer_calendar_repair(source, answer=1, observed=observed))
        changed_primary = self.profile.read_bytes() + b"\n"
        self.profile.write_bytes(changed_primary)
        self.finish_calendar_repair()
        self.assertEqual(self.profile.read_bytes(), changed_primary)
        self.assertEqual(m.journal_liste(), [])
        self.assertTrue(self.probe._gesperrt)
        self.assertEqual(observed[-1], "destroyed")

    def test_calendar_repair_recovers_only_a_committed_receipt_transition(self):
        removed = "removed-local-appointment@2030-05-10T10:30:17+00:00:v2:alarm-absolut"
        retained = "retained-local-appointment@2030-05-10T10:30:17+00:00:v2:alarm-absolut"
        stamp = "2030-05-10 10:30"
        sidecar = Path(m._kalender_reparatur_zwischenstand())
        for committed in (False, True):
            with self.subTest(committed=committed):
                source = self.calendar_pair()
                before = self.profile.read_bytes()
                self.assertTrue(m.erinnerung_zustand_schreiben({"gemeldet": {removed: stamp}}))
                observed = []
                self.assertTrue(self.offer_calendar_repair(source, answer=1, observed=observed))
                if committed:
                    failure = patch.object(m, "erinnerung_zustand_schreiben", return_value=False)
                else:
                    failure = patch.object(m, "speichere_text", side_effect=OSError("fixture stopped before replacement"))
                with failure:
                    self.finish_calendar_repair()
                self.assertTrue(sidecar.exists())
                self.assertEqual(self.profile.read_bytes() != before, committed)
                self.assertEqual(m.erinnerung_zustand_lesen()["gemeldet"], {removed: stamp})
                with m._erinnerung_zustand_sperren():
                    m._kalender_reparatur_belege_abschliessen()
                    m._kalender_reparatur_belege_abschliessen()
                self.assertFalse(sidecar.exists())
                expected = {removed: stamp, **({retained: stamp} if committed else {})}
                self.assertEqual(m.erinnerung_zustand_lesen()["gemeldet"], expected)

    def test_calendar_repair_pending_receipts_reject_a_third_primary_or_damaged_ledger(self):
        source = self.calendar_pair()
        removed = "removed-local-appointment@2030-05-10T10:30:17+00:00:v2:alarm-absolut"
        self.assertTrue(m.erinnerung_zustand_schreiben({"gemeldet": {removed: "2030-05-10 10:30"}}))
        self.assertTrue(self.offer_calendar_repair(source, answer=1, observed=[]))
        with patch.object(m, "erinnerung_zustand_schreiben", return_value=False):
            self.finish_calendar_repair()
        sidecar = Path(m._kalender_reparatur_zwischenstand())
        pending = sidecar.read_bytes()
        committed = self.profile.read_bytes()
        ledger = Path(m.erinnerung_zustand_datei())
        receipts = ledger.read_bytes()
        for primary, current_ledger in ((committed + b"\n", receipts), (committed, b'{"gemeldet":')):
            with self.subTest(damaged_ledger=current_ledger != receipts):
                self.profile.write_bytes(primary)
                ledger.write_bytes(current_ledger)
                with m._erinnerung_zustand_sperren(), self.assertRaises(OSError):
                    m._kalender_reparatur_belege_abschliessen()
                self.assertEqual(ledger.read_bytes(), current_ledger)
                self.assertEqual(self.profile.read_bytes(), primary)
                self.assertEqual(sidecar.read_bytes(), pending)

    def test_calendar_repair_does_not_open_or_overwrite_a_damaged_receipt_store(self):
        source = self.calendar_pair()
        before = self.profile.read_bytes()
        ledger = Path(m.erinnerung_zustand_datei())
        ledger.write_bytes(b'{"gemeldet":')
        observed = []
        self.assertTrue(self.offer_calendar_repair(source, answer=1, observed=observed))
        self.finish_calendar_repair()
        self.assertEqual(self.profile.read_bytes(), before)
        self.assertEqual(ledger.read_bytes(), b'{"gemeldet":')
        self.assertEqual(m.journal_liste(), [])
        self.assertEqual(observed[-1], source)
        self.assertTrue(any(name == "App.syncFehler" for name, _ in self.probe.responses))

    def test_calendar_repair_does_not_propose_ambiguous_pairs(self):
        source = self.calendar_pair()
        third = copy.deepcopy(source)
        third["termine"].append(dict(third["termine"][0], id="third-appointment"))
        conflict = copy.deepcopy(source)
        conflict["termine"][1]["opaque"] = {"stored": ["conflict", 1]}
        unknown = dict(source, unknown={"link": source["termine"][1]["id"]})
        wrong_occurrence = copy.deepcopy(source)
        wrong_occurrence["termine"][1]["icsRoundtrip"][0] = "RECURRENCE-ID:20300507T103000Z"
        for book in (third, conflict, unknown, wrong_occurrence):
            with self.subTest(book=book):
                self.assertIsNone(m._kalender_paarplan(book, book["termine"][0]["id"]))

    def test_legacy_projection_and_changed_bytes_ignored(self):
        value = json.loads(self.projection.read_text())
        value.pop("profilSha256")
        self.projection.write_text(json.dumps(value))
        self.assertIsNone(m.erinnerungsdaten_lesen())
        m.erinnerungsdaten_schreiben(kennwort=self.probe._kennwort)
        self.profile.write_text(self.profile.read_text() + "\n")
        self.assertIsNone(m.erinnerungsdaten_lesen())

    def test_false_return_is_reported_not_ignored(self):
        with patch.object(m, "erinnerungsdaten_schreiben", lambda *args, **kwargs: False):
            ack = self.probe.save(data("committed"))
        self.assert_warning(ack)
        self.assertEqual(self.stored(), data("committed"))

    def test_session_crypto_uses_committed_bytes_and_strict_consent(self):
        with patch.object(m, "entschluesseln", side_effect=AssertionError("Autosave must not repeat password KDF")):
            self.assertTrue(m.erinnerungsdaten_schreiben(data("not-committed"),
                schluessel=(self.probe._daten_dek, self.probe._daten_dek_kennung)))
        self.assertEqual(m.erinnerungsdaten_lesen()["termine"][0]["titel"], "old")
        with self.assertRaises(RuntimeError):
            m.erinnerungsdaten_schreiben(schluessel=(self.probe._daten_dek, b"wrong-session-id"))
        value = data("not-authorized", "false")
        self.assertTrue(self.probe.save(value)["ok"])
        self.assertIsNone(m.erinnerungsdaten_lesen())


if __name__ == "__main__":
    unittest.main(verbosity=2)
