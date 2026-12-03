/* macOS JavaScript for Automation. Only invoke documented accessibility
 * actions and keys on the GUI of the signed, installed application. */
ObjC.import('AppKit');
ObjC.import('ApplicationServices');
// Make the out-parameter and the CF/Objective-C bridge explicit on both SDKs.
for (const [name, signature] of [
  ['AXUIElementCreateApplication', ['id', ['int']]],
  ['AXUIElementCopyAttributeValue', ['int', ['id','id','id *']]],
  ['AXUIElementPerformAction', ['int', ['id','id']]],
  ['AXUIElementSetAttributeValue', ['int', ['id','id','id']]],
  ['AXIsProcessTrusted', ['bool', []]]
]) {
  try { ObjC.bindFunction(name, signature); }
  catch (error) { if (typeof $[name] !== 'function') throw error; }
}

function attr(element, name) {
  const value = Ref();
  if (Number($.AXUIElementCopyAttributeValue(element, $(name), value)) !== 0) return null;
  return value[0];
}
function str(element, name) {
  try {
    const raw = attr(element, name);
    const value = raw && ObjC.unwrap(raw);
    return typeof value === 'string' ? value : '';
  } catch (_) { return ''; }
}
function array(raw) {
  if (!raw) return [];
  const nodes = [];
  for (let i = 0; i < Number(raw.count); i++) nodes.push(raw.objectAtIndex(i));
  return nodes;
}
function controls(roots, wanted, dump) {
  const queue = roots.slice();
  for (let i = 0; i < queue.length && i < 4500; i++) {
    const node = queue[i], role = str(node, 'AXRole');
    let found;
    if (wanted.roles.indexOf(role) >= 0) {
      const labels = ['AXTitle','AXDescription','AXValue','AXIdentifier','AXDOMIdentifier']
        .map(key => str(node, key)).filter(Boolean);
      if (dump.length < 220 && labels.length) dump.push(role + ': ' + labels.join(' / ').slice(0,100));
      found = labels.some(label => wanted.labels.some(expected => label === expected || expected.endsWith('*') && label.startsWith(expected.slice(0,-1))));
    }
    if (found) return node;
    // Tables, date grids, application menus and unrelated controls can be large.
    if (['AXMenuBar','AXToolbarItem','AXScrollBar'].indexOf(role) < 0) queue.push(...array(attr(node, 'AXChildren')));
  }
  return null;
}
const button = ['AXButton','AXRadioButton','AXTab','AXCheckBox','AXLink'];
const finders = {
  settings: {roles:button,labels:['knopf-einstellungen','Settings','Einstellungen','Import, export and synchronization']},
  import: {roles:button,labels:['einst-tab-import','Import']},
  vcf: {roles:button,labels:['vCard (.vcf)*']},
  ldif: {roles:button,labels:['LDIF address book (.ldif)*','LDIF-Adressbuch (.ldif)*']},
  apply: {roles:button,labels:['Apply','Anwenden','Übernehmen']},
  open: {roles:['AXButton'],labels:['Open','Öffnen']},
  cancel: {roles:['AXButton'],labels:['Cancel','Abbrechen']}
};
function run(args) {
  const bundle = args[0], action = args[1], pick = args[2] || '';
  const appID = 'io.gitlab.maik3531.MagnolieOrganizer.macOSBeta';
  const matches = array($.NSRunningApplication.runningApplicationsWithBundleIdentifier(appID));
  const exact = matches.filter(app => ObjC.unwrap(app.bundleURL.URLByResolvingSymlinksInPath.path) === bundle);
  if (action === 'running') return String(exact.length);
  if (matches.length !== 1 || exact.length !== 1) throw Error('Expected exactly one instance of installed bundle '+bundle);
  const app = exact[0], pid = Number(app.processIdentifier);
  if (action === 'quit') {
    if (!app.terminate) throw Error('Cocoa termination rejected');
    return 'normal termination requested for PID ' + pid;
  }
  app.activateWithOptions($.NSApplicationActivateIgnoringOtherApps);
  if (!$.AXIsProcessTrusted()) throw Error('Accessibility permission unavailable for the existing osascript runner; no permission was changed.');
  const ax = $.AXUIElementCreateApplication(pid);
  // Make the complete web accessibility tree available to the assistive client.
  $.AXUIElementSetAttributeValue(ax, $('AXEnhancedUserInterface'), $.NSNumber.numberWithBool(true));
  const se = Application('System Events');
  const until = Date.now() + 22000;
  let dump = [];
  while (Date.now() < until) {
    dump = [];
    let roots = array(attr(ax, 'AXWindows'));
    if (action === 'inspect') {
      controls(roots, {roles:button.concat(['AXWindow','AXStaticText','AXGroup','AXHeading','AXWebArea']),labels:[]},dump);
      return dump.join('\n');
    }
    if (action === 'openPanel' || action === 'chooseFile') {
      const services = array($.NSWorkspace.sharedWorkspace.runningApplications)
        .filter(a => /OpenAndSavePanelService/i.test(String(ObjC.unwrap(a.bundleIdentifier) || '')));
      for (const service of services) roots.push(...array(attr($.AXUIElementCreateApplication(Number(service.processIdentifier)), 'AXWindows')));
      let panel = null;
      for (const w of roots) {
        if (controls([w],finders.open,dump) && controls([w],finders.cancel,dump)) { panel = w; break; }
      }
      if (panel) {
        if (action === 'openPanel') return 'observed Open and Cancel in native file selector: '+str(panel,'AXTitle');
        se.keystroke('g',{using:['command down','shift down']}); delay(0.8);
        const pb = $.NSPasteboard.generalPasteboard;
        pb.clearContents;
        pb.setStringForType($(pick), $.NSPasteboardTypeString);
        se.keystroke('v',{using:'command down'}); delay(0.8);
        se.keyCode(36); delay(0.9);
        const open = controls([panel],finders.open,dump);
        if (open) {
          const err = Number($.AXUIElementPerformAction(open,$('AXPress')));
          if (err !== 0) throw Error('Cannot confirm native file selection, AX '+err);
        }
        return 'selected '+pick;
      }
    } else {
      const node = controls(roots,finders[action],dump);
      if (node) {
        if (pick === 'observe') return 'observed '+action;
        const err = Number($.AXUIElementPerformAction(node,$('AXPress')));
        if (err === 0) return 'pressed '+action;
      }
    }
    delay(0.35);
  }
  throw Error('Timed out locating '+action+'. Relevant controls: '+dump.join(' | '));
}
