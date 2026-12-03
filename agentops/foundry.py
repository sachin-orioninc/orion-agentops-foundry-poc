"""Read-only Foundry Agent Service client.

Only HTTP GET is implemented. There is deliberately no method that can issue
POST/PUT/PATCH/DELETE, so this module cannot create, update or delete anything.
"""
from __future__ import annotations

import re
from typing import Any

import requests

from .errors import AuthenticationOrIamError, PlatformError

TOKEN_SCOPE = "https://ai.azure.com/.default"
# (list path, api-version, style). New Foundry agents first, classic assistants as fallback.
API_VARIANTS = [
    ("/agents", "v1", "versioned"),
    ("/assistants", "v1", "classic"),
]


def get_credential():
    from azure.identity import DefaultAzureCredential

    # Non-interactive chain only: env vars (secret fallback), workload identity, Azure CLI (OIDC via azure/login).
    # The shared token cache and IDE credentials are excluded: they can block on a missing keyring in CI.
    return DefaultAzureCredential(
        exclude_interactive_browser_credential=True,
        exclude_shared_token_cache_credential=True,
        exclude_visual_studio_code_credential=True,
        exclude_visual_studio_credential=True,
        exclude_powershell_credential=True,
        exclude_developer_cli_credential=True,
        exclude_broker_credential=True,
    )


class FoundryReader:
    def __init__(self, endpoint: str, credential=None, timeout: int = 30):
        self.endpoint = endpoint.rstrip("/")
        self._credential = credential
        self.timeout = timeout
        self.style: str | None = None

    def _headers(self) -> dict[str, str]:
        if self._credential is None:
            self._credential = get_credential()
        try:
            token = self._credential.get_token(TOKEN_SCOPE).token
        except Exception as exc:  # azure.core.exceptions.ClientAuthenticationError and friends
            raise AuthenticationOrIamError(
                f"Could not obtain an Azure token for {TOKEN_SCOPE}: {exc}"
            ) from exc
        return {"Authorization": f"Bearer {token}", "Accept": "application/json"}

    def _get(self, path: str, api_version: str, params: dict | None = None) -> requests.Response:
        q = {"api-version": api_version, **(params or {})}
        return requests.get(
            f"{self.endpoint}{path}", headers=self._headers(), params=q, timeout=self.timeout
        )

    def _json(self, resp: requests.Response, what: str) -> Any:
        if resp.status_code in (401, 403):
            raise AuthenticationOrIamError(
                f"{what}: HTTP {resp.status_code}. The identity needs the 'Azure AI User' role "
                f"(or equivalent agents/read data action) on the Foundry project. Body: {resp.text[:300]}"
            )
        if resp.status_code >= 400:
            raise PlatformError(f"{what}: HTTP {resp.status_code}: {resp.text[:300]}")
        return resp.json()

    def list_agents(self) -> list[dict]:
        last: PlatformError | None = None
        for path, api_version, style in API_VARIANTS:
            resp = self._get(path, api_version, {"limit": 100})
            if resp.status_code == 404:
                last = PlatformError(f"GET {path}: 404")
                continue
            body = self._json(resp, f"GET {path}")
            self.style = style
            items = body.get("data", body.get("value", [])) if isinstance(body, dict) else body
            return list(items)
        raise last or PlatformError("No agent list endpoint responded")

    def get_agent(self, summary: dict) -> dict:
        """Return the full raw agent record for a list entry (already full for most APIs)."""
        if self.style == "versioned":
            name = summary.get("name")
            resp = self._get(f"/agents/{name}", "v1")
            return self._json(resp, f"GET /agents/{name}")
        agent_id = summary.get("id")
        resp = self._get(f"/assistants/{agent_id}", "v1")
        return self._json(resp, f"GET /assistants/{agent_id}")


def pick_agent(agents: list[dict], name: str | None, pattern: str | None) -> dict:
    names = [a.get("name") or a.get("id") for a in agents]
    if name:
        hits = [a for a in agents if a.get("name") == name or a.get("id") == name]
        if not hits:
            raise PlatformError(f"Agent '{name}' not found. Available: {names}")
        return hits[0]
    if pattern:
        rx = re.compile(pattern)
        hits = [a for a in agents if rx.search(a.get("name") or "")]
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            raise PlatformError(f"Several agents match '{pattern}': {[h.get('name') for h in hits]}. Pass --agent-name.")
    raise PlatformError(f"No HR agent found by pattern. Available agents: {names}. Pass --agent-name.")
