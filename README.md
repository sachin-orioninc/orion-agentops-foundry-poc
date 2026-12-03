# orion-agentops-foundry-poc

Read-only proof of concept of **Orion AgentOps** (CI/CD and configuration management for AI agents)
against an agent in **Microsoft Foundry**. It is the Foundry adapter slice of the design in
`agentops-accelerator-adapter-design.md`: export -> validate -> drift check -> eval gate, run from GitHub Actions.

**Nothing in this repo creates, updates, deletes, deploys or promotes anything in Foundry.** The client
(`agentops/foundry.py`) only implements HTTP `GET`; a unit test asserts it exposes no write method.

## Target (non-secret, see `config/target.yaml`)

| Item | Value |
| --- | --- |
| Service principal (app) | `test-foundry-resource1411` - client ID `33e498ab-8570-47de-b55c-8e2ace6bea83` |
| Subscription | Visual Studio Professional Subscription - `53b45952-0bb8-4260-9e1f-1df1718edeb9` |
| Foundry project | `test-foundry-resource1411` / `rg-test-foundry1-proj` |
| Project endpoint (derived) | `https://test-foundry-resource1411.services.ai.azure.com/api/projects/rg-test-foundry1-proj` |
| CI | GitHub Actions |

The endpoint is derived from the names given. If the account/project names differ, copy the real project
endpoint from the Foundry portal (Project > Overview) into `config/target.yaml` or the
`FOUNDRY_PROJECT_ENDPOINT` env var.

## What is in the repo

| Path | Purpose |
| --- | --- |
| `agentops/foundry.py` | Read-only REST client. Lists agents (new versioned `/agents`, falls back to classic `/assistants`), picks the HR agent. |
| `agentops/manifest.py` | Maps the raw agent to an Agent-as-Code manifest (`agentops.orion.io/v1alpha1`, kind `AgentSpec`). Redacts header/key/secret/token fields. |
| `schemas/agent-spec.schema.json` + `agentops/validate.py` | Schema validation plus instructions SHA-256 integrity check. Exit code 2. |
| `agentops/drift.py` | Compares live vs committed manifest (ignores `exportedAt`), prints a unified diff. Exit code 7. |
| `evals/golden.jsonl` + `agentops/evalgate.py` | **POC placeholder** eval gate: stub responses, keyword scoring, threshold. Not a quality signal. Exit code 5. |
| `.github/workflows/agentops-foundry-readonly.yml` | `workflow_dispatch` + `pull_request`: validate/tests/eval job, then live export + validate + drift job. |
| `manifests/` | Committed baseline manifests (empty until you bootstrap, below). |
| `tests/` | Offline unit tests with a sample fixture (no Azure needed). |

Manifest contents: name, version, model and parameters (temperature, top_p, ...), instructions (+ SHA-256),
tools, knowledge (vector stores / AI Search indexes / files), guardrails (RAI policy name where present on the
agent record; deployment-level content filters are on the model deployment in ARM and are not read in this POC).

Exit codes follow the AgentOps contract: `2` validation, `5` eval gate, `7` drift, `8` platform error, `9` auth/IAM.

## Setup (one-time, by a person with rights in Entra ID, Azure and GitHub)

### 1. Grant the service principal read access (least privilege)

Assign **`Azure AI User`** to the service principal at the **Foundry project** scope (not subscription):

```bash
az role assignment create \
  --assignee 33e498ab-8570-47de-b55c-8e2ace6bea83 \
  --role "Azure AI User" \
  --scope "/subscriptions/53b45952-0bb8-4260-9e1f-1df1718edeb9/resourceGroups/<resource-group>/providers/Microsoft.CognitiveServices/accounts/test-foundry-resource1411/projects/rg-test-foundry1-proj"
```

`Azure AI User` carries the `Microsoft.CognitiveServices/accounts/AIServices/agents/*` data actions the agent
list/get calls need; it is the narrowest built-in role that can read agents. (If your tenant surfaces this role
under the newer name "Foundry User", use that.) No Contributor/Owner is needed, and this POC never uses write
permissions it may have.

### 2. Authenticate GitHub Actions to Azure - choose ONE

**Option A (preferred): OIDC federated credential - no secret stored.** In Entra ID > App registrations >
the app with client ID `33e498ab-...` > Certificates & secrets > Federated credentials > Add (scenario
"GitHub Actions deploying Azure resources"). Create these subjects for repo `sachin-orioninc/orion-agentops-foundry-poc`:

| Name | Subject |
| --- | --- |
| `gh-pr` | `repo:sachin-orioninc/orion-agentops-foundry-poc:pull_request` |
| `gh-main` | `repo:sachin-orioninc/orion-agentops-foundry-poc:ref:refs/heads/main` |

Issuer `https://token.actions.githubusercontent.com`, audience `api://AzureADTokenExchange`.
(Add `...:ref:refs/heads/<branch>` if you run the manual trigger from another branch.)

**Option B (fallback): client secret.** Create a client secret on the app yourself and add it as the repo
secret `AZURE_CLIENT_SECRET`. When that secret is set the workflow skips `azure/login` and the Azure SDK uses
the environment credential. Never commit it or paste it into chat or issues.

### 3. Add repository secrets (Settings > Secrets and variables > Actions)

| Secret | Value |
| --- | --- |
| `AZURE_CLIENT_ID` | `33e498ab-8570-47de-b55c-8e2ace6bea83` |
| `AZURE_TENANT_ID` | your Entra tenant ID (not known to this repo) |
| `AZURE_SUBSCRIPTION_ID` | `53b45952-0bb8-4260-9e1f-1df1718edeb9` |
| `AZURE_CLIENT_SECRET` | only for Option B |

### 4. Bootstrap the baseline manifest

1. Actions > **AgentOps Foundry (read-only POC)** > Run workflow (leave agent name blank to auto-pick the HR
   agent, or enter the exact name). The first run's drift step fails with "No committed manifest" - expected.
2. Download the `foundry-agent-manifest` artifact (`live.yaml`), review it, and commit it as
   `manifests/<agent-name>.yaml` (the name is in `metadata.name`).
3. Re-run: the drift check now passes. Change the agent in Foundry (or the manifest) and it fails with a diff
   (`-` committed in Git, `+` live) in the log and job summary.

## Run locally

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q                                       # offline tests, sample fixture
python -m agentops eval                                   # POC eval gate
az login --service-principal ...                          # or export AZURE_CLIENT_ID/TENANT_ID/CLIENT_SECRET
python -m agentops export                                 # writes manifests/<agent>.yaml
python -m agentops validate
python -m agentops drift --manifest manifests/<agent>.yaml
```

Offline demo without Azure: `python -m agentops export --fixture tests/fixtures/hr-agent.sample.json --out /tmp/m.yaml`.

## Known limits of the POC

- The live Foundry REST shapes (`/agents` and `/assistants`, api-version `v1`) are implemented from the public
  contract and covered by offline fixtures; the first authenticated run is the real validation. If the project
  uses an API shape that differs, adjust `API_VARIANTS` in `agentops/foundry.py`.
- Eval gate is a stub (see `agentops/evalgate.py`); it never calls the agent.
- Fork pull requests skip the live job (no OIDC token for forks).
- Only the latest agent version is exported; version pinning and rollback belong to later phases.
