"""Путь CLI AgentSecrets в потоках: единый источник <Root>\\bin с откатом на профиль.

Решение архитектора 30.12.2026 (Ф1): на FOK CLI лежит в <Root>\\bin, на
laptop_2 — в профиле службы pplx_svc. Пять потоков берут путь из одного
порядка кандидатов, поэтому cli_not_found на FOK уходит, а «нет сессии»
остаётся своей настоящей причиной.
"""
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("name", ["agentsecrets-webinput", "as-cli", "as-seed"])
def test_root_bin_wins_when_present(load_module, name, tmp_path):
    module = load_module(name)
    primary = tmp_path / "bin" / "agentsecrets.exe_3.4.0"
    fallback = tmp_path / "profile" / "agentsecrets.exe_3.4.0"
    primary.parent.mkdir(parents=True)
    fallback.parent.mkdir(parents=True)
    primary.write_bytes(b"fok")
    fallback.write_bytes(b"laptop")
    assert module._cli_path(primary, fallback) == primary


@pytest.mark.parametrize("name", ["agentsecrets-webinput", "as-cli", "as-seed"])
def test_profile_is_the_fallback_for_laptop_2(load_module, name, tmp_path):
    module = load_module(name)
    primary = tmp_path / "bin" / "agentsecrets.exe_3.4.0"
    fallback = tmp_path / "profile" / "agentsecrets.exe_3.4.0"
    fallback.parent.mkdir(parents=True)
    fallback.write_bytes(b"laptop")
    assert module._cli_path(primary, fallback) == fallback


@pytest.mark.parametrize("name", ["agentsecrets-webinput", "as-cli", "as-seed"])
def test_primary_path_is_named_when_nothing_exists(load_module, name, tmp_path):
    module = load_module(name)
    primary = tmp_path / "bin" / "agentsecrets.exe_3.4.0"
    fallback = tmp_path / "profile" / "agentsecrets.exe_3.4.0"
    # Ни одного кандидата: ошибка обязана назвать путь установки FOK.
    assert module._cli_path(primary, fallback) == primary


def test_every_flow_keeps_the_same_candidate_order():
    for rel in (
        "catalog/agentsecrets-webinput/flow.py",
        "catalog/as-cli/flow.py",
        "catalog/as-seed/flow.py",
    ):
        t = (REPO / rel).read_text(encoding="utf-8")
        assert 'BASE / "bin" / CLI_NAME' in t, rel
        assert 'Path(SVC_PROFILE) / ".agentsecrets" / "bin" / CLI_NAME' in t, rel
        assert t.index('BASE / "bin" / CLI_NAME') < t.index('Path(SVC_PROFILE) / ".agentsecrets" / "bin" / CLI_NAME'), rel


def test_string_style_flows_try_root_bin_first():
    for rel in ("catalog/perpl-asdoctor/flow.py", "catalog/perpl-key-probe/flow.py"):
        t = (REPO / rel).read_text(encoding="utf-8")
        assert 'ROOT_BIN = r"C:\\Perpl_onprem\\bin\\agentsecrets.exe_3.4.0"' in t, rel
        assert 'PROFILE_BIN = SVC + r"\\.agentsecrets\\bin\\agentsecrets.exe_3.4.0"' in t, rel
        assert "AS_BIN = ROOT_BIN if os.path.exists(ROOT_BIN) else (PROFILE_BIN if os.path.exists(PROFILE_BIN) else ROOT_BIN)" in t, rel
