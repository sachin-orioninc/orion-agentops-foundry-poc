import json
from pathlib import Path

import pytest

from agentops.cli import main
from agentops.drift import check_drift
from agentops.errors import DriftDetectedError, ManifestValidationError
from agentops.foundry import FoundryReader, pick_agent
from agentops.manifest import build_manifest, dump_yaml, load_yaml
from agentops.validate import validate_manifest

FIX = Path(__file__).parent / "fixtures" / "hr-agent.sample.json"
TARGET = {"foundryProject": "p", "projectEndpoint": "https://x"}


def raw():
    return json.loads(FIX.read_text())


def test_manifest_valid_and_redacted():
    m = build_manifest(raw(), TARGET)
    validate_manifest(m)
    text = dump_yaml(m)
    assert "SHOULD-BE-REDACTED" not in text
    assert m["spec"]["knowledge"] == [{"type": "vector_store", "id": "vs_hr_policies"}]
    assert m["spec"]["model"]["parameters"] == {"temperature": 0.2, "top_p": 0.9}


def test_validation_rejects_bad_manifest():
    m = build_manifest(raw(), TARGET)
    m["spec"]["instructions"] = "tampered"
    with pytest.raises(ManifestValidationError):
        validate_manifest(m)
    del m["spec"]["model"]
    with pytest.raises(ManifestValidationError):
        validate_manifest(m)


def test_drift_detects_change_and_ignores_timestamp():
    a = build_manifest(raw(), TARGET, exported_at="2026-01-01T00:00:00Z")
    b = build_manifest(raw(), TARGET, exported_at="2026-02-02T00:00:00Z")
    check_drift(a, b)
    r = raw()
    r["versions"]["latest"]["definition"]["model"] = "gpt-4.1"
    with pytest.raises(DriftDetectedError) as ei:
        check_drift(a, build_manifest(r, TARGET))
    assert "-    name: gpt-4o" in str(ei.value) and "+    name: gpt-4.1" in str(ei.value)


def test_cli_roundtrip(tmp_path, capsys):
    out = tmp_path / "m.yaml"
    assert main(["export", "--fixture", str(FIX), "--out", str(out)]) == 0
    assert main(["validate", str(out)]) == 0
    assert main(["drift", "--fixture", str(FIX), "--manifest", str(out)]) == 0
    r = raw()
    r["versions"]["latest"]["definition"]["instructions"] = "changed"
    changed = tmp_path / "changed.json"
    changed.write_text(json.dumps(r))
    assert main(["drift", "--fixture", str(changed), "--manifest", str(out)]) == 7


def test_eval_gate(tmp_path):
    assert main(["eval"]) == 0
    ds = tmp_path / "d.jsonl"
    ds.write_text('{"id":"a","expected_keywords":["x"],"stub_fail":true}\n')
    assert main(["eval", "--dataset", str(ds)]) == 5


def test_pick_agent():
    agents = [{"name": "Sales"}, {"name": "HR Helper"}]
    assert pick_agent(agents, None, r"(?i)\bhr\b")["name"] == "HR Helper"
    with pytest.raises(Exception):
        pick_agent([{"name": "Sales"}], None, r"(?i)\bhr\b")


def test_reader_is_get_only():
    public = [n for n in dir(FoundryReader) if not n.startswith("_")]
    assert not any(v in n for n in public for v in ("create", "update", "delete", "post", "put", "patch"))


def test_reader_list_falls_back_to_classic(monkeypatch):
    import agentops.foundry as f

    calls = []

    class R:
        def __init__(self, code, body):
            self.status_code, self._b, self.text = code, body, ""

        def json(self):
            return self._b

    def fake_get(url, headers=None, params=None, timeout=None):
        calls.append(url)
        return R(404, {}) if url.endswith("/agents") else R(200, {"data": [{"id": "asst_1", "name": "HR"}]})

    class Cred:
        def get_token(self, scope):
            return type("T", (), {"token": "t"})()

    monkeypatch.setattr(f.requests, "get", fake_get)
    reader = f.FoundryReader("https://x/api/projects/p", credential=Cred())
    assert reader.list_agents() == [{"id": "asst_1", "name": "HR"}]
    assert reader.style == "classic" and all(True for _ in calls)
