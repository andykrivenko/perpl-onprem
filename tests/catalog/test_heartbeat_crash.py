"""perpl-heartbeat: падение потока не теряет предыдущую метку живости.

Сценарий a1 поведенческого стенда: поток живости упал с кодом выхода 1 между
записью временного файла и подменой основного. Проверка воспроизводит ровно это
— подменяет os.replace отказом в отдельном процессе, — и смотрит, что осталось
на диске и что делает следующий запуск.
"""
import glob
import subprocess
import sys

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def hb(load_module, stack_root, monkeypatch):
    module = load_module("perpl-heartbeat")
    state = stack_root / "ops" / "session-heartbeat.txt"
    state.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(module, "STATE", str(state))
    return module


@pytest.fixture
def state_file(hb):
    return hb.STATE


def crash_before_replace(flow_path, state_path):
    """Отдельный процесс: падает до подмены файла, как упавший поток."""
    code = (
        "import importlib.util, sys\n"
        "flow_path, state_path = sys.argv[1], sys.argv[2]\n"
        "spec = importlib.util.spec_from_file_location('hb_under_test', flow_path)\n"
        "m = importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(m)\n"
        "m.STATE = state_path\n"
        "def boom(src, dst):\n"
        "    raise RuntimeError('crash before replace')\n"
        "m.os.replace = boom\n"
        "m.heartbeat_update('2026-12-30T00:10:00Z')\n"
    )
    return subprocess.run([sys.executable, "-c", code, str(flow_path), str(state_path)],
                          capture_output=True, text=True)


def test_a_crash_before_the_replace_keeps_the_previous_mark(hb, state_file, repo_root):
    before = "2026-12-30T00:00:00Z working\nauto_prev=\nagent=agent=probe\n"
    with open(state_file, "w") as f:
        f.write(before)
    run = crash_before_replace(repo_root / "catalog" / "perpl-heartbeat" / "flow.py", state_file)
    assert run.returncode == 1, run.stderr
    assert "crash before replace" in run.stderr
    with open(state_file, "r") as f:
        assert f.read() == before
    assert len(glob.glob(state_file + ".tmp-*")) == 1
    body = hb.heartbeat_update("2026-12-30T00:20:00Z")
    assert "auto_prev=2026-12-30T00:00:00Z" in body
    assert body.endswith("agent=agent=probe\n")


def test_a_leftover_temp_file_does_not_break_the_next_run(hb, state_file):
    before = "2026-12-30T00:00:00Z working\nauto_prev=\nagent=agent=probe\n"
    with open(state_file, "w") as f:
        f.write(before)
    leftover = state_file + ".tmp-99999"
    with open(leftover, "w") as f:
        f.write("half written")
    body = hb.heartbeat_update("2026-12-30T00:30:00Z")
    assert "auto_prev=2026-12-30T00:00:00Z" in body
    assert body.endswith("agent=agent=probe\n")
    with open(state_file, "r") as f:
        assert f.read() == body
    with open(leftover, "r") as f:
        assert f.read() == "half written"
