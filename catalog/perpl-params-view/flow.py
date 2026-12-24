"""Витрина параметров стека Perpl_onprem на laptop_2 — только чтение.

Модуль читает машиночитаемый baseline параметров и публикует артефакт-таблицу,
которая рендерится в интерфейсе планировщика на 127.0.0.1:4200. Ничего не меняет:
ни файлов конфигурации, ни служб, ни развёртываний. Единственная запись — артефакт
в самом планировщике, и она видна в истории запусков.

Зачем так: панели параметров на узле нет, а порт 8702 занят формой ввода ключей
AgentSecrets. Показывать параметры там нельзя — это смешало бы секреты с
конфигурацией. Артефакт планировщика даёт готовый механизм: таблица, обновление по
тому же ключу, отслеживание версий, и всё это без нового веб-приложения.

Запуск: C:\\Perpl_onprem\\bin\\prefect-run.cmd flow perpl-params-view
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from prefect import flow, get_run_logger
from prefect.artifacts import create_table_artifact

BASELINE = Path(r"C:\Perpl_onprem\state\params\baseline.json")
ARTIFACT_KEY = "stack-parameters"
ARTIFACT_DESCRIPTION = "Параметры стека Perpl_onprem: значение, уровень, место задания. Только чтение."
RECEIPT = Path(r"C:\Perpl_onprem\state\params\view-last-run.json")

SKIP_TOP = {
    "captured",
    "captured_from",
    "version",
    "level_legend",
    "levels",
    "sources",
    "session_value_overrides",
    "session_value_overrides_note",
    "document_params",
    "network_note",
    "parameter_view",
}


def flatten(node: object, prefix: str = ""):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from flatten(value, f"{prefix}.{key}" if prefix else str(key))
    else:
        yield prefix, node


def render(value: object) -> str:
    if value is None:
        return "не задан"
    if isinstance(value, bool):
        return "да" if value else "нет"
    if isinstance(value, (list, tuple)):
        return ", ".join(str(item) for item in value)
    return str(value)


@flow(name="perpl-params-view")
def perpl_params_view_flow() -> dict:
    logger = get_run_logger()
    data = json.loads(BASELINE.read_text(encoding="utf-8"))
    levels = data.get("levels", {})
    sources = data.get("sources", {})

    rows = []
    for key, value in flatten({k: v for k, v in data.items() if k not in SKIP_TOP}):
        rows.append(
            {
                "параметр": key,
                "значение": render(value),
                "уровень": str(levels.get(key, "не размечен")),
                "где задаётся": str(sources.get(key, "место не зафиксировано")),
            }
        )

    for item in data.get("document_params", {}).get("items", []):
        rows.append(
            {
                "параметр": str(item.get("key", "")),
                "значение": render(item.get("value")) if item.get("value") is not None else "не задан, предложено: " + str(item.get("proposed")),
                "уровень": str(item.get("level", "")),
                "где задаётся": str(item.get("source", "") or "не задано"),
            }
        )

    rows.sort(key=lambda row: (row["уровень"], row["параметр"]))
    unplaced = [row["параметр"] for row in rows if row["где задаётся"] == "место не зафиксировано"]
    unleveled = [row["параметр"] for row in rows if row["уровень"] == "не размечен"]

    logger.info(
        "витрина параметров: всего %d, без места задания %d, без уровня %d",
        len(rows),
        len(unplaced),
        len(unleveled),
    )
    if unplaced:
        logger.warning("место задания не зафиксировано: %s", ", ".join(unplaced))

    create_table_artifact(
        key=ARTIFACT_KEY,
        table=rows,
        description=ARTIFACT_DESCRIPTION,
    )

    receipt = {
        "published_at": datetime.now(timezone.utc).isoformat(),
        "rows": len(rows),
        "unplaced": len(unplaced),
        "unleveled": len(unleveled),
        "artifact_key": ARTIFACT_KEY,
        "baseline": str(BASELINE),
    }
    RECEIPT.parent.mkdir(parents=True, exist_ok=True)
    RECEIPT.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "rows": len(rows),
        "unplaced": len(unplaced),
        "unleveled": len(unleveled),
        "captured": data.get("captured", ""),
        "published_at": datetime.now(timezone.utc).isoformat(),
    }


if __name__ == "__main__":
    perpl_params_view_flow()
