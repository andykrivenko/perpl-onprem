"""perpl-heartbeat: состояние пишется под блокировкой и без стирания файла."""
import threading
import time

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


def test_body_keeps_the_previous_shape(hb):
    body = hb.heartbeat_body("2026-12-30T00:00:00Z", "", "agent=unknown")
    assert body == "2026-12-30T00:00:00Z working\nauto_prev=\nagent=unknown\n"


def test_first_run_writes_the_unknown_agent(hb, state_file):
    body = hb.heartbeat_update("2026-12-30T00:00:00Z")
    assert body == "2026-12-30T00:00:00Z working\nauto_prev=\nagent=unknown\n"
    with open(state_file, "r") as f:
        assert f.read() == body


def test_second_run_keeps_the_agent_and_the_previous_mark(hb, state_file):
    with open(state_file, "w") as f:
        f.write("2026-12-30T00:00:00Z working\nauto_prev=\nagent=agent=probe\n")
    body = hb.heartbeat_update("2026-12-30T00:10:00Z")
    assert "auto_prev=2026-12-30T00:00:00Z" in body
    assert body.endswith("agent=agent=probe\n")


def test_a_reader_never_sees_the_state_erased(hb, state_file):
    hb.heartbeat_update("2026-12-30T00:00:00Z")
    stop = threading.Event()
    seen = {"reads": 0, "empty": 0, "without_agent": 0}

    def reader():
        while not stop.is_set():
            with open(state_file, "r") as f:
                text = f.read()
            seen["reads"] += 1
            if text == "":
                seen["empty"] += 1
            elif "agent=" not in text:
                seen["without_agent"] += 1

    thread = threading.Thread(target=reader)
    thread.start()
    try:
        for i in range(300):
            hb.heartbeat_update("2026-12-30T00:%02d:00Z" % (i % 60))
    finally:
        stop.set()
        thread.join()
    assert seen["reads"] > 0
    assert seen["empty"] == 0
    assert seen["without_agent"] == 0


def test_two_writers_do_not_lose_the_agent_line(hb, state_file):
    with open(state_file, "w") as f:
        f.write("2026-12-30T00:00:00Z working\nauto_prev=\nagent=agent=probe\n")
    errors = []

    def worker(n):
        try:
            for i in range(50):
                hb.heartbeat_update("2026-12-30T01:%02d:%02dZ" % (n, i))
                time.sleep(0.001)
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=worker, args=(n,)) for n in (0, 1)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    with open(state_file, "r") as f:
        text = f.read()
    assert "agent=agent=probe" in text
    assert text.endswith("\n")


def test_the_lock_holds_a_second_writer_out(hb, state_file):
    held = threading.Event()
    release = threading.Event()
    waited = {}

    def holder():
        with hb.state_lock(state_file):
            held.set()
            release.wait(5)

    def waiter():
        held.wait(5)
        start = time.monotonic()
        with hb.state_lock(state_file):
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
