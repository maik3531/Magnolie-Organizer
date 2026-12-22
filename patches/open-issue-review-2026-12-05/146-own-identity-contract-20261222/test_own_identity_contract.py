import copy
import unittest
from own_identity_contract import capture, resolve

SOURCE = "generic-dav-addressbook:fixture-a"
OTHER = "generic-dav-addressbook:fixture-b"
TOKEN = "urn:magnolie:import:notes:" + "a" * 64


def book():
    return {"syncEpoch": "epoch-1", "eigenesProfil": {"version": 1, "kind": "own_profile", "id": "self-1",
            "data": {"vorname": "Fixture", "geburtstag": "--05-10"}},
            "kontakte": [{"id": "a", "uid": "uid-a", "vorname": "Fixture", "geburtstag": "--05-10",
                          "syncQuellen": {SOURCE: {"id": "/self.vcf", "etag": "v1"}}},
                         {"id": "b", "uid": "uid-b", "vorname": "Fixture", "geburtstag": "--05-10",
                          "syncQuellen": {OTHER: {"id": "/self.vcf", "etag": "v1"}}}]}


class Contract(unittest.TestCase):
    def setUp(self):
        self.book = book()
        self.proof = capture(self.book, contact_id="a", kind="provider", source=SOURCE,
                             object_id="/self.vcf", confirmed=True)
        self.assertIsNotNone(self.proof)

    def check(self, expected, proof=None):
        if proof is None:
            proof = self.proof
        before = copy.deepcopy((self.book, proof))
        self.assertEqual(resolve(self.book, proof), expected)
        self.assertEqual((self.book, proof), before)

    def test_exact_provider_and_distinct_source(self): self.check("a")
    def test_missing_confirmation(self):
        self.assertIsNone(capture(self.book, contact_id="a", kind="provider", source=SOURCE, object_id="/self.vcf"))
    def test_wrong_profile(self):
        self.book["eigenesProfil"]["id"] = "self-2"; self.check(None)
    def test_wrong_epoch(self):
        self.book["syncEpoch"] = "epoch-2"; self.check(None)
    def test_missing_epoch(self):
        self.book["syncEpoch"] = ""; self.check(None)
    def test_bad_profile_version(self):
        self.book["eigenesProfil"]["version"] = True; self.check(None)
    def test_same_name_and_birthday_no_binding(self):
        del self.book["kontakte"][0]["syncQuellen"]; self.check(None)
    def test_same_object_in_other_source(self):
        self.book["kontakte"][0]["syncQuellen"] = {OTHER: {"id": "/self.vcf"}}; self.check(None)
    def test_duplicate_provider_object(self):
        self.book["kontakte"][1]["syncQuellen"][SOURCE] = {"id": "/self.vcf"}; self.check(None)
    def test_etag_change(self):
        self.book["kontakte"][0]["syncQuellen"][SOURCE]["etag"] = "v2"; self.check("a")
    def test_provider_reassignment(self):
        self.book["kontakte"][0]["syncQuellen"][SOURCE]["id"] = "/other.vcf"; self.check(None)
    def test_provider_conflict(self):
        self.book["kontakte"][0]["kontaktProviderKonflikte"] = {SOURCE: {"entfernt": True}}; self.check(None)
    def test_other_provider_conflict(self):
        self.book["kontakte"][0]["kontaktProviderKonflikte"] = {OTHER: {"entfernt": True}}; self.check("a")
    def test_unproven_move(self):
        self.book["kontakte"][0]["id"] = "new"; self.check(None)
    def test_merge_requires_fresh_confirmation(self):
        self.book["kontakte"][0].update(id="new", kontaktAliase={"ids": ["a"]}); self.check(None)
        new_proof = capture(self.book, contact_id="new", kind="provider", source=SOURCE, object_id="/self.vcf", confirmed=True)
        self.assertIsNotNone(new_proof); self.check("new", new_proof)
    def test_stale_alias_cannot_capture(self):
        self.book["kontakte"][0].update(id="new", kontaktAliase={"ids": ["a"]})
        self.assertIsNone(capture(self.book, contact_id="a", kind="provider", source=SOURCE, object_id="/self.vcf", confirmed=True))
    def test_reused_anchor(self):
        self.book["kontakte"][0].update(id="new", kontaktAliase={"ids": ["a"]})
        self.book["kontakte"][1]["id"] = "a"; self.check(None)
    def test_ambiguous_alias(self):
        self.book["kontakte"][0].update(id="new", kontaktAliase={"ids": ["a"]})
        self.book["kontakte"][1]["kontaktAliase"] = {"ids": ["a"]}; self.check(None)
    def test_duplicate_current_id(self):
        self.book["kontakte"][1]["id"] = "a"; self.check(None)
    def test_deleted_contact(self):
        self.book["kontakte"].pop(0); self.check(None)
    def test_malformed_mapping(self):
        self.book["kontakte"][1]["syncQuellen"] = []; self.check(None)
    def test_malformed_aliases(self):
        self.book["kontakte"][1]["kontaktAliase"] = {"ids": "a"}; self.check(None)
    def test_unknown_proof_field(self): self.check(None, dict(self.proof, write=True))
    def test_exact_case(self): self.check(None, dict(self.proof, object_id="/SELF.vcf"))
    def test_roundtrip(self):
        import json
        self.book, self.proof = json.loads(json.dumps([self.book, self.proof])); self.check("a")
    def test_import_identity(self):
        self.book["kontakte"][0]["importBindungen"] = [TOKEN]
        proof = capture(self.book, contact_id="a", kind="import", source="", object_id=TOKEN, confirmed=True)
        self.assertIsNotNone(proof); self.check("a", proof)
        self.book["kontakte"][1]["importBindungen"] = [TOKEN]; self.check(None, proof)
    def test_import_conflict(self):
        self.book["kontakte"][0]["importBindungen"] = [TOKEN]
        proof = capture(self.book, contact_id="a", kind="import", source="", object_id=TOKEN, confirmed=True)
        self.assertIsNotNone(proof)
        self.book["kontakte"][0]["importKonflikt"] = True; self.check(None, proof)
    def test_invalid_import_token(self):
        self.assertIsNone(capture(self.book, contact_id="a", kind="import", source="", object_id="uid-a", confirmed=True))
    def test_local_identity(self):
        del self.book["kontakte"][0]["syncQuellen"]
        proof = capture(self.book, contact_id="a", kind="local", source="", object_id="uid-a", confirmed=True)
        self.assertIsNotNone(proof); self.check("a", proof)
        self.book["kontakte"][0].update(id="new", kontaktAliase={"ids": ["a"]}); self.check(None, proof)
    def test_local_proof_cannot_grant_provider_binding(self):
        del self.book["kontakte"][0]["syncQuellen"]
        proof = capture(self.book, contact_id="a", kind="local", source="", object_id="uid-a", confirmed=True)
        self.assertIsNotNone(proof)
        self.book["kontakte"][0]["syncQuellen"] = {SOURCE: {"id": "/self.vcf"}}; self.check(None, proof)
    def test_two_independent_confirmed_sources(self):
        proof = capture(self.book, contact_id="b", kind="provider", source=OTHER, object_id="/self.vcf", confirmed=True)
        self.assertIsNotNone(proof); self.check("a"); self.check("b", proof)
    def test_wrong_type_version(self): self.check(None, dict(self.proof, version=True))


if __name__ == "__main__":
    unittest.main(verbosity=2)
