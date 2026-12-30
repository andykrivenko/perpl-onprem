"""Живые адреса FOK живут только на узле в state/ops, а не в репозитории.

Пункт П8 аудита P4E 30.12.2026: репозиторий стека публичный, поэтому внешний
адрес узла и адреса ngrok-туннелей не публикуются файлами репозитория. В
документах на месте значения стоит указание на место хранения — файлы узла в
`state/ops`, а инструмент проверки публичного входа читает адрес из
`state\\ops\\fok-public-endpoint.txt` и без файла отказывает понятным текстом.

Проверка статическая: она читает текстовые файлы репозитория и ищет четыре
значения, которые убраны этим пунктом. Значения собираются из частей, чтобы
сам тест не стал ещё одной копией адреса.
"""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

SKIP_DIRS = {".git", "dist", "node_modules", "__pycache__", ".pytest_cache"}
SKIP_SUFFIXES = {".zip", ".png", ".jpg", ".jpeg", ".gif", ".pyc", ".exe", ".dll"}

REMOVED_VALUES = [
    "217." + "27.132.250",
    "0.tcp." + "eu.ngrok.io:19915",
    "2.tcp." + "eu.ngrok.io:19896",
    "7.tcp." + "eu.ngrok.io:14332",
]


def iter_text_files():
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(ROOT).parts):
            continue
        if path.suffix.lower() in SKIP_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        yield path, text


def test_removed_addresses_are_absent():
    hits = []
    for path, text in iter_text_files():
        for value in REMOVED_VALUES:
            if value in text:
                hits.append(f"{path.relative_to(ROOT).as_posix()}: {value}")
    assert hits == [], "адрес вернулся в репозиторий: " + ", ".join(hits)


def test_drill_reads_public_address_from_node_state():
    script = (ROOT / "tools" / "drill-perpl-tunnel.ps1").read_text(encoding="utf-8")
    assert "state\\ops\\fok-public-endpoint.txt" in script, (
        "проверка публичного входа обязана брать адрес из файла узла state\\ops"
    )
    assert "Invoke-WebRequest -Uri (Get-PublicUrl)" in script, (
        "проверка публичного входа обязана идти по адресу из файла узла, а не по литералу"
    )
    assert "PUBLIC ENDPOINT MISSING" in script and "PUBLIC ENDPOINT EMPTY" in script, (
        "без файла адреса проверка обязана отказывать понятным текстом"
    )
