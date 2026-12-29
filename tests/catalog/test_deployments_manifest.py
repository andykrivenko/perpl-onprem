"""Манифест развёртываний: загрузчик находит объявленную функцию каждого потока.

Причина появления файла — долг 5 плана доводки: задача cred-scan была снята с
расписания, потому что загрузчик не находил объявленную функцию, и она не
отработала ни разу. Проверка держит два слоя. Статический разбирает исходник
через ast и не импортирует модули: часть потока тянет winreg и рассчитана
только на узел Windows. Динамический прогоняет настоящий загрузчик Prefect по
строке entrypoint для cred-scan, у которого импорт безопасен, и сверяет имя
потока с именем развёртывания.
"""
import ast
import re

import pytest

pytestmark = pytest.mark.unit

MANIFEST = "prefect.yaml"
ENTRYPOINT = re.compile(r"^    entrypoint: (\S+?):(\w+)$", re.MULTILINE)


def entrypoints(text):
    pairs = ENTRYPOINT.findall(text)
    assert pairs, "в манифесте нет ни одной строки entrypoint"
    return pairs


def test_every_entrypoint_declares_its_function(repo_root):
    """Имя функции из манифеста объявлено в файле потока."""
    pairs = entrypoints((repo_root / MANIFEST).read_text(encoding="utf-8"))
    assert len(pairs) >= 5
    missing = []
    for rel, name in pairs:
        path = repo_root / rel
        if not path.is_file():
            missing.append(rel + ": файла нет")
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        declared = {n.name for n in ast.walk(tree)
                    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        if name not in declared:
            missing.append(rel + ": нет функции " + name)
    assert not missing, "загрузчик не найдёт объявленную функцию: " + "; ".join(missing)


def test_cred_scan_entrypoint_loads_through_prefect():
    """Настоящий загрузчик Prefect разрешает entrypoint cred-scan."""
    from prefect.flows import load_flow_from_entrypoint

    flow = load_flow_from_entrypoint("catalog/cred-scan/flow.py:cred_scan_flow")
    assert flow.name == "cred-scan"


def test_schedule_loader_finds_cred_scan(repo_root):
    """Загрузчик расписаний находит поток по имени задачи, а не по числу потоков."""
    import importlib.util
    import sys
    from prefect.flows import Flow

    path = repo_root / "catalog" / "cred-scan" / "flow.py"
    spec = importlib.util.spec_from_file_location("gate_schedule_cred_scan", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
        flows = [v for v in vars(module).values() if isinstance(v, Flow)]
        assert [f.name for f in flows] == ["cred-scan"]
    finally:
        sys.modules.pop(spec.name, None)
