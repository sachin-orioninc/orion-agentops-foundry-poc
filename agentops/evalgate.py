"""POC evaluation gate. NOT a real evaluator.

The runner does not call the agent. It scores a stubbed response per golden case with a trivial
keyword check so the gate wiring (dataset -> score -> threshold -> exit code) can be exercised.
Replace `stub_agent_response` with a real call to a candidate agent version and swap the scorer
for Foundry Evals / an LLM judge for production use.
"""
from __future__ import annotations

import json
from pathlib import Path

from .errors import QualityGateError

POC_BANNER = "*** POC EVAL GATE: stub responses, keyword scoring only - not a quality signal ***"


def load_dataset(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip() and not l.startswith("//")]


def stub_agent_response(case: dict) -> str:
    # Echoes the expected keywords for "ok" cases so the POC passes; flip `stub_fail` in a case to see a failure.
    if case.get("stub_fail"):
        return "I don't know."
    return " ".join(case.get("expected_keywords", []))


def score_case(case: dict) -> bool:
    resp = stub_agent_response(case).lower()
    return all(k.lower() in resp for k in case.get("expected_keywords", []))


def run_gate(dataset: Path, threshold: float) -> dict:
    cases = load_dataset(dataset)
    results = [{"id": c["id"], "passed": score_case(c)} for c in cases]
    rate = sum(r["passed"] for r in results) / len(results) if results else 0.0
    report = {"poc": True, "threshold": threshold, "passRate": round(rate, 4), "cases": results}
    report["gate"] = "pass" if rate >= threshold else "fail"
    return report


def enforce(report: dict) -> None:
    if report["gate"] != "pass":
        raise QualityGateError(
            f"Eval gate FAILED (POC): pass rate {report['passRate']:.0%} < threshold {report['threshold']:.0%}"
        )
