# Cross-platform imports must preserve absence as well as local values.
# Use the actual restore transform, which adds only the new sync epoch/guard.
import itertools

foreign = {"einstellungen": {"allgemein": {"tray": {"autostart": True},
                                             "sicherungsordner": "C:/foreign",
                                             "theme": "dark"},
                              "sync": {"kalenderUids": ["foreign"]},
                              "future": {"keep": 42}},
           "future": [1, None, False]}
paths = (("allgemein", "tray"), ("allgemein", "sicherungsordner"), ("sync",))
values = (False, "", {})
missing = object()
for states in itertools.product(range(3), repeat=3):
    local = {"einstellungen": {"allgemein": {}}}
    for path, state, value in zip(paths, states, values):
        parent = local["einstellungen"] if len(path) == 1 else local["einstellungen"][path[0]]
        if state:
            parent[path[-1]] = None if state == 1 else value
    before = copy.deepcopy((foreign, local))
    result = m.gesamtarchiv_lokales_bewahren(foreign, local, True)
    for path, state, value in zip(paths, states, values):
        parent = result["einstellungen"] if len(path) == 1 else result["einstellungen"][path[0]]
        assert parent.get(path[-1], missing) == (value if state == 2 else missing), (states, path)
    assert result["einstellungen"]["allgemein"]["theme"] == "dark"
    assert result["einstellungen"]["future"] == {"keep": 42}
    assert result["future"] == foreign["future"]
    restored = m.journal_restore_daten(result, local)
    sync = restored["einstellungen"]["sync"]
    assert set(sync) == {"syncEpoch", "ersteSyncLoeschungsfrei"}
    assert sync["syncEpoch"] == restored["syncEpoch"] and sync["ersteSyncLoeschungsfrei"] is True
    assert (foreign, local) == before
    assert m.gesamtarchiv_lokales_bewahren(foreign, local, False) == foreign
for local in ({}, {"einstellungen": {}}, {"einstellungen": {"allgemein": None}}):
    # Null local allgemeine settings are not consulted by the restore transform.
    result = m.gesamtarchiv_lokales_bewahren(foreign, local, True)
    assert result["einstellungen"]["allgemein"] == {"theme": "dark"}
    assert "sync" not in result["einstellungen"]
local = {"einstellungen": {"allgemein": {"tray": {"autostart": False},
                                           "sicherungsordner": "/local"},
                            "sync": {"kalenderUids": ["local"], "unknown": [1, 2]}}}
result = m.gesamtarchiv_lokales_bewahren(foreign, local, True)
restored = m.journal_restore_daten(result, local)
assert restored["einstellungen"]["sync"]["kalenderUids"] == ["local"]
assert restored["einstellungen"]["sync"]["unknown"] == [1, 2]
assert restored["einstellungen"]["allgemein"]["tray"] == {"autostart": False}
assert restored["einstellungen"]["allgemein"]["sicherungsordner"] == "/local"
assert m.gesamtarchiv_lokales_bewahren({}, {}, True) == {}
assert m.gesamtarchiv_lokales_bewahren({}, local, True)["einstellungen"] == local["einstellungen"]
