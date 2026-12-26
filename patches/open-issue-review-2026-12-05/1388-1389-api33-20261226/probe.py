#!/usr/bin/env python3
"""Isolated API33 published APK UI probe. Never run on a personal device."""
import argparse
import re
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path

PKG = "io.gitlab.maik3531.magnolienotes"
COMPONENT = PKG + "/.MainActivity"
parser = argparse.ArgumentParser()
parser.add_argument("--version", required=True, choices=["1.0.21", "1.0.22"])
parser.add_argument("--output", required=True, type=Path)
args = parser.parse_args()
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

def wizard():
    steps=["Notes","Tasks","Import","Connections","Recovery"]
    for index,name in enumerate(steps,1):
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
for name,size,font in (("normal","720x1280","1.0"),("compact","640x960","1.3")):
    log("PROFILE",name,size,font)
    sh("am","force-stop",PKG)
    assert sh("pm","clear",PKG)=="Success"
    sh("wm","size",size)
    sh("wm","density","320")
    sh("settings","put","system","font_scale",font)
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
