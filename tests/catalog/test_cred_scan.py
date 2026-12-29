"""cred-scan: Gitleaks и TruffleHog, живость ключей, отсутствие ключей в отчёте.

Интеграционные тесты запускают настоящие сканеры, а роль GitHub играет
локальный сервис. Если сканеры не установлены, эти тесты пропускаются с причиной:
    python catalog/cred-scan/cred_scan_scanners.py install
"""
import os
import re
import shutil

import pytest


@pytest.fixture
def cred_scan(load_module, repo_root, monkeypatch):
    module = load_module("cred-scan")
    # Сканеры берём из репозитория или PATH, а сканируем временный корень.
    for name, spec in module.scanners.load_config()["scanners"].items():
        local = repo_root / "tools" / (name + (".exe" if os.name == "nt" else ""))
        if not os.environ.get(spec["bin_env"]) and local.is_file():
            monkeypatch.setenv(spec["bin_env"], str(local))
    return module


@pytest.fixture
def installed_scanners(cred_scan):
    """Пропустить тест, если сканера нет. Неверный путь в PERPL_*_BIN — это отказ."""
    missing = [name for name, spec in cred_scan.scanners.load_config()["scanners"].items()
               if not os.environ.get(spec["bin_env"], "").strip() and not shutil.which(name)]
    if missing:
        pytest.skip("не установлены сканеры: " + ", ".join(missing)
                    + "; команда: python catalog/cred-scan/cred_scan_scanners.py install")


@pytest.fixture
def with_github(cred_scan, installed_scanners, http_status, monkeypatch):
    """Подменить GitHub локальным сервисом с заданным кодом ответа."""
    def use(code):
        url = http_status(code)
        config = cred_scan.scanners.load_config()
        config["env_keys"] = [{"name": "GITHUB_REPO_TOKEN", "confirm_url": url + "/user"}]
        config["trufflehog_args"] = ["--verifier", "github=" + url, "--custom-verifiers-only"]
        monkeypatch.setattr(cred_scan.scanners, "load_config", lambda: config)
        return cred_scan
    return use


@pytest.mark.unit
@pytest.mark.parametrize("code, state", [
    (200, "alive"), (401, "dead"), (302, "unknown"), (403, "unknown"), (429, "unknown"), (503, "unknown")])
def test_only_401_means_dead(cred_scan, http_status, code, state):
    url = http_status(code, {"Location": "/elsewhere"} if code == 302 else None)
    assert cred_scan.scanners.confirm(url, "value") == state


@pytest.mark.unit
def test_exclusions_work_for_both_path_styles(cred_scan):
    patterns = cred_scan.scanners.exclude_patterns(cred_scan.scanners.load_config())

    def skipped(path):
        return any(re.search(p, path) for p in patterns)
    assert skipped("state/secrets/a.txt") and skipped(r"State\Secrets\a.txt") and skipped("x/node_modules/y")
    assert skipped("tools/gitleaks.exe") and not skipped("tools/gitleaks-notes.md")
    assert not skipped("docs/state-secrets.md") and not skipped("database/a.txt")


@pytest.mark.unit
def test_database_storage_and_third_party_archive_are_skipped(cred_scan):
    """Данные СУБД и сторонний архив не сканируются: их находки — шум, а не утечка.

    Живой прогон 29.12 дал 200 находок, среди них пачки совпадений внутри
    state\\pgsql-data и state\\pg17.zip; настоящие утечки терялись в этом шуме. Исключение не должно накрывать ни конфигурацию туннеля, ни
    журнал веб-ввода: там находки как раз настоящие.
    """
    patterns = cred_scan.scanners.exclude_patterns(cred_scan.scanners.load_config())

    def skipped(path):
        return any(re.search(p, path) for p in patterns)
    assert skipped(r"state\pgsql-data\pg_wal\000000010000000000000030")
    assert skipped("state/pgsql-data/base/16388/17006") and skipped("state/pg17.zip")
    assert not skipped("state/pgsql-data-notes.md") and not skipped("docs/perpl-karta-rabot.md")
    assert not skipped("config/ngrok-policy.yml") and not skipped("state/webinput/webapp.log")


