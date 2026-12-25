import json


def _gesamtarchiv_kanonisch(wert):
    return json.dumps(wert, ensure_ascii=True, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def _gesamtarchiv_tokens_pruefen(wert):
    if isinstance(wert, dict):
        for name, inhalt in wert.items():
            schluessel = str(name).replace("_", "").replace("-", "").lower()
            if schluessel in ("graphtoken", "accesstoken", "refreshtoken",
                              "clientsecret"):
                raise RuntimeError(
                    "Externe Integrationstokens dürfen nicht im Gesamtarchiv enthalten sein.")
            _gesamtarchiv_tokens_pruefen(inhalt)
    elif isinstance(wert, list):
        for inhalt in wert:
            _gesamtarchiv_tokens_pruefen(inhalt)
