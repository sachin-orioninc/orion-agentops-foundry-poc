"""Map a raw Foundry agent record to the Agent-as-Code manifest."""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Any

import yaml

API_VERSION = "agentops.orion.io/v1alpha1"
KIND = "AgentSpec"
_SENSITIVE = re.compile(r"(authorization|api[_-]?key|secret|password|token|headers|credential)", re.I)
MODEL_PARAM_KEYS = ["temperature", "top_p", "max_output_tokens", "max_completion_tokens", "reasoning", "response_format", "text", "seed"]


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: ("<redacted>" if _SENSITIVE.search(k) and v else redact(v)) for k, v in sorted(value.items())}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def _definition(raw: dict) -> tuple[dict, dict]:
    """Return (definition, version_record) for new versioned agents or classic assistants."""
    latest = (raw.get("versions") or {}).get("latest")
    if latest:
        return latest.get("definition", {}), latest
    return raw, raw


def _tool_resources(defn: dict) -> dict:
    return defn.get("tool_resources") or {}


def _knowledge(defn: dict) -> list[dict]:
    out: list[dict] = []
    res = _tool_resources(defn)
    for tool in defn.get("tools") or []:
        t = tool.get("type")
        if t == "file_search":
            ids = list(tool.get("vector_store_ids") or [])
            ids += (res.get("file_search") or {}).get("vector_store_ids", [])
            for vs in sorted(set(ids)):
                out.append({"type": "vector_store", "id": vs})
        elif t == "azure_ai_search":
            for idx in (tool.get("azure_ai_search") or {}).get("indexes", []) or tool.get("indexes", []):
                out.append({"type": "azure_ai_search", "connectionId": idx.get("project_connection_id"), "indexName": idx.get("index_name")})
    for ci in ((res.get("code_interpreter") or {}).get("file_ids") or []):
        out.append({"type": "file", "id": ci})
    return out


def _guardrails(defn: dict, version: dict) -> dict:
    rai = defn.get("rai_config") or version.get("rai_config") or {}
    policy = rai.get("rai_policy_name")
    return {
        "readable": True,
        "raiPolicyName": policy,
        "note": "Deployment-level content filters live on the model deployment (ARM), not in the agent record; not read in this POC.",
    }


def build_manifest(raw: dict, project: dict, exported_at: str | None = None) -> dict:
    defn, ver = _definition(raw)
    instructions = defn.get("instructions") or ""
    params = {k: defn[k] for k in MODEL_PARAM_KEYS if defn.get(k) is not None}
    tools = [redact({k: v for k, v in t.items() if k != "vector_store_ids"}) for t in (defn.get("tools") or [])]
    metadata = {**(raw.get("metadata") or {}), **(ver.get("metadata") or {})}
    return {
        "apiVersion": API_VERSION,
        "kind": KIND,
        "metadata": {
            "name": raw.get("name") or raw.get("id"),
            "version": str(ver.get("version") or "unversioned"),
            "description": ver.get("description") or raw.get("description"),
            "labels": redact(metadata),
            "source": {
                "platform": "azure-foundry",
                "project": project.get("foundryProject"),
                "endpoint": project.get("projectEndpoint"),
                "agentId": raw.get("id"),
                "exportedAt": exported_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        },
        "spec": {
            "kind": defn.get("kind") or "assistant",
            "model": {"name": defn.get("model"), "parameters": params},
            "instructions": instructions,
            "instructionsSha256": "sha256:" + hashlib.sha256(instructions.encode()).hexdigest(),
            "tools": tools,
            "knowledge": _knowledge(defn),
            "guardrails": _guardrails(defn, ver),
        },
    }


class _Dumper(yaml.SafeDumper):
    pass


def _str_repr(dumper, data):
    style = "|" if "\n" in data else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=style)


_Dumper.add_representer(str, _str_repr)


def dump_yaml(manifest: dict) -> str:
    return yaml.dump(manifest, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=100)


def load_yaml(text: str) -> dict:
    return yaml.safe_load(text)
