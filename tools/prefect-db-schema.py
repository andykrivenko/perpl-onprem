"""Снимок схемы базы планировщика Prefect.

Зачем: установщик обязан доказать, что база планировщика не пустая и стоит на
голове миграций, а не принять за доказательство ответ службы. Ответивший API
одинаково отвечает и на пустой базе, и на недоигранной миграции, поэтому схема
читается напрямую из файла базы.

Вывод — одна строка JSON:
    {"db": "<путь>", "exists": true, "tables": ["..."], "alembic_version": "..."}

Коды выхода:
    0 — файл прочитан, отчёт в stdout;
    2 — неверные аргументы;
    3 — файла базы нет (exists false, поле error);
    4 — файл есть, но база не читается (exists true, поле error).

Скрипт запускается интерпретатором окружения Prefect на узле и годен без
сторонних пакетов: только стандартная библиотека.
"""
import json
import os
import sqlite3
import sys


def report(path):
    """Прочитать схему базы и вернуть словарь отчёта."""
    if not os.path.isfile(path):
        return {"db": path, "exists": False, "error": "missing"}, 3
    try:
        con = sqlite3.connect(path, timeout=10)
        try:
            rows = con.execute(
                "select name from sqlite_master where type = 'table' and name not like 'sqlite_%' order by name"
            ).fetchall()
            tables = [str(r[0]) for r in rows]
            version = None
            if "alembic_version" in tables:
                vrow = con.execute("select version_num from alembic_version").fetchone()
                version = None if vrow is None else str(vrow[0])
        finally:
            con.close()
    except sqlite3.Error as e:
        return {"db": path, "exists": True, "error": "unreadable: " + str(e)}, 4
    return {"db": path, "exists": True, "tables": tables, "alembic_version": version}, 0


def main(argv):
    if len(argv) != 2:
        sys.stderr.write("usage: prefect-db-schema.py <path to prefect.db>\n")
        return 2
    doc, code = report(argv[1])
    sys.stdout.write(json.dumps(doc, ensure_ascii=False) + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
