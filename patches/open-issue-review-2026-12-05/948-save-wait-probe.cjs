"use strict";
const assert = require('node:assert/strict');
const { webcrypto: crypto } = require('node:crypto');
const { performance } = require('node:perf_hooks');
const tick = () => new Promise(resolve => setImmediate(resolve));
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
// Product function, copied verbatim from both Web copies; surrounding dependencies are doubles.
async function probe(mode, candidate) {
  const DATEN = {syncEpoch: 'epoch'};
  const job = {book:DATEN, epoch:DATEN.syncEpoch, phase:'saving', provider_success:mode!=='provider_error', commit_required:mode!=='no_journal', transaction_id:'e'.repeat(64), data_saved:false};
  const mcpSyncLauf = job, gesperrt = false, letzterSpeicherText = 'synthetic saved book';
  let commitMessage, finishCommit, hashRelease, ackCount = 0;
  const hashGate = new Promise(resolve => { hashRelease = resolve; });
  const nativeGate = new Promise(resolve => { finishCommit = resolve; });
  const MagnolieMcp = {ToolError:class extends Error{constructor(code,message){super(message);this.code=code;}}};
  const mcpSyncFehlgeschlagen = (j, code) => {j.phase='failed';j.error_code=code;};
  async function personalSyncHash(wert) {
    await hashGate; // Controlled delay, not a measured real-world SHA runtime.
    const bytes = new TextEncoder().encode(JSON.stringify(wert));
    const digest = await crypto.subtle.digest('SHA-256',bytes);
    return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2,'0')).join('');
  }
  async function mcpNativeAufruf(command, args) {commitMessage={cmd:command,...args}; return nativeGate;}
  async function mcpSyncDauerhaft(job, command, callback) {
    if (!job || job !== mcpSyncLauf || job.book !== DATEN || job.epoch !== DATEN.syncEpoch || gesperrt) { mcpSyncFehlgeschlagen(job, "source_changed"); return; }
    try {
      job.data_saved = true;
      job.saved_book_revision = await personalSyncHash(letzterSpeicherText);
      if (job.book !== DATEN || job.epoch !== DATEN.syncEpoch || gesperrt) throw new MagnolieMcp.ToolError("source_changed", "Book changed before native sync commit");
      if (!job.provider_success) { mcpSyncFehlgeschlagen(job, "provider_failed"); return; }
      if (job.commit_required) {
        job.phase = "committing";
        const value = await mcpNativeAufruf(command, { transactionId: job.transaction_id }, callback, new AbortController().signal);
        if (value.ok !== true || value.transactionId !== job.transaction_id) throw new MagnolieMcp.ToolError("commit_unconfirmed", "Native sync commit was not confirmed");
        job.native_commit_confirmed = true;
      }
      job.phase = "completed"; job.error_code = "none";
    } catch (error) { mcpSyncFehlgeschlagen(job, ["source_changed", "native_timeout", "commit_unconfirmed"].includes(error.code) ? error.code : "native_operation_failed"); }
  }
  const saves = [1];
  let task;
  async function ack() { assert.ok(saves.shift()); ackCount++; task=mcpSyncDauerhaft(job,'sync_bestaetigen','syncBestaetigt'); await tick(); }
  async function status(id) { return {job:{...job}}; }
  const id='synthetic';
  let timer;
  if(candidate && mode!=='timeout') timer=setTimeout(hashRelease,35);
  try {
    if (!candidate) {
      for (let i = 0; i < 10 && (await status(id)).job.phase === "saving"; i++) { if (saves.length) await ack(); else await tick(); }
      assert.equal(commitMessage,undefined); assert.equal(job.phase,'saving'); assert.equal(ackCount,1);
      // Explicitly release after the old wait bound, proving it has not awaited completion.
      hashRelease(); while(job.phase==='saving') await pause(1);
      assert.equal(commitMessage.transactionId,job.transaction_id);
      finishCommit({ok:true,transactionId:job.transaction_id}); await task;
      assert.equal(job.phase,'completed');
      return 'old wait exhausted before valid commit; later completion observed';
    }
    // Candidate wait, same control structure as patch; timeout reduced to 100 ms only for probe.
    const saveDeadline = performance.now() + 100;
    while ((await status(id)).job.phase === "saving") {
      assert.ok(performance.now() < saveDeadline, `MCP sync ${mode}: save/hash phase did not finish (pending saves: ${saves.length}, commit observed: ${!!commitMessage})`);
      if (saves.length) await ack(); else await new Promise(resolve => setTimeout(resolve, 5));
    }
    assert.equal(ackCount,1);
    if(mode==='provider_error'){assert.equal(job.phase,'failed'); assert.equal(commitMessage,undefined); await task;}
    else if(mode==='no_journal'){assert.equal(job.phase,'completed');assert.equal(commitMessage,undefined);await task;}
    else {assert.equal(job.phase,'committing'); assert.equal(commitMessage.transactionId,job.transaction_id);assert.match(job.saved_book_revision,/^[0-9a-f]{64}$/);assert.notEqual(job.native_commit_confirmed,true);finishCommit({ok:mode!=='commit_rejected',transactionId:job.transaction_id});await task;assert.equal(job.phase,mode==='commit_rejected'?'failed':'completed');}
    return 'candidate wait observed correct state and retained commit/negative checks';
  } catch(e) {
    if(mode!=='timeout') throw e;
    assert.match(e.message,/save\/hash phase did not finish/);assert.equal(job.phase,'saving');assert.equal(commitMessage,undefined);assert.equal(ackCount,1);
    hashRelease(); while(job.phase==='saving') await pause(1);finishCommit({ok:true,transactionId:job.transaction_id});await task;
    return 'permanently held hash produces bounded diagnostic, no false commit';
  } finally {clearTimeout(timer);}
}
(async()=>{for(const [mode,candidate] of [['success',false],['success',true],['commit_rejected',true],['provider_error',true],['no_journal',true],['timeout',true]]) console.log(`${mode} ${candidate?'candidate':'original'}: ${await probe(mode,candidate)}`); console.log('6/6 controlled scenarios passed; no JSDOM/native package test');})().catch(e=>{console.error(e);process.exitCode=1;});
