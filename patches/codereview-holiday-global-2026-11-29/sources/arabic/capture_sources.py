#!/usr/bin/env python3
"""Refresh the explicitly reviewed primary sources; never download at app runtime.

The manifest hashes the actual stored response bytes. A failed download is kept
as an error in capture-errors.json and cannot silently replace a previous capture.
"""
from __future__ import annotations

import concurrent.futures
import datetime as dt
import hashlib
import json
from pathlib import Path
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parent


def capture(spec: dict) -> dict:
    url = urllib.parse.quote(spec["url"], safe=":/?&=%@#+,;!()[]")
    req = urllib.request.Request(url, headers={"User-Agent": "Magnolie-calendar-source-review/1.0", "Accept": "text/html,application/pdf,text/plain,*/*"})
    with urllib.request.urlopen(req, timeout=28) as response:
        raw = response.read(25_000_001)
        if len(raw) > 25_000_000:
            raise ValueError("source exceeds 25 MB")
        content_type = response.headers.get("Content-Type", "application/octet-stream")
        extension = ".pdf" if raw.startswith(b"%PDF") else ".html"
        name = spec["id"] + extension
        (ROOT / "raw" / name).write_bytes(raw)
        return {**spec, "fetchedAt": dt.datetime.now(dt.timezone.utc).isoformat(),
                "sha256": hashlib.sha256(raw).hexdigest(), "rawFile": name,
                "contentType": content_type, "byteLength": len(raw),
                "resolvedUrl": response.url, "captureMethod": "http-response-bytes",
                "license": spec.get("license", "Official source; no general redistribution licence asserted. Only calendar facts and original translations are integrated into the product.")}


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ids", nargs="*", help="Only refresh these source IDs")
    args = parser.parse_args()
    specs = json.loads((ROOT / "source_specs.json").read_text())
    existing_path = ROOT / "sources.json"
    existing = {s["id"]: s for s in json.loads(existing_path.read_text())} if existing_path.exists() else {}
    selected = [s for s in specs if not args.ids or s["id"] in args.ids]
    (ROOT / "raw").mkdir(exist_ok=True)
    errors = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(capture, spec): spec for spec in selected}
        for future in concurrent.futures.as_completed(futures):
            spec = futures[future]
            try:
                result = future.result()
                existing[result["id"]] = result
                print(result["id"], result["byteLength"], flush=True)
            except Exception as exc:
                errors.append({"id": spec["id"], "url": spec["url"], "error": str(exc)})
                print(spec["id"], type(exc).__name__, str(exc), flush=True)
    existing_path.write_text(json.dumps(list(sorted(existing.values(), key=lambda s: s["id"])), ensure_ascii=False, indent=2) + "\n")
    (ROOT / "capture-errors.json").write_text(json.dumps(errors, ensure_ascii=False, indent=2) + "\n")
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
