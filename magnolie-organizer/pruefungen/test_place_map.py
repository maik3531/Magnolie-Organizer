"""Exercise the actual map functions with no GTK, network or external launch."""
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch
from urllib.parse import unquote


class PlaceMapTests(unittest.TestCase):
    def setUp(self):
        source = (Path(__file__).resolve().parents[1] / "bin/magnolie-organizer").read_text()
        scope = {"shutil": shutil, "_": lambda s: s}
        exec(source[source.index("def karten_adresse("):source.index("def mail_oeffnen(")], scope)
        self.open = scope["karte_oeffnen"]
        self.point = {"position": {"lat": 51.17, "lon": -14.42}}
        self.calls = []
        self.enterContext(patch.object(shutil, "which", side_effect=lambda name: "/mock/" + name))

    def test_map_and_route(self):
        coords = "51.17000000,-14.42000000"
        for service, target, route in [
                ("auto", "geo:" + coords, "maps:saddr=Weg 1&daddr=" + coords),
                ("gnome-maps", "geo:" + coords, "maps:saddr=Weg 1&daddr=" + coords),
                ("openstreetmap", "https://www.openstreetmap.org/?mlat=51.17000000&mlon=-14.42000000",
                 "https://www.openstreetmap.org/directions?from=Weg 1&to=" + coords),
                ("google", "https://www.google.com/maps/search/?api=1&query=" + coords,
                 "https://www.google.com/maps/dir/?api=1&destination=" + coords + "&origin=Weg 1")]:
            for enabled, expected in [(False, target), (True, route)]:
                self.assertTrue(self.open(self.point, service, self.calls.append, "DE", enabled, "Private\nWeg 1")["ok"])
                self.assertEqual(unquote(self.calls.pop()[-1]), expected)
        self.assertTrue(self.open({"strasse": "Weg 1", "ort": "Berlin"}, "google", self.calls.append)["ok"])
        self.assertTrue(unquote(self.calls.pop()[-1]).endswith("Weg 1, Berlin, Deutschland"))

    def test_reject(self):
        for bad in [True, False, None, "51", [], {}, float("inf"), float("nan"), -91, 91]:
            self.assertFalse(self.open({"position": {"lat": bad, "lon": 1}}, starter=self.calls.append)["ok"])
        for contact in [{**self.point, "ort": "x"}, {"position": {"lat": 1, "lon": 181}},
                        {"position": {"lat": 1, "lon": 1, "uri": "file:"}}, {"position": {}}]:
            self.assertFalse(self.open(contact, starter=self.calls.append)["ok"])
        for options in [dict(route=True), dict(route=True, absender="Name"), dict(dienst="file:")]:
            self.assertFalse(self.open(self.point, starter=self.calls.append, **options)["ok"])
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
