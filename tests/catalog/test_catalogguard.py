"""perpl-catalogguard: сверка каталога с манифестом отпечатков, без правок каталога."""
import hashlib
import json

import pytest


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest().upper()


def make_tree(root, files):
    base = root / "catalog"
    for rel, text in files.items():
        path = base / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return base


def manifest_for(root, rels, version=1):
    entries = []
    for rel in rels:
        path = root / "catalog" / rel
        data = path.read_bytes()
        entries.append({"module": rel.split("/")[0], "file": rel.split("/")[1],
                        "size": len(data), "sha256": hashlib.sha256(data).hexdigest().upper()})
    return {"version": version, "entries": entries}


@pytest.fixture
def guard(load_module, stack_root, monkeypatch):
    module = load_module("perpl-catalogguard")
    monkeypatch.setattr(module, "ROOT", str(stack_root))
    monkeypatch.setattr(module, "MAN", str(stack_root / "state" / "params" / "catalog-manifest.json"))
    monkeypatch.setattr(module, "JRN", str(stack_root / "state" / "ops" / "catalogguard.jsonl"))
    monkeypatch.setattr(module, "STF", str(stack_root / "state" / "ops" / "catalogguard-state.json"))
    monkeypatch.setattr(module, "ALM", str(stack_root / "state" / "ops" / "catalogguard-alarm.txt"))
    (stack_root / "state" / "params").mkdir(parents=True, exist_ok=True)
    (stack_root / "state" / "ops").mkdir(parents=True, exist_ok=True)
    return module


@pytest.mark.unit
def test_clean_catalog_matches_manifest(guard, stack_root):
    make_tree(stack_root, {"perpl-a/flow.py": "print(1)\n", "perpl-b/flow.py": "print(2)\n"})
    man = manifest_for(stack_root, ["perpl-a/flow.py", "perpl-b/flow.py"])
    result = guard.verify(man, str(stack_root))
    assert result["ok"] is True
    assert result["counts"]["ok"] == 2
    assert result["bad"] == []


@pytest.mark.unit
def test_verify_reports_every_kind_of_divergence(guard, stack_root):
    make_tree(stack_root, {"perpl-a/flow.py": "print(1)\n", "perpl-b/flow.py": "print(2)\n",
                           "perpl-c/flow.py": "print(3)\n"})
    man = manifest_for(stack_root, ["perpl-a/flow.py", "perpl-b/flow.py"])
    (stack_root / "catalog" / "perpl-b" / "flow.py").write_text("print(999)\n", encoding="utf-8")
    (stack_root / "catalog" / "perpl-b" / "flow.py").unlink()
    result = guard.verify(man, str(stack_root))
    seen = {r["file"]: r["status"] for r in result["rows"]}
    assert seen == {"perpl-a/flow.py": "ok", "perpl-b/flow.py": "missing", "perpl-c/flow.py": "extra"}
    assert result["ok"] is False
    assert result["counts"] == {"ok": 1, "missing": 1, "mismatch": 0, "extra": 1}


@pytest.mark.unit
def test_changed_file_gives_mismatch_with_its_own_hash(guard, stack_root):
    make_tree(stack_root, {"perpl-a/flow.py": "print(1)\n"})
    man = manifest_for(stack_root, ["perpl-a/flow.py"])
    (stack_root / "catalog" / "perpl-a" / "flow.py").write_text("print(1)\nprint(2)\n", encoding="utf-8")
    result = guard.verify(man, str(stack_root))
    assert result["rows"][0]["status"] == "mismatch"
    assert result["rows"][0]["sha256"] == sha("print(1)\nprint(2)\n")
    assert result["counts"]["mismatch"] == 1


@pytest.mark.unit
def test_flow_alarms_on_drift_and_resets_after_clean_run(guard, stack_root, call_flow):
    make_tree(stack_root, {"perpl-a/flow.py": "print(1)\n"})
    man = manifest_for(stack_root, ["perpl-a/flow.py"])
    (stack_root / "state" / "params" / "catalog-manifest.json").write_text(json.dumps(man), encoding="utf-8")
    flow = guard.perpl_catalogguard
    first = call_flow(flow)
    assert (first["status"], first["consecutive"], first["cycle"]) == ("ok", 0, 1)
    (stack_root / "catalog" / "perpl-a" / "flow.py").write_text("print(9)\n", encoding="utf-8")
    second = call_flow(flow)
    assert (second["status"], second["code"], second["consecutive"]) == ("fail", "catalog_changed", 1)
    alarm = (stack_root / "state" / "ops" / "catalogguard-alarm.txt").read_text(encoding="utf-8")
    assert "code=catalog_changed" in alarm
    assert "mismatch perpl-a/flow.py" in alarm
    assert len((stack_root / "state" / "ops" / "catalogguard.jsonl").read_text(encoding="utf-8").splitlines()) == 2
    state = json.loads((stack_root / "state" / "ops" / "catalogguard-state.json").read_text(encoding="utf-8"))
    assert (state["consecutive"], state["cycles"], state["last_status"]) == (1, 2, "fail")
    (stack_root / "catalog" / "perpl-a" / "flow.py").write_text("print(1)\n", encoding="utf-8")
    third = call_flow(flow)
    assert (third["status"], third["consecutive"]) == ("ok", 0)


@pytest.mark.unit
def test_missing_manifest_is_a_visible_failure_not_a_pass(guard, stack_root, call_flow):
    make_tree(stack_root, {"perpl-a/flow.py": "print(1)\n"})
    result = call_flow(guard.perpl_catalogguard)
    assert (result["status"], result["code"], result["checked"]) == ("fail", "no_manifest", 0)
    alarm = (stack_root / "state" / "ops" / "catalogguard-alarm.txt").read_text(encoding="utf-8")
    assert "code=no_manifest" in alarm


@pytest.mark.unit
def test_guard_never_touches_the_catalog_itself(guard, stack_root, call_flow):
    make_tree(stack_root, {"perpl-a/flow.py": "print(1)\n"})
    man = manifest_for(stack_root, ["perpl-a/flow.py"])
    (stack_root / "state" / "params" / "catalog-manifest.json").write_text(json.dumps(man), encoding="utf-8")
    (stack_root / "catalog" / "perpl-a" / "flow.py").write_text("print(7)\n", encoding="utf-8")
    before = {p: p.read_bytes() for p in (stack_root / "catalog").rglob("*.py")}
    call_flow(guard.perpl_catalogguard)
    after = {p: p.read_bytes() for p in (stack_root / "catalog").rglob("*.py")}
    assert before == after
