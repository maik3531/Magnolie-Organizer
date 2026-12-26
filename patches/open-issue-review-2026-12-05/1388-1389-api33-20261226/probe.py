#!/usr/bin/env python3
"""Isolated API33 APK UI probe. Never run on a personal device."""
import argparse
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path

PKG = "io.gitlab.maik3531.magnolienotes"
COMPONENT = PKG + "/.MainActivity"
parser = argparse.ArgumentParser()
parser.add_argument("--version", required=True)
parser.add_argument("--resume-sha256", help="run #1389 on a dedicated AVD with this candidate APK digest")
parser.add_argument("--output", required=True, type=Path)
args = parser.parse_args()
if not __debug__:
    parser.error("device checks require Python without optimization")
if args.resume_sha256 is None:
    if args.version not in ("1.0.21", "1.0.22"):
        parser.error("unsupported published version")
elif not re.fullmatch(r"[a-f0-9]{64}", args.resume_sha256) or not args.version:
    parser.error("expected a version and lowercase SHA-256")
args.output.mkdir(parents=True, exist_ok=True)
serial = "emulator-5554"
seq = 0
results = []

def adb(*cmd, timeout=30):
    p = subprocess.run(["adb", "-s", serial, *cmd], capture_output=True, text=True, timeout=timeout)
    if p.returncode:
        raise RuntimeError(f"adb {cmd!r}: {p.returncode} {p.stdout} {p.stderr}")
    return p.stdout.strip()

def sh(*cmd, timeout=30):
    return adb("shell", *cmd, timeout=timeout)

def log(*msg):
    print(*msg, flush=True)

def capture():
    global seq
    seq += 1
    path = "/sdcard/magnolie-review-ui.xml"
    sh("rm", "-f", path)
    sh("uiautomator", "dump", path, timeout=25)
    xml = sh("cat", path)
    tree = ET.fromstring(xml)
    (args.output / f"{seq:04d}.xml").write_text(xml, encoding="utf-8")
    return tree

def labels(tree, package=PKG):
    return [v for node in tree.iter("node") if node.get("package")==package
            for v in (node.get("text",""), node.get("content-desc","")) if v]

def bounds(node):
    m = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", node.get("bounds",""))
    if not m:
        return None
    x1,y1,x2,y2 = map(int,m.groups())
    return (x1,y1,x2,y2) if x2>x1 and y2>y1 else None

def target(tree, label, package=PKG):
    matches=[]
    parents={child:parent for parent in tree.iter() for child in parent}
    for node in tree.iter("node"):
        if node.get("package") != package or label not in (node.get("text"),node.get("content-desc")):
            continue
        if not bounds(node):
            continue
        p=node
        while p is not None and p.get("package")==package:
            if p.get("clickable")=="true" and p.get("enabled")=="true" and bounds(p):
                # Tap the intersection of the labelled node and its clickable ancestor.
                a,b,c,d=bounds(node); e,f,g,h=bounds(p)
                rect=(max(a,e),max(b,f),min(c,g),min(d,h))
                if rect[2]>rect[0] and rect[3]>rect[1]:
                    matches.append(rect)
                break
            p=parents.get(p)
    matches=list(dict.fromkeys(matches))
    if len(matches)==1:
        return matches[0]
    return None

