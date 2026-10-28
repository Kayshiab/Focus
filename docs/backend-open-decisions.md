# Backend implementation boundaries

Source: Focus living design document v0.38 (24 October 2026) and
Goldfish Review #1 (15 findings). This is an implementation note, **not**
a new product decision.

## Implemented in backend v0.1

- Keep logical tasks independent across wearer interactions (D39/D40).
- Assign persistent task IDs and deduplicate by client request ID.
- Cancel an **explicitly selected** task; never cancel all jobs.
- Keep cancellation-requested separate from cancellation-confirmed.
- Keep verified completion/failure separate from uncertain outcomes.
- Treat the /health response as backend responsiveness only.

## Not decided / not implemented

- G01: how a tap selects activation vs cancellation when work is in the background.
- G02: preserving unsent audio/transcripts through connection loss.
- G03: wearer verification and recovery before authorizing email sends.
- G04: proactive status delivery while the ear device sleeps.
- G05: canonical split between device states and backend task states.
- G06: speech-end detection on firmware vs streaming to cloud.
- G08/G09: dictate vs compose; contact source and ambiguous email recipients.
- G10/G11: explicit V1 email acceptance gates and milestone ownership.
- G12/G13/G14: local audio cue source, provisioned device identity, test Wi-Fi.

## Safety boundary

Only simulated tasks are present. Simulator endpoints are disabled by default.
Do not use the development token as production authentication, and do not
connect real messaging or payment actions before their approval and provider
verification rules are implemented.
