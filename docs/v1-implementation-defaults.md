# V1 provisional recommendations

These are revisable implementation defaults, not final approvals for every Goldfish finding.

- G01: idle/sleep tap starts listening, even with background work. Tap while currently processing foreground work requests cancellation only for that task. A spoken update from an older task stops playback only.
- G02: bounded local audio chunk queue; stop and warn on overflow. Current in-memory component is **not** durable across resets or connected to microphone/transport.
- G03: email sending requires explicit authenticated approval tied to recipient and draft revision; voice authentication is not implemented.
- G04: continue cloud tasks while sleeping; defer delivered updates until the device is idle after waking. Queue acknowledges only after playback.
- G05: independent device session states and backend task states.
- G06: cloud endpointing is a candidate; actual speech streaming and comparison testing remain open.
- G08: light grammar cleanup without changing meaning is a proposal; AI drafting is not implemented.
- G09: disambiguate names by email address; connector permissions not implemented.
- G10: verified real email sending after explicit approval is a future acceptance test; no real send code exists.

Current server uses a shared development token and globally scoped tasks/notifications. Run on localhost only, with simulated/test content. Authentication, isolation and per-device notification routing must be implemented before deployment.
