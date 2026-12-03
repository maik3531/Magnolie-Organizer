"""Verify actual ODS archive contents against independent expected cases.
No office GUI or spreadsheet formula recalculation is implied."""
from datetime import date
import hashlib
import json
import math
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
import zipfile

TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
OFFICE = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
def t(key): return "{" + TABLE + "}" + key
def o(key): return "{" + OFFICE + "}" + key
def plain(cell): return "".join(cell.itertext())
def numeric(cell, expected):
    assert cell.get(o("value-type")) == "float"
    assert math.isclose(float(cell.get(o("value"))), expected, rel_tol=0, abs_tol=1e-10)
def cells(row): return row.findall(t("table-cell"))

def verify_one(path, case):
    with zipfile.ZipFile(path) as archive:
        assert archive.testzip() is None
        first = archive.infolist()[0]
        assert first.filename == "mimetype" and first.compress_type == zipfile.ZIP_STORED
        assert archive.read("mimetype") == b"application/vnd.oasis.opendocument.spreadsheet"
        xml = ET.fromstring(archive.read("content.xml"))
        ET.fromstring(archive.read("styles.xml"))
        ET.fromstring(archive.read("META-INF/manifest.xml"))
    tables = xml.findall(".//" + t("table"))
    assert len(tables) == 1
    table = tables[0]
    rows = table.findall(t("table-row"))
    daily = rows[4:-3]
    assert len(daily) == 4, "Expected one Sunday + three actual entries"
    sunday = cells(daily[0])
    assert date.fromisoformat(case["sunday"]).weekday() == 6
    assert sunday[0].get(o("date-value")) == case["sunday"]
    assert sunday[0].get(t("style-name")) == "dateSunday"
    assert not plain(sunday[2]) and not plain(sunday[4])
    assert sunday[5].get(o("value")) is None and sunday[7].get(o("value")) is None
    style = "dateHoliday" if case["holiday"] else "date"
    for index, (gross, pause, net) in enumerate([(480,30,450),(60,5,55),(None,7,None)], 1):
        row = cells(daily[index])
        n = 7 + index
        assert len(row) == 11
        assert row[0].get(o("date-value")) == case["date"] and row[0].get(t("style-name")) == style
        assert row[1].get(o("value-type")) == "string" and plain(row[1]) == f"Synthetic {index}"
        assert (case["name"] in plain(row[8])) == case["holiday"], "Holiday name leaked or missing"
        assert row[8].get(t("formula")) is None and row[8].get(o("value-type")) == "string"
        if index == 1:
            assert '=HYPERLINK("not a formula") <&>' in plain(row[8])
        assert row[5].get(t("formula"), "").startswith("of:=IF(COUNT(")
        assert f"[.J{n}]" in row[5].get(t("formula"))
        assert row[7].get(t("formula"), "") == f'of:=IF([.F{n}]="";"";IF([.K{n}]>[.F{n}];NA();[.F{n}]-[.K{n}]))'
        assert f"[.G{n}]" in row[10].get(t("formula"), "")
        numeric(row[6], pause)
        if gross is None:
            assert not plain(row[4]) and row[5].get(o("value")) is None and row[7].get(o("value")) is None and row[10].get(o("value")) is None
        else:
            numeric(row[5], gross/1440)
            numeric(row[7], net/1440)
            numeric(row[10], pause/1440)
    total = cells(rows[-3])
    numeric(total[5], 540/1440)
    numeric(total[6], 35)
    numeric(total[7], 505/1440)
    assert total[5].get(t("formula")) == "of:=SUM([.F7:.F46])"
    assert total[6].get(t("formula")) == "of:=SUM([.K7:.K46])*1440"
    assert total[7].get(t("formula")) == "of:=SUM([.H7:.H46])"
    assert "Deleted" not in "".join(xml.itertext())
    return {"id":case["id"], "dateStyle":style, "sundayStyle":"dateSunday",
            "grossMinutes":540,"pauseMinutes":35,"netMinutes":505,
            "sha256":hashlib.sha256(path.read_bytes()).hexdigest(),"ok":True}

def main():
    fixture, directory, output = map(Path, sys.argv[1:])
    data = json.loads(fixture.read_text(encoding="utf-8"))
    assert data["schemaVersion"] == 1 and len(data["cases"]) == 20
    assert len({c["id"] for c in data["cases"]}) == 20
    assert {p.name for p in directory.iterdir()} == {f"case-{i:02}.ods" for i in range(20)}
    results = []
    for i, case in enumerate(data["cases"]):
        try:
            item = verify_one(directory / f"case-{i:02}.ods", case)
        except Exception as exc:
            item = {"id":case["id"],"ok":False,"error":repr(exc)}
            import traceback
            traceback.print_exc()
        results.append(item)
        print(json.dumps(item, ensure_ascii=True), flush=True)
    report = {"fixtureSHA256":hashlib.sha256(fixture.read_bytes()).hexdigest(),
              "sourceBlobs":data["sourceBlobs"],"catalogBlob":data["catalogBlob"],"results":results}
    output.write_text(json.dumps(report,indent=2)+"\n", encoding="utf-8")
    assert all(r["ok"] for r in results), "Native ODS cases failed"
    print("PASS 20/20 actual ODS archives, cells, formulas, and cached totals.")
if __name__ == "__main__":
    main()