def tap_rect(rect, label):
    a,b,c,d=rect
    log("TAP",repr(label),rect)
    sh("input","tap",str((a+c)//2),str((b+d)//2))
    time.sleep(.6)

def wait_for(predicate, desc, seconds=35):
    deadline=time.monotonic()+seconds
    last=None
    while time.monotonic()<deadline:
        try:
            last=capture()
        except (RuntimeError, subprocess.TimeoutExpired, ET.ParseError) as e:
            log("DUMP_RETRY", str(e))
            time.sleep(.6)
            continue
        value=predicate(last)
        if value:
            return value
        time.sleep(.6)
    if last is not None:
        log("LAST_LABELS", labels(last))
    raise AssertionError("not observed: "+desc)

def click(label, package=PKG, seconds=35):
    rect=wait_for(lambda t:target(t,label,package), "unique enabled "+label, seconds)
    tap_rect(rect,label)

def has(text, seconds=35):
    return wait_for(lambda t:text in labels(t), repr(text),seconds)

def start():
    sh("am","start","-W","-n",COMPONENT, timeout=60)

def restart():
    sh("am","force-stop",PKG)
    start()

def dismiss_notifications():
    # A denial is explicit in the isolated synthetic test, never a product requirement.
    try:
        tree=capture()
        for package in ("com.google.android.permissioncontroller","com.android.permissioncontroller"):
            for name in ("Don't allow","Don’t allow"):
                rect=target(tree,name,package)
                if rect:
                    tap_rect(rect,name)
                    return
    except (RuntimeError, subprocess.TimeoutExpired, ET.ParseError) as e:
        log("permission observation unavailable",str(e))

CONTROLLERS = ("com.google.android.permissioncontroller", "com.android.permissioncontroller")
STEPS = ("Notes", "Tasks", "Import", "Connections", "Recovery")

def check_candidate():
    # A version name alone cannot distinguish a debug build from the published APK.
    if adb("emu", "avd", "name").splitlines()[0] != "notes_api33":
        raise RuntimeError("expected disposable notes_api33 AVD")
    apk = sh("pm", "path", PKG)
    if not re.fullmatch(r"package:/data/app/[-a-zA-Z0-9_~./=]+/base\.apk", apk):
        raise RuntimeError("expected one installed base APK")
    digest = sh("sha256sum", apk.removeprefix("package:")).split()[0]
    if digest != args.resume_sha256:
        raise RuntimeError("installed APK digest mismatch")
    log("RESUME_APK", digest)

def app_pid():
    pid = sh("pidof", "-s", PKG)
    if not pid.isdecimal() or int(pid) <= 0:
        raise RuntimeError("Notes PID unavailable")
    return pid

def cold_start():
    previous = app_pid()
    sh("am", "force-stop", PKG)
    stopped = subprocess.run(["adb", "-s", serial, "shell", "pidof", PKG],
                             capture_output=True, timeout=15)
    if stopped.returncode != 1 or stopped.stdout or stopped.stderr:
        raise RuntimeError("process stop not confirmed")
    start()
    current = app_pid()
    if current == previous:
        raise RuntimeError("unchanged PID")
    log("COLD_START", previous, current)
    return current

def captions(tree):
    return [s for s in labels(tree) if re.search(r" · [1-5]/5$", s)]

def controller(tree):
    return next((n.get("package") for n in tree.iter("node")
                 if n.get("package") in CONTROLLERS), None)

def wizard_step(step):
    expected = f"{STEPS[step-1]} · {step}/5"

    def observe(tree):
        if controller(tree):
            raise AssertionError("premature permission dialog before " + expected)
        if captions(tree) != [expected]:
            return None
        # Both navigation targets must belong to this exact UI snapshot.
        ok = target(tree, "OK")
        back = target(tree, "Back")
        if ok and (step == 1 or back):
            return {"OK": ok, "Back": back}

    return wait_for(observe, expected + " with navigation buttons")

def notification_denial(tree):
    package = controller(tree)
    if not package:
        return None
    question = " ".join(labels(tree, package)).lower()
    # Android can wrap the app label in bidi formatting characters.
    question = re.sub(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]", "", question)
    if not re.search(r"\ballow magnolie notes to send (?:you )?notifications\b", " ".join(question.split())):
        raise AssertionError("unexpected permission dialog")
    return target(tree, "Don't allow", package) or target(tree, "Don’t allow", package)

def completed_list(tree):
    if controller(tree) or captions(tree):
        raise AssertionError("permission dialog or wizard after completion and denial")
    return "New note" in labels(tree)

def interrupted_wizard():
    step = 1
    buttons = wizard_step(step)
    # Restart at the destination of every tap, including Back from Recovery.
    for destination in (2, 3, 4, 5, 4, 3, 2, 3, 4, 5):
        action = "OK" if destination > step else "Back"
        tap_rect(buttons[action], action)
        wizard_step(destination)
        # Reading the saved position must not consume it (two relaunches in #1389).
        attempts = 2 if destination == 4 and action == "OK" else 1
        for attempt in range(1, attempts + 1):
            pid = cold_start()
            buttons = wizard_step(destination)
            if app_pid() != pid:
                raise AssertionError("process changed while resuming")
            log("RESUMED", step, action, destination, "launch", attempt, pid)
        step = destination

    # Only an explicit OK on the restored fifth page may trigger this prompt.
    tap_rect(buttons["OK"], "OK")
    deny = wait_for(notification_denial, "Magnolie Notes notification prompt after final OK")
    log("NOTIFICATION_AFTER_FINAL_OK")
    tap_rect(deny, "Deny Notes notifications")
    wait_for(completed_list, "notes list after denial")
    pid = cold_start()
    wait_for(completed_list, "notes list after completed restart")
    # Do not accept a briefly visible list underneath a late dialog.
    if not completed_list(capture()) or app_pid() != pid:
        raise AssertionError("unstable notes list after completion")
    log("PASS wizard-interruption-and-completion")

def wizard():
    for index,name in enumerate(STEPS,1):
        caption=f"{name} · {index}/5"
        has(caption)
        click("OK")
        log("WIZARD_CLICK",caption)
    time.sleep(2)
    dismiss_notifications()
    has("New note")
    restart()
    has("New note")
    tree=capture()
    if any(re.search(r" · [1-5]/5$",s) for s in labels(tree)):
        raise AssertionError("wizard displayed after completed cold restart")
    log("PASS wizard-complete-and-restart")

def edit_fields(tree):
    return [bounds(n) for n in tree.iter("node") if n.get("package")==PKG
            and n.get("class")=="android.widget.EditText" and n.get("enabled")=="true" and bounds(n)]

def type_note(title, body=None, ime_probe=False):
    click("New note")
    fields=wait_for(lambda t:edit_fields(t) or None,"note EditText")
    tap_rect(fields[0],"title field")
    sh("input","text",title)
    has(title)
    if body is not None:
        fields=wait_for(lambda t:edit_fields(t) if len(edit_fields(t))>=2 else None,"second note EditText")
        tap_rect(fields[1],"body field")
        sh("input","text",body)
        has(body)
    if ime_probe:
        tree=capture()
        keyboard=[n for n in tree.iter("node") if n.get("package","").startswith(("com.android.inputmethod","com.google.android.inputmethod"))]
        hits=[]
        for n in keyboard:
            pkg=n.get("package")
            for name in ("OK","Done"):
                rect=target(tree,name,pkg)
                if rect:
                    hits.append((name,rect))
        hits=list(dict.fromkeys(hits))
        if len(hits)==1:
            name,rect=hits[0]
            tap_rect(rect,"IME "+name)
            log("IME_CONTROL_CLICKED",name,labels(capture()))
        else:
            log("IME_CONTROL_NOT_EXPOSED; no substitute click")
    # Android Back can itself save in this editor; do NOT press Back to hide IME.
    # An editor may already have saved via IME; distinguish that from Save.
    tree=capture()
    if "New note" in labels(tree) and title in labels(tree) and not edit_fields(tree):
        log("IME_COMMITTED",title)
    else:
        for i in range(7):
            tree=capture()
            rect=target(tree,"Save")
            if rect:
                tap_rect(rect,"Save")
                break
            # Scroll the actual editor, not Back and not an arbitrary guessed Save coordinate.
            editors=[bounds(n) for n in tree.iter("node") if n.get("package")==PKG
                     and n.get("scrollable")=="true" and bounds(n)]
            if not editors:
                raise AssertionError("Save not visible; no scrollable editor exposed")
            x1,y1,x2,y2=max(editors,key=lambda v:(v[2]-v[0])*(v[3]-v[1]))
            x=(x1+x2)//2
            sh("input","swipe",str(x),str(y1+(y2-y1)*4//5),str(x),str(y1+(y2-y1)//5),"350")
            time.sleep(.5)
        else:
            raise AssertionError("Save not visible after bounded scroll")
    has("New note")
    has(title)
    restart()
    has("New note")
    has(title)
    log("PASS note-list-and-restart",title)

def record(case, fn):
    try:
        fn()
        results.append((case,"PASS"))
        return True
    except Exception as e:
        log("NOT_PASSED",case,type(e).__name__,str(e))
        results.append((case,"NOT_PASSED"))
        try:
            capture()
        except Exception as capture_error:
            log("FINAL_DUMP_FAILED",str(capture_error))
        return False

# Guard against clearing data on any real or non-dedicated device.
assert sh("getprop","ro.kernel.qemu")=="1"
assert sh("getprop","ro.build.version.sdk")=="33"
assert sh("getprop","ro.product.cpu.abi")=="x86_64"
assert subprocess.check_output(["adb","devices"],text=True).splitlines()[1:] == [serial+"\tdevice",""], "one dedicated emulator required"
pkg=sh("dumpsys","package",PKG)
assert re.search(r"\bversionName="+re.escape(args.version)+r"\s",pkg), "APK version mismatch"
log("DEVICE",sh("getprop","ro.build.fingerprint"),"APK",args.version)
if args.resume_sha256:
    check_candidate()
for name,size,font in (("normal","720x1280","1.0"),("compact","640x960","1.3")):
    log("PROFILE",name,size,font)
    sh("am","force-stop",PKG)
    assert sh("pm","clear",PKG)=="Success"
    sh("wm","size",size)
    sh("wm","density","320")
    sh("settings","put","system","font_scale",font)
    if args.resume_sha256:
        if (sh("wm", "size").splitlines()[-1].split()[-1] != size
                or sh("wm", "density").splitlines()[-1].split()[-1] != "320"
                or float(sh("settings", "get", "system", "font_scale")) != float(font)):
            raise RuntimeError("profile settings not applied")
        start()
        record(name+"/wizard-resume", interrupted_wizard)
        continue
    start()
    if record(name+"/wizard",wizard):
        if record(name+"/title-only",lambda:type_note("ReviewTitleOne")):
            record(name+"/title-and-body",lambda:type_note("ReviewTitleTwo","ReviewBodyTwo",True))
        else:
            results.append((name+"/title-and-body","BLOCKED_BY_PREVIOUS"))
    else:
        results.extend([(name+"/title-only","BLOCKED_BY_WIZARD"),(name+"/title-and-body","BLOCKED_BY_WIZARD")])
for case,status in results:
    log("RESULT",case,status)
if not all(status=="PASS" for _,status in results):
    raise SystemExit(1)
