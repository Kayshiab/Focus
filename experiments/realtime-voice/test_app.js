/* Offline browser-behavior test. No mic, network or paid API calls. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const source = fs.readFileSync(path.join(__dirname, "app.js"), "utf8");

function harness(microphone) {
  const listeners = {};
  const elements = Object.fromEntries(
    ["start","stop","status","password","voice"].map((id) => [id, {
      disabled: id === "stop",
      textContent: "",
      value: id === "password" ? "test-password" : "",
      srcObject: null,
      addEventListener(event, fn) { listeners[id + ":" + event] = fn; },
      pause() {},
    }])
  );
  let requests = 0;
  const environment = {
    document: { getElementById: (id) => elements[id] },
    window: { addEventListener(event, fn) { listeners["window:" + event] = fn; } },
    navigator: { mediaDevices: { getUserMedia: microphone } },
    RTCPeerConnection: class { constructor() { throw Error("Should not open connection in this test"); } },
    fetch: () => { requests++; throw Error("Unexpected network request"); },
    setTimeout, clearTimeout, AbortController,
  };
  vm.runInNewContext(source, environment);
  return { elements, listeners, getRequests: () => requests };
}

async function testStopBeforePermissionResolves() {
  let resolveMic;
  const stream = {
    track: { stopped: false, stop() { this.stopped = true; } },
    getTracks() { return [this.track]; },
  };
  const h = harness(() => new Promise((resolve) => { resolveMic = resolve; }));
  const pending = h.listeners["start:click"]();
  h.listeners["stop:click"]();
  resolveMic(stream);
  await pending;
  assert.equal(stream.track.stopped, true, "Late-granted mic must be turned off");
  assert.equal(h.elements.stop.disabled, true);
  assert.equal(h.elements.start.disabled, false);
  assert.equal(h.getRequests(), 0, "Canceled session must not mint API credentials");
}

async function testDeniedPermissionResetsControls() {
  const h = harness(async () => {
    const error = new Error("Denied");
    error.name = "NotAllowedError";
    throw error;
  });
  await h.listeners["start:click"]();
  assert.equal(h.elements.start.disabled, false);
  assert.equal(h.elements.stop.disabled, true);
  assert.match(h.elements.status.textContent, /permission denied/i);
  assert.equal(h.getRequests(), 0);
}

(async () => {
  await testStopBeforePermissionResolves();
  await testDeniedPermissionResetsControls();
  console.log("Browser cleanup behavior: 2 tests passed.");
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
