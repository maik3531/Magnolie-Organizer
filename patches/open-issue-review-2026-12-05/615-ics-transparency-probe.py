"""Source-bound method probe (no native OR6 reader or full ICS export)."""
import inspect

def _ics_prop_roh(name, params, wert):
    parameter = []
    for schluessel, inhalt in (params or {}).items():
        text = str(inhalt)
        if any(c in text for c in ':;,') and not text.startswith('"'):
            text = '"' + text + '"'
        parameter.append(";" + schluessel + ("=" + text if inhalt else ""))
    return "%s%s:%s" % (name, "".join(parameter), wert)


def _ics_roundtrip(props, komplex=False, zusaetzlich=()):
    namen = {"RRULE", "RDATE", "EXDATE", "EXRULE", "RECURRENCE-ID", "DURATION",
             "DTSTART", "DTEND", "DUE",
             "LOCATION", "URL", "ORGANIZER", "ATTENDEE", "ATTACH", "X-ALT-DESC",
             "TRANSP", "BEGIN", "END", "ACTION", "TRIGGER", "REPEAT"}
    namen.update(zusaetzlich)
    erzeugt = {"UID", "DTSTAMP", "LAST-MODIFIED", "SEQUENCE", "DTSTART", "DTEND", "DUE", "SUMMARY",
               "DESCRIPTION", "CATEGORIES", "CLASS", "STATUS", "PRIORITY",
               "PERCENT-COMPLETE", "X-MAGNOLIE-ERINNERUNG-AM-TAG",
               "X-MAGNOLIE-KOSTENSTELLE", "X-MAGNOLIE-KUNDE",
               "X-MAGNOLIE-ERINNERUNG-TAGE", "X-MAGNOLIE-STANDARDERINNERUNG",
                "X-MAGNOLIE-DATE", "X-MAGNOLIE-REIHENFOLGE"}
    if komplex or any(name in ("RRULE", "RDATE", "EXRULE", "EXDATE", "RECURRENCE-ID", "DURATION")
                      for name, _params, _wert in props):
        namen.update(("DTSTART", "DTEND", "DUE"))
    if any(name == "RECURRENCE-ID" for name, _, _ in props):
        namen.update(("SUMMARY", "DESCRIPTION", "CATEGORIES", "CLASS", "STATUS", "PRIORITY"))
    if any(params.get("TZID") for _, params, _ in props):
        namen.update(("DTSTART", "DTEND", "DUE"))
    ergebnis, tiefe = [], 0
    for name, params, wert in props:
        if (name == "RELATED-TO" and
                str((params or {}).get("RELTYPE") or "").upper() == "PARENT"):
            continue
        if name == "BEGIN":
            tiefe += 1
        if tiefe or name in namen or name not in erzeugt or (
                name == "STATUS" and str(wert).upper() == "CANCELLED"):
            ergebnis.append(_ics_prop_roh(name, params, wert))
        if name == "END" and tiefe:
            tiefe -= 1
    return ergebnis


def fingerprint(fn):
    src=inspect.getsource(fn).rstrip()
    h=2166136261
    for c in src:
        h=((h^ord(c))*16777619)&0xffffffff
    return len(src),f'{h:08x}'

assert fingerprint(_ics_roundtrip)==(1799,'3c880393')
assert fingerprint(_ics_prop_roh)==(377,'35d3a304')
print('Two source-method fingerprints match release/main extracts.')
passed=0
for recurrence in (False,True):
    for status in ('CONFIRMED','TENTATIVE','CANCELLED'):
        for transparency in (None,'OPAQUE','TRANSPARENT'):
            p=[('STATUS',{},status)]
            if recurrence:
                p.insert(0,('RECURRENCE-ID',{},'20261101T100000'))
            if transparency is not None:
                p.append(('TRANSP',{},transparency))
            got=_ics_roundtrip(p)
            assert [v for v in got if v.startswith('TRANSP:')]==([] if transparency is None else ['TRANSP:'+transparency])
            assert ('STATUS:'+status in got)==(recurrence or status=='CANCELLED')
            passed+=1
            print(f'PASS recurrence={recurrence} status={status} transparency={transparency}: {got}')
print(f'{passed}/18 method cases passed; no inference from native $Busy, no full export or native import.')
