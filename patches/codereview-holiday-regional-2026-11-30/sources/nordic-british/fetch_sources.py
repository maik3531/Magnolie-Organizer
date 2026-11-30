#!/usr/bin/env python3
"""Fetch public primary sources to a private directory; never ship raw pages."""
import argparse
import concurrent.futures
import datetime as dt
import hashlib
import json
from pathlib import Path
import urllib.request

HERE = Path(__file__).resolve().parent


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--capture-dir", type=Path, required=True)
    p.add_argument("--report", type=Path, required=True,
                   help="New fetch report, not the reviewed source-manifest.json")
    args = p.parse_args()
    target = args.capture_dir.resolve()
    if target == HERE or HERE in target.parents:
        raise SystemExit("Raw captures must be outside this publication directory")
    if args.report.resolve() == (HERE / "source-manifest.json").resolve():
        raise SystemExit("A new live fetch must not overwrite the reviewed manifest")
    target.mkdir(parents=True, exist_ok=True)
    sources = json.loads((HERE / "source-manifest.json").read_text())["sources"]

    def fetch(source):
        result = {"id": source["id"], "url": source["url"]}
        try:
            req = urllib.request.Request(source["url"], headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=40) as response:
                data = response.read()
                filename = source.get("rawFile", source["id"] + ".html")
                (target / filename).write_bytes(data)
                result.update(captureStatus="captured", rawFile=filename,
                              bytes=len(data), sha256=hashlib.sha256(data).hexdigest(),
                              fetchedAt=dt.datetime.now(dt.timezone.utc).isoformat(),
                              finalUrl=response.url, rawFileIncluded=False)
        except Exception as exc:
            result.update(captureStatus="failed", error=str(exc))
        return result

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(fetch, sources))
    args.report.write_text(json.dumps({"sources": results}, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"captured": sum(s["captureStatus"] == "captured" for s in results),
                      "failed": [s["id"] for s in results if s["captureStatus"] != "captured"]}))


if __name__ == "__main__":
    main()
