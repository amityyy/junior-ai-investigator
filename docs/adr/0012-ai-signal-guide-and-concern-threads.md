# 0012. Let the AI decide which signals matter: a signal guide, cutoff-free case input and concern threads

- **Status:** Accepted
- **Date:** 2026-12-11
- **Roadmap PR:** follow-up after #11

## Context

The brief says part of what is evaluated is "how you decide which signals matter, how you combine them into a meaningful assessment, and how you communicate that to a human investigator."

Before this change, the coding agent decided which signals matter while it wrote the code. Prototype cutoffs per care setting (for example 10 visits a week for in-home care) turned each value into a checklist level of normal, watch or elevated. A fixed counting rule turned the levels into a risk band. The model received every signal's level and its cutoffs, so its risk level matched the counting rule on 48 of 50 cases. The workspace showed the checklist beside the AI as a second judge. The submission therefore showed AI explaining a rule, not AI deciding which signals matter.

We considered three options:

1. Keep the cutoffs and only explain them better. This is cheap, but the core question stays unanswered.
2. Let the model read raw values with no structure. The run-to-run variance would be unbounded, nothing would be auditable, and a sensible-sounding answer could hide a misread.
3. Split facts from judgment. Code computes facts. The AI writes, once per batch, a guide to what the signals mean, and then combines the signals per case. Code checks every output.

## Decision

We chose option 3.

- **Facts in code, with no cutoffs.**
  - `assessments/signal_context.py` computes, per care setting, how each number spreads (median, quartiles, range) and how often each flag is set. It also computes how signals move together, and where each case's value sits: same-setting cases lower and higher, the median, and the middle half.
  - These are referred cases only, with no outcomes, and the prompts say so.
- **An AI-written signal guide, checked before any case reads it.**
  - Before triage, the model reads the facts and investigators' notes on earlier guides.
  - It gives each of the ten signals a role (primary, supporting or context only), with where the signal matters, its innocent explanations, what would make it more concerning and which signals overlap. It also writes up to four combinations.
  - `check_guide` requires every signal exactly once and at least one primary signal. Its text may use only numbers from the facts, so it cannot invent a cutoff, and it may not use raw field names or state conclusions. A failed guide is retried once with the problems listed; a second failure stops the run.
  - The guide is saved with the batch (migration `0801`), exported in the replay (format 2) and shown on its own page.
  - Investigators can add notes. A note never changes a saved assessment; the next guide reads every note.
- **Cutoff-free case input.**
  - The evidence pack no longer carries checklist levels, cutoff numbers or the rule band.
  - Each case gets its values, their same-setting positions, plain definitions of the three care settings, the guide and retrieved public guidance.
  - Guidance retrieval and playbook matching now key off set flags and same-setting position.
- **Concern threads decide the risk level.**
  - The draft groups signals into one to three threads. Each thread has what the signals suggest together, the innocent explanation that could account for all of them, the deciding record and a strength.
  - Code checks that the risk level follows the strongest thread: High needs a strong thread, Moderate a moderate one, and a Low call allows only weak threads. Every signal that drives the call and every set duplicate or overlap flag must sit in a thread.
- **Facts-based guardrails only.**
  - The AI-versus-checklist hold is replaced by `low_call_with_billing_flag`: a Low call on a case whose referral sets a duplicate or overlap flag stays out of Quick review.
  - Shared claim numbers and missing inputs still block closing.
  - The counting rule stays as the rules-only fallback and as an evaluation baseline in `rule_comparison`. The workspace no longer shows it.
- **Evaluation proves reasoning rather than agreement.**
  - Golden cases and three-run stability are kept.
  - `evaluate-assessments --counterfactuals` changes one input of a real case, reruns it with the same guide, and checks that the call moves the expected way.
  - Grading the loaded batch also prints how often the AI drove, supported or discounted each signal, and where it differs from the counting rule.

## Consequences

- **What the submission now shows.** Which signals matter, decided by AI at run time and visible on the signal-guide page. How they combine, through the concern threads on each case. How the AI uses each signal, both in the queue and on the case page.
- **Less anchoring means more variance.** The guide itself varies between runs; its primary signals changed across our regenerations. That is why the guide is saved, shown, and pinned by ID in every assessment's versions, and why live evaluations reuse the loaded guide.
- **Prompt definitions, not cutoffs.** Three prompt iterations were needed to reach 11/11 golden cases:
  - values inside a setting's middle half are ordinary;
  - the care settings are defined;
  - a flag alone, with ordinary values, is a moderate thread;
  - signals belong in the thread they strengthen.
- **Contract changes.**
  - `CaseSignal` now carries `context` and `ai_use` instead of `level` and cutoffs.
  - `HoldCode` replaces `ai_rules_disagreement` with `low_call_with_billing_flag`.
  - `AssessmentDraft` adds `concern_threads`.
  - `AssessmentVersions` adds `signal_guide_id`.
  - There is a new `/api/signal-guide` route. Old replays no longer load.
- **When to revisit.** With confirmed outcomes or investigator dispositions, the guide's roles could be checked against which signals actually separated escalated cases from closed ones, instead of relying on the model's reading alone.
