'use strict';
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
// Pass a product web source with the patch applied. The test extracts the real
// typed response router and the newly wired weather callback, not a model.
for (const filename of process.argv.slice(2)) {
  const source = fs.readFileSync(filename, 'utf8');
  const router = source.match(/^  function mcpNativeAntwort\(value, callback = "telefonEntwicklerDiagnose"\) \{\n[\s\S]*?^  \}/m)?.[0];
  const callback = source.match(/^    wetterMcpErgebnis\(nutzlast\) \{[^\n]*\},$/m)?.[0];
  assert.ok(router && callback, 'missing actual typed response router/callback');
  const received = [], pending = new Map([
    ['weather', {callback:'wetterMcpErgebnis', receive:value=>received.push(value)}],
    ['phone', {callback:'telefonMcpErgebnis', receive:()=>assert.fail('wrong callback')}]
  ]);
  const context = vm.createContext({mcpNativeAnfragen:pending});
  vm.runInContext(`${router}\nthis.app = {${callback}};`, context);
  const valid = {requestId:'weather',ok:true,forecast:{tage:[]}};
  const failed = {requestId:'weather',ok:false,code:'native_timeout'};
  const app = context.app;
  for (const value of [null, {}, {kennung:1}, {requestId:'unknown'}, {requestId:'phone'}]) {
    app.wetterMcpErgebnis(value);
    assert.equal(received.length,0);
  }
  app.wetterMcpErgebnis(valid); assert.equal(received[0],valid);
  app.wetterMcpErgebnis(failed); assert.equal(received[1],failed);
  pending.delete('weather'); app.wetterMcpErgebnis(valid); assert.equal(received.length,2);
  console.log(`${filename}: 8/8 typed callback scenarios passed`);
}
