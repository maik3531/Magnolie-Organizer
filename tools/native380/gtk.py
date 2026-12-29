import gi
import json
from pathlib import Path
import sys
import traceback

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import GLib, Gtk, WebKit2

print("WebKitGTK", WebKit2.get_major_version(), WebKit2.get_minor_version(), WebKit2.get_micro_version())
win = Gtk.Window()
win.set_default_size(1100, 700)
web = WebKit2.WebView.new_with_context(WebKit2.WebContext.new_ephemeral())
win.add(web)
code = 1

def done(view, result, *_):
    global code
    try:
        text = view.evaluate_javascript_finish(result).to_string()
        Path("result380.json").write_text(text, encoding="utf-8")
        print("WebKitGTK UA", json.loads(text).get("ua"))
        code = 0
    except Exception:
        traceback.print_exc()
    Gtk.main_quit()

def loaded(view, event):
    if event == WebKit2.LoadEvent.FINISHED:
        js = 'JSON.stringify({...window.report380, errors:window.errors380, title:document.title})'
        view.evaluate_javascript(js, -1, None, None, None, done, None)

def timeout():
    print("WebKitGTK timeout")
    Gtk.main_quit()
    return False

web.connect("load-changed", loaded)
web.connect("web-process-terminated", lambda w, why: (print(why), Gtk.main_quit()))
win.show_all()
web.grab_focus()
web.load_uri(Path(sys.argv[1]).resolve().as_uri())
GLib.timeout_add_seconds(90, timeout)
Gtk.main()
sys.exit(code)
