from __future__ import annotations

import hashlib
import json
from pathlib import Path

from jsonschema import Draft202012Validator

from .config import ROOT
from .errors import ManifestValidationError
from .manifest import load_yaml

SCHEMA_PATH = ROOT / "schemas" / "agent-spec.schema.json"


def validate_manifest(manifest: dict, label: str = "manifest") -> None:
    schema = json.loads(SCHEMA_PATH.read_text())
    errors = sorted(Draft202012Validator(schema).iter_errors(manifest), key=lambda e: list(e.path))
    problems = [f"  {'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}" for e in errors]
    spec = manifest.get("spec", {}) if isinstance(manifest, dict) else {}
    if isinstance(spec.get("instructions"), str) and spec.get("instructionsSha256"):
        want = "sha256:" + hashlib.sha256(spec["instructions"].encode()).hexdigest()
        if want != spec["instructionsSha256"]:
            problems.append(f"  spec/instructionsSha256: does not match instructions (expected {want})")
    if problems:
        raise ManifestValidationError(f"{label} failed validation:\n" + "\n".join(problems))


def validate_file(path: Path) -> dict:
    manifest = load_yaml(path.read_text())
    validate_manifest(manifest, str(path))
    return manifest
