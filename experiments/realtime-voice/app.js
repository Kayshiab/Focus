/* Browser-only voice/audio path. The server mints an ephemeral token.
   No raw audio or transcripts are saved or sent to the task database. */
"use strict";

const startButton = document.getElementById("start");
const stopButton = document.getElementById("stop");
const statusNode = document.getElementById("status");
const passwordInput = document.getElementById("password");
const audio = document.getElementById("voice");
let current = null;
let generation = 0;

function status(message) {
  statusNode.textContent = message;
}

function cleanup(message = "Disconnected. Your microphone is off.") {
  generation++;
  const active = current;
  current = null;
  if (active?.setupLimit) clearTimeout(active.setupLimit);
  if (active?.sessionLimit) clearTimeout(active.sessionLimit);
  if (active) {
    active.abort.abort();
    try { active.dc?.close(); } catch (_) {}
    try { active.pc?.close(); } catch (_) {}
    for (const track of active.stream?.getTracks() || []) track.stop();
  }
  audio.pause();
  audio.srcObject = null;
  startButton.disabled = false;
  stopButton.disabled = true;
  passwordInput.disabled = false;
  status(message);
}

function ensureCurrent(id) {
  if (id !== generation) throw new Error("Session start canceled");
}

function waitForIce(pc, timeoutMs = 7000) {
  if (pc.iceGatheringState === "complete") return Promise.resolve();
  return new Promise((resolve, reject) => {
    const deadline = setTimeout(() => finish(new Error("Network setup timed out")), timeoutMs);
    const check = () => {
      if (pc.iceGatheringState === "complete") finish();
    };
    const finish = (error) => {
      clearTimeout(deadline);
      pc.removeEventListener("icegatheringstatechange", check);
      error ? reject(error) : resolve();
    };
    pc.addEventListener("icegatheringstatechange", check);
    check();
  });
}

async function start() {
  if (current || startButton.disabled) return;
  const password = passwordInput.value;
  if (!password) {
    status("Enter the local development password.");
    return;
  }

  const id = ++generation;
  const active = { abort: new AbortController(), pc: null, dc: null, stream: null, sessionLimit: null, setupLimit: null };
  current = active;
  startButton.disabled = true;
  stopButton.disabled = false;
  passwordInput.disabled = true;
  status("Requesting microphone permission…");

  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    // Stop may have been pressed while the permission prompt was open.
    // In that case cleanup ran before the stream existed: release it here.
    if (id !== generation) {
      for (const track of stream.getTracks()) track.stop();
      return;
    }
    active.stream = stream;
    // Bound setup once capture starts; Stop still works during permission prompts.
    active.setupLimit = setTimeout(() => {
      if (id === generation) cleanup("Voice setup timed out. Your microphone is off. Try again.");
    }, 30 * 1000);

    const pc = new RTCPeerConnection();
    active.pc = pc;
    pc.addEventListener("track", (event) => {
      if (id !== generation) return;
      audio.srcObject = new MediaStream([event.track]);
      audio.play().catch(() => status("Allow audio playback in your browser."));
    });
    pc.addEventListener("connectionstatechange", () => {
      if (id !== generation) return;
      if (pc.connectionState === "connected") {
        clearTimeout(active.setupLimit);
        active.setupLimit = null;
        status("Connected. Speak naturally. This demo ends automatically after 10 minutes.");
        if (!active.sessionLimit) {
          active.sessionLimit = setTimeout(() => {
            if (id === generation) cleanup("Session limit reached (10 minutes). Microphone off.");
          }, 10 * 60 * 1000);
        }
      }
      if (pc.connectionState === "disconnected") status("Connection interrupted…");
      if (pc.connectionState === "failed" || pc.connectionState === "closed") {
        cleanup("Voice connection ended. Your microphone is off.");
      }
    });
    pc.addTrack(stream.getAudioTracks()[0], stream);

    const dc = pc.createDataChannel("oai-events");
    active.dc = dc;
    dc.addEventListener("message", (event) => {
      if (id !== generation) return;
      let message;
      try { message = JSON.parse(event.data); } catch (_) { return; }
      if (message.type === "input_audio_buffer.speech_started") {
        status("Listening…");
      } else if (message.type === "response.created") {
        status("Focus is responding…");
      } else if (message.type === "response.done") {
        status("Ready for your next question.");
      } else if (message.type === "error") {
        status("Voice service error. Stop and reconnect.");
      }
    });

    const offer = await pc.createOffer();
    ensureCurrent(id);
    await pc.setLocalDescription(offer);
    await waitForIce(pc);
    ensureCurrent(id);

    status("Connecting to the voice model…");
    const credentialResponse = await fetch("/api/client-secret", {
      method: "POST",
      headers: { "X-Focus-Dev-Password": password },
      signal: active.abort.signal,
    });
    ensureCurrent(id);
    if (!credentialResponse.ok) {
      const failure = await credentialResponse.json().catch(() => ({}));
      throw new Error(failure.error || "Could not authorize voice session");
    }
    const credential = await credentialResponse.json();
    if (typeof credential.value !== "string" || !credential.value.startsWith("ek_")) {
      throw new Error("Voice session credential missing");
    }
    const response = await fetch("https://api.openai.com/v1/realtime/calls", {
      method: "POST",
      headers: {
        "Authorization": "Bearer " + credential.value,
        "Content-Type": "application/sdp",
      },
      body: pc.localDescription.sdp,
      signal: active.abort.signal,
    });
    ensureCurrent(id);
    if (!response.ok) throw new Error("Voice connection rejected (HTTP " + response.status + ")");
    await pc.setRemoteDescription({ type: "answer", sdp: await response.text() });
    ensureCurrent(id);
    status("Connecting audio…");
  } catch (error) {
    if (id !== generation) return;  // Stop was pressed during setup.
    const msg = error?.name === "NotAllowedError"
      ? "Microphone permission denied."
      : "Unable to start voice: " + (error?.message || "Unknown error");
    cleanup(msg);
  }
}

startButton.addEventListener("click", start);
stopButton.addEventListener("click", () => cleanup());
window.addEventListener("pagehide", () => cleanup());
