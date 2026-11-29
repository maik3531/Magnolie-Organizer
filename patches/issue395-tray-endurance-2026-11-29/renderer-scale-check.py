#!/usr/bin/env python3
"""Synthetic helper scale check; not a native Organizer or endurance result.

Usage:
  python3 -B renderer-scale-check.py --product-root /path/to/magnolie-organizer \
    --output /path/to/renderer-scale-check.json
The 250,000 records exist only in the child Node VM and die with that process.
"""

import argparse
import hashlib
import json
from pathlib import Path
import platform
import re
import resource
import subprocess
import sys
import time
import tracemalloc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    tests = args.product_root.resolve() / "pruefungen"
    sys.path.insert(0, str(tests))
    import tray_soak_support as support
    from test_tray_soak_support import NodeBook

    class MeasuredNodeBook(NodeBook):
        def __init__(self):
            self.reset_measurements()
            super().__init__({})

        def reset_measurements(self):
            self.calls = 0
            self.chunk_calls = 0
            self.max_chunk_rows = 0
            self.max_chunk_serialized_bytes = 0
            self.max_reply_bytes = 0
            self.fields = {}

        def __call__(self, script):
            value = super().__call__(script)
            # The test harness records scripts for assertions; retain no growing
            # history in this scale check. The product helper also retains none.
            self.scripts.clear()
            self.calls += 1
            chunk = re.search(r'book\[("(?:\\.|[^"\\])*")\]\.slice\((\d+), (\d+)\)', script)
            metadata = re.search(r'JSON\.stringify\(book\[("(?:\\.|[^"\\])*")\]\)', script)
            if chunk:
                key = json.loads(chunk[1])
                actual_rows = len(json.loads(value))
                assert actual_rows == int(chunk[3]) - int(chunk[2])
                self.chunk_calls += 1
                self.max_chunk_rows = max(self.max_chunk_rows, actual_rows)
                size = len(value.encode("utf-8"))
                self.max_chunk_serialized_bytes = max(self.max_chunk_serialized_bytes, size)
                field = self.fields.setdefault(key, {"json_bytes": 2, "chunks": 0})
                field["json_bytes"] += size - 2 + (1 if field["chunks"] else 0)
                field["chunks"] += 1
            elif metadata:
                self.fields[json.loads(metadata[1])] = {"json_bytes": len(value.encode("utf-8")), "chunks": 1}
            return value

        def measurements(self):
            # Exact UTF-8 JSON size reconstructed from bounded returned values;
            # no whole-book JSON string is produced or transferred for this.
            json_bytes = 2 + max(0, len(self.fields) - 1) + sum(
                len(json.dumps(key, ensure_ascii=False).encode("utf-8")) + 1 + field["json_bytes"]
                for key, field in self.fields.items())
            return {"javascript_calls": self.calls, "array_chunk_calls": self.chunk_calls,
                    "largest_actual_chunk_rows": self.max_chunk_rows,
                    "largest_serialized_chunk_bytes": self.max_chunk_serialized_bytes,
                    "largest_callback_reply_bytes": self.max_reply_bytes,
                    "reconstructed_fixture_json_bytes": json_bytes,
                    "retained_script_history": len(self.scripts)}

    report = {"kind": "synthetic_renderer_fingerprint_scale_check", "schema_version": 1,
              "native_gtk_webkit_test": False, "organizer_normalization_test": False,
              "duration_acceptance": False,
              "fixture": {"rows_per_domain": 50000, "total_rows": 250000,
                          "domains": ["termine", "aufgaben", "kontakte", "notizen", "jahrestage"],
                          "storage": "ephemeral child Node VM only"},
              "environment": {"python": platform.python_version(), "platform": platform.platform(),
                              "node": subprocess.check_output(["node", "--version"], text=True).strip()},
              "sources": {name: support.file_fingerprint(tests / name) for name in
                          ("tray_soak_support.py", "test_tray_soak_support.py")},
              "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "passes": [], "passed": False}
    node = MeasuredNodeBook()
    started = time.monotonic()
    try:
        node("""(() => {
          book = {version: 6, einstellungen: {allgemein: {sprache:'de'},
            erinnerung:{an:false}, update:{automatisch:false}},
            termine:[], aufgaben:[], kontakte:[], notizen:[], jahrestage:[]};
          for (let i=0; i<50000; i++) {
            const suffix = String(i).padStart(5, '0');
            const day = '2026-' + String(1 + i%12).padStart(2,'0') + '-' + String(1+i%28).padStart(2,'0');
            book.termine.push({id:'event-'+suffix, titel:'Synthetic appointment '+suffix,
              datum:day, zeit:'10:00', endZeit:'10:30', ort:'Owned fixture'});
            book.aufgaben.push({id:'task-'+suffix,titel:'Synthetic task '+suffix,faellig:day,erledigt:false});
            book.kontakte.push({id:'contact-'+suffix,vorname:'Synthetic',nachname:'Contact '+suffix,
              emails:['contact-'+suffix+'@example.test'],telefone:[{wert:'+4930555'+suffix,typen:['WORK']}]});
            book.notizen.push({id:'note-'+suffix,titel:'Synthetic note '+suffix,
              text:'Synthetic Ä🌸中文 text '+suffix+'; '.repeat(24),
              html:'<p>Owned synthetic text '+suffix+'</p>'});
            book.jahrestage.push({id:'anniversary-'+suffix,name:'Synthetic anniversary '+suffix,
              datum:'1990'+day.slice(4),typ:'other'});
          }
          return JSON.stringify(true);
        })()""")
        report["fixture_creation_s"] = time.monotonic() - started
        tracemalloc.start()
        hashes = []
        for name in ("first", "unchanged_repeat", "last_record_changed"):
            if name == "last_record_changed":
                node("book.notizen[49999].text += ' ALTERED END RECORD'; JSON.stringify(true)")
            node.reset_measurements()
            tracemalloc.reset_peak()
            before, _ = tracemalloc.get_traced_memory()
            pass_started = time.monotonic()
            value = support.renderer_fingerprint(node, chunk_rows=256)
            elapsed = time.monotonic() - pass_started
            current, peak = tracemalloc.get_traced_memory()
            assert value["counts"] == {key: 50000 for key in report["fixture"]["domains"]}
            measurements = node.measurements()
            assert measurements["largest_actual_chunk_rows"] <= 256
            assert measurements["largest_serialized_chunk_bytes"] <= 1024 * 1024
            assert measurements["retained_script_history"] == 0
            report["passes"].append({"name": name, "elapsed_s": elapsed, "fingerprint": value,
                                     **measurements, "python_traced_before_bytes": before,
                                     "python_traced_current_bytes": current,
                                     "python_traced_peak_bytes": peak})
            hashes.append(value["sha256"])
        report["unchanged_hash_matches"] = hashes[0] == hashes[1]
        report["last_record_change_detected"] = hashes[1] != hashes[2]
        assert report["unchanged_hash_matches"] and report["last_record_change_detected"]
        report["python_max_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        status = dict(line.split(":", 1) for line in Path('/proc/%d/status' % node.process.pid).read_text().splitlines() if ':' in line)
        report["node_vm_peak_rss_kib"] = int(status["VmHWM"].split()[0])
        report["passed"] = True
    except BaseException as error:
        report["error"] = {"type": type(error).__name__, "message": str(error)}
        raise
    finally:
        if tracemalloc.is_tracing():
            tracemalloc.stop()
        node.close()
        report["node_process_exited"] = node.process.returncode is not None
        report["wall_duration_s"] = time.monotonic() - started
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"passed": report["passed"], "passes": [
        {key: row[key] for key in ("name", "elapsed_s", "largest_actual_chunk_rows",
                                    "largest_callback_reply_bytes", "python_traced_peak_bytes")}
        for row in report["passes"]], "result": str(args.output)}))


if __name__ == "__main__":
    main()
