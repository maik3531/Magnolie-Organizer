// Evaluate the shipped recurrence functions in real WebKit with its native Worker.
const T = window.OrganizerTest;
const check = (condition, message) => { if (!condition) throw new Error(message); };
const nativeWorker = window.Worker;
const requests = new Set(), replies = new Set(), workers = [];
const observe = (worker) => {
  workers.push(worker);
  worker.addEventListener("message", ({ data }) => {
    if (data?.key && data.timeZoneIdentity === expectedHash && !data.error) replies.add(data.key);
  });
  const post = worker.postMessage.bind(worker);
  worker.postMessage = (data, ...rest) => {
    if (data?.key && data.timeZoneIdentity === expectedHash) requests.add(data.key);
    return post(data, ...rest);
  };
};
if (T.icsRuntime.state?.worker) observe(T.icsRuntime.state.worker);
window.Worker = class extends nativeWorker {
  constructor(...args) { super(...args); observe(this); }
};

async function expand(record, lower, upper, task) {
  const args = task ? [lower, upper, true] : [lower, upper];
  const before = new Set(replies);
  let value = T.icsRuntime("expand", record, args);
  const deadline = performance.now() + 12000;
  while (value === null) {
    check(performance.now() < deadline, "Native Worker deadline: " + (T.icsRuntime.lastError || ""));
    check(![...T.icsRuntime.state.jobs.values()].some(job => job.status === "error"),
          "Native Worker failed: " + T.icsRuntime.lastError);
    await new Promise(resolve => setTimeout(resolve, 10));
    value = T.icsRuntime("expand", record, args);
  }
  check([...replies].some(key => !before.has(key) && requests.has(key) && T.icsRuntime.state.jobs.get(key)?.result === value),
        "No matching native Worker reply for " + record.uid);
  return value;
}

try {
  check(window.MagnolieTime.identity.payloadSHA256 === expectedHash, "Wrong packaged timezone resource");
  check(oracle.clocks.length === 37, "Wrong independent oracle");
  let count = 0;
  const phases = ["UTC", "America/New_York", "UTC"];
  for (const [phase, zone] of phases.entries()) {
    window.MacBeta.receive("init", { daten: {
      notizen: [{ id: "untouched-note", titel: "Unrelated synthetic note", text: "retain" }],
      einstellungen: { allgemein: { handbuchHinweisGezeigt: true }, regional: { timeZone: zone },
                       erinnerung: { an: false }, update: { automatisch: false }, sync: { beimStart: false } },
    }, neu: false, regional: { language: "en", timeZone: zone } });
    const note = JSON.stringify(T.daten().notizen);
    check(T.daten().einstellungen.regional.timeZone === zone, "Display timezone did not apply");
    for (const [index, clock] of oracle.clocks.entries()) {
      const lower = clock.epochMs - 86400000, upper = clock.epochMs + 86400000;
      const wall = clock.wall.replace(/[-:]/g, "") + "00";
      const start = "DTSTART;TZID=" + clock.identifier + ":" + wall;
      for (const task of [false, true]) {
        const end = task ? "DUE;TZID=" + clock.identifier + ":" + wall : "DURATION:PT1M";
        const id = [phase, index, task].join("-");
        const record = { id, uid: id, icsRoundtrip: [start, end] };
        const main = T.icsExpansion(record, lower, upper, task);
        const worker = await expand(record, lower, upper, task);
        for (const value of [main, worker]) {
          check(value.length === 1 && value[0].icsStartUtc === clock.epochMs &&
                value[0].icsEndUtc === clock.epochMs + (task ? 0 : 60000),
                "Independent clock mismatch: " + [zone, clock.identifier, clock.wall, task].join("/"));
          count++;
        }
      }
    }
    check(JSON.stringify(T.daten().notizen) === note, "Unrelated note changed");
  }
  check(count === 444 && replies.size >= 222, "Incomplete main/Worker evidence");
  return { result: "pass", assertions: count, clocks: oracle.clocks.length, phases,
           workerResponses: replies.size, nativeWorker: true, payloadSHA256: expectedHash,
           scope: "packaged web assets in a dedicated native WKWebView test host" };
} finally {
  window.Worker = nativeWorker;
  for (const worker of workers) worker.terminate();
}
