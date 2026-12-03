from __future__ import annotations

import copy
import difflib

from .errors import DriftDetectedError
from .manifest import dump_yaml

VOLATILE_PATHS = [("metadata", "source", "exportedAt")]


def comparable(manifest: dict) -> dict:
    m = copy.deepcopy(manifest)
    for path in VOLATILE_PATHS:
        node = m
        for key in path[:-1]:
            node = node.get(key, {})
        node.pop(path[-1], None)
    return m


def diff_manifests(committed: dict, live: dict) -> str:
    a = dump_yaml(comparable(committed)).splitlines(keepends=True)
    b = dump_yaml(comparable(live)).splitlines(keepends=True)
    return "".join(
        difflib.unified_diff(a, b, "git:committed-manifest", "live:foundry-agent", n=3)
    )


def check_drift(committed: dict, live: dict) -> None:
    diff = diff_manifests(committed, live)
    if diff:
        raise DriftDetectedError(
            "DRIFT DETECTED: live Foundry agent differs from the manifest committed in Git.\n"
            "(- = committed in Git, + = live in Foundry)\n\n" + diff
        )
