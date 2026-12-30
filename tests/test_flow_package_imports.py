"""Поток из пакета грузится без подстановки: его импорты разрешаются в пакете.

Аудит P4E 30.12.2026, пункты 4 и 5. Поток `catalog/perpl-installer/flow.py`
импортировал пакет `installer`, которого в zip нет: аудитор получил
ModuleNotFoundError на временной копии пакета. Поток числился рабочим, потому что
проверялся в репозитории, где `installer/` лежит рядом.

Правило, которое держат эти проверки: каждый поток, объявленный рабочим в
`build/fok-core-flows.json`, импортирует только то, что есть в распакованном
пакете, — стандартную библиотеку, объявленные сторонние пакеты и файлы своего
каталога. Проверка статическая: она разбирает исходники потоков и состав
каталога, ничего не запускает. Живая загрузка с
`load_flow_from_entrypoint(..., use_placeholder_flow=False)` требует Windows:
`perpl-key-probe` импортирует winreg, `perpl-guardcheck` зовёт sc.exe.

Та же проверка держит пункты 6, 7 и 13 аудита: ни одно сообщение установщика не
ссылается на файл пакета установщика, которого в пакете нет, а документы
`README.md` и `instructions/OWNER-STEPS.md` одинаково называют вход с чистой
машины.
"""

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORE_FLOWS = ROOT / "build" / "fok-core-flows.json"
CATALOG = ROOT / "catalog"
PREFECT_YAML = ROOT / "prefect.yaml"
INSTALLER = ROOT / "installer" / "fok"
README = ROOT / "README.md"
OWNER_STEPS = ROOT / "instructions" / "OWNER-STEPS.md"

# Сторонние пакеты, которые поток вправе импортировать: они стоят на узле и в
# окружении прогона тестов. Список закрытый: новое имя — повод для решения, а не
# тихий проход.
THIRD_PARTY = {"prefect", "jsonschema", "pydantic"}

# Модули, которых на Linux физически нет, но которые есть в стандартной
# библиотеке Windows. Поток с ними грузится на узле и не грузится в прогоне на
# POSIX, поэтому живая загрузка здесь не делается.
WINDOWS_ONLY = {
    "winreg",
    "_winreg",
    "msvcrt",
    "win32api",
    "win32con",
    "winerror",
    "servicemanager",
    "pywintypes",
    "pythoncom",
    "win32service",
    "win32serviceutil",
    "win32event",
    "ntsecuritycon",
    "wmi",
}


def core_flows() -> list:
    data = json.loads(CORE_FLOWS.read_text(encoding="utf-8"))
    return list(data["core_catalog"])


