# 0012. The AI decides which signals matter: a signal guide, positions instead of cutoffs, and concern threads

- **Status:** Accepted
- **Date:** 2026-12-11

## Context

The brief says part of what is evaluated is "how you decide which signals matter, how you combine them into a meaningful assessment, and how you communicate that to a human investigator." The ten signals are illustrative and come with no outcomes, so there is no learned weight to apply.

Options considered:

1. **Fixed cutoffs per care setting and a counting rule.** Cheap and stable, but the choice of which signals matter would be made by whoever wrote the cutoffs, not by the system. The AI would only restate the rule.
2. **Raw values with no structure.** Run-to-run variance would be unbounded, nothing would be auditable, and a sensible-sounding answer could hide a misread.
3. **Split facts from judgment.** Code computes facts. The AI writes, once per batch, a guide to what the signals mean, and then combines the signals per case. Code checks every output.

## Decision

We chose option 3.

- **Facts in code, with no cutoffs.**
  - `assessments/signal_context.py` computes, per care setting, how each number spreads (median, quartiles, range) and how often each flag is set.
  - It also computes how signals move together, and where each case's value sits: same-setting cases lower and higher, the median, and the middle half.
  - These are referred cases only, with no outcomes, and the prompts say so.
- **An AI-written signal guide, checked before any case reads it.**
  - Before triage, the model reads the facts and investigators' notes on earlier guides.
  - It gives each of the ten signals a role (primary, supporting or context only), with where the signal matters, its innocent explanations, what would make it more concerning and which signals overlap. It also writes up to four combinations.
  - `check_guide` requires every signal exactly once and at least one primary signal. Its text may use only numbers from the facts, so it cannot invent a cutoff, and it may not use raw field names or state conclusions.
  - A failed guide is retried once with the problems listed; a second failure stops the run.
  - The guide is saved with the batch (migration `0801`), exported in the replay and shown on its own page.
  - Investigators can add notes. A note never changes a saved assessment; the next guide reads every note.
- **Case input: values and positions.**
  - Each case gets its values, their same-setting positions, plain definitions of the care settings, the guide and retrieved public guidance.
  - It never gets a cutoff, a checklist level or a rule band.
  - Guidance retrieval and playbook matching key off set flags and same-setting position.
- **Concern threads decide the risk level.**
  - The draft groups signals into one to three threads. Each thread has:
    - what the signals suggest together
    - the innocent explanation that could account for all of them
    - the deciding record
    - a strength: weak, moderate or strong
  - Code checks that the risk level follows the strongest thread: High needs a strong thread, Moderate a moderate one, and a Low call allows only weak threads.
  - Every signal that drives the call and every set duplicate or overlap flag must sit in a thread.
  - The prompt defines the terms rather than giving numbers:
    - values inside a setting's middle half are ordinary
    - what each care setting means, so distance is context in residential care
    - a flag alone, with ordinary values, is a moderate thread
    - a signal belongs in the thread it strengthens
- **Guardrails from facts only.**
  - `low_call_with_billing_flag`: a Low call on a case whose referral sets a duplicate or overlap flag stays out of Quick review.
  - Shared claim numbers and missing inputs block closing.
- **A checklist as baseline and fallback, never as input.**
  - A simple cutoff checklist and counting rule (`rules/baseline.py`) produce the labeled rules-only fallback when an AI draft fails twice.
  - The same rule is the evaluation baseline in `rule_comparison`.
  - Neither the AI nor the workspace shows it.
- **Evaluation of the reasoning, not just the output.**
  - Golden cases and three-run stability.
  - `evaluate-assessments --counterfactuals` changes one input of a real case, reruns it with the same guide, and checks that the call moves the expected way.
  - Grading the loaded batch prints how often the AI drove, supported or discounted each signal, and where it differs from the checklist baseline.

## Consequences

- **What it shows.**
  - Which signals matter, decided by the AI at run time and visible on the signal-guide page.
  - How they combine, through the concern threads on each case.
  - How the AI used each signal, both in the queue and on the case page.
- **More variance than a fixed rule.**
  - The guide varies between runs, and cases near a boundary can move one risk level.
  - This is why the guide is saved, shown, and pinned by ID in every assessment's versions, and why live evaluations reuse the loaded guide.
  - Safety holds keep a flagged Low call out of Quick review regardless.
- **Contracts.**
  - `CaseSignal` carries `context` (position) and `ai_use`.
  - `AssessmentDraft` has `concern_threads`.
  - `AssessmentVersions` has `signal_guide_id`.
  - `/api/signal-guide` serves the guide and accepts notes.
- **When to revisit.** With confirmed outcomes or investigator dispositions, the guide's roles could be checked against which signals actually separated escalated cases from closed ones, instead of relying on the model's reading alone.