@pytest.mark.unit
def test_missing_scanner_is_failure_not_clean(cred_scan, call_flow, monkeypatch):
    monkeypatch.setenv("PERPL_GITLEAKS_BIN", "no-such-file")
    monkeypatch.setenv("PERPL_TRUFFLEHOG_BIN", "no-such-file")
    with pytest.raises(RuntimeError, match="gitleaks.*trufflehog"):
        call_flow(cred_scan.cred_scan_flow)
    assert "СБОЙ СКАНЕРА" in cred_scan.REPORT.read_text(encoding="utf-8")


@pytest.mark.integration
@pytest.mark.parametrize("code, error, text", [
    (401, "мёртвые ключи в окружении: GITHUB_REPO_TOKEN", "GITHUB_REPO_TOKEN: МЁРТВ"),
    (200, None, "GITHUB_REPO_TOKEN: жив"),
    (503, None, "GITHUB_REPO_TOKEN: проверить не удалось"),
], ids=["dead-401", "alive-200", "outage-503"])
def test_env_token_liveness(with_github, call_flow, fake_github_token, monkeypatch, code, error, text):
    module = with_github(code)
    monkeypatch.setenv("GITHUB_REPO_TOKEN", fake_github_token)
    if error:
        with pytest.raises(RuntimeError, match=error):
            call_flow(module.cred_scan_flow)
    else:
        call_flow(module.cred_scan_flow)
    report = module.REPORT.read_text(encoding="utf-8")
    assert text in report and fake_github_token not in report


@pytest.mark.integration
@pytest.mark.parametrize("code, live", [(200, True), (401, False)], ids=["alive", "rejected"])
def test_key_in_file_found_by_both_scanners(with_github, call_flow, stack_root, fake_github_token, code, live):
    module = with_github(code)
    (stack_root / "leak.env").write_text("KEY=" + fake_github_token + "\n", encoding="utf-8")
    hidden = stack_root / "state" / "secrets"
    hidden.mkdir(parents=True)
    (hidden / "skip.env").write_text("KEY=" + fake_github_token + "\n", encoding="utf-8")
    if live:
        with pytest.raises(RuntimeError, match="живые ключи найдены в файлах: 1"):
            call_flow(module.cred_scan_flow)
    else:
        assert call_flow(module.cred_scan_flow)["live"] == 0
    with pytest.raises(RuntimeError, match="строгий режим: находок сканеров 2"):
        call_flow(module.cred_scan_flow, strict=True)
    report = module.REPORT.read_text(encoding="utf-8")
    assert "gitleaks:github-pat" in report and "trufflehog:Github" in report
    assert "skip.env" not in report and fake_github_token not in report


@pytest.mark.integration
def test_clean_tree_through_prefect_engine(with_github, fake_github_token, monkeypatch):
    from prefect.testing.utilities import prefect_test_harness
    module = with_github(200)
    monkeypatch.setenv("GITHUB_REPO_TOKEN", fake_github_token)
    with prefect_test_harness():
        result = module.cred_scan_flow(strict=True)
    assert result["findings"] == 0 and result["env_keys"] == {"GITHUB_REPO_TOKEN": "alive"}


@pytest.mark.unit
def test_long_finding_list_is_disclosed_in_report(cred_scan, call_flow, stack_root, monkeypatch):
    """Отчёт не молчит о том, что часть находок не помещена в таблицу.

    Живой прогон 29.12 нашёл 209 совпадений, а таблица отчёта ограничена 200
    строками; без строки о срезе скрытая часть выглядит как отсутствующая.
    """
    for i in range(205):
        (stack_root / f"note{i}.md").write_text("sk-" + str(i) + "\n", encoding="utf-8")
    monkeypatch.setenv("PERPL_GITLEAKS_BIN", "no-such-file")
    monkeypatch.setenv("PERPL_TRUFFLEHOG_BIN", "no-such-file")
    with pytest.raises(RuntimeError):
        call_flow(cred_scan.cred_scan_flow)
    report = cred_scan.REPORT.read_text(encoding="utf-8")
    assert "Показано 200 из 205 находок" in report