def flow_module_names(flow_file: Path) -> set:
    """Верхние имена модулей, которые поток импортирует на верхнем уровне и в функциях."""
    tree = ast.parse(flow_file.read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                names.add(node.module.split(".")[0])
    return names


def test_every_core_flow_import_resolves_inside_the_package():
    """Пункт 5: поток грузится без заглушки, потому что его импорты есть в пакете."""
    problems = []
    for name in core_flows():
        flow_dir = CATALOG / name
        flow_file = flow_dir / "flow.py"
        assert flow_file.is_file(), "объявленный рабочим поток без flow.py: " + name
        for module in sorted(flow_module_names(flow_file)):
            if module == "__future__":
                continue
            if module in sys.stdlib_module_names or module in WINDOWS_ONLY:
                continue
            if module in THIRD_PARTY:
                continue
            # Соседний файл каталога едет в пакет вместе с потоком.
            if (flow_dir / (module + ".py")).is_file() or (flow_dir / module).is_dir():
                continue
            problems.append(name + ": " + module)
    assert not problems, "поток импортирует то, чего в пакете нет: " + "; ".join(problems)


def test_installer_flow_is_local_and_not_a_core_flow():
    """Пункт 4: поток установщика остаётся в репозитории и не едет рабочим."""
    data = json.loads(CORE_FLOWS.read_text(encoding="utf-8"))
    assert "perpl-installer" not in data["core_catalog"], "поток установщика не может быть рабочим"
    assert "perpl-installer" not in data["core_deployments"], "развёртывание потока установщика не объявляется"
    assert "perpl-installer" in data["local_catalog"], "поток обязан быть классифицирован как локальный"
    assert "perpl-installer" in data["decisions"], "локальный поток обязан нести записанное решение"
    assert (CATALOG / "perpl-installer" / "flow.py").is_file(), "поток остаётся в репозитории"


def test_no_local_flow_reaches_the_deployment_file():
    """Пункт 4: prefect.yaml площадки не объявляет локальный поток."""
    text = PREFECT_YAML.read_text(encoding="utf-8")
    assert "perpl-installer" not in text, "локальный поток не попадает в развёртывания площадки"


def message_lines():
    """Строки установщика, которые печатают сообщение владельцу."""
    files = [INSTALLER / "install-fok.ps1", INSTALLER / "common.psm1"]
    files += sorted((INSTALLER / "modules").glob("*.ps1"))
    marker = re.compile(r"Fail-BeforeStart|Write-Host|Write-Output|throw\s|Write-Warning")
    for path in files:
        for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
            if marker.search(line):
                yield path.name, number, line


def test_no_install_message_names_an_installer_module_the_package_lacks():
    """Пункты 6 и 13: сообщение не отправляет владельца к файлу, которого нет.

    Пакет установщика не несёт ни одного `installer/*.py`: сборщик их не кладёт.
    Поэтому любое упоминание такого файла в сообщении — ложный путь. Проверяются
    все сообщения установщика, а не одно известное место.
    """
    pattern = re.compile(r"installer[/\\][A-Za-z0-9_./\\-]+\.py")
    problems = []
    for name, number, line in message_lines():
        for match in pattern.finditer(line):
            problems.append(name + ":" + str(number) + " -> " + match.group(0))
    assert not problems, "сообщение ссылается на отсутствующий в пакете файл: " + "; ".join(problems)


def test_the_refusal_sentence_names_the_machine_variable_and_the_step():
    """Пункт 13: отказ говорит, что задать и что будет дальше."""
    sentence = " и запустите установку заново в новой сессии; шаг 07 перенесёт значение в хранилище узла"
    installer = (INSTALLER / "install-fok.ps1").read_text(encoding="utf-8-sig")
    common = (INSTALLER / "common.psm1").read_text(encoding="utf-8-sig")
    assert "Задайте машинную переменную " in installer and sentence in installer
    assert "Задайте машинную переменную " in common and sentence in common
    assert "installer/secrets.py" not in installer
    assert "installer/secrets.py" not in common


def test_readme_and_owner_steps_agree_on_the_clean_machine_entry():
    """Пункт 7: правда README — чистая машина идёт через bootstrap-fok.ps1."""
    readme = README.read_text(encoding="utf-8")
    steps = OWNER_STEPS.read_text(encoding="utf-8")
    for label, text in (("README.md", readme), ("OWNER-STEPS.md", steps)):
        assert "installer/fok/bootstrap-fok.ps1" in text, label + ": вход с чистой машины не назван"
        assert "bootstrap/bootstrap.ps1" in text, label + ": диагностический файл не назван"
        assert "laptop_2" in text, label + ": диагностический файл не привязан к узлу-образцу"
        assert "не вход для чистой машины" in text or "не используется" in text, (
            label + ": диагностический файл не отделён от входа"
        )
    # Владельца ведут загрузчиком, а не диагностикой образца.
    assert "powershell -ExecutionPolicy Bypass -File bootstrap-fok.ps1" in steps
    assert not re.search(r"Bypass -File\s+bootstrap[/\\]bootstrap\.ps1", steps), (
        "OWNER-STEPS ведёт владельца диагностикой узла-образца"
    )
