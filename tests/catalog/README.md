# Гейт модулей каталога

    python -m pip install -r tests/requirements.txt
    python catalog/cred-scan/cred_scan_scanners.py install
    python -m pytest -m unit
    python -m pytest

- `unit` — без внешней сети, движка и сторонних программ.
- `integration` — настоящий Prefect и настоящие Gitleaks и TruffleHog; GitHub
  заменён локальным сервисом. Если сканеры не установлены, тесты со сканерами
  пропускаются, причина видна в выводе.
- `quality` — оценка текста ответа через DeepEval, см. ниже.

Перед выпуском `skipped` от сканеров быть не должно: пропуск означает, что
настоящие Gitleaks и TruffleHog не проверялись.

Каждый тест обязан иметь ровно одну из этих меток. `test_contract.py`
автоматически проверяет синтаксис каждого `catalog/*/flow.py`, не выполняя его.

## Оценка качества (DeepEval)

Слой необязательный: DeepEval 4.3.7 добавляет около 45 пакетов и 150 МБ и меняет
версии `click` и `rich`, поэтому ставится в отдельное окружение:

    python -m pip install -r tests/requirements-quality.txt
    python -m pytest -m quality

Без DeepEval эти тесты пропускаются. Проверка по образцу работает без модели и
сети. Тест с моделью-судьёй включается, когда заданы `LOCAL_MODEL_BASE_URL`,
`LOCAL_MODEL_NAME` и `LOCAL_MODEL_API_KEY` (любой сервис с API как у OpenAI).
Судье уходит только выдуманный результат пробы и отчёт по нему. Телеметрия
DeepEval отключена в `conftest.py`.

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
