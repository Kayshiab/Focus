# Focus agent working agreement

This repository develops **Focus Brain** and **VoiceOS**. Focus HQ is a separate project and is out of scope.

## Elephant–Goldfish design workflow (on demand)

Use Google's official Elephant–Goldfish Model (EGM) plugin:
https://github.com/google/elephant-goldfish-model

**Do not pretend that this AGENTS.md file installs or executes EGM.** The complete EGM plugin must be installed in the coding-agent host. Its skills rely on bundled reviewer personas and document standards; copying just skills into this repository is insufficient.

When the user explicitly asks to use Elephant–Goldfish for a design:
1. Load the official EGM plugin and use its actual brainstorm/draft workflow. Read the existing Focus code and documents before proposing a design.
2. Keep an Elephant design artifact with goals, requirements, alternatives, assumptions, uncertainties, and references to existing source files.
3. Only run the official Goldfish review through genuinely fresh, independent subagent contexts that receive the design artifact and its referenced files, **not** earlier conversation or Elephant conclusions. If isolated reviewers are unavailable, report the limitation; do not simulate independent review in the same context.
4. Present objections, trade-offs, and unresolved questions rather than reflexively agreeing.
5. Ask for approval of the design before implementing changes. No coding or repo modifications beyond user-requested workflow setup while the user is designing.
6. Keep critiques and decisions traceable in design documents. Do not invent completed tests, approvals, or integrations.

EGM should **not** be automatically invoked for every small task; the user chooses when to use it.

## Focus project boundaries

- Reuse existing backend/voice work, especially the `feature/gemini-live-computer-prototype` branch, rather than reinventing it.
- Preserve the separation between device/voice transport, AI providers, task state, authorization, and verified external actions.
- Never treat an AI model's claim as proof a real-world task succeeded.
- Consequential actions require explicit approval and independent result verification.
- Prototype credentials, authentication, live audio, and device integration are not production-ready. Do not claim they are.
