# Handoff: host the prototype privately on Azure Container Apps with Microsoft Entra sign-in

Read this whole file before running anything. Follow the steps in order. Do not improvise
alternatives; if a step fails, use the matching row in [Troubleshooting](#5-troubleshooting) or stop
and ask the user.

## 1. Goal

Put the prototype on a private HTTPS URL that **only invited email addresses** can open:

- Host: Azure Container Apps (one container, FastAPI serves the API and the built React UI).
- Access: Container Apps built-in authentication ("Easy Auth") with Microsoft Entra ID. Interviewers
  are invited as **guest users** by email and **assigned** to the app. Anyone not assigned is
  blocked by Microsoft's login page before the request reaches the app.
- Image build: **GitHub Actions** builds the image and pushes it to the private GitHub Container
  Registry (GHCR). Azure pulls it with a read-only token.
- **No application code changes.** The only repo additions are a `Dockerfile`, a `.dockerignore`,
  a GitHub Actions workflow and a short README section.

The repository to deploy is the **submission repo `pengran712-hue/junior-ai-investigator`**, not the
repo this handoff file lives in.

## 2. Hard rules (identity and secrets)

1. **Identity.** Everything the interviewer can see must use the submission identity
   (`pengran712-hue` on GitHub, and the new personal Azure account). Before any `git push`, `gh`
   or `az` write command, run the identity checks in [step 4.0](#40-identity-checks-run-before-every-session).
   If a check fails, stop and ask the user. Never use any other GitHub account or any
   work/corporate Azure tenant.
2. **Git commit identity** in the submission repo clone:
   `git config user.name "Junior AI Investigator"` and
   `git config user.email "submission@example.invalid"` (unless the user gives you different values).
   Add the trailer `Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>` to commits.
3. **Secrets never pass through you.** Never ask the user to paste a secret (OpenAI key, GitHub
   token, client secret) into the chat. Never print, `cat`, `type` or `Get-Content` a `.env` file.
   The user enters the OpenAI key and the GitHub token themselves (steps 4.6 and 4.9). The only
   secret you handle is the Entra client secret in step 4.8, which goes from one command straight
   into the next through a variable and is never printed.
4. **Never weaken access.** Never set `--unauthenticated-client-action AllowAnonymous`, never set
   `appRoleAssignmentRequired=false`, never make the GHCR package public, never create the app with
   the real image before sign-in is on (step 4.8 comes before step 4.10 on purpose).
5. Windows PowerShell is the shell. Use `;` not `&&` between PowerShell statements.

## 3. What was already verified (so you do not need to re-check it)

These were tested on 2026-12-11 against the code in this repo (commit `7f0aa5a`):

| Item | Result |
|---|---|
| `Dockerfile` in this folder builds on GitHub Actions (`ubuntu-latest`), full multi-stage build incl. `npm ci`, `npm run build`, `pip install -r requirements.txt` | Passed, using the exact workflow in `container-image.yml` (with `push: false` for the test) |
| Action versions `actions/checkout@v7`, `docker/setup-buildx-action@v4`, `docker/login-action@v4`, `docker/build-push-action@v7` | Latest releases on 2026-12-11; build ran with no deprecation warnings |
| Container start: `load-replay` then uvicorn on `0.0.0.0:$PORT` | Logs `Loaded batch_... (replay): 50 AI drafts, 0 rules-only fallbacks` then `Uvicorn running on http://0.0.0.0:<PORT>` |
| `GET /api/health` | `{"status":"ok"}` |
| `GET /api/runtime` without a key | `live_ai.enabled=false`, `reason_code=missing_api_key`, `assessments.data.case_count=50` |
| `GET /` and a client route such as `GET /queue` | 200 (React app; SPA fallback works) |
| Upload `data/demo/C1006-payment-history.pdf` as `payment_record` | 201; files written to `/app/state/investigator.sqlite3` and `/app/state/documents/` |
| Runs as non-root user `app`; no `.env` inside the image | Confirmed |
| Container restart | Reloads the saved batch and serves again |
| Azure CLI parameter names used below (`az containerapp`, `az containerapp auth`, `az ad app`, `az ad sp`) | Checked against `az` 2.94.1 with `containerapp` extension 1.3.0b6 |
| Microsoft Graph delegated scope IDs used in step 4.8 | Read from the Graph service principal |

**Not verified** (needs the user's new Azure account; you verify these as you go): every `az` write
command, the GHCR pull from Azure, the guest invitation and sign-in, and live AI on Azure.

**Do not build the image locally with Docker on the user's machine.** On that machine, containers
cannot open TLS connections to PyPI or npm (`SSLV3_ALERT_HANDSHAKE_FAILURE`), so `docker build`
fails at `pip install`. Also **do not use `az acr build` or `az containerapp up --source`**: Azure is
currently refusing ACR Tasks for free-credit and many new subscriptions (`TasksOperationsNotAllowed`).
GitHub Actions is the build path.

## 4. Steps

Placeholders used below (set them as PowerShell variables in each new shell):

```powershell
$RG      = "rg-junior-ai"
$LOC     = "westus2"
$ENVNAME = "cae-junior-ai"
$APP     = "junior-ai-investigator"
$REPO    = "pengran712-hue/junior-ai-investigator"
$IMAGE   = "ghcr.io/pengran712-hue/junior-ai-investigator"
```

### 4.0 Identity checks (run before every session)

```powershell
gh api user --jq .login          # must print: pengran712-hue
az account show --query "{user:user.name, tenant:tenantId, sub:name}" -o json
```

- `gh` must print `pengran712-hue`. If not: ask the user to run `gh auth login` (or
  `gh auth switch`) themselves and sign in as `pengran712-hue`.
- `az account show` must show the **new personal Azure account** the user created for this
  submission. Show the output to the user and ask them to confirm it is that account. If it shows a
  work/corporate email or tenant, stop and ask the user to run
  `az login --tenant <their new tenant>` themselves.
- Write down the tenant ID: `$TENANT = az account show --query tenantId -o tsv`.

### 4.1 Prerequisites the user does (ask them, wait for "done")

Ask the user to do these themselves, in a **private browser window** for every sign-in:

1. Confirm `https://github.com/pengran712-hue/junior-ai-investigator` opens while signed in as
   pengran712-hue. (On 2026-12-11 the account returned 404 to another account; it may be private,
   renamed or deleted. If it is gone, stop.)
2. `gh auth login` as pengran712-hue.
3. Create a personal Azure account at <https://azure.microsoft.com/free> with a neutral or pengran
   email (not a work email). This creates their own Entra tenant where they are Global Administrator.
4. Rename the tenant so invitation emails do not say "Default Directory": portal ->
   **Microsoft Entra ID** -> **Overview** -> **Manage tenants** -> select it -> **Properties** ->
   Name: `Junior AI Investigator` -> Save. Also check their own display name (top-right profile),
   because invitations say "<display name> invited you".
5. `az login --tenant <new tenant domain or ID>` and pick the new account.
6. Give you: the interviewer email address(es) and one extra test email of their own (not a work
   email) for testing.

Then run [4.0](#40-identity-checks-run-before-every-session).

### 4.2 Clone the submission repo and check it matches what the Dockerfile expects

```powershell
cd $HOME
gh repo clone $REPO junior-ai-investigator-submission
cd junior-ai-investigator-submission
git config user.name "Junior AI Investigator"
git config user.email "submission@example.invalid"
```

Check every path below exists. The Dockerfile depends on them. If any is missing, stop and tell the
user (the submission repo differs from the verified version).

```powershell
@(
  "contracts\openapi.json", "contracts\examples",
  "frontend\package.json", "frontend\package-lock.json", "frontend\.npmrc",
  "requirements.txt", "pyproject.toml", "README.md", "src\investigator",
  "data\sample_cases.csv", "data\assessments\replay.json", "data\demo\C1006-payment-history.pdf"
) | ForEach-Object { "{0}  {1}" -f (Test-Path $_), $_ }
Select-String -Path requirements.txt -Pattern '^-e \.$'                       # must match once
Select-String -Path frontend\package.json -Pattern '"prebuild": "npm run generate:api"'  # must match
```

Also confirm `Dockerfile`, `.dockerignore` and `.github/workflows/` do not already exist
(`Test-Path Dockerfile, .dockerignore, .github\workflows`). If they exist, stop and ask the user.

Confirm the default branch is `main`: `git branch --show-current` must print `main`. If it prints
something else, stop and ask the user (the workflow and the push command assume `main`).

### 4.3 Add the deploy files

Copy the three verified files from this handoff folder into the submission repo. Do not edit them.

| Source (this folder) | Destination (submission repo root) |
|---|---|
| `Dockerfile` | `Dockerfile` |
| `dockerignore` | `.dockerignore` (note the leading dot) |
| `container-image.yml` | `.github/workflows/container-image.yml` |

If you only have this file, the exact contents of all three are in [Appendix A](#appendix-a-file-contents). Copy them byte for byte.

What they do:

- `Dockerfile`: stage 1 (`node:22-bookworm-slim`) builds `frontend/dist`; stage 2
  (`python:3.12-slim`) installs the pinned requirements, copies `data/` and the built UI, runs as
  non-root user `app`, stores state in `/app/state`, sets `OPENAI_MODEL=gpt-5.4-mini-2026-03-17`
  and `PORT=8000`, and starts with `python -m investigator load-replay && exec uvicorn
  investigator.api:app --host 0.0.0.0 --port ${PORT} ...`.
- `.dockerignore`: keeps `.env`, `.local`, `.venv`, `node_modules`, `.git`, `tests`, `docs` and
  caches out of the image.
- Workflow: on every push to `main` (and manual runs), builds and pushes
  `ghcr.io/pengran712-hue/junior-ai-investigator:latest` and `:<commit sha>` using the built-in
  `GITHUB_TOKEN`. No secrets to configure.

### 4.4 Commit, push, and confirm the image build

```powershell
git add Dockerfile .dockerignore .github/workflows/container-image.yml
git commit -m "Add container image build for hosted demo" -m "Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>"
git push origin main
Start-Sleep 15
$RUN = gh run list --workflow container-image.yml --limit 1 --json databaseId --jq '.[0].databaseId'
gh run watch $RUN --exit-status --interval 15
$SHA = git rev-parse HEAD
"Image: ${IMAGE}:$SHA"
```

Expected: the run ends with `completed with 'success'` (about 2–3 minutes). If it fails, run
`gh run view $RUN --log-failed` and see [Troubleshooting](#5-troubleshooting).

Confirm the package is **private**: open `https://github.com/pengran712-hue?tab=packages` (ask the
user to look) -> `junior-ai-investigator` -> Package settings -> Visibility must be **Private**.
It inherits the repo's visibility; if it shows Public, ask the user to change it to Private.

### 4.5 Register Azure resource providers (new subscriptions need this)

```powershell
az extension add --name containerapp --upgrade --only-show-errors
az provider register --namespace Microsoft.App --wait
az provider register --namespace Microsoft.OperationalInsights --wait
```

### 4.6 User creates a GitHub token for Azure to pull the image

Ask the user to do this themselves in the browser (signed in as pengran712-hue):

<https://github.com/settings/tokens/new> -> **Generate new token (classic)** -> Note
`azure-pull-junior-ai` -> Expiration **90 days** -> scope **only `read:packages`** -> Generate.
They keep the token for step 4.9. (Fine-grained tokens do not support GHCR; it must be classic.)

### 4.7 Create the environment and the app with a placeholder image

The placeholder is Microsoft's public quickstart image, so nothing real is exposed before sign-in
is turned on.

```powershell
az group create --name $RG --location $LOC -o none
az containerapp env create --name $ENVNAME --resource-group $RG --location $LOC -o none
az containerapp create --name $APP --resource-group $RG --environment $ENVNAME `
  --image mcr.microsoft.com/k8se/quickstart:latest `
  --ingress external --target-port 80 `
  --min-replicas 1 --max-replicas 1 --cpu 0.5 --memory 1Gi -o none
$FQDN = az containerapp show --name $APP --resource-group $RG --query properties.configuration.ingress.fqdn -o tsv
"App URL: https://$FQDN"
```

`--max-replicas 1` is required: state is a SQLite file inside the container, so there must be
exactly one copy. `--min-replicas 1` avoids cold starts and keeps state while idle.

### 4.8 Turn on Microsoft Entra sign-in (before the real image)

```powershell
# 1. App registration: single tenant, so only users in this tenant (incl. invited guests) can sign in.
$APPID = az ad app create --display-name "Junior AI Investigator" `
  --sign-in-audience AzureADMyOrg `
  --web-redirect-uris "https://$FQDN/.auth/login/aad/callback" `
  --enable-id-token-issuance true --query appId -o tsv

# 2. Delegated Microsoft Graph permissions: User.Read, openid, profile, email, offline_access.
az ad app permission add --id $APPID --api 00000003-0000-0000-c000-000000000000 --api-permissions `
  e1fe6dd8-ba31-4d61-89e7-88639da4683d=Scope 37f7f235-527c-4136-accd-4a02d197296e=Scope `
  14dad69e-099b-42c9-810b-d002981feec1=Scope 64a6cdd6-aab1-4aaf-94b8-3cc8405e90d0=Scope `
  7427e0e9-2fba-42fe-b0c0-848c9e6a8182=Scope

# 3. Service principal, and require assignment so only assigned users get in.
$SPID = az ad sp create --id $APPID --query id -o tsv
az ad sp update --id $APPID --set appRoleAssignmentRequired=true

# 4. Tenant-wide admin consent, so guests never see "Need admin approval".
az ad app permission grant --id $APPID --api 00000003-0000-0000-c000-000000000000 `
  --scope "openid profile email offline_access User.Read" -o none

# 5. Client secret straight into Easy Auth (never printed).
$CLIENT_SECRET = az ad app credential reset --id $APPID --display-name "easyauth" --years 1 --query password -o tsv
az containerapp auth microsoft update --name $APP --resource-group $RG `
  --client-id $APPID --client-secret $CLIENT_SECRET `
  --issuer "https://login.microsoftonline.com/$TENANT/v2.0" --yes -o none
Remove-Variable CLIENT_SECRET

# 6. Block every unauthenticated request.
az containerapp auth update --name $APP --resource-group $RG --enabled true `
  --unauthenticated-client-action RedirectToLoginPage `
  --require-https true -o none
```

`az ad sp update` / `az ad app permission grant` can fail for a few seconds right after creation
(replication delay). If so, wait 30 seconds and rerun only the failed command.

Verify sign-in is enforced:

```powershell
# Needs PowerShell 7 (pwsh). -ErrorAction hides the expected "maximum redirection" message.
$r = Invoke-WebRequest -Uri "https://$FQDN/" -MaximumRedirection 0 -SkipHttpErrorCheck -ErrorAction SilentlyContinue
"$($r.StatusCode) $($r.Headers.Location)"
$r = Invoke-WebRequest -Uri "https://$FQDN/api/health" -MaximumRedirection 0 -SkipHttpErrorCheck -ErrorAction SilentlyContinue
"$($r.StatusCode) $($r.Headers.Location)"
```

Expected for both: `302` with a `Location` that starts with
`https://$FQDN/.auth/login/aad` or `https://login.microsoftonline.com/<TENANT>/`. If you get `200`,
sign-in is not on: stop and fix before continuing.

Ask the user to check in the portal: **Microsoft Entra ID -> Enterprise applications -> Junior AI
Investigator -> Properties**: **Assignment required? = Yes**. Then **Permissions**: admin consent
granted for Microsoft Graph.

### 4.9 User connects the private registry (they type the token)

Ask the user to run this **in their own terminal** (it prompts for the token with hidden input):

```powershell
$t = Read-Host "GitHub token (read:packages)" -AsSecureString
az containerapp registry set --name junior-ai-investigator --resource-group rg-junior-ai `
  --server ghcr.io --username pengran712-hue `
  --password ([System.Net.NetworkCredential]::new('', $t).Password) -o none
Remove-Variable t
```

Then you verify: `az containerapp registry list --name $APP --resource-group $RG -o table` shows
server `ghcr.io`.

### 4.10 Switch to the real image

```powershell
az containerapp ingress update --name $APP --resource-group $RG --target-port 8000 -o none
az containerapp update --name $APP --resource-group $RG --image "${IMAGE}:$SHA" -o none
Start-Sleep 60
az containerapp revision list --name $APP --resource-group $RG `
  --query "[].{name:name, active:properties.active, health:properties.healthState, running:properties.runningState, replicas:properties.replicas}" -o table
az containerapp logs show --name $APP --resource-group $RG --tail 30 --type console
```

Expected: the newest revision is `Healthy` with 1 replica, and the console log contains
`Loaded batch_... (replay): 50 AI drafts, 0 rules-only fallbacks` and
`Uvicorn running on http://0.0.0.0:8000`. Repeat the two `Invoke-WebRequest` checks from 4.8:
both must still return `302`.

### 4.11 Invite and assign users (test email first)

For each email, write the invitation body to a file (avoids PowerShell quoting problems), invite,
then assign. Run it for the user's **test email first**.

```powershell
function Invite-And-Assign([string]$Email) {
  $body = @{
    invitedUserEmailAddress = $Email
    inviteRedirectUrl       = "https://$FQDN/"
    sendInvitationMessage   = $true
    invitedUserMessageInfo  = @{ customizedMessageBody = "Access to my take-home submission, Junior AI Investigator. Accept to open the hosted demo." }
  } | ConvertTo-Json -Depth 4
  $file = New-TemporaryFile
  Set-Content -Path $file -Value $body -Encoding utf8
  $userId = az rest --method POST --url "https://graph.microsoft.com/v1.0/invitations" `
    --body "@$file" --headers "Content-Type=application/json" --query invitedUser.id -o tsv
  Remove-Item $file
  $assign = @{ principalId = $userId; resourceId = $SPID; appRoleId = "00000000-0000-0000-0000-000000000000" } | ConvertTo-Json
  $file = New-TemporaryFile
  Set-Content -Path $file -Value $assign -Encoding utf8
  az rest --method POST --url "https://graph.microsoft.com/v1.0/servicePrincipals/$SPID/appRoleAssignedTo" `
    --body "@$file" --headers "Content-Type=application/json" -o none
  Remove-Item $file
  "Invited and assigned: $Email ($userId)"
}
Invite-And-Assign "<test email>"
```

If the assignment call fails with "does not exist" right after the invitation, wait 30 seconds and
run only the assignment part again for that `$userId`.

List assignments to confirm:

```powershell
az rest --method GET --url "https://graph.microsoft.com/v1.0/servicePrincipals/$SPID/appRoleAssignedTo" `
  --query "value[].principalDisplayName" -o tsv
```

### 4.12 End-to-end test with the user (before inviting interviewers)

Ask the user to do each of these and report the result:

| # | Action | Expected |
|---|---|---|
| 1 | Open the invitation email at the test address (check spam), click **Accept invitation** | Microsoft consent page names the tenant "Junior AI Investigator" and their display name; no work or other personal names |
| 2 | Sign in (one-time code to the email if it is not a Microsoft/Google account) | App opens on the morning briefing with 50 cases |
| 3 | In a private window, open `https://<FQDN>/` and sign in with any Microsoft account that was **not** invited | Blocked (for example `AADSTS50020`, or `AADSTS50105` "not assigned") |
| 4 | Open C1006, upload `data/demo/C1006-payment-history.pdf` as **Payment record** | Upload succeeds |

Fix anything that fails before continuing.

### 4.13 Live AI key (user does it in the portal)

Ask the user to:

1. Set a monthly spending limit on their OpenAI project first (platform.openai.com -> Limits).
2. Portal -> Container Apps -> `junior-ai-investigator` -> **Settings -> Secrets** -> **Add**:
   Key `openai-api-key`, Type Container Apps secret, Value = their OpenAI key -> **Add**.
3. Tell you when done. Do not ask for the key.

Then:

```powershell
az containerapp update --name $APP --resource-group $RG --set-env-vars "OPENAI_API_KEY=secretref:openai-api-key" -o none
Start-Sleep 60
az containerapp logs show --name $APP --resource-group $RG --tail 20 --type console
```

Ask the user to reload the app: the header must show **Live AI on**. On C1006, ask
"Can you confirm whether this claim was paid more than once?" in the chat; an answer must come
back. Then click **Reassess**; it should finish in about one minute.

Note: every `az containerapp update` creates a new revision, which starts a fresh container and
resets review work to the 50 saved assessments. That is expected.

### 4.14 Invite the interviewers

Run `Invite-And-Assign "<interviewer email>"` for each interviewer address the user gave you.
Optionally remove the test guest afterwards (ask the user first):
`az ad user delete --id <test guest object id>`.

### 4.15 README section in the submission repo

Add this section to the submission repo's `README.md` directly after the existing "run it
locally" / quick start section (keep everything else unchanged), commit with the same identity and
trailer, and push. The push triggers a new image build; that is fine, the running app keeps its
current image.

```markdown
## Hosted version

A private hosted copy runs on Azure Container Apps. Access is limited to invited email addresses:
accept the Microsoft invitation sent to your email, then sign in with your work account or with a
one-time code sent to that address. The hosted copy starts from the 50 saved AI assessments and
resets to them whenever the container restarts. Running it locally (above) is unchanged.
```

Do **not** put the app URL in the README (the README is in the repo; the URL goes in the email).

### 4.16 Hand back to the user

Give the user:

- The app URL `https://<FQDN>/`.
- The list of invited and assigned emails.
- This block for their submission email:

  > **Hosted version:** https://&lt;FQDN&gt;/. You will receive a Microsoft invitation at this
  > address; accept it and sign in with your work account or a one-time code sent to your email.
  > Access is limited to invited addresses. The demo resets to the 50 saved assessments if the app
  > restarts.

- A reminder: the GitHub token from 4.6 expires in 90 days; the Azure free credit lasts 30 days, after
  which the subscription must be upgraded to pay-as-you-go to keep the app running. Suggest a budget
  alert: portal -> **Cost Management -> Budgets -> Add**, $20/month, email alert at 80%.
- The cleanup commands in section 6.

## 5. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `gh api user` is not `pengran712-hue` | Wrong GitHub account active | User runs `gh auth switch` or `gh auth login` themselves |
| Workflow fails at `npm ci` or `npm run build` | Submission repo's frontend differs | Show the failing log lines to the user; do not edit app code |
| Workflow fails at `pip install` | `requirements.txt` changed | Same as above |
| Workflow fails at `docker/login-action` with `denied` | Workflow lacks package permission | Repo -> Settings -> Actions -> General -> Workflow permissions: "Read and write" (user does it), rerun |
| `MissingSubscriptionRegistration` | Provider not registered | Rerun step 4.5 |
| Revision `Unhealthy`, logs show `ImagePullBackOff` / `unauthorized` | Registry credentials wrong or token lacks `read:packages` | User redoes 4.6 and 4.9 |
| Revision `Unhealthy`, logs show a Python traceback | App start failed | Show the traceback to the user; do not change app code |
| `/` returns 200 without sign-in | Auth not enabled | Rerun 4.8 step 6, then `az containerapp auth show --name $APP --resource-group $RG` |
| Sign-in error `AADSTS50011` (redirect URI mismatch) | FQDN changed or typo | `az ad app update --id $APPID --web-redirect-uris "https://$FQDN/.auth/login/aad/callback"` |
| Guest sees "Need admin approval" | Consent not granted | Rerun 4.8 step 4, or portal: Enterprise applications -> app -> Permissions -> **Grant admin consent** |
| Invited guest gets `AADSTS50105` | Not assigned | Rerun the assignment part of 4.11 for that user |
| Interviewer's company blocks the invite (cross-tenant access policy) | Their tenant forbids external tenants | Invite a personal email of theirs instead (ask the user) |
| App shows an error after a long idle tab | Easy Auth session expired; API calls get redirected | Reload the page and sign in again |
| Live AI still off after 4.13 | Secret name mismatch or env var not set | `az containerapp show --name $APP --resource-group $RG --query "properties.template.containers[0].env"` must include `OPENAI_API_KEY` with `secretRef: openai-api-key` |

## 6. Cleanup (after the hiring process)

```powershell
az group delete --name rg-junior-ai --yes --no-wait
az ad app delete --id <APPID>
# For each guest: az ad user delete --id <guest object id>
```

The user also deletes the GitHub token (github.com/settings/tokens) and, if wanted, the GHCR package.

## 7. Cost estimate

- Container App, 0.5 vCPU / 1 GiB, always on (1 replica): roughly $10–35/month depending on use;
  part is covered by the monthly free grant.
- Log Analytics: cents.
- GHCR private package: free within GitHub's included storage.
- OpenAI: capped by the user's spending limit.

## Appendix A: file contents

### `Dockerfile`

```dockerfile
# Single container: FastAPI serves the API and the built React UI on one port.
# State (SQLite + uploads) lives in /app/state, which is empty on every new container,
# so each start loads the 50 saved AI assessments again.

FROM node:22-bookworm-slim AS ui
WORKDIR /app
# The UI build generates its API types from ../contracts/openapi.json and reads ../contracts/examples.
COPY contracts/ contracts/
COPY frontend/package.json frontend/package-lock.json frontend/.npmrc frontend/
RUN npm --prefix frontend ci --no-audit --no-fund
COPY frontend/ frontend/
RUN npm --prefix frontend run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt pyproject.toml README.md ./
COPY src/ src/
RUN pip install -r requirements.txt
# Runtime data is read relative to /app (data/sample_cases.csv, data/assessments/replay.json, ...).
COPY data/ data/
COPY --from=ui /app/frontend/dist frontend/dist
RUN useradd --create-home --uid 10001 app \
    && mkdir -p /app/state \
    && chown -R app:app /app/state
USER app
ENV INVESTIGATOR_SQLITE_PATH=/app/state/investigator.sqlite3 \
    INVESTIGATOR_DOCUMENTS_DIR=/app/state/documents \
    OPENAI_MODEL=gpt-5.4-mini-2026-03-17 \
    PORT=8000
EXPOSE 8000
CMD ["sh", "-c", "python -m investigator load-replay && exec uvicorn investigator.api:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips '*'"]
```

### `.dockerignore`

```text
# Never send secrets or local state to the image build.
.env
**/.env
.local
.venv
**/node_modules
frontend/dist
.git
**/__pycache__
.mypy_cache
.pytest_cache
.ruff_cache
tests
docs
```

### `.github/workflows/container-image.yml`

```yaml
name: Build container image

on:
  push:
    branches: [main]
  workflow_dispatch:

permissions:
  contents: read
  packages: write

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: docker/setup-buildx-action@v4
      - uses: docker/login-action@v4
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}
      - uses: docker/build-push-action@v7
        with:
          context: .
          push: true
          tags: |
            ghcr.io/${{ github.repository }}:latest
            ghcr.io/${{ github.repository }}:${{ github.sha }}
```
