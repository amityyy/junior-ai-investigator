## Summary

<!-- What does this PR change, and why? -->

**Roadmap PR:** #  <!-- from docs/copilot-pr-handoffs.md -->
**Depends on:** <!-- merged PRs this builds on -->

## Scope

- In scope:
- Out of scope (deferred to):

## Checks run

<!-- Paste the result of each command from CONTRIBUTING.md. Note skipped suites and why. -->

- [ ] `pytest`
- [ ] `ruff check` and `ruff format --check`
- [ ] `mypy`
- [ ] `export-openapi --check`
- [ ] Frontend `typecheck`, `lint`, `test` and `build`
- [ ] `supplied_data` checks ran on the supplied CSV (or why not); live-model behavior checked by hand if the PR touches it

## Contract, data and docs

- [ ] API changes: `contracts/openapi.json` and examples updated, or no API change
- [ ] Schema changes: new migrations in this PR's version range, or none
- [ ] README, architecture repository map and decision records updated where needed
- [ ] No secrets, internal registry URLs, local state or unpublished interview materials

## Verification and limits

<!-- What you verified by hand, what you could not verify, and known limitations. -->
