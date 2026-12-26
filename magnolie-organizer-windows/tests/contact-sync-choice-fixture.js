"use strict";

const organizer = { device_id: "33333333-3333-4333-8333-333333333333", fingerprint: "1234-ABCD-EF56-7890" };
const choice = phoneFingerprint => `${organizer.device_id}/${organizer.fingerprint}/${phoneFingerprint}`;

module.exports = { organizer, choice };
