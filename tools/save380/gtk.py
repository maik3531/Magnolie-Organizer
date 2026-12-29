"""Use the production Linux save queue, writer, and native JSON loader."""
from pathlib import Path
import hashlib
import json
import queue
import runpy
import sys
import threading
import traceback
import gi

gi.require_version("Gtk","3.0")
gi.require_version("WebKit2","4.1")
from gi.repository import GLib, Gtk, WebKit2

page, profile, result, step, mode = sys.argv[1:]
app = runpy.run_path("magnolie-organizer/bin/magnolie-organizer", run_name="native380")
F = app["Fenster"]
file = Path(app["daten_datei"]())
assert file == Path(profile)/"daten.json"
book, new, migrated = app["lade_daten"]()
assert book and not new and not migrated
print("WebKitGTK", WebKit2.get_major_version(), WebKit2.get_minor_version(), WebKit2.get_micro_version(), flush=True)
win = Gtk.Window()
win.set_default_size(1100,700)
web = WebKit2.WebView.new_with_context(WebKit2.WebContext.new_ephemeral())
win.add(web)
code = 1

def fail(*args):
    print("FAILED380", *args, flush=True)
    Gtk.main_quit()
    return False

def handle(view, task, callback):
    try:
        value = view.evaluate_javascript_finish(task)
        if callback: callback(value.to_string())
    except Exception:
        traceback.print_exc()
        fail("evaluation")

def execute(script, callback=None):
    web.evaluate_javascript(script, -1, None, None, None, handle, callback)
    return False

class Session:
    _organizer_vertraut = F._organizer_vertraut
    _darf_schreiben = F._darf_schreiben
    _vielleicht_verschluesseln = F._vielleicht_verschluesseln
    _journal_snapshot = F._journal_snapshot
    _organizer_geladen = False
    _organizer_uri = Path(page).as_uri()
    ansicht = web
    _daten_sperre = threading.RLock()
    _speicher_auftraege = queue.Queue()
    _aktuelle_daten = book
    _kennwort = ""
    _gesperrt = False
    def antwort(self, method, payload):
        if method=="App.gespeichert":
            GLib.idle_add(execute, method+"("+json.dumps(payload)+");void 0")
        else:
            GLib.idle_add(fail, method, str(payload)[:300])
    def message(self, manager, value):
        try:
            assert json.loads(value.get_js_value().to_string())["cmd"]=="speichern"
            F.bei_nachricht(self, manager, value)
        except Exception:
            traceback.print_exc()
            fail("message")

session = Session()
worker = threading.Thread(target=F._speicher_lauf,args=(session,),daemon=True)
worker.start()
manager = web.get_user_content_manager()
manager.connect("script-message-received::bridge", session.message)
assert manager.register_script_message_handler("bridge")

def received(value):
    global code
    data = json.loads(value)
    if data is None:
        GLib.timeout_add(45, tick)
    elif data.get("pass"):
        Path(result).write_text(value,encoding="utf-8")
        code = 0
        Gtk.main_quit()
    else:
        fail(value[:1200])

def tick():
    h = hashlib.sha256(file.read_bytes()).hexdigest()
    execute(f'JSON.stringify(window.tick380 ? tick380("{h}",{step},"{mode}") : {{errors:errors380}})',received)
    return False

def loaded(view,event):
    if event == WebKit2.LoadEvent.FINISHED:
        session._organizer_geladen = True
        execute("App.init("+json.dumps({"daten":book})+");void 0", lambda _: tick())

web.connect("load-changed",loaded)
web.connect("web-process-terminated",lambda w,why:fail(why))
win.show_all()
web.load_uri(session._organizer_uri)
GLib.timeout_add_seconds(85, fail, "timeout")
Gtk.main()
session._speicher_auftraege.put(None)
worker.join(timeout=5)
sys.exit(code)
