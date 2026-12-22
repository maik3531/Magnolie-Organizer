"""Exact #146 identity matching; native private store must attest provenance."""
import re

_FIELDS = {"version", "profile_id", "epoch", "contact_id", "kind", "source", "object_id"}
_IMPORT = re.compile(r"urn:magnolie:import:(?:android|kde|notes):[0-9a-f]{64}")


def _text(value):
    return isinstance(value, str) and 0 < len(value) <= 8192 and bool(value.strip())


def _scope(book):
    if not isinstance(book, dict):
        return None
    profile = book.get("eigenesProfil")
    epoch = book.get("syncEpoch")
    if (not isinstance(profile, dict) or type(profile.get("version")) is not int
            or profile["version"] != 1 or profile.get("kind") != "own_profile"
            or not isinstance(profile.get("data"), dict) or not _text(profile.get("id"))
            or not _text(epoch)):
        return None
    return profile["id"], epoch


def resolve(book, proof):
    """Return a unique current local ID, or None. Read-only; no rights granted.

    proof must come from the trusted, private, explicitly confirmed book state,
    never from a provider response or an imported contact. Exact strings only.
    """
    scope = _scope(book)
    if (scope is None or not isinstance(proof, dict) or set(proof) != _FIELDS
            or type(proof.get("version")) is not int or proof["version"] != 1
            or (proof["profile_id"], proof["epoch"]) != scope
            or not _text(proof["contact_id"]) or not _text(proof["object_id"])):
        return None
    kind, source, oid = proof["kind"], proof["source"], proof["object_id"]
    if kind == "provider":
        if not _text(source):
            return None
    elif kind == "import":
        if source != "" or not _IMPORT.fullmatch(oid):
            return None
    elif kind == "local":
        if source != "":
            return None
    else:
        return None
    contacts = book.get("kontakte")
    if not isinstance(contacts, list) or any(not isinstance(c, dict) or not _text(c.get("id")) for c in contacts):
        return None
    anchor = proof["contact_id"]
    anchors, matches = [], []
    for c in contacts:
        aliases = c.get("kontaktAliase")
        if aliases is not None and not isinstance(aliases, dict):
            return None
        ids = (aliases or {}).get("ids", [])
        if not isinstance(ids, list) or any(not _text(i) for i in ids):
            return None
        if c["id"] == anchor or anchor in ids:
            anchors.append(c)
        if kind == "provider":
            mappings = c.get("syncQuellen")
            if mappings is not None and not isinstance(mappings, dict):
                return None
            mapping = (mappings or {}).get(source)
            if mapping is not None and not isinstance(mapping, dict):
                return None
            match = isinstance(mapping, dict) and mapping.get("id") == oid
        elif kind == "import":
            tokens = c.get("importBindungen", [])
            if not isinstance(tokens, list) or any(not isinstance(t, str) for t in tokens):
                return None
            match = oid in tokens
        else:
            match = c.get("uid") == oid
        if match:
            matches.append(c)
    if len(anchors) != 1 or len(matches) != 1 or anchors[0] is not matches[0]:
        return None
    selected = matches[0]
    if sum(c["id"] == selected["id"] for c in contacts) != 1:
        return None
    if kind == "provider":
        conflicts = selected.get("kontaktProviderKonflikte")
        if conflicts is not None and (not isinstance(conflicts, dict) or source in conflicts):
            return None
    if kind == "import" and selected.get("importKonflikt") is not None and selected.get("importKonflikt") is not False:
        return None
    # An ordinary saved alias is not a trusted eigenidentity migration proof.
    # A new current ID requires a fresh explicit confirmation until a private
    # merge/SaveACK migration contract exists.
    if selected["id"] != anchor:
        return None
    if kind == "local" and (selected.get("syncQuellen") or selected.get("importBindungen")):
        return None
    return selected["id"]


def capture(book, *, contact_id, kind, source, object_id, confirmed=False):
    """Call only after an explicit selection was confirmed in the owning book.

    The caller must enforce trusted UI provenance and SaveACK; a boolean is not
    authentication. Capture cannot select a contact via a stale local ID alias.
    """
    scope = _scope(book)
    if confirmed is not True or scope is None:
        return None
    proof = dict(version=1, profile_id=scope[0], epoch=scope[1], contact_id=contact_id,
                 kind=kind, source=source, object_id=object_id)
    return proof if resolve(book, proof) == contact_id and _text(contact_id) else None
