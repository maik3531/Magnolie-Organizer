"""Use the regular native app menu, file picker, and foreground reminder path."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import selectors
import subprocess
import sys
import time
from uuid import uuid4


CONTROLS = """
finders.ics = {roles:button, labels:['Calendar file (.ics/.vcs/.lcs)*']};
finders.remindersImported = {roles:['AXStaticText','AXGroup'], labels:['Imported:*']};
finders.notes = {roles:button, labels:['Notes','NOTES']};
const normalRun = run;
run = function(args) {
  if (args[1] !== 'enableNotices') return normalRun(args);
  const expected = 'io.gitlab.maik3531.MagnolieOrganizer.macOSBeta';
  const apps = array($.NSRunningApplication.runningApplicationsWithBundleIdentifier(expected));
  if (apps.length !== 1 || ObjC.unwrap(apps[0].bundleURL.URLByResolvingSymlinksInPath.path) !== args[0] ||
      !$.AXIsProcessTrusted()) throw Error('Expected the exact app and preexisting Accessibility access');
  const app = apps[0];
  app.activateWithOptions($.NSApplicationActivateIgnoringOtherApps);
  const ax = $.AXUIElementCreateApplication(Number(app.processIdentifier));
  const press = node => node && Number($.AXUIElementPerformAction(node, $('AXPress'))) === 0;
  const menuItems = array(attr(attr(ax, 'AXMenuBar'), 'AXChildren'));
  const ownerMenus = menuItems.filter(item => /^Magnolie Organizer(?:\\s|$)/.test(str(item, 'AXTitle')));
  if (ownerMenus.length !== 1)
    throw Error('Cannot identify the Organizer application menu: ' + menuItems.map(item => str(item, 'AXTitle')).join(' | '));
  const menu = ownerMenus[0];
  if (!press(menu)) throw Error('Cannot open Organizer application menu');
  const request = {roles:['AXMenuItem'], labels:['Enable in-app notifications...', 'Enable in-app notifications…']};
  const menuUntil = Date.now() + 4000, menuDump = [];
  let selected = false;
  while (Date.now() < menuUntil) {
    if (press(controls(array(attr(menu, 'AXChildren')), request, menuDump))) { selected = true; break; }
    delay(0.35);
  }
  if (!selected) {
    Application('System Events').keyCode(53);
    throw Error('Cannot select the normal notification consent action: ' + menuDump.join(' | '));
  }
  const label = {roles:['AXStaticText','AXGroup','AXWindow'], labels:['Notifications enabled for this session,*']};
  const denied = {roles:['AXStaticText','AXGroup','AXWindow'], labels:['Notification permission was not granted.*']};
  const ok = {roles:['AXButton'], labels:['OK']};
  const consent = {roles:['AXButton'], labels:['Allow']};
  const until = Date.now() + 27000;
  let clicked = false, details = [];
  while (Date.now() < until) {
    for (const window of array(attr(ax, 'AXWindows'))) {
      if (controls([window], label, []) && press(controls([window], ok, [])))
        return clicked ? 'Granted using the native prompt and confirmed Organizer session receipt' :
                         'Confirmed Organizer session notification receipt';
      if (controls([window], denied, []) && press(controls([window], ok, [])))
        throw Error('macOS declined notification permission for the Organizer');
    }
    if (!clicked) {
      const services = array($.NSWorkspace.sharedWorkspace.runningApplications).filter(item =>
        /^com\\.apple\\.(?:notificationcenterui|usernotificationcenter(?:agent)?)$/i
          .test(String(ObjC.unwrap(item.bundleIdentifier) || '')));
      for (const service of services) {
        const serviceAX = $.AXUIElementCreateApplication(Number(service.processIdentifier));
        for (const window of array(attr(serviceAX, 'AXWindows'))) {
          const dump = [];
          const allow = controls([window], consent, dump);
          controls([window], {roles:['AXStaticText','AXWindow','AXGroup'], labels:[]}, dump);
          const text = dump.join(' ').toLowerCase();
          if (text.includes('magnolie organizer')) details = dump.slice(0, 40);
          if (allow && text.includes('magnolie organizer') && text.includes('notifications') && press(allow)) {
            clicked = true;
            break;
          }
        }
        if (clicked) break;
      }
    }
    delay(0.5);
  }
  throw Error('Organizer notification consent receipt was not observed (Allow clicked: ' + clicked +
              '): ' + details.join(' | '));
};
"""


def fixture(evidence):
    start = (int(time.time()) // 60 + 3) * 60
    salt = uuid4().hex[:8].upper()
    cases = [{"label": label + " " + salt, "due": start + index * 60, "expected": index < 2}
             for index, label in enumerate(("Cedar", "Maple", "Birch"))]
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Magnolie synthetic test//EN"]
    for index, case in enumerate(cases):
        stamp = datetime.fromtimestamp(case["due"], timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        kind = "VEVENT" if index == 1 else "VTODO"
        lines += [f"BEGIN:{kind}", "UID:" + case["label"].replace(" ", "-"), "SUMMARY:" + case["label"],
                  "CLASS:" + ("PUBLIC" if case["expected"] else "CONFIDENTIAL")]
        if kind == "VEVENT":
            lines += ["DTSTART:" + stamp, "DURATION:PT5M", "RRULE:FREQ=DAILY;COUNT=2",
                      "X-MAGNOLIE-STANDARDERINNERUNG:1"]
        else:
            lines += ["DUE:" + stamp, "STATUS:NEEDS-ACTION",
                      "X-MAGNOLIE-ERINNERUNG-AM-TAG:" + ("1" if case["expected"] else "0")]
        lines += ["BEGIN:VALARM", "ACTION:DISPLAY", "TRIGGER;VALUE=DATE-TIME:" + stamp,
                  "DESCRIPTION:" + case["label"], "END:VALARM", f"END:{kind}"]
    lines.append("END:VCALENDAR")
    calendar = evidence / "reminders.ics"
    calendar.write_bytes(("\r\n".join(lines) + "\r\n").encode("ascii"))
    (evidence / "notification-cases.json").write_text(json.dumps(cases), encoding="utf-8")
    return calendar, cases


def verify(result, cases, evidence):
    rows = result["cases"]
    assert len(rows) == len(cases) and result["screenFrames"] > 0 and result["audioBuffers"] > 0
    for actual, expected in zip(rows, cases):
        assert all(actual[key] == expected[key] for key in ("label", "due", "expected"))
        assert actual["audioSeconds"] >= 32, actual
        if expected["expected"]:
            times = actual["bannerTimes"]
            assert len(times) == 1 and expected["due"] <= times[0] <= expected["due"] + 36, actual
            assert actual["audioPeak"] >= 0.01, actual
            assert (evidence / f"banner-{expected['label']}-1.png").is_file(), actual
        else:
            assert not actual["bannerTimes"] and actual["audioPeak"] < 0.01, actual


def run(bundle, evidence, driver, capture):
    profile = Path.home() / "Library/Application Support/io.gitlab.maik3531.MagnolieOrganizer.macOSBeta"
    if profile.exists() or profile.is_symlink():
        raise RuntimeError("Existing Organizer profile refused")
    profile.mkdir(mode=0o700)
    document = profile / "organizer.json"
    document.write_text(json.dumps({
        "termine": [], "aufgaben": [], "kontakte": [], "notizen": [],
        "einstellungen": {
            "allgemein": {"handbuchHinweisGezeigt": True},
            "regional": {"language": "en", "timeZone": "UTC"},
            "erinnerung": {"an": True, "art": "both", "stil": "system", "vorlauf": 0},
            "sicherheit": {"vertraulicheErinnerungen": False},
            "sync": {"beimStart": False}, "update": {"automatisch": False},
        },
    }), encoding="utf-8")
    document.chmod(0o600)
    script = evidence.parent / "notification-ui.js"
    script.write_text(driver.read_text(encoding="utf-8") + CONTROLS, encoding="utf-8")

    def ax(action, arg=""):
        result = subprocess.check_output(
            ["/usr/bin/osascript", "-l", "JavaScript", str(script), str(bundle), action, str(arg)],
            text=True, timeout=45,
        ).strip()
        print(result, flush=True)
        return result

    def observe_consent():
        with (evidence / "consent-visual-observer.log").open("w", encoding="utf-8") as log:
            with subprocess.Popen([capture, "--inspect-consent"], stdout=subprocess.PIPE,
                                  stderr=log, text=True) as observer:
                try:
                    with selectors.DefaultSelector() as ready:
                        ready.register(observer.stdout, selectors.EVENT_READ)
                        if not ready.select(12) or observer.stdout.readline().strip() != "READY":
                            raise RuntimeError("Independent consent visibility observer did not start")
                    return ax("enableNotices")
                finally:
                    try:
                        output, _ = observer.communicate(timeout=36)
                    except subprocess.TimeoutExpired:
                        observer.terminate()
                        output, _ = observer.communicate(timeout=6)
                    (evidence / "consent-visual-observer.json").write_text(output, encoding="utf-8")

    if ax("running") != "0":
        raise RuntimeError("Expected no already running Organizer")
    try:
        subprocess.run(["/usr/bin/open", "-n", "-a", str(bundle), "--args", "-AppleLanguages", "(en)", "-AppleLocale", "en_US"],
                       check=True, timeout=15)
        ax("settings", "observe")
        consent = observe_consent()
        calendar, cases = fixture(evidence)
        for action in ("settings", "import", "ics", "openPanel"):
            ax(action)
        ax("chooseFile", calendar)
        ax("remindersImported", "observe")
        ax("notes")
        if time.time() >= cases[0]["due"] - 8:
            raise RuntimeError("The first reminder is too near to start an independent capture")
        observed = evidence / "notification-capture.json"
        with observed.open("w", encoding="utf-8") as output:
            subprocess.run([capture, str(evidence / "notification-cases.json"), str(evidence)], check=True,
                           timeout=340, stdout=output)
        verify(json.loads(observed.read_text(encoding="utf-8")), cases, evidence)
    finally:
        if ax("running") == "1":
            ax("quit")
            until = time.monotonic() + 35
            while ax("running") != "0":
                if time.monotonic() >= until:
                    raise RuntimeError("Organizer did not close normally")
                time.sleep(0.5)

    book = json.loads(document.read_bytes())
    records = {record["titel"]: record for record in book["termine"] + book["aufgaben"]}
    assert set(records) == {case["label"] for case in cases}
    for case in cases:
        expected = "CLASS:" + ("PUBLIC" if case["expected"] else "CONFIDENTIAL")
        assert expected in records[case["label"]]["icsRoundtrip"]
    (evidence / "notifications-ui-result.json").write_text(json.dumps({
        "result": "pass", "arch": os.uname().machine, "foregroundBannerAndAudio": 2, "silentControl": 1,
        "savedFixture": True, "consent": consent, "normalClose": True,
    }, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    run(*(Path(value).resolve(strict=True) for value in sys.argv[1:]))
