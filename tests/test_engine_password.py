"""Пароль движка 2.6.4: создаётся шагом 07, обязателен для движка и моста.

Аудит P4E 30.12.2026, пункты 17-1..17-4. Движок v2 всегда требует пароль
сервера: без него каждый вызов получает 401, мост поднимается и не может дойти
до движка, а приёмка этого не видит, потому что initialize и tools/list
проходят и при мёртвом движке.

Правила, которые держат эти проверки:
1. Шаг 07 создаёт случайный OPENCODE_SERVER_PASSWORD, если его нет в хранилище,
   и никогда не меняет существующий: одно и то же значение читают движок, мост
   и рабочий.
2. Движок без пароля в хранилище останавливает шаг до создания службы, а не
   пишет запись info.
3. Мост получает то же значение: без него вызовы движка получают 401.
4. Приёмка W82-05 делает один безопасный вызов инструмента через мост, поэтому
   обрыв между мостом и движком виден как красный критерий.

Живая половина пункта 17-5 требует движка opencode под Windows и заглушки
модели: в окружении сборки движка нет, поэтому живой прогон делается на узле.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULES = ROOT / "installer" / "fok" / "modules"
MODULE07 = MODULES / "07-secrets.ps1"
ENGINE = MODULES / "09-engine.ps1"
BRIDGE = MODULES / "09-bridge.ps1"
ACCEPTANCE = MODULES / "91-acceptance-82.ps1"
CHECKLIST = ROOT / "installer" / "fok" / "acceptance-8.2-checklist.json"
CONFIG = ROOT / "config" / "example.json"


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def generation_block() -> str:
    """Блок 3b3 модуля 07: создание пароля движка."""
    body = text(MODULE07)
    start = body.index("    # 3b3) Engine server password.")
    end = body.index("    # 3c) OPAQUE sidecar secrets.")
    return body[start:end]


def test_step07_creates_the_engine_password_only_when_the_store_has_none():
    block = generation_block()
    read = block.index("$enginePwValue = Read-PerplSecretValue -Name $enginePwName")
    branch = block.index("if ([string]::IsNullOrWhiteSpace([string]$enginePwValue)) {")
    write = block.index("Write-PerplSecretValue -Name $enginePwName -Value $enginePwValue")
    assert read < branch < write, "существующее значение хранилища не перезаписывается"
    assert "RandomNumberGenerator" in block, "значение случайное, а не выведенное из имени"
    assert "did not read back from the node store after write" in block, "запись подтверждается обратным чтением"
    assert "$result.engine_password_state = $enginePwState" in block
    assert "$result.engine_password_length = ([string]$enginePwValue).Length" in block, "в отчёт идёт длина"
    assert "Write-Host" not in block, "значение не печатается"
    # Файл модуля 07 обязан оставаться чистым ASCII без BOM.
    raw = MODULE07.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert [b for b in raw if b > 127] == []


def test_engine_stops_before_the_service_when_the_password_is_absent():
    body = text(ENGINE)
    check = body.index("$serverPw = Read-PerplSecretValue -Name 'OPENCODE_SERVER_PASSWORD'")
    refuse = body.index("секрет OPENCODE_SERVER_PASSWORD отсутствует в хранилище", check)
    service = body.index("Install-PerplCmdService -NssmPath $nssm -ServiceName $name", check)
    assert check < refuse < service, "отказ приходит до создания службы, а не записью info"
    refused = body[check:service]
    assert "401" in refused, "отказ объясняет, чем кончается движок без пароля"
    assert "Write-PerplJournal -Event info" not in refused, "это отказ, а не заметка"
    assert "$vars['OPENCODE_SERVER_PASSWORD'] = [string]$serverPw" in body, "движок получает то же значение"


def test_bridge_carries_the_same_password_as_the_engine():
    body = text(BRIDGE)
    check = body.index("$serverPw = Read-PerplSecretValue -Name 'OPENCODE_SERVER_PASSWORD'")
    refuse = body.index("секрет OPENCODE_SERVER_PASSWORD отсутствует в хранилище", check)
    var = body.index("$vars['OPENCODE_SERVER_PASSWORD'] = [string]$serverPw", check)
    env = body.index("Set-PerplNssmEnvironment", check)
    assert check < refuse < var < env, "мост получает пароль до записи окружения службы"
    assert "401" in body[check:var], "отказ объясняет, что вызовы получат 401"
    assert "$result.server_password_length = ([string]$serverPw).Length" in body, "в отчёт идёт длина"


def test_worker_gets_the_same_password_from_the_store():
    cfg = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    worker = [s for s in cfg["services"] if s["name"] == "perpl-worker"][0]
    markers = list(worker.get("optional_markers") or [])
    assert "OPENCODE_SERVER_PASSWORD=vault:OPENCODE_SERVER_PASSWORD" in markers, (
        "рабочий читает то же имя хранилища, что движок и мост"
    )


def test_acceptance_calls_one_safe_tool_through_the_bridge():
    body = text(ACCEPTANCE)
    call = body.index('"method":"tools/call"')
    init = body.index('"method":"initialize"')
    listing = body.index('"method":"tools/list"')
    assert init < listing < call, "вызов идёт после рукопожатия и списка"
    assert '"name":"opencode_status"' in body, "вызывается безопасный инструмент состояния"
    assert "tool_call_unavailable" in body and "tool_call_failed" in body, "отказ вызова делает критерий красным"


def test_checklist_revision_ten_keeps_thirteen_criteria_and_hardens_w82_05():
    data = json.loads(CHECKLIST.read_text(encoding="utf-8-sig"))
    assert data["revision"] == 10, "ревизия поднята из-за усиления W82-05"
    assert len(data["criteria"]) == 13, "критериев по-прежнему тринадцать"
    criterion = [c for c in data["criteria"] if c["id"] == "W82-05"][0]
    assert "opencode_status" in criterion["expect"], "ожидание называет живой вызов"
    assert "tool_call_unavailable" in criterion["fail_codes"]
    assert any(code.startswith("tool_call_failed") for code in criterion["fail_codes"])
