# 0011. Answer case questions with checked, read-only tool calls and add reassessments as versions

- **Status:** Accepted
- **Date:** 2026-12-10
- **Roadmap PR:** #7

## Context

Investigators need to ask follow-up questions about a case ("why High?", "were payments checked?", "does this invoice change anything?") and to get a new assessment once they add evidence. Both call a model while the app runs, and both are risky:
- An answer can explain a different version from the one on screen.
- It can cite another case, invent a payment record, or treat public guidance as proof.
- A new assessment can silently replace the one an investigator already reviewed.

Options considered:
- Free-text chat over the whole case file. It is easy to build, but nothing can be checked.
- An agent framework with planning and memory. That is more than one case's read-only lookups need.
- Re-running the batch for one case. That loses the history and is the wrong unit.

## Decision

- **One thread per case, about one exact version.** `chat_messages` (migration `0701`) keeps one numbered thread per case. Each question names the `assessment_id` on screen, and the reply explains that saved version, even after a newer one exists. A version from another case is a 404, as is a document ID from another case.
- **Read-only tools, bounded.** The model may call six tools during a turn, at most 3 rounds and 5 calls. Every tool is bound to the open case and none can write anything. The tools return:
  - case evidence
  - the source list
  - document lists and page excerpts
  - public guidance search (generic words only)
  - playbook checks
  - review context
  
  Payments, policy and investigation history answer `not_connected` with `records: null`, so "unknown" is never presented as "no records".
- **Structured reply, checked in code.** The model returns a `ReplyDraft` through a strict JSON schema. `conversation/validation.py` rejects a reply in these cases:
  - a citation is not from this case, or is neither in the saved version nor read this turn
  - an `updated_view` rests on guidance alone
  - the reply states a prohibited conclusion

  A failure is retried once; a rejected reply's retry is told which checks failed. After that the API returns a retryable error and saves nothing, so the same question can be asked again.
  Public passages cited by the reply are saved with the turn (migration `0702`) and resolve only on that case.
- **Reassessment adds a version.** `POST .../reassessments` names the version the investigator is looking at; if a newer one exists it returns `409 stale_assessment` with the current ID.
  - It reuses PR #5's `retrieve_guidance`, `build_pack`, `check_draft` and `build_ai_record`. Eligible uploaded pages are added as investigator-supplied `D` evidence. Uploads naming only a different claim are excluded from both reassessment and chat evidence.
  - The current version is rechecked inside the SQLite write lock, after the model call. Version n+1 and the thread marker commit together. Earlier versions and review status stay unchanged.
- **Prompt provenance.** Batch, chat and reassessment use the same signed peer-average definition. Reassessment adds its own instructions and records `prompt_version` as `<batch>+reassess`; it is not a replayable batch draft.
- **Demo documents are generated and labeled.** `demo-documents` writes SYNTHETIC PDFs for C1050 (a corrected invoice) and C1037 (an attendance log) into `data/demo/`, reusing claim numbers from the supplied file.

## Consequences

- Chat and reassessment need `OPENAI_API_KEY` and `OPENAI_MODEL`; without them the thread stays readable and the panel says why it is disabled.
- Code checks catch wrong citations and unsafe wording, not unsound reasoning. Replies say what was checked so a reader can judge.
- With `store=False`, reasoning items are carried forward between tool rounds (`include=["reasoning.encrypted_content"]`). Nothing is kept on the provider's side.
- Chat requests a low reasoning effort, because GPT-5.4 models default to none and a turn should stay quick. Reassessment uses the assessment model's medium effort.
- The review-context tool returns "not connected" until PR #6's review service is wired in; PR #7 phase B does that.
