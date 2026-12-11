# Frontend features

Each feature owns one folder, so parallel PRs add folders instead of editing the same files.

| Folder | Owner | Contents |
|---|---|---|
| `runtime/` | PR #1 | API reachability, assessment provenance and live AI status |
| `workspace/` | PR #6 | Morning briefing, queue with the side-by-side signal view, case shell (Overview, Reasoning, Documents, Decision & records), signal rows, concern threads, citation panel, review forms, Quick review, the records-request editor and the signal guide page. `WorkspaceApp` and `CaseView` take a `conversationSlot` render prop (`ConversationSlot`) for the conversation panel. |
| `conversation/` | PR #7 | The **Ask this case** panel, mounted in the PR #6 case shell |

Shared code lives outside this folder: `src/api/` holds the typed client and the types generated from `contracts/openapi.json`. Do not edit `schema.gen.ts`; run `npm run generate:api` after the backend contract changes.

Fetch data only through `ApiClient` in `src/api/client.ts`. Never call the model or a database from the browser.
