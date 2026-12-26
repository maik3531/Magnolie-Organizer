#!/usr/bin/env python3
"""Isolated API33 CI candidate. No production or upgrade evidence."""
import argparse
import os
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
assert __debug__ and os.environ.get("GITHUB_ACTIONS")=="true"
assert os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted"
assert os.environ.get("ANDROID_ADB_SERVER_PORT")=="5048" and os.environ.get("ANDROID_SERIAL")==serial
assert not os.environ.get("ADB_SERVER_SOCKET") and not os.environ.get("ANDROID_ADB_SERVER_ADDRESS")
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
        log("VISIBLE_PACKAGES",sorted({n.get("package","") for n in last.iter("node")})[:8],
            "APP_NODES",sum(n.get("package")==PKG for n in last.iter("node")))
    raise AssertionError("not observed: "+desc)

def click(label, package=PKG, seconds=35):
    rect=wait_for(lambda t:target(t,label,package), "unique enabled "+label, seconds)
    tap_rect(rect,label)

def has(text, seconds=35):
    return wait_for(lambda t:text in labels(t), repr(text),seconds)

def start():
    global started_pid
    launch = sh("am","start","-W","-n",COMPONENT,timeout=60)
    started_pid = sh("pidof","-s",PKG)
    assert started_pid.isdecimal()
    log("LAUNCH", started_pid, [v for v in launch.splitlines() if v.startswith(("Status:", "Activity:", "LaunchState:"))])

def observe_failure():
    # Only the disposable API33 guest. Never export UI XML, crash messages or logcat.
    state = subprocess.run(["adb","-s",serial,"shell","pidof","-s",PKG],capture_output=True,text=True,timeout=10)
    log("APP_PID",started_pid,state.stdout.strip() if state.stdout.strip().isdecimal() else "absent")
    crash = sh("logcat","-b","crash","-d","--pid="+started_pid,"-v","raw","AndroidRuntime:E","*:S",timeout=10)
    if "Process: "+PKG+"," in crash:
        log("APP_CRASH_TYPES",re.findall(r"(?m)^(?:Caused by: )?([a-zA-Z0-9_.$]+(?:Exception|Error))(?::|$)",crash)[:6])
        log("APP_CRASH_FRAMES",re.findall(r"(?m)^\s*at ("+re.escape(PKG)+r"[a-zA-Z0-9_.$]+)\(",crash)[:8])
    log("GUEST_AWAKE", "mWakefulness=Awake" in sh("dumpsys","power",timeout=10))

def restart(resume=None, draft=None):
    previous = sh("pidof", "-s", PKG)
    assert previous.isdecimal() and previous==started_pid
    sh("am", "force-stop", PKG)
    stopped = subprocess.run(["adb", "-s", serial, "shell", "pidof", PKG],
                             capture_output=True, timeout=15)
    assert stopped.returncode == 1 and not stopped.stdout and not stopped.stderr
    start()
    current = sh("pidof", "-s", PKG)
    assert current.isdecimal() and previous != current and current==started_pid
    log("COLD_START", previous, current)
    if draft:
        assert not resume
        wait_for(lambda tree: draft_field(tree,draft), "reopened draft in title field")
        assert sh("pidof","-s",PKG)==current
        log("DRAFT_RESUME",current,draft)
        return
    if resume:
        def exact_step(tree):
            assert not any(n.get("package") in ("com.google.android.permissioncontroller","com.android.permissioncontroller")
                           for n in tree.iter("node"))
            visible=[s for s in labels(tree) if re.search(r" · [1-5]/5$",s)]
            if visible:
                assert visible==[resume], visible
                return target(tree,"Back") and target(tree,"OK")
            return None
        wait_for(exact_step, "resume "+resume)
        assert sh("pidof", "-s", PKG)==current
        log("WIZARD_RESUME",current,resume)
        return
    def foreground(tree):
        for package in ("com.google.android.permissioncontroller","com.android.permissioncontroller"):
            prompt = " ".join(labels(tree, package)).lower()
            if "notifications" not in prompt or "magnolie" not in prompt:
                continue
            for name in ("Don't allow","Don’t allow"):
                deny = target(tree, name, package)
                if deny:
                    return ("notification", deny)
        if "New note" in labels(tree):
            return ("notes", None)
        return None
    kind, deny = wait_for(foreground, "Notes or its notification question after restart")
    log("RESTART_FOREGROUND", current, kind)
    assert kind=="notes" and deny is None
    assert sh("pidof", "-s", PKG)==current

