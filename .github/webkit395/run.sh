#!/bin/bash
set -euo pipefail
umask 077
export PATH=/usr/bin:/bin
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_OS:-} == Linux && $EUID != 0 ]]
[[ -d ${RUNNER_TEMP:?} && -z ${DISPLAY:-} && -z ${WAYLAND_DISPLAY:-} ]]
links=(/sys/class/net/*)
[[ ${links[*]} == /sys/class/net/lo ]] || { echo 'Requires private network namespace (lo only)' >&2; exit 2; }
here=$(cd -- "$(dirname -- "$0")" && pwd -P)
rev=680c3086b5e832ba792f77ece2d91bb953e79b4e
tmp=$(mktemp -d "$RUNNER_TEMP/395.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
export HOME=$tmp TMPDIR=$tmp GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
export GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL='' GIT_NO_REPLACE_OBJECTS=1
mkdir "$tmp/web" "$tmp/tz" "$tmp/web/schriften"
blob() { git --no-pager show --no-textconv "$rev:$1" > "$tmp/$2"; }
for f in index.html stil.css qr-dialog.css i18n{,-en,-start}.js zeichenblatt.js \
    mcp-protocol.js contact-group-aliases.js qr-{decoder,dialog}.js appearance.js \
    anwendung.js country-flags.png schriften/Z003-MediumItalic.otf; do
    blob "magnolie-organizer/web/$f" "web/$f"
done
blob magnolie-organizer/werkzeuge/zeitzonen_erzeugen.py recipe.py
for f in resolver.js port-runtime.js bootstrap.template.js provenance.json tzdb-2026egtz.json LICENSE-tzdb.txt; do
    blob "port-adapters/timezones/$f" "tz/$f"
done
cp "$here"/{probe.py,month.js} "$tmp/"
cd "$tmp"
for n in 10000 50000; do
    h=$tmp/$n
    mkdir "$h"
    env -i PATH=/usr/bin:/bin HOME="$h" XDG_RUNTIME_DIR="$h" TMPDIR="$h" \
        GDK_BACKEND=x11 NO_AT_BRIDGE=1 GSETTINGS_BACKEND=memory LANG=C.UTF-8 TZ=UTC \
        timeout -k 5s 55s xvfb-run -a -s '-screen 0 1920x1200x24 -nolisten tcp' \
        dbus-run-session -- /usr/bin/python3 -I -B probe.py "$n"
done
echo "PASS395_WEBKIT $rev 10000 50000"
