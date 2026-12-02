#!/bin/sh
# Exercise the packaged GTK registry and ELF loader without a desktop session.
set -eu
APPDIR=$(CDPATH= cd -- "${1:?AppDir fehlt}" && pwd)
DISPLAY= WAYLAND_DISPLAY= LD_BIND_NOW=1 PYTHONDONTWRITEBYTECODE=1 PYTHONOPTIMIZE=0 \
LD_LIBRARY_PATH="$APPDIR/usr/lib/x86_64-linux-gnu:$APPDIR/usr/lib" \
GI_TYPELIB_PATH="$APPDIR/usr/lib/x86_64-linux-gnu/girepository-1.0" \
PYTHONHOME="$APPDIR/usr" PYTHONPATH="$APPDIR/usr/lib/python3/dist-packages" \
"$APPDIR/usr/bin/python3" -S - "$APPDIR" <<'PY'
import os
from pathlib import Path
import sys
import tempfile

appdir = Path(sys.argv[1])
sys.path.insert(0, str(appdir / "usr/share/magnolie-organizer/werkzeuge"))
from appimage_runtime import configure_ibus

with tempfile.TemporaryDirectory(dir="/tmp") as directory:
    runtime = Path(directory)
    source = runtime / "host.cache"
    other = b'"/external/im-other.so"\n"other" "Other" "" "" "*"\n'
    # A missing host module makes an accidental host-cache fallback observable.
    old = b'"/absent/on/this/host/im-ibus.so"'
    meta = b'  # IBus\n"ibus" "IBus" "ibus" "" "ja:ko:zh:*"\n'
    original = other + b'\n' + old + meta
    source.write_bytes(original)
    os.environ.update(GTK_IM_MODULE_FILE=str(source), GTK_IM_MODULE="ibus")
    configure_ibus(appdir, runtime, os.environ)
    active = Path(os.environ["GTK_IM_MODULE_FILE"])
    assert active.read_bytes() == original.replace(old, os.fsencode(f'"{runtime}/im-ibus.so"'))
    assert source.read_bytes() == original

    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    context = Gtk.IMMulticontext.new()
    context.set_context_id("ibus")
    context.get_preedit_string()  # Instantiate GTK's delegate, including on failure.
    mapped = set()
    for line in Path("/proc/self/maps").read_text().splitlines():
        fields = line.split(None, 5)
        if len(fields) == 6 and fields[5].startswith("/"):
            mapped.add(Path(fields[5]).resolve())
    for name in ("im-ibus.so", "libibus-1.0.so.5", "libgio-2.0.so.0",
                 "libglib-2.0.so.0", "libgtk-3.so.0"):
        library = (appdir / "usr/lib" / name).resolve(strict=True)
        assert library in mapped, f"GTK did not load {library}"
        print(library)
PY
