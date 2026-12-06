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
        return ergebnis[-1] if ergebnis[0] else None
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
        client.modify_object_sync(comp, ECal.ObjModType.ALL,
                                  ECal.OperationFlags.NONE, None)
    except TypeError:
        client.modify_object_sync(comp, ECal.ObjModType.ALL, None)


def eds_event_loeschen(client, uid_wert):
    if isinstance(client, AkonadiClient):
        client.delete(uid_wert)
        return
    ECal = _EDS["ECal"]
    try:
        client.remove_object_sync(uid_wert, None, ECal.ObjModType.ALL,
                                  ECal.OperationFlags.NONE, None)
    except TypeError:
        client.remove_object_sync(uid_wert, None, ECal.ObjModType.ALL, None)


