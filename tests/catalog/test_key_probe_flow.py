"""perpl-key-probe: поток оформлен по образцу соседей, скриптовый вход не тронут.

Модуль читается как текст, а не импортируется: он тянет winreg и рассчитан на
узел Windows, поэтому импорт сломал бы прогон на другой платформе. Проверки
держат ровно то, ради чего модуль переведён в поток: декоратор с именем,
обёртка над main(), прежний режим --child и запись деплоймента в манифесте.
"""
import pytest
from pathlib import Path

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
FLOW = REPO / "catalog" / "perpl-key-probe" / "flow.py"
MANIFEST = REPO / "prefect.yaml"


def test_flow_decorator_and_name():
    text = FLOW.read_text(encoding="utf-8")
    assert text.count('@flow(name="perpl-key-probe")') == 1
    assert "from prefect import flow" in text


def test_wrapper_calls_main():
    lines = FLOW.read_text(encoding="utf-8").splitlines()
    idx = lines.index('@flow(name="perpl-key-probe")')
    assert lines[idx + 1] == "def perpl_key_probe_flow():"
    assert lines[idx + 2] == "    main()"


def test_script_entry_unchanged():
    text = FLOW.read_text(encoding="utf-8")
    assert 'if __name__ == "__main__":\n    child() if "--child" in sys.argv else main()\n' in text


def test_manifest_has_deployment():
    text = MANIFEST.read_text(encoding="utf-8")
    assert "  - name: perpl-key-probe\n" in text
    assert "entrypoint: catalog/perpl-key-probe/flow.py:perpl_key_probe_flow\n" in text
    assert "#   perpl-asdoctor, perpl-engsvc, perpl-filehash, perpl-key-probe," not in text


# --- D92: профиль службы хранилища берётся из ProfileList по SID -------------
#
# Прежний зашитый C:\Users\pplx_svc — догадка: Windows держит фактический
# каталог профиля в ProfileList, а повторная установка даёт суффиксное имя
# (pplx_svc.FOK-AI), и зашитый путь после переустановки смотрит в старый
# профиль (урок D9). Проверки держат поведение service_profile: выбор SID по
# имени службы, разворачивание значения и честный откат на профиль процесса с
# отметкой источника, когда записи нет.

import ast
import json
import os
import types


class _RegKey:
    def __init__(self, values):
        self.values = values

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def _fake_winreg(entries):
    """Подставной winreg: только то, чем пользуется service_profile."""
    module = types.SimpleNamespace()
    module.HKEY_LOCAL_MACHINE = "HKLM"

    def open_key(hive, path):
        if path not in entries:
            raise OSError(2, "key absent")
        return _RegKey(entries[path])

    def query_value(key, name):
        return (key.values[name], 1)

    module.OpenKey = open_key
    module.QueryValueEx = query_value
    return module


def _service_profile(registry, state_file):
    """Выполнить service_profile из потока с подставным winreg.

    Импортировать модуль нельзя (winreg и prefect, платформа не Windows),
    поэтому из разбора берутся только константы и сама функция, а зависимости
    подставляются: проверяется настоящее тело функции, а не копия.
    """
    tree = ast.parse(FLOW.read_text(encoding="utf-8"))
    body = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "service_profile":
            body.append(node)
        elif isinstance(node, ast.Assign):
            names = [t.id for t in node.targets if isinstance(t, ast.Name)]
            if {"NODE_PROFILE", "PROFILELIST", "SERVICE"} & set(names):
                body.append(node)
    namespace = {"json": json, "os": os, "winreg": registry}
    exec(compile(ast.Module(body=body, type_ignores=[]), str(FLOW), "exec"), namespace)
    return namespace["service_profile"](state_file=str(state_file))


def _node_profile(path):
    path.write_text(json.dumps({
        "service_map": [
            {"service_name": "AgentSecretsKeychain", "account_sid": "S-1-5-18"},
            {"service_name": "AgentSecretsApi", "account_sid": "S-1-5-21-1-2-3-1001"},
        ],
    }), encoding="utf-8")
    return path


