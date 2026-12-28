# Гейт модулей каталога

    python -m pip install -r tests/requirements.txt
    python catalog/cred-scan/cred_scan_scanners.py install
    python -m pytest -m unit
    python -m pytest

- `unit` — без внешней сети, движка и сторонних программ.
- `integration` — настоящий Prefect и настоящие Gitleaks и TruffleHog; GitHub
  заменён локальным сервисом. Без сканеров эти тесты падают, а не пропускаются.

Каждый тест обязан иметь ровно одну из этих меток. `test_contract.py`
автоматически проверяет синтаксис каждого `catalog/*/flow.py`, не выполняя его.

## Тест для нового модуля

Создать `tests/catalog/test_<модуль>.py`:

    @pytest.mark.unit
    def test_rule(load_module, call_flow):
        module = load_module("perpl-example")
        assert call_flow(module.example_flow) == ...

`load_module` подставляет временный корень через `PERPL_ROOT`. Если у модуля
путь записан константой, её надо подменить через `monkeypatch`, как в
`test_public_probe.py`. Модули с действиями при импорте загружать нельзя.

Старые тесты установщика (`tests/test_*.py`) в этот гейт не входят:

    python -m unittest discover -s tests -t .
