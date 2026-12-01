#!/usr/bin/env python3
"""Generate deterministic handbook download metadata and inline QR images."""

import base64
import json
import os
import sys
from urllib.parse import urlparse

import qrcode


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, "web", "mobile-downloads.json")
TARGET = os.path.join(ROOT, "web", "mobile-downloads.js")


def qr_data(url):
    code = qrcode.QRCode(border=2)
    code.add_data(url)
    matrix = code.get_matrix()
    # Keep the canonical SVG and the resulting Gettext keys independent of
    # qrcode's SVG renderer and its optional XML backend.
    units = [f"{module * 0.4:.1f}".removesuffix(".0") for module in range(len(matrix) + 1)]
    path = "".join(
        f"M{units[col]},{units[row]}H{units[col + 1]}V{units[row + 1]}H{units[col]}z"
        for row, modules in enumerate(matrix) for col, filled in enumerate(modules) if filled
    )
    size = units[-1]
    svg = (
        "<?xml version='1.0' encoding='UTF-8'?>\n"
        f'<svg width="{size}mm" height="{size}mm" version="1.1" viewBox="0 0 {size} {size}" '
        'xmlns="http://www.w3.org/2000/svg">'
        f'<path d="{path}" id="qr-path" fill="#000000" fill-opacity="1" fill-rule="nonzero" stroke="none"/></svg>'
    )
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("ascii")).decode("ascii")


def render(values):
    values = {key: dict(item) for key, item in values.items()}
    for item in values.values():
        url = item.get("url", "")
        if urlparse(url).scheme != "https" or not urlparse(url).netloc:
            raise ValueError("Download addresses must use HTTPS")
        item["qr"] = qr_data(url)
    return "window.MAGNOLIE_MOBILE_DOWNLOADS = Object.freeze(" + json.dumps(
        values, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + ");\n"


def main(source=SOURCE, target=TARGET):
    with open(source, encoding="utf-8") as stream:
        text = render(json.load(stream))
    with open(target, "w", encoding="utf-8", newline="\n") as stream:
        stream.write(text)


if __name__ == "__main__":
    main(*(sys.argv[1:3]))
