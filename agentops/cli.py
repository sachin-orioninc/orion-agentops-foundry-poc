from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import ROOT, load_target
from .drift import check_drift
from .errors import AgentOpsError, PlatformError
from .evalgate import POC_BANNER, enforce, run_gate
from .foundry import FoundryReader, pick_agent
from .manifest import build_manifest, dump_yaml, load_yaml
from .validate import validate_file, validate_manifest


def _live_manifest(args, target) -> dict:
    if args.fixture:
        raw = json.loads(Path(args.fixture).read_text())
        print(f"[offline] using raw agent fixture {args.fixture}", file=sys.stderr)
    else:
        reader = FoundryReader(target["projectEndpoint"])
        agents = reader.list_agents()
        print("Agents in project: " + ", ".join(a.get("name") or a.get("id") for a in agents), file=sys.stderr)
        summary = pick_agent(agents, args.agent_name or None, target.get("agentNamePattern"))
        raw = reader.get_agent(summary)
    return build_manifest(raw, target)


def cmd_validate(args, target) -> int:
    paths = [Path(p) for p in args.paths] or sorted((ROOT / target["manifestDir"]).glob("*.y*ml"))
    if not paths:
        print("No manifests to validate (none committed yet). Run `export` and commit the result.")
        return 0 if args.allow_empty else 2
    for p in paths:
        validate_file(p)
        print(f"OK  {p}")
    return 0


def cmd_export(args, target) -> int:
    manifest = _live_manifest(args, target)
    validate_manifest(manifest, "exported manifest")
    out = Path(args.out) if args.out else ROOT / target["manifestDir"] / f"{manifest['metadata']['name']}.yaml"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(dump_yaml(manifest))
    print(f"Wrote {out} (read-only export; nothing changed in Foundry)")
    return 0


def cmd_drift(args, target) -> int:
    committed_path = Path(args.manifest)
    if not committed_path.exists():
        raise PlatformError(f"No committed manifest at {committed_path}. Run `export`, review and commit it first.")
    committed = load_yaml(committed_path.read_text())
    validate_manifest(committed, str(committed_path))
    live = _live_manifest(args, target)
    validate_manifest(live, "live manifest")
    check_drift(committed, live)
    print("No drift: live agent matches the committed manifest.")
    return 0


def cmd_eval(args, target) -> int:
    print(POC_BANNER)
    report = run_gate(Path(args.dataset), args.threshold)
    print(json.dumps(report, indent=2))
    enforce(report)
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="agentops", description="Orion AgentOps Foundry POC (read-only)")
    sub = p.add_subparsers(dest="cmd", required=True)

    def live_opts(sp):
        sp.add_argument("--agent-name", help="Exact Foundry agent name (default: match HR pattern from config)")
        sp.add_argument("--fixture", help="Offline: read raw agent JSON from file instead of calling Foundry")

    v = sub.add_parser("validate", help="Validate manifest(s) against the schema")
    v.add_argument("paths", nargs="*")
    v.add_argument("--allow-empty", action="store_true", help="Succeed when no manifest is committed yet")
    v.set_defaults(fn=cmd_validate)

    e = sub.add_parser("export", help="Read the live agent and write the manifest YAML")
    live_opts(e)
    e.add_argument("--out")
    e.set_defaults(fn=cmd_export)

    d = sub.add_parser("drift", help="Compare live agent with the committed manifest")
    live_opts(d)
    d.add_argument("--manifest", required=True)
    d.set_defaults(fn=cmd_drift)

    g = sub.add_parser("eval", help="POC placeholder evaluation gate")
    g.add_argument("--dataset", default=str(ROOT / "evals" / "golden.jsonl"))
    g.add_argument("--threshold", type=float, default=0.8)
    g.set_defaults(fn=cmd_eval)

    args = p.parse_args(argv)
    try:
        return args.fn(args, load_target())
    except AgentOpsError as exc:
        print(f"ERROR ({type(exc).__name__}): {exc}", file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":
    sys.exit(main())
