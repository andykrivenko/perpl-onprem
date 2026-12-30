"""perpl-limiter-watchdog: состояние под блокировкой и без стирания файла."""
import json
import os
import threading
import time

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def wd(load_module, stack_root, monkeypatch):
    module = load_module("perpl-limiter-watchdog")
    state = stack_root / "ops" / "limiter-watchdog-state.json"
    state.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(module, "STF", str(state))
    return module


@pytest.fixture
def state_file(wd):
    return wd.STF


def seed(path, cycles=0):
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps({"consecutive": 0, "cycles": cycles, "restores": ["2026-12-30T00:00:00Z"]}, indent=2))


def read_state(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.loads(f.read())


def test_a_reader_never_sees_the_state_erased(wd, state_file):
    seed(state_file)
    stop = threading.Event()
    seen = {"reads": 0, "empty": 0, "invalid": 0}

    def reader():
        while not stop.is_set():
            with open(state_file, "r", encoding="utf-8") as f:
                text = f.read()
            seen["reads"] += 1
            if text.strip() == "":
                seen["empty"] += 1
            try:
                json.loads(text)
            except Exception:
                seen["invalid"] += 1

    thread = threading.Thread(target=reader)
    thread.start()
    try:
        for i in range(300):
            wd.write_state_json(state_file, {"consecutive": 0, "cycles": i, "restores": ["2026-12-30T00:00:00Z"]})
    finally:
        stop.set()
        thread.join()
    assert seen["reads"] > 0
    assert seen["empty"] == 0
    assert seen["invalid"] == 0


def test_the_written_state_is_the_last_one_written(wd, state_file):
    seed(state_file)
    wd.write_state_json(state_file, {"consecutive": 2, "cycles": 7, "restores": []})
    st = read_state(state_file)
    assert st == {"consecutive": 2, "cycles": 7, "restores": []}


def test_two_writers_do_not_lose_cycles(wd, state_file):
    seed(state_file)
    errors = []

    def worker():
        try:
            for i in range(100):
                with wd.state_lock(state_file):
                    st = read_state(state_file)
                    st["cycles"] = int(st.get("cycles", 0)) + 1
                    wd.write_state_json(state_file, st)
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert read_state(state_file)["cycles"] == 200


def test_the_lock_holds_a_second_writer_out(wd, state_file):
    held = threading.Event()
    release = threading.Event()
    waited = {}

    def holder():
        with wd.state_lock(state_file):
            held.set()
            release.wait(5)

    def waiter():
        held.wait(5)
        start = time.monotonic()
        with wd.state_lock(state_file):
            waited["s"] = time.monotonic() - start

    first = threading.Thread(target=holder)
    second = threading.Thread(target=waiter)
    first.start()
    second.start()
    held.wait(5)
    time.sleep(0.2)
    release.set()
    first.join()
    second.join()
    assert waited["s"] >= 0.15


@pytest.mark.skipif(os.name == "nt", reason="проверка блокировки через fcntl")
def test_the_cycle_runs_under_the_lock(wd, state_file, monkeypatch):
    import fcntl

    seen = {}

    def fake_cycle():
        f = open(state_file + ".lock", "a+b")
        try:
            try:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                seen["free"] = True
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
            except OSError:
                seen["free"] = False
        finally:
            f.close()

    monkeypatch.setattr(wd, "_run_cycle", fake_cycle)
    wd.perpl_limiter_watchdog.fn()
    assert seen["free"] is False


def test_failed_service_restart_is_reported_and_reverted(wd, tmp_path, monkeypatch):
    """Отказ перезапуска службы не молчит: файл возвращается, причина в отчёте.

    Находка P4E 30.12.2026 (блокер 3): результат nssm restart не проверялся, и
    неудавшийся перезапуск выглядел как успешное восстановление.
    """
    root = tmp_path
    (root / "tools").mkdir()
    (root / "state" / "tmp").mkdir(parents=True)
    live = root / "tools" / "mcp-limit.js"
    live.write_text("// live\n", encoding="utf-8")
    src = root / "ops" / "copy.js"
    src.parent.mkdir()
    src.write_text("// good\n", encoding="utf-8")
    lg = root / "state" / "params" / "limiter-last-good.json"
    lg.parent.mkdir(parents=True)
    lg.write_text(json.dumps({"records": [{"source": "ops/copy.js", "sha256": "AA"}]}), encoding="utf-8")
    monkeypatch.setattr(wd, "ROOT", str(root))
    monkeypatch.setattr(wd, "LIVE", str(live))
    monkeypatch.setattr(wd, "LG", str(lg))
    monkeypatch.setattr(wd, "sha", lambda p: "AA")
    monkeypatch.setattr(wd, "syntax", lambda p: 0)
    monkeypatch.setattr(wd, "testport", lambda p: (True, "ok"))
    monkeypatch.setattr(wd, "nssm_restart", lambda: (1, "service not found"))
    verdict, detail = wd.do_restore(False, "20261230T000000Z")
    assert verdict == "restart_fail_reverted"
    assert "rc=1" in detail
    assert live.read_text(encoding="utf-8") == "// live\n"


def test_a_damaged_working_file_restores_from_the_state_copy(wd, tmp_path, monkeypatch):
    """Жёлтое F, П33: эталон — копия в state, а не сам рабочий файл.

    При ссылке эталона на tools/mcp-limit.js порча рабочего файла означала бы
    несовпадение хэша и восстановление не срабатывало бы: сторож ищет копию,
    сверяет её отпечаток с записью и только потом возвращает файл. Здесь рабочий
    файл испорчен, копия цела, и возврат обязан пройти из копии.
    """
    root = tmp_path
    (root / "tools").mkdir()
    (root / "state" / "tmp").mkdir(parents=True)
    (root / "state" / "ops").mkdir(parents=True)
    live = root / "tools" / "mcp-limit.js"
    live.write_text("// damaged working file\n", encoding="utf-8")
    copy = root / "state" / "ops" / "mcp-limit.last-good.js"
    copy.write_text("// good copy of the limiter\n", encoding="utf-8")
    good_sha = wd.sha(str(copy))
    assert good_sha != wd.sha(str(live)), "файлы обязаны различаться, иначе тест ничего не проверяет"
    lg = root / "state" / "params" / "limiter-last-good.json"
    lg.parent.mkdir(parents=True)
    lg.write_text(
        json.dumps({"records": [{"source": "state/ops/mcp-limit.last-good.js", "sha256": good_sha}]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(wd, "ROOT", str(root))
    monkeypatch.setattr(wd, "LIVE", str(live))
    monkeypatch.setattr(wd, "LG", str(lg))
    monkeypatch.setattr(wd, "syntax", lambda p: 0)
    monkeypatch.setattr(wd, "testport", lambda p: (True, "ok"))
    monkeypatch.setattr(wd, "nssm_restart", lambda: (0, ""))
    # Уборка резервной копии идёт через cmd /c del: на сборочной машине POSIX
    # такого файла нет, поэтому вызов подменяется — проверяется возврат файла,
    # а не уборка.
    monkeypatch.setattr(wd.subprocess, "run", lambda *a, **k: type("R", (), {"returncode": 0})())
    monkeypatch.setattr(
        wd,
        "http",
        lambda method, url, body=None, timeout=4, ua="perpl-watchdog-1": (
            (200, json.dumps({"ok": True, "policy_mode": "none"}))
            if url.endswith("/__limit/health")
            else (401, json.dumps({"error": {"code": 401}}))
        ),
    )
    verdict, detail = wd.do_restore(False, "20261230T000000Z")
    assert verdict == "restore_applied", detail
    assert live.read_text(encoding="utf-8") == "// good copy of the limiter\n", (
        "рабочий файл возвращён из копии эталона"
    )
    assert detail == "mcp-limit.last-good.js", detail


def test_a_tampered_copy_is_not_used_for_restore(wd, tmp_path, monkeypatch):
    """Копия сверяется по хэшу: подменённый эталон восстановлением не становится."""
    root = tmp_path
    (root / "tools").mkdir()
    (root / "state" / "tmp").mkdir(parents=True)
    (root / "state" / "ops").mkdir(parents=True)
    live = root / "tools" / "mcp-limit.js"
    live.write_text("// damaged working file\n", encoding="utf-8")
    copy = root / "state" / "ops" / "mcp-limit.last-good.js"
    copy.write_text("// good copy of the limiter\n", encoding="utf-8")
    lg = root / "state" / "params" / "limiter-last-good.json"
    lg.parent.mkdir(parents=True)
    lg.write_text(
        json.dumps({"records": [{"source": "state/ops/mcp-limit.last-good.js", "sha256": "AB" * 32}]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(wd, "ROOT", str(root))
    monkeypatch.setattr(wd, "LIVE", str(live))
    monkeypatch.setattr(wd, "LG", str(lg))
    verdict, detail = wd.do_restore(False, "20261230T000000Z")
    assert verdict == "no_verified_copy", (verdict, detail)
    assert live.read_text(encoding="utf-8") == "// damaged working file\n", (
        "без сверенной копии рабочий файл не трогается"
    )