def _profile_key(sid):
    return "SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\ProfileList\\" + sid


def test_profile_comes_from_profilelist_by_service_sid(tmp_path):
    # Служб в профиле узла несколько, и учётки у них разные: нужен SID именно
    # AgentSecretsApi, потому что её учётка владеет сессией хранилища.
    state = _node_profile(tmp_path / "perpl-profil-uzla.json")
    registry = {
        _profile_key("S-1-5-18"): {"ProfileImagePath": "C:\\Windows\\system32\\config\\systemprofile"},
        _profile_key("S-1-5-21-1-2-3-1001"): {"ProfileImagePath": "C:\\Users\\pplx_svc.FOK-AI"},
    }
    path, source = _service_profile(_fake_winreg(registry), state)
    assert source == "profilelist"
    assert path == "C:\\Users\\pplx_svc.FOK-AI", "взят профиль не той службы: " + path


def test_profile_path_is_expanded(tmp_path, monkeypatch):
    # ProfileImagePath бывает REG_EXPAND_SZ: без разворачивания путь остаётся
    # строкой с переменной и каталога не существует.
    monkeypatch.setenv("PERPL_TEST_HOME", "/srv/home")
    state = _node_profile(tmp_path / "perpl-profil-uzla.json")
    registry = {_profile_key("S-1-5-21-1-2-3-1001"):
                {"ProfileImagePath": "${PERPL_TEST_HOME}/profile-of-service"}}
    path, source = _service_profile(_fake_winreg(registry), state)
    assert (path, source) == ("/srv/home/profile-of-service", "profilelist")


def test_missing_service_entry_uses_process_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", "C:\\Users\\current")
    state = tmp_path / "perpl-profil-uzla.json"
    state.write_text(json.dumps({"service_map": [
        {"service_name": "AgentSecretsKeychain", "account_sid": "S-1-5-18"},
    ]}), encoding="utf-8")
    path, source = _service_profile(_fake_winreg({}), state)
    assert (path, source) == ("C:\\Users\\current", "process")


def test_missing_state_file_uses_process_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", "C:\\Users\\current")
    path, source = _service_profile(_fake_winreg({}), tmp_path / "absent.json")
    assert (path, source) == ("C:\\Users\\current", "process")


def test_absent_registry_key_uses_process_profile(tmp_path, monkeypatch):
    # Запись профиля узла есть, а ключа в ProfileList нет: подставлять путь
    # наугад нельзя, остаётся профиль процесса с отметкой источника.
    monkeypatch.setenv("USERPROFILE", "C:\\Users\\current")
    state = _node_profile(tmp_path / "perpl-profil-uzla.json")
    path, source = _service_profile(_fake_winreg({}), state)
    assert (path, source) == ("C:\\Users\\current", "process")


def test_broken_state_file_uses_process_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", "C:\\Users\\current")
    state = tmp_path / "perpl-profil-uzla.json"
    state.write_text("{не json", encoding="utf-8")
    path, source = _service_profile(_fake_winreg({}), state)
    assert (path, source) == ("C:\\Users\\current", "process")


def test_flow_reports_where_the_profile_came_from():
    # Источник профиля печатается в отчёте пробы: profilelist — путь из
    # ProfileList, process — записи нет и взят профиль процесса. Молча
    # подставленный профиль скрыл бы, что SID не нашёлся.
    text = FLOW.read_text(encoding="utf-8")
    assert 'NODE_PROFILE = r"C:\\Perpl_onprem\\state\\perpl-profil-uzla.json"' in text
    assert 'PROFILELIST = r"SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\ProfileList"' in text
    assert 'SERVICE = "AgentSecretsApi"' in text
    assert "SVC, PROFILE_SOURCE = service_profile()" in text
    assert 'print("PROFILE_SOURCE " + PROFILE_SOURCE + " " + SVC)' in text
    assert 'SVC = r"C:\\Users\\pplx_svc"' not in text, "зашитый профиль остался"
