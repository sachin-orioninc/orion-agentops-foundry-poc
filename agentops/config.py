from __future__ import annotations

import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def load_target(path: Path | None = None) -> dict:
    cfg = yaml.safe_load((path or ROOT / "config" / "target.yaml").read_text())
    if os.environ.get("FOUNDRY_PROJECT_ENDPOINT"):
        cfg["projectEndpoint"] = os.environ["FOUNDRY_PROJECT_ENDPOINT"]
    return cfg