def dismiss_notifications():
    def permission(tree):
        for package in ("com.google.android.permissioncontroller","com.android.permissioncontroller"):
            prompt=" ".join(labels(tree, package)).lower()
            if "notifications" not in prompt or "magnolie" not in prompt:
                continue
            for name in ("Don't allow","Don’t allow"):
                rect=target(tree,name,package)
                if rect:
                    return rect
    tap_rect(wait_for(permission,"notification permission after completion"),"Deny Notes notifications")

def wizard():
    steps=["Notes","Tasks","Import","Connections","Recovery"]
    for index,name in enumerate(steps,1):
        caption=f"{name} · {index}/5"
        has(caption)
        if index==4:
            restart(caption)
        if index==5:
            click("Back")
            has("Connections · 4/5")
            restart("Connections · 4/5")
            click("OK")
            has(caption)
            restart(caption)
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

def header_save(tree, label):
    icons=[n for n in tree.iter("node") if n.get("package")==PKG and n.get("content-desc")=="Save"]
    icon,=icons
    rect=bounds(icon)
    assert rect and icon.get("clickable")=="true" and icon.get("enabled")=="true"
    assert rect[3]<=edit_fields(tree)[0][1] and min(rect[2]-rect[0],rect[3]-rect[1])>=96
    tap_rect(rect,label)

def stored_files():
    # Only existence/non-zero size in this synthetic debug app; no data readout.
    flags=sh("run-as",PKG,"/system/bin/sh","-c",
             "'for f in files/entwurf.json files/notizen.json; do if [ -s \"$f\" ]; then echo yes; else echo no; fi; done'")
    assert flags.splitlines() in (["yes","no"],["yes","yes"]),flags
    return flags.splitlines()[1]

def list_roundtrip(title, body=None):
    for phase in ("immediate","reopened"):
        if phase=="reopened":
            restart()
        def exact(tree):
            texts=labels(tree)
            return "New note" in texts and title in texts and (body is None or body in texts) and \
                   not any(s.startswith("No notes yet") for s in texts)
        wait_for(exact,"list entry "+phase)
        assert stored_files()=="yes"
        log("COMMITTED_LIST",phase,title,body or "-")
    log("PASS note-list-and-restart",title)

def note_inputs(tree):
    return sorted((n for n in tree.iter("node") if n.get("package")==PKG
                   and n.get("class")=="android.widget.EditText" and n.get("enabled")=="true"
                   and bounds(n)),key=lambda n:bounds(n)[1])

