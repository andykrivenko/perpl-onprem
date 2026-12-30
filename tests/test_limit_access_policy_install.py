"""Ограничитель: файл правил доступа кладёт установка, вход проверяется отказом.

Решение архитектора 30.12.2026 по развилке П19, вариант А: начальный файл правил
создаётся установкой в режиме наблюдения (mode none), переход в enforce — отдельный
задокументированный шаг владельца после окна, а не решение установщика. Причина в
том, что отказ по умолчанию (fail-closed) сделал пропажу файла отказом всех
вызовов, и оставлять ограничитель без файла после установки больше нельзя.

Проба закрытости входа переформулирована архитектором: ожидается отказ вообще —
401 от моста или 403 от ограничителя; любой не-отказ, включая 200, красный. Отказ
есть и в режиме наблюдения, поэтому проверка выполнима на чистой установке.

Эти проверки читают код модуля установщика и образец правил, ничего не запуская:
без PowerShell на сборочной машине живой прогон шага невозможен, а текстовые
утверждения падают при откате правки.
"""

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODULE = ROOT / "installer" / "fok" / "modules" / "09-limit.ps1"
EXAMPLE = ROOT / "config" / "limit-policy.example.json"
BUILDER = ROOT / "tools" / "build-fok-package.ps1"


def module_text() -> str:
    return MODULE.read_text(encoding="utf-8-sig")


def example() -> dict:
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def builder_text() -> str:
    return BUILDER.read_text(encoding="utf-8-sig")


def test_the_installer_lays_the_rules_file_down_from_the_package_example():
    text = module_text()
    assert "Join-Path $paramsDir 'access-policy.json'" in text, (
        "путь файла правил берётся из каталога параметров, а не из литерала"
    )
    assert "Join-Path $root 'config\\limit-policy.example.json'" in text, (
        "образец правил берётся из пакета, иначе чистая установка падает на шаге"
    )
    assert "Copy-Item -LiteralPath $policyExample -Destination $policyPath" in text, (
        "файл правил кладётся копией образца при первом создании состояния"
    )


def test_an_existing_rules_file_is_never_overwritten():
    text = module_text()
    assert "if (Test-Path -LiteralPath $policyPath) {" in text
    assert "$result.access_policy_created = $false" in text, (
        "существующий файл правил принадлежит оператору и не перезаписывается"
    )
    assert "$result.access_policy_created = $true" in text


def test_creating_the_rules_file_is_covered_by_rollback():
    text = module_text()
    start = text.index("$policyPath = Join-Path $paramsDir 'access-policy.json'")
    block = text[start:text.index("$result.access_policy = $policyPath", start)]
    assert "Register-PerplRollback" in block, (
        "созданный файл правил обязан сниматься откатом шага"
    )
    assert "-UndoArgs @($policyPath)" in block


def test_the_missing_example_stops_the_step_with_its_path():
    text = module_text()
    assert "limiter access policy example is absent: $policyExample" in text, (
        "пропажа образца — названный отказ шага, а не тихий пропуск"
    )
    assert "The package carries config\\limit-policy.example.json." in text


def test_the_package_carries_the_rules_example():
    text = builder_text()
    assert "@{ src = 'config\\limit-policy.example.json'; dst = 'config\\limit-policy.example.json' }" in text, (
        "образец правил, на который модуль ссылается как на файл пакета, обязан ехать в пакете"
    )


def test_the_example_starts_in_observation_with_deny_by_default():
    doc = example()
    assert doc["version"] == 1, "ограничитель читает файл только при наличии version"
    assert doc["mode"] == "none", "начальное состояние — наблюдение, enforce решает владелец после окна"
    assert doc["identities"] == [], "настоящих личностей в репозитории быть не может"
    assert doc["rules"] == [], "правил с настоящими отпечатками в репозитории быть не может"
    assert doc["default"]["allow"] is False, "запрет по умолчанию не настраивается"
    assert str(doc["default"]["reason"]).strip(), "причина отказа по умолчанию называется явно"


def test_closedness_is_proven_by_a_refusal_not_by_one_code():
    text = module_text()
    assert "limiter entry is not closed" in text, (
        "незакрытый вход обязан быть красным отказом шага"
    )
    assert "if ($closedCode -ne 401 -and $closedCode -ne 403) {" in text, (
        "зелёными считаются только отказы: 403 ограничителя или 401 моста"
    )
    assert "$result.closed_status = $closedCode" in text, (
        "код ответа пробы попадает в результат шага"
    )


def test_a_passing_answer_fails_the_step_in_observation_mode():
    text = module_text()
    start = text.index("$probeClosed = 'http://' + $bind + ':' + $port + '/mcp'")
    block = text[start:]
    assert "$closedCode = 200" in block, (
        "успешный ответ фиксируется как 200 и попадает в отказ проверки"
    )
    assert "A pass-through answer means the entry accepts callers without a token" in block, (
        "текст отказа называет смысл: вход принимает вызовы без токена"
    )
    assert "the bridge refuses with 401 by token" in block, (
        "отказ называет оба законных кода, чтобы разбор не искал третий"
    )


def test_the_installer_lays_the_watchdog_manifest_down_once():
    text = module_text()
    assert "Join-Path $paramsDir 'limiter-watchdog-manifest.json'" in text, (
        "манифест сторожа берётся из каталога параметров"
    )
    assert "Join-Path $root 'config\\limiter-watchdog-manifest.example.json'" in text, (
        "образец манифеста приходит в пакете; без него цикл сторожа отказывает"
    )
    assert "Copy-Item -LiteralPath $manExample -Destination $manPath" in text
    assert "$result.watchdog_manifest_created = $false" in text, (
        "существующий манифест принадлежит оператору и не перезаписывается"
    )
    start = text.index("$manPath = Join-Path $paramsDir 'limiter-watchdog-manifest.json'")
    block = text[start:text.index("$result.watchdog_manifest = $manPath", start)]
    assert "Register-PerplRollback" in block, "созданный манифест обязан сниматься откатом шага"
    assert "-UndoArgs @($manPath)" in block


def test_the_watchdog_manifest_example_keeps_restore_disabled():
    doc = json.loads((ROOT / "config" / "limiter-watchdog-manifest.example.json").read_text(encoding="utf-8"))
    assert doc["version"] == 1, "поток сторожа пишет версию манифеста в запись журнала"
    assert doc["restore_enabled"] is False, (
        "право на возврат включается владельцем после живой пробы копии, а не установкой"
    )
    assert doc["consecutive_failures_to_restore"] == 3, "порог восстановления назван в образце явно"
