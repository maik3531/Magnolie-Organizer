'use strict';
const assert = require('node:assert/strict');
const fixture = require('../../contracts/fixtures/holiday-reminder-sources-161.json');
const clone = value => JSON.parse(JSON.stringify(value));

// Run the independently reviewed contract against each complete projected UI.
// The selector itself is never extracted or reimplemented in this runner.
module.exports = function verifySchoolHolidaySources(test, platform) {
  let checks = 0;
  for (const entry of fixture.sourceCases) {
    const item = clone(entry.item), before = JSON.stringify(item);
    assert.deepEqual(clone(test.schulferienQuelle(item)), entry.expectedSource, entry.name);
    assert.equal(JSON.stringify(item), before, entry.name + ': original source retained');
    checks++;
  }
  for (const entry of fixture.matchCases) {
    const item = clone(entry.item), rules = clone(entry.rules);
    const data = { einstellungen: { erinnerung: { schulferienQuellen: rules } } };
    const before = JSON.stringify([item, data]);
    assert.equal(test.schulferienQuellenPruefer(data)(item), entry.expectedMatch, entry.name);
    assert.equal(JSON.stringify([item, data]), before, entry.name + ': matching is read-only');
    checks++;
  }
  for (const entry of fixture.normalizationCases) {
    const rules = clone(entry.rules), before = JSON.stringify(rules);
    assert.deepEqual(clone(test.saubereSchulferienQuellen(rules)), entry.expectedRules, entry.name);
    assert.equal(JSON.stringify(rules), before, entry.name + ': input rules retained');
    checks++;
  }
  console.log('School holiday source contract: ' + checks + ' ' + platform + ' cases; actual projected helpers.');
  return checks;
};
