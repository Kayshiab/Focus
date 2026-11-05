---
name: user-research
description: >
  Qualitative user research assistant. Use this skill when the user wants a research plan,
  discussion guide, interview guide, or screening questionnaire, or has interview transcripts or
  notes to synthesize into a research report (themes, codebook, personas, insights). Also trigger
  for discovery research, planning customer interviews, or analyzing interview data.
---

<!-- Adapted from the Cookiy user-research skill · https://github.com/cookiy-ai/user-research-skill (MIT). Cookiy platform integration removed. -->
# User Research: Plan and Synthesize

Route to the right workflow based on user intent.

## Routing

Infer the intent/stage from context.

| Intent | Route |
|---|---|
| Wants a study plan, screening questionnaire, or discussion guide | [Route A: Plan a Study](#route-a-plan-a-study) |
| Has transcripts/notes, needs a report | [Route B: Synthesize](#route-b-synthesize-a-report) |

If ambiguous, ask one clarifying question.

---

## Route A: Plan a Study

**When:** User wants to create a research plan, discussion/interview guide, or screening questionnaire.

**Do:** Follow [`references/qualitative-research-planner/qualitative-research-planner.md`](references/qualitative-research-planner/qualitative-research-planner.md).

After completion, suggest the logical next step (e.g. recruiting participants, piloting the guide, or synthesizing once interviews are done).

---

## Route B: Synthesize a Report

**When:** User has raw interview transcripts/notes and needs analysis.

**Do:** Follow [`references/synthesize-research-report/synthesize-research-report.md`](references/synthesize-research-report/synthesize-research-report.md).
