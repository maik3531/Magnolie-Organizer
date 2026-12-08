# Verbatim guard from both main and v2.0.34 (connector read).
def nextcloud_jahrestag(item):
    props, tiefe = [], 0
    for line in item.get("icsRoundtrip", []):
        prop = _prop_zerlegen(line)
        if not prop:
            continue
        if prop[0] == "BEGIN":
            tiefe += 1
        elif prop[0] == "END":
            tiefe = max(0, tiefe - 1)
        elif not tiefe:
            props.append(prop)
    return bool(_nextcloud_geburtstagsdatum(props))

def pruefe_jahrestagsbereich(gelesen, text):
    # Existing contact-derived legacy birthday resources have a
    # separate supported duplicate-cleanup/recovery lifecycle.
    # Fence the explicit marker from this confirmed missing scope,
    # without disabling that existing lifecycle.
    if gelesen.get("jahrestage") and (any(line.split(":", 1)[0].split(";", 1)[0].upper() ==
            "X-MAGNOLIE-JAHRESTAG-TYP" for line in _entfalte_zeilen(text)) or
            any(nextcloud_jahrestag(item) for item in gelesen["jahrestage"])):
        raise NextcloudError("Marked CalDAV anniversaries are not supported.",
                             "calendar_anniversaries_unsupported")
