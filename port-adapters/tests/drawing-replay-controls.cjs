'use strict';
// #458 · 63e4c5043 · Only replace the raster sampler in the in-memory scenario.
const assert = require('node:assert/strict');
const vm = require('node:vm');
const filename = require('node:path').join(__dirname, 'domain-scenarios.js');
const source = require('node:fs').readFileSync(filename, 'utf8');
const script = new vm.Script(source.replace(/  function drawingReplayState\([\s\S]*?\n  }/, ''), {filename});
const clone = value => JSON.parse(JSON.stringify(value));
const changes = {
  channel: ['rgbaEqual', s => s.pixels[23]++],
  short: ['rgbaEqual', s => s.pixels = s.pixels.slice(0, -1)],
  bitmap: ['bitmapEqual', s => s.summary.bitmap.reverse()],
  point: ['modelEqual', s => s.summary.drawing.strokes[0].points[1][1] += .125],
  png: ['pngEqual', s => s.png = 'other']
};

async function check(phase, kind) {
  const label = phase ? `${phase}/${kind}` : 'success';
  const stroke = {tool:'pen', points:[[.1,.2,1],[.5,.4,1],[.9,.2,1]]};
  const drawing = {width:4, height:2, strokes:[stroke]};
  const item = {id:1, type:'drawing', drawing};
  const original = {width:4, height:2}, fresh = {...original};
  const legacyPNG = phase === 'redo' && kind === 'png';
  let action = 'before', saves = 0;
  const window = {
    OrganizerTest: {daten:()=>({customOrganizer:{modules:[item]}}), speichereJetzt:()=>saves++},
    MagnolieI18n: {gettext:text=>text}, MagnolieZeichnen: {valid:()=>true},
    __domainCanvasBefore:'blank', __domainIntendedStroke:{widthFraction:.8},
    __domainPointers:{down:1, move:2, pressedMove:2, up:1, untrusted:0}
  };
  const document = {
    querySelector:()=>action === 'before' ? original : action === 'Redo' && kind === 'missing' ? null : fresh,
    querySelectorAll:()=>['Undo','Redo'].map(name=>({
      getAttribute:()=>name,
      click() { action = name; drawing.strokes = name === 'Undo' ? [] : [stroke]; }
    })),
    // Let the real PNG diagnostic matrix record the boundary of this synthetic environment.
    createElement() { throw Error('synthetic: no renderer'); }
  };
  function drawingReplayState(canvas, module) {
    const state = {pixels:new Uint8ClampedArray(32), png:'blank',
      summary:{bitmap:[canvas.width,canvas.height], drawing:clone(module.drawing)}};
    if (action !== 'Undo') { state.pixels.fill(64); state.png = 'stroke'; }
    if (action === 'Redo' && (canvas === original ? 'redo' : 'freshRedo') === phase)
      changes[kind][1](state);
    return state;
  }
  script.runInNewContext({window, document, drawingReplayState, setTimeout:fn=>fn(), performance:{now:()=>0}});
  const proof = window.NativeDomains.drawingProof();
  if (!phase) {
    const equal = {modelEqual:true, bitmapEqual:true, pngEqual:true, rgbaEqual:true};
    assert.deepEqual(clone((await proof).replay458), {width:4, height:2, pointCount:3,
      channelsPerComparison:32, redo:equal, freshRedo:equal});
    assert.equal(saves, 1, label);
    return;
  }
  const message = legacyPNG ? 'Drawing Redo did not restore rendered pixels'
    : kind === 'missing' ? 'Fresh Drawing Redo canvas or module missing'
    : `Drawing ${phase} differs from BeforeUndo: ${changes[kind][0]}`;
  try { await assert.rejects(proof, {message}, label); }
  finally { assert.equal(saves, 0, label); }
  const diag = window.__domainReplayDiagnostics;
  if (legacyPNG) assert.equal(diag.matrix.error, 'synthetic: no renderer', label);
  else assert.equal(diag.matrix, undefined, label);
  if (kind === 'missing') return assert.equal(diag.freshAfterRedo.missing, true);
  const diff = phase === 'redo' ? diag.diff : diag.freshDiff;
  if (kind === 'short') assert.deepEqual(clone(diff), {sameLength:false, before:32, after:31}, label);
  else {
    const delta = Number(kind === 'channel');
    assert.deepEqual([diff.sameLength, diff.changedChannels, diff.maxDelta], [true, delta, delta], label);
  }
}

(async () => {
  await check();
  let negative = 0;
  for (const phase of ['redo','freshRedo']) {
    for (const kind of Object.keys(changes)) { await check(phase, kind); negative++; }
  }
  await check('freshRedo', 'missing');
  negative++;
  console.log(`#458: ${1 + negative} synthetische Kontrollen bestanden (1 Erfolg, ${negative} Ablehnungen ohne Save). Keine echte Renderprobe.`);
})().catch(error => { console.error(error); process.exitCode = 1; });
