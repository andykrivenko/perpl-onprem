"""Сторож ворот CI: файл тестов не должен оставаться вне прогонов молча.

Правило нуля пропусков: каждый файл вида tests/**/test_*.py либо попадает в
ворота, либо отнесён к законному перечню integration/quality. Попаданием в
ворота считается одно из двух: файл лежит в области сбора шага с меткой unit
или его имя перечислено в воркфлоу явным списком.

Проверка статическая: разбираются pytest.ini, воркфлоу .github/workflows и
метки в самих файлах тестов. Тесты не запускаются, поведение не проверяется,
поэтому проверка дешёвая и годится для каждого прогона.

Живой повод: на 4139948 шесть корневых файлов на 56 тестов не исполнялись в
CI ни разу. Пять были без метки, а test_narrow_rights с меткой unit не попадал
в область сбора, потому что шаг с меткой ограничен testpaths=tests/catalog.
"""

from __future__ import annotations

import ast
import re
import shlex
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
LEVELS = ("unit", "integration", "quality")
PYTEST_CMDS = ("python -m pytest", "python3 -m pytest", "pytest ")
# Служебная обвязка перед командой в строке воркфлоу: элемент списка YAML,
# ключ run и присваивание переменной оболочки. Всё остальное — не команда.
CMD_LEAD = re.compile(r"^(?:-\s+|run:\s+|\$\w+\s*=\s*)*")


def _mark_names(node: ast.AST) -> set[str]:
    """Имена меток вида pytest.mark.<level> внутри узла."""
    names: set[str] = set()
    for child in ast.walk(node):
        if not isinstance(child, ast.Attribute) or child.attr not in LEVELS:
            continue
        inner = child.value
        if isinstance(inner, ast.Attribute) and inner.attr == "mark":
            names.add(child.attr)
    return names


def _file_marks(path: Path) -> dict[str, set[str]]:
    """Метки файла: module — модульные, tests — по каждому тесту отдельно."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    module: set[str] = set()
    tests: dict[str, set[str]] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "pytestmark":
                    module |= _mark_names(node.value)
        funcs = []
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            funcs = [node]
        elif isinstance(node, ast.ClassDef):
            funcs = [n for n in node.body
                     if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        for func in funcs:
            if not func.name.startswith("test"):
                continue
            marks: set[str] = set()
            for dec in func.decorator_list:
                marks |= _mark_names(dec)
            tests[f"{node.name}.{func.name}" if isinstance(node, ast.ClassDef) else func.name] = marks
    return {"module": module, "tests": tests}


def _test_count(marks: dict[str, set[str]]) -> int:
    return len(marks["tests"])


def _has(marks: dict[str, set[str]], level: str) -> bool:
    if level in marks["module"]:
        return True
    return any(level in test_marks for test_marks in marks["tests"].values())


def _testpaths() -> list[str]:
    ini = REPO / "pytest.ini"
    for line in ini.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() == "testpaths":
            return [part.strip() for part in value.split() if part.strip()]
    return []


def _commands_in_text(text: str) -> list[list[str]]:
    """Аргументы команд pytest из текста воркфлоу."""
    commands: list[list[str]] = []
    for line in text.splitlines():
        rest = CMD_LEAD.sub("", line.strip())
        for prefix in PYTEST_CMDS:
            if rest.startswith(prefix):
                commands.append(shlex.split(rest))
                break
    return commands


def _gate_commands() -> list[list[str]]:
    """Аргументы всех команд pytest из воркфлоу."""
    commands: list[list[str]] = []
    for wf in sorted((REPO / ".github" / "workflows").glob("*.yml")):
        commands.extend(_commands_in_text(wf.read_text(encoding="utf-8")))
    return commands


def _gates() -> tuple[set[str], list[tuple[list[Path], str]]]:
    """Явный список файлов и шаги с меткой: (области сбора, выражение)."""
    explicit: set[str] = set()
    marked: list[tuple[list[Path], str]] = []
    default_scope = [REPO / path for path in _testpaths()]
    for args in _gate_commands():
        paths: list[Path] = []
        marker = ""
        index = 0
        while index < len(args):
            token = args[index]
            if token in ("-m", "--markers") and index + 1 < len(args):
                marker = args[index + 1]
                index += 2
                continue
            if token.endswith(".py"):
                candidate = (REPO / token).resolve()
                explicit.add(str(candidate.relative_to(REPO)))
                paths.append(candidate)
            index += 1
        if marker:
            marked.append((paths or default_scope, marker))
    return explicit, marked


def _test_files() -> list[Path]:
    return sorted((REPO / "tests").rglob("test_*.py"))


def test_workflow_has_parseable_gates():
    """Разбор конфигурации обязан что-то найти: пустой разбор не зелёный."""
    explicit, marked = _gates()
    assert explicit, "в воркфлоу не найден явный список файлов тестов"
    assert any("unit" in expr for _, expr in marked), "в воркфлоу не найден шаг с меткой unit"
    assert _testpaths(), "в pytest.ini не найден testpaths"


def test_every_test_file_is_gated_or_excluded():
    """Каждый файл тестов либо в воротах, либо законно вне их по меткам."""
    explicit, marked = _gates()
    uncovered: list[str] = []
    for path in _test_files():
        rel = str(path.relative_to(REPO))
        marks = _file_marks(path)
        if rel in explicit:
            continue
        in_scope = False
        for scope, expression in marked:
            if "unit" not in expression:
                continue
            for root in scope:
                root = root.resolve()
                if path.resolve() == root or root in path.resolve().parents:
                    in_scope = True
        if in_scope and _has(marks, "unit"):
            continue
        if not _has(marks, "unit") and (_has(marks, "integration") or _has(marks, "quality")):
            continue
        uncovered.append(f"{rel} ({_test_count(marks)} тестовых функций)")
    assert not uncovered, (
        "файлы тестов вне ворот CI и вне перечня integration/quality: "
        + "; ".join(uncovered)
    )

def test_command_lines_only_are_parsed():
    """Строка с упоминанием pytest вне команды не разбирается и не роняет сторож."""
    text = "\n".join([
        "python -m pytest tests/test_x.py -q",
        'if ($code -ne 0) { throw "pytest завершился с кодом $code" }',
        "run: pytest tests -m unit",
    ])
    assert _commands_in_text(text) == [
        ["python", "-m", "pytest", "tests/test_x.py", "-q"],
        ["pytest", "tests", "-m", "unit"],
    ]
