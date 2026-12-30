"""Целевая картина FOK: раскладка учёток в поставляемой конфигурации по дизайну.

Решение архитектора 30.12.2026: источник истины для целевой картины FOK —
дизайн и чек-лист приёмки 8.2, а не пример конфигурации. Пример приведён к ним:
perpl-prefect и perpl-worker идут от perpl_svc (pplx_svc держит хранилище и
обслуживает только четыре службы AgentSecrets), запись службы perpl-heartbeat
убрана — решение владельца 29.12.2026: сердцебиение пишет деплоймент.
"""

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "config" / "example.json"


def services() -> dict[str, str]:
    doc = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    return {s["name"]: s["account"] for s in doc["services"]}


def test_agentsecrets_services_run_from_the_vault_account():
    got = services()
    for name in ("AgentSecretsPostgres", "AgentSecretsApi", "AgentSecretsOpaque", "AgentSecretsKeychain"):
        assert got[name] == "pplx_svc", name


def test_engine_runs_from_its_own_account():
    assert services()["perpl-engine"] == "perpl_eng"


def test_prefect_and_worker_run_from_the_service_account():
    got = services()
    assert got["perpl-prefect"] == "perpl_svc"
    assert got["perpl-worker"] == "perpl_svc"


def test_bridges_run_from_the_service_account():
    got = services()
    assert got["perpl-bridge"] == "perpl_svc"


def test_heartbeat_is_not_a_service():
    assert "perpl-heartbeat" not in services()


def test_essential_tools_artifact_path_is_declared():
    # Куда приёмка 8.2 кладёт эталон перечня инструментов (W82-05).
    doc = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    assert doc["artifacts"]["essential_tools"] == r"state\ops\fok-essential-tools.json"
