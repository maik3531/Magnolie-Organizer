"""#395: private driver, only via run.sh in a network-isolated Linux job."""
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import sys

if not re.fullmatch(r":\d+", os.environ.get("DISPLAY", "")) or os.environ.get("HOME") != str(Path.cwd()/sys.argv[1]):
    raise SystemExit("use isolated wrapper")
size = int(sys.argv[1])
if size not in (10000, 50000):
    raise SystemExit("unexpected size")

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gtk, WebKit2 as WK, GLib, Gio

root = "magnolie-organizer://app/"
recipe = runpy.run_path("recipe.py")
tz = recipe["build_assets"](recipe["read_inputs"](Path.cwd()/"tz"))["normative-timezones.js"]
if hashlib.sha256(tz).hexdigest() != "82a07365a6a4076609dfa3ed7b4eba4125b38b3daf16a5cf8e95278c0cb45c8b":
    raise SystemExit("timezone vector mismatch")
assets = {root+p.relative_to("web").as_posix(): p.read_bytes()
          for p in Path("web").rglob("*") if p.is_file()}
assets[root+"i18n-active.js"] = assets[root+"i18n-en.js"]
assets[root+"normative-timezones.js"] = tz
source = assets[root+"anwendung.js"].decode()
for key, extra in [
    ("window.OrganizerTest = {", "window.draw395=zeichneAlles;"),
    ("function planeSpeichern() {", "window.save395++;"),
    ("function speichereJetzt(beenden = false) {", "window.save395++;"),
]:
    if source.count(key) != 1:
        raise SystemExit("hook mismatch: "+key)
    source = source.replace(key, extra+key if key.startswith("window.") else key+extra)
assets[root+"anwendung.js"] = source.encode()
types = {"js":"application/javascript", "css":"text/css", "html":"text/html",
         "otf":"font/otf", "png":"image/png"}
loop = GLib.MainLoop()
passed = False


def fail(reason):
    global passed
    passed = False
    print("FAIL395_WEBKIT", size, reason, flush=True)
    loop.quit()
    return False


def serve(request):
    uri = request.get_uri()
    if uri not in assets:
        request.finish_error(GLib.Error("outside fixture"))
        fail("unknown asset")
        return
    data = assets[uri]
    request.finish(Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(data)),
                   len(data), types[uri.rsplit(".", 1)[1]])


context = WK.WebContext.new_ephemeral()
context.set_sandbox_enabled(True)
if not context.get_sandbox_enabled():
    raise SystemExit("sandbox unavailable")
security = context.get_security_manager()
security.register_uri_scheme_as_secure("magnolie-organizer")
security.register_uri_scheme_as_display_isolated("magnolie-organizer")
context.register_uri_scheme("magnolie-organizer", serve)
manager = WK.UserContentManager()
manager.add_script(WK.UserScript.new("""
window.save395=0; window.__MAGNOLIE_SPRACHE__='en';
for (const name of ['error','unhandledrejection','securitypolicyviolation'])
  addEventListener(name, () => webkit.messageHandlers.result395.postMessage('error:'+name), true);
""", WK.UserContentInjectedFrames.TOP_FRAME, WK.UserScriptInjectionTime.START, None, None))
ready = False
labels = ["disabled","patients","changed-policy","overview-only","changed-contact","disabled-again"]
seen = []


def bridge(_, result):
    global ready
    try:
        value = result.get_js_value()
        cmd = (json.loads(value.to_string())["cmd"] if value.is_string()
               else value.object_get_property("cmd").to_string())
        if cmd == "bereit":
            ready = True
        if cmd == "speichern":
            fail("save")
    except Exception:
        fail("invalid bridge event")


def receive(_, result):
    global passed
    text = result.get_js_value().to_string()
    if text == "done" and ready and seen == labels:
        passed = True
        loop.quit()
        return
    try:
        row = json.loads(text)
        if row["label"] != labels[len(seen)] or row["saves"] != 0:
            raise ValueError()
        seen.append(row["label"])
        print("MEASURE395_WEBKIT", size, text, flush=True)
    except Exception:
        fail(text[:240])


for name, callback in [("bridge", bridge), ("result395", receive)]:
    manager.connect("script-message-received::"+name, callback)
    if not manager.register_script_message_handler(name):
        raise SystemExit("handler registration failed")
view = WK.WebView(web_context=context, user_content_manager=manager)
view.get_settings().set_hardware_acceleration_policy(WK.HardwareAccelerationPolicy.NEVER)
view.get_settings().set_enable_dns_prefetching(False)
window = Gtk.Window()
window.set_default_size(1720, 1080)
window.add(view)
window.show_all()


def evaluated(obj, task, *_):
    try:
        obj.evaluate_javascript_finish(task)
    except Exception as exc:
        fail(str(exc))


def loaded(obj, event):
    if event == WK.LoadEvent.FINISHED:
        obj.evaluate_javascript("const count395=%d;\n" % size + Path("month.js").read_text(),
                                -1, None, None, None, evaluated, None)


def policy(_, decision, kind):
    if kind == WK.PolicyDecisionType.NAVIGATION_ACTION and decision.get_navigation_action().get_request().get_uri() == root+"index.html":
        return False
    if kind == WK.PolicyDecisionType.RESPONSE and decision.get_response().get_uri() in assets:
        return False
    decision.ignore()
    fail("outside navigation")
    return True


view.connect("decide-policy", policy)
view.connect("load-changed", loaded)
view.connect("web-process-terminated", lambda *_: fail("renderer terminated"))
GLib.timeout_add_seconds(45, fail, "timeout")
print("START395_WEBKIT", size, WK.get_major_version(), WK.get_minor_version(), WK.get_micro_version(), flush=True)
view.load_uri(root+"index.html")
loop.run()
window.destroy()
sys.exit(0 if passed else 1)
