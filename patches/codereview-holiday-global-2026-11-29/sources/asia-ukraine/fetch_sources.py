#!/usr/bin/env python3
"""Refetch official sources into a NEW candidate directory; never bless changes.

Usage: python3 fetch_sources.py --output candidate-snapshot
Review differences, update pinned PDF transcriptions if necessary, then rerun
the builder and verifier. This script deliberately does not overwrite raw/ or
the reviewed manifest. A changing government page must not silently change dates.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="candidate-snapshot")
    parser.add_argument("--id", action="append", dest="ids", help="Fetch only this manifest source ID (repeatable)")
    args = parser.parse_args()
    destination = (ROOT / args.output).resolve()
    if ROOT not in destination.parents or destination == ROOT / "raw" or destination.exists():
        parser.error("output must be a new directory below this source bundle")
    sources = json.loads((ROOT / "sources.json").read_text())
    if args.ids:
        sources = [source for source in sources if source["id"] in args.ids]
        if len(sources) != len(set(args.ids)):
            parser.error("unknown source ID")
    destination.mkdir(parents=True)

    def fetch(source):
        try:
            request = Request(source["url"], headers={"User-Agent": "Magnolie-calendar-source-review/1.0"})
            with urlopen(request, timeout=40) as response:
                raw, final, mime = response.read(), response.url, response.headers.get("Content-Type", "")
            relative = source["rawFile"]
            path = destination / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
            digest = hashlib.sha256(raw).hexdigest()
            return {**source, "finalUrl": final, "contentType": mime, "sha256": digest,
                    "bytes": len(raw), "fetchedAt": datetime.now(timezone.utc).isoformat(),
                    "matchesReviewedSnapshot": digest == source["sha256"]}
        except Exception as error:
            return {"id": source["id"], "url": source["url"], "error": str(error)}

    with ThreadPoolExecutor(max_workers=4) as executor:
        captures = list(executor.map(fetch, sources))
    (destination / "sources.json").write_text(json.dumps(captures, ensure_ascii=False, indent=2) + "\n")
    for capture in captures:
        print(capture["id"], "ERROR" if "error" in capture else "UNCHANGED" if capture["matchesReviewedSnapshot"] else "REVIEW REQUIRED")


if __name__ == "__main__":
    main()
