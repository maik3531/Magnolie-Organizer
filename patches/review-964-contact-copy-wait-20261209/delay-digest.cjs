// Review-only artificial host scheduling delay. Preserve the real digest result.
const { webcrypto } = require("node:crypto");
const real = webcrypto.subtle.digest;
webcrypto.subtle.digest = async function (...args) {
  const value = await real.apply(this, args);
  await new Promise(resolve => setTimeout(resolve, 25));
  return value;
};
if (webcrypto.subtle.digest === real) throw new Error("Digest delay was not installed");
