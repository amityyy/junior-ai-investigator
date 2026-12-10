# 0005. Pin the toolchain and keep lockfiles portable

- **Status:** Accepted
- **Date:** 2026-12-09
- **Roadmap PR:** #1

## Context

- The Vite template now defaults to TypeScript 7, whose package no longer exposes the compiler API that `openapi-typescript` needs.
- Starlette 1.10 deprecates `httpx` for its test client in favor of `httpx2`, and the test suite treats warnings as errors.
- The development machine installs packages through an internal mirror. By default, `package-lock.json` would record that mirror's URLs, which a public clone cannot reach.

## Decision

- Pin TypeScript to `~5.9` in the frontend.
- Use `httpx2` for backend tests.
- Pin runtime Python packages exactly in `requirements.txt`, with compatible ranges in `pyproject.toml`.
- Set `omit-lockfile-registry-resolved=true` in `frontend/.npmrc`. The lockfile keeps versions and integrity hashes, so `npm ci` stays reproducible against the public registry or any mirror.
- A test fails if a lockfile or requirements file references an internal registry.

## Consequences

- Revisit the TypeScript pin when `openapi-typescript` supports TypeScript 7.
- Each environment resolves packages from its own configured registry; integrity hashes still guarantee the same artifacts.