def reveal_body(title, empty_body):
    width=int(sh("wm","size").splitlines()[-1].split()[-1].split("x")[0])
    for step in range(7):
        tree=capture()
        nodes=note_inputs(tree)
        fields=[bounds(n) for n in nodes]
        # NotizBlatt: full-width verticalScroll inside imePadding, not the symbol row.
        areas=[bounds(n) for n in tree.iter("node") if n.get("package")==PKG
               and n.get("scrollable")=="true" and bounds(n)
               and bounds(n)[0]==0 and bounds(n)[2]==width]
        log("BODY_VIEW",step,areas,fields)
        assert len(areas)==1, "body: editor viewport"
        assert re.search(r"\bmInputShown=true\b",sh("dumpsys","input_method")), "body: IME"
        x1,y1,x2,y2=areas[0]
        assert x2-x1>=96 and y2-y1>=64, "body: viewport size"
        assert len(nodes)<=2, "body: ambiguous fields"
        if step==0:
            assert nodes and nodes[0].get("text")==title and nodes[0].get("focused")=="true", "body: initial title"
            title_edges=fields[0][::2]
        if len(fields)==2:
            assert fields[0][3]<=fields[1][1] and nodes[0].get("text")==title, "body: field order"
        # The two inputs were verified before IME resize. Only the body still
        # has its initial empty value; the title was confirmed focused above.
        if nodes and nodes[-1].get("text")==empty_body and nodes[-1].get("focused")=="false":
            l,t,r,bottom=fields[-1]
            rect=(max(l,x1),max(t,y1),min(r,x2),min(bottom,y2))
            if rect[3]-rect[1]>=32 and rect[2]-rect[0]>=64:
                assert (l,r)==title_edges, "body: field alignment"
                tap_rect(rect,"body field")
                return
        assert step<6, "body: bounded editor scroll exhausted"
        x=x1+20
        assert x<title_edges[0] and all(x<a for a,b,c,d in fields), "body: editor gutter"
        sh("input","swipe",str(x),str(y1+(y2-y1)*9//10),str(x),str(y1+(y2-y1)//10),"350")
        time.sleep(.5)

def confirm_body(title, expected=None):
    for attempt in range(4):
        nodes=note_inputs(capture())
        focused=[n for n in nodes if n.get("focused")=="true"]
        if len(nodes) in (1,2) and focused==[nodes[-1]]:
            if len(nodes)==2:
                assert nodes[0].get("text")==title and bounds(nodes[0])[3]<=bounds(nodes[1])[1], "body: title changed"
            value=focused[0].get("text")
            if (value in ("","Write here …") if expected is None else value==expected):
                log("BODY_FOCUS" if expected is None else "BODY_EXACT",bounds(focused[0]))
                return
        time.sleep(.5)
    raise AssertionError("body: focus before input" if expected is None else "body: exact focused text")

def type_note(title, body=None):
    click("New note")
    fields=wait_for(lambda t:edit_fields(t) or None,"note EditText")
    if body is not None:
        tree=capture()
        inputs=note_inputs(tree)
        fields=[bounds(n) for n in inputs]
        assert len(fields)==2 and fields[0][3]<=fields[1][1], "body: initial field order"
        assert "Add attachment" in labels(tree), "body: initial attachment action"
        empty_body=inputs[1].get("text")
        assert empty_body in ("","Write here …") and empty_body!=title, "body: initial value"
    tap_rect(fields[0],"title field")
    sh("input","text",title)
    has(title)
    if body is not None:
        reveal_body(title,empty_body)
        confirm_body(title)
        sh("input","text",body)
        confirm_body(title,body)
        has(body)
        assert re.search(r"\bmInputShown=true\b",sh("dumpsys","input_method")), "body: IME before lower Save"
    # Android Back can itself save in this editor; do NOT press Back to hide IME.
    tree=capture()
    if body is None:
        assert draft_field(tree,title)
        ime=sh("dumpsys","input_method")
        assert re.search(r"\bmInputShown=true\b",ime)
        log("IME_SHOWN_BEFORE_DIRECT_SAVE",title)
        header_save(tree,"Save header")
    else:
        for i in range(11):
            tree=capture()
            # Test only the text-labelled action in the lower editor.
            for node in tree.iter("node"):
                if node.get("content-desc")=="Save":
                    node.attrib.pop("content-desc")
            rect=target(tree,"Save")
            areas=[bounds(n) for n in tree.iter("node") if n.get("package")==PKG
                   and n.get("scrollable")=="true" and bounds(n)]
            log("EDITOR", i, "fields", edit_fields(tree), "scroll", areas[:5], "save", rect)
            if rect:
                tap_rect(rect,"Save")
                break
            if not areas or i==10:
                raise AssertionError("Save not reachable by bounded outer editor scroll")
            x1,y1,x2,y2=max(areas,key=lambda v:(v[2]-v[0])*(v[3]-v[1]))
            assert x2-x1>=96 and y2-y1>=64
            x=x1+20
            assert all(not (a<=x<c) for a,b,c,d in edit_fields(tree))
            sh("input","swipe",str(x),str(y1+(y2-y1)*9//10),str(x),str(y1+(y2-y1)//10),"350")
            time.sleep(.5)
    list_roundtrip(title,body)

def draft_field(tree,title):
    fields=[n for n in tree.iter("node") if n.get("package")==PKG and
            n.get("class")=="android.widget.EditText" and n.get("enabled")=="true" and bounds(n)]
    return bool(fields and fields[0].get("text")==title and "New note" not in labels(tree))

def draft_restart():
    # Independent negative control, before the first committed note. Never
    # treat the header title or a list row as a restored editable draft.
    title="DraftOnly"
    wait_for(lambda tree:any(s.startswith("No notes yet") for s in labels(tree)), "empty list")
    click("New note")
    fields=wait_for(lambda tree:edit_fields(tree) or None,"draft EditText")
    tap_rect(fields[0],"draft title")
    sh("input","text",title)
    wait_for(lambda tree:draft_field(tree,title),"typed draft title")
    sh("input","keyevent","KEYCODE_HOME")
    wait_for(lambda tree:all(n.get("package")!=PKG for n in tree.iter("node")),"Notes backgrounded")
    log("FIRST_DRAFT_FILE yes BOOK_FILE",stored_files())
    restart(draft=title)
    tree=capture()
    assert draft_field(tree,title)
    log("PASS unsaved-editor-and-restart")
    header_save(tree,"Save restored draft")
    list_roundtrip(title)

def record(case, fn):
    try:
        fn()
        results.append((case,"PASS"))
        return True
    except Exception as e:
        log("NOT_PASSED",case,type(e).__name__,str(e))
        try:
            observe_failure()
        except Exception as observed:
            log("DIAGNOSIS_UNAVAILABLE",type(observed).__name__)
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
assert adb("emu","avd","name").splitlines()[0]=="notes_api33"
digest=os.environ["DIGEST"]
assert re.fullmatch(r"[a-f0-9]{64}",digest)
def installed():
    apk=sh("pm","path",PKG)
    assert re.fullmatch(r"package:/data/app/[-a-zA-Z0-9_~./=]+/base\.apk",apk)
    assert sh("sha256sum",apk.removeprefix("package:")).split()[0]==digest
    log("VERIFIED_INSTALLED",digest)
pkg=sh("dumpsys","package",PKG)
assert re.search(r"\bversionName="+re.escape(args.version)+r"\s",pkg), "APK version mismatch"
log("DEVICE",sh("getprop","ro.build.fingerprint"),"APK",args.version)
for name,size,font in (("normal","720x1280","1.0"),("compact","640x960","1.3")):
    installed()
    log("PROFILE",name,size,font)
    sh("am","force-stop",PKG)
    assert sh("pm","clear",PKG)=="Success"
    sh("wm","size",size)
    sh("wm","density","320")
    sh("settings","put","system","font_scale",font)
    sh("settings","put","secure","show_ime_with_hard_keyboard","1")
    assert sh("wm","size").splitlines()[-1].split()[-1]==size
    assert sh("wm","density").splitlines()[-1].split()[-1]=="320"
    assert float(sh("settings","get","system","font_scale"))==float(font)
    start()
    if record(name+"/wizard",wizard):
        if record(name+"/draft",draft_restart):
            if record(name+"/title-only",lambda:type_note("ReviewTitleOne")):
                record(name+"/title-and-body",lambda:type_note("ReviewTitleTwo","ReviewBodyTwo"))
    else:
        results.extend([(name+"/title-only","BLOCKED_BY_WIZARD"),(name+"/title-and-body","BLOCKED_BY_WIZARD")])
for case,status in results:
    log("RESULT",case,status)
if len(results)!=8 or not all(status=="PASS" for _,status in results):
    raise SystemExit(1)
