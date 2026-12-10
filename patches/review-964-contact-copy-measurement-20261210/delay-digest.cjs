"use strict";
// Review-only host delay. Compute the real result first, then postpone delivery.
// This changes scheduling deliberately and is never part of the target patch.
const { webcrypto } = require("node:crypto");
const original = webcrypto.subtle.digest;
const delayMs = 25;
let started = 0, delivered = 0;
webcrypto.subtle.digest = function (...args) {
  started++;
  return Reflect.apply(original, this, args).then(value => new Promise(resolve => {
    setTimeout(() => { delivered++; resolve(value); }, delayMs);
  }));
};
if (webcrypto.subtle.digest === original) throw new Error("Review digest delay was not installed");
console.log(JSON.stringify({ contactCopyReviewDigestDelay: { installed: true, delayMs } }));
process.on("exit", () => console.log(JSON.stringify({ contactCopyReviewDigestDelay: { delayMs, started, delivered } })));
