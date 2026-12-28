"""Минимальный контракт каждого модуля каталога: flow.py разбирается Python.

Проверка статическая, код модулей не выполняется.
"""
import ast
import warnings
from pathlib import Path

import pytest

CATALOG = Path(__file__).resolve().parents[2] / "catalog"
# Известный долг: модули сломаны синтаксически. После починки xfail_strict
# потребует убрать имя отсюда.
BROKEN = {"perpl-chain1", "perpl-t5c"}


def _params() -> list:
    params = []
    for path in sorted(CATALOG.glob("*/flow.py")):
        name = path.parent.name
        marks = [pytest.mark.xfail(raises=SyntaxError, reason="синтаксис сломан")] if name in BROKEN else []
        params.append(pytest.param(path, id=name, marks=marks))
    return params


@pytest.mark.unit
@pytest.mark.parametrize("path", _params())
def test_flow_parses(path):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        ast.parse(path.read_bytes(), filename=str(path))
