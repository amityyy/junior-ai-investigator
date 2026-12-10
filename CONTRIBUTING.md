# Contributing

This repository is built as a sequence of roadmap PRs. Read the [design plan](docs/design-plan.md) for the product, the [architecture guide](docs/architecture.md) for where code goes, and the [decision records](docs/adr/README.md) before changing an established choice.

## Workflow

1. **Start from the merged baseline.** `git fetch origin --prune`, then `git switch -c <branch> origin/main`. Use the branch name from the [PR handoffs](docs/copilot-pr-handoffs.md).
2. **One roadmap PR per branch.** Stay within that PR's scope. Open a separate PR for unrelated fixes.
3. **A push is not a merge.** Work on another branch reaches `main` only when its PR merges. If a dependency merges while you work, integrate `origin/main` and rerun the checks before asking for review.
4. **Open the PR against `main`** using the template, and list anything you could not verify.

Expect small conflicts only in shared documentation such as the README configuration table and the architecture repository map. Keep those tables sorted as described below so parallel additions land in different places.

## Definition of Done

- [ ] The change does what the PR's handoff asks and nothing outside its scope.
- [ ] New behavior has focused tests: unit tests for logic, API tests for HTTP behavior, and fixtures for external resources.
- [ ] Every check below passes locally, and tests that need an unavailable resource are reported as skipped with the reason.
- [ ] API changes are reflected in `contracts/openapi.json` and `contracts/examples`, and the frontend still type-checks.
- [ ] Schema changes are new migrations in your PR's version range.
- [ ] Documentation is current: README for setup and configuration, the architecture repository map for new folders, and a decision record for any significant new choice.
- [ ] No secrets, internal registry URLs, local state or unpublished interview materials are committed.

## Checks

Run from the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m mypy
.\.venv\Scripts\python.exe -m investigator export-openapi --check
npm --prefix .\frontend run typecheck
npm --prefix .\frontend run lint
npm --prefix .\frontend test
npm --prefix .\frontend run build
```

`pytest -m supplied_data` runs only the checks on the supplied 50-case CSV (`data/sample_cases.csv`, or `INVESTIGATOR_REFERRALS_CSV`); they skip with the reason when the file is absent.

The suite keeps tests for the product's guarantees: input validation, the rule baseline and safety holds, draft checks with retry and fallback, replay integrity, citations, chat, human review, knowledge fingerprints and labeled degradation, the event log, the launcher and the main API routes. Add a test when you add or fix one of those behaviors, not to cover plumbing.

## Conventions

### Python

- Python 3.11+, fully typed; `mypy --strict` must pass. Add a `[[tool.mypy.overrides]]` entry only for a third-party package that ships no type information.
- `ruff` handles linting, import order and formatting (100 columns).
- Comment why, not what: add a comment where intent, a constraint or a safety rule is not obvious from the code. Keep every comment block and docstring to at most two lines; longer explanations belong in `docs/`.
- API shapes subclass `ContractModel`, which rejects unknown fields and serializes every field.
- Services stay free of FastAPI so the CLI and tests can use them directly. Routes translate HTTP to service calls.
- Raise `ApiError(ErrorCode.X)` for expected HTTP failures. Add a new `ErrorCode` only when no existing code describes the failure.

### Tests

- `tests/unit/` for logic and `tests/api/` for HTTP behavior. Mirror the feature in a subfolder (`tests/unit/referrals/`) when a feature has several test files.
- Name tests after the behavior they protect: `test_a_held_case_cannot_sit_in_quick_review`.
- Default runs never call the model or the network and use temporary databases.
- Put synthetic inputs in `tests/fixtures/<feature>/`. Use case IDs from `C9000` to `C9999` so they cannot be mistaken for supplied cases.
- Warnings are errors. Fix the cause instead of filtering the warning.

### API contract

1. Change the models in `src/investigator/contracts/` and the route.
2. Run `python -m investigator export-openapi`.
3. Add or update the example in `contracts/examples/` that the API and frontend tests read.
4. Run the frontend checks; the TypeScript types regenerate automatically.

### Storage

- **SQLite:** add `NNNN_<name>.sql` in your PR's [version range](src/investigator/storage/migrations/README.md). Never edit an applied migration.
- **PostgreSQL:** knowledge DDL lives in the knowledge package and only ever holds public guidance.

### Configuration

- App-wide settings live in `investigator.config.Settings`. Feature settings live in the feature's `settings.py` and read variables with `env_value`.
- Document every variable in the README configuration table, sorted alphabetically.
- Secrets come from the backend environment only. Never log, return or commit them.

### Dependencies

- Add a runtime package to `pyproject.toml` with a compatible range **and** to `requirements.txt` with an exact pin. Development tools go in the `dev` extra and `requirements-dev.txt`.
- Add frontend packages with `npm --prefix .\frontend install`. The lockfile omits registry URLs (see [ADR 0005](docs/adr/0005-toolchain-pins-and-portable-lockfiles.md)); a test fails if an internal registry appears.

### Data and secrets

- Use synthetic or approved public data only. The supplied CSV is synthetic and committed; never add real customer or provider data.
- Label fixtures as fixtures. Never present test data or mock model output as a replay or as AI output.

### Commits

Use [Conventional Commits](https://www.conventionalcommits.org/): `feat(referrals): validate the referral CSV`, `fix(api): ...`, `docs: ...`, `test: ...`, `chore: ...`. Keep each commit focused.
