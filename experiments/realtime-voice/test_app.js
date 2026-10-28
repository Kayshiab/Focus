/* Offline browser-behavior test. No mic, network or paid API calls. */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const source = fs.readFileSync(path.join(__dirname, "app.js"), "utf8");

function harness(microphone, overrides = {}) {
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
    ...overrides,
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

async function testSetupDeadlineAndSuccessfulConnection() {
  for (const connects of [false, true]) {
    const timers = new Map();
    const events = {};
    let nextTimer = 0;
    let aborted = false;
    let closed = false;
    const track = { stopped: false, stop() { this.stopped = true; } };
    const stream = { getTracks: () => [track], getAudioTracks: () => [track] };
    let fetchStarted;
    const started = new Promise(resolve => { fetchStarted = resolve; });
    let pc;
    const h = harness(async () => stream, {
      setTimeout(fn, ms) { timers.set(++nextTimer, { fn, ms }); return nextTimer; },
      clearTimeout(id) { timers.delete(id); },
      RTCPeerConnection: class {
        constructor() { pc = this; this.iceGatheringState = "complete"; }
        addEventListener(name, fn) { events[name] = fn; }
        addTrack() {}
        createDataChannel() { return { addEventListener() {}, close() {} }; }
        async createOffer() { return { type: "offer", sdp: "test" }; }
        async setLocalDescription(offer) { this.localDescription = offer; }
        async setRemoteDescription() {}
        close() { closed = true; }
      },
      fetch(_url, options) {
        fetchStarted();
        return new Promise((resolve, reject) => {
          options.signal.addEventListener("abort", () => { aborted = true; reject(new Error("aborted")); });
        });
      },
    });
    const pending = h.listeners["start:click"]();
    await started;
    const deadline = [...timers.values()].find(t => t.ms === 30000);
    assert.ok(deadline, "Setup needs a deadline after microphone capture starts");
    if (connects) {
      // Connection handler must remove setup deadline and install session limit.
      pc.connectionState = "connected";
      events.connectionstatechange();
      assert.equal([...timers.values()].some(t => t.ms === 30000), false);
      assert.equal([...timers.values()].some(t => t.ms === 600000), true);
      assert.equal(track.stopped, false);
      h.listeners["stop:click"]();
    } else {
      deadline.fn();
      assert.match(h.elements.status.textContent, /timed out/i);
    }
    await pending;
    assert.ok(track.stopped && closed && aborted);
    assert.equal(h.elements.start.disabled, false);
    assert.equal(timers.size, 0);
  }
}

(async () => {
  await testStopBeforePermissionResolves();
  await testDeniedPermissionResetsControls();
  await testSetupDeadlineAndSuccessfulConnection();
  console.log("Browser cleanup behavior: 4 scenarios passed.");
})().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
