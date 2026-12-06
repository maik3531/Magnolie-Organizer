def eds_event_anlegen(client, text):
    if isinstance(client, AkonadiClient):
        return client.create(_akonadi_ical_text(text))
    ECal = _EDS["ECal"]
    comp = _icomp_aus_text(text)
    if comp is None:
        raise RuntimeError(_("Appointment could not be read"))
    try:
        ergebnis = client.create_object_sync(comp, ECal.OperationFlags.NONE, None)
    except TypeError:
        ergebnis = client.create_object_sync(comp, None)
    if isinstance(ergebnis, tuple):
        if len(ergebnis) != 2 or ergebnis[0] is not True:
            raise RuntimeError(_("The calendar backend reported an incomplete result."))
        ergebnis = ergebnis[1]
    if not isinstance(ergebnis, str) or not ergebnis.strip():
        raise RuntimeError(_("The calendar backend reported an incomplete result."))
    return ergebnis


def eds_event_aendern(client, text):
    if isinstance(client, AkonadiClient):
        client.modify_content(_akonadi_ical_text(text))
        return
    ECal = _EDS["ECal"]
    comp = _icomp_aus_text(text)
    if comp is None:
        raise RuntimeError(_("Appointment could not be read"))
    try:
        ergebnis = client.modify_object_sync(comp, ECal.ObjModType.ALL,
                                            ECal.OperationFlags.NONE, None)
    except TypeError:
        ergebnis = client.modify_object_sync(comp, ECal.ObjModType.ALL, None)
    if ergebnis is not True:
        raise RuntimeError(_("The calendar backend reported an incomplete result."))


def eds_event_loeschen(client, uid_wert):
    if isinstance(client, AkonadiClient):
        client.delete(uid_wert)
        return
    ECal = _EDS["ECal"]
    try:
        ergebnis = client.remove_object_sync(uid_wert, None, ECal.ObjModType.ALL,
                                            ECal.OperationFlags.NONE, None)
    except TypeError:
        ergebnis = client.remove_object_sync(uid_wert, None, ECal.ObjModType.ALL, None)
    if ergebnis is not True:
        raise RuntimeError(_("The calendar backend reported an incomplete result."))


