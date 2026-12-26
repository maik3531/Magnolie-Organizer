"""Offline review of a proposed Places reference. Never writes or fetches data."""
import datetime
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
try:
    import magnolie_places as places
finally:
    sys.path.pop(0)


def require(ok):
    if not ok:
        raise ValueError("invalid Places release evidence")


def unique(pairs):
    result = dict(pairs)
    require(len(pairs) == len(result))
    return result


def document(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique)


def projection(release, read):
    """Return all metadata only after checking the complete local STAC set."""
    require(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\.[0-9]{1,3}", release))
    date = release.split(".")[0]
    datetime.date.fromisoformat(date)
    base = f"https://stac.overturemaps.org/{release}/places/place/"
    collection = document(read("stac-collection.json", 512 * 1024))
    require(collection["id"] == "place" and collection["schema:version"] == "2.1.0")
    count = collection["partition:file_count"]
    require(type(count) is int and 0 < count <= 64)
    links = [link["href"] for link in collection["links"] if link["rel"] == "item"]
    require(len(links) == count and set(links) == {f"{base}{i:05d}/{i:05d}.json" for i in range(count)})
    parts, paths = [], {}
    for i in range(count):
        key = f"{i:05d}"
        item = document(read(f"item-{key}.json", 65536))
        require(item["id"] == key and item["collection"] == "place" and item["type"] == "Feature")
        props, asset = item["properties"], item["assets"]["aws"]
        require(props["datetime"] == date + "T00:00:00Z")
        require(props["storage:schemes"]["aws"]["requester_pays"] is False)
        prefix = f"https://{places._S3}/release/{release}/theme=places/type=place/part-{key}-"
        require(re.fullmatch(re.escape(prefix) + places._UUID + r"-c000\.zstd\.parquet", asset["href"]))
        path = asset["href"].removeprefix("https://" + places._S3)
        bbox = item["bbox"]
        require(isinstance(bbox, list))
        rows, groups, size = props["num_rows"], props["num_row_groups"], asset["file:size"]
        if key in places._PINS:
            azure = item["assets"]["azure"]
            require(props["storage:schemes"]["azure"]["requester_pays"] is False)
            require(azure["href"] == "https://overturemapswestus2.blob.core.windows.net" + path)
            require(azure["file:size"] == size)
            paths[key] = path
        parts.append(places.Partition(key, tuple(bbox), size, groups, rows))
    require(type(collection["table:row_count"]) is int and
            sum(p.rows for p in parts) == collection["table:row_count"])
    return tuple(parts), paths


def check(directory, evidence):
    def bounded(path, limit):
        with path.open("rb") as stream:
            data = stream.read(limit + 1)
        require(0 < len(data) <= limit)
        return data

    parts, paths = projection(places._RELEASE, lambda name, limit: bounded(directory / name, limit))
    require(parts == places.PlaceSnapshot(lambda: True).load() and paths.keys() == places._PINS.keys())
    proof = document(bounded(evidence, 65536))
    require(list(proof) == [places._RELEASE])
    pins = proof[places._RELEASE]
    require(pins.keys() == paths.keys())
    for key, pin in places._PINS.items():
        item = pins[key]
        require(item["path"] == paths[key] == pin.path and item["size"] == parts[int(key)].size)
        require(item["footerBytes"] == pin.footer_bytes and item["footerSha256"] == pin.footer_sha256)
        require(item["etag"]["aws"] == pin.etag and re.fullmatch(r"0x[0-9A-Fa-f]+", item["etag"]["azure"]))
    print(places._RELEASE, len(parts), "partitions,", len(pins), "reviewed objects: OK")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: check_places_release.py STAC_DIRECTORY MIRROR_PINS_JSON")
    check(Path(sys.argv[1]), Path(sys.argv[2]))
