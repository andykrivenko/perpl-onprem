"""perpl-history-cleanup: отбор просроченных прогонов истории Prefect.

Причина файла: срок хранения у истории планировщика появился впервые, и ошибка
отбора опасна с двух сторон — удалить живой прогон или не удалить старый.
Отбор вынесен в чистую функцию, поэтому проверяется на простых записях без
сервера и без сети; границы срока и предела выборки проверяются отдельно.
"""
import asyncio
import datetime

import pytest

pytestmark = pytest.mark.unit


class State:
    """Состояние прогона как у клиента Prefect: поле type и перечисление в нём."""

    def __init__(self, value):
        self.type = StateType(value)


class StateType:
    def __init__(self, value):
        self.value = value


class Run:
    def __init__(self, rid, state, end):
        self.id = rid
        self.state = state
        self.end_time = end


@pytest.fixture
def cleanup(load_module, stack_root):
    return load_module("perpl-history-cleanup")


def utc(y, m, d):
    return datetime.datetime(y, m, d, tzinfo=datetime.timezone.utc)


def test_state_type_reads_the_enum_value(cleanup):
    assert cleanup.state_type(Run("1", State("COMPLETED"), None)) == "COMPLETED"
    assert cleanup.state_type(Run("1", "FAILED", None)) == "FAILED"
    assert cleanup.state_type(Run("1", None, None)) == ""


def test_end_time_treats_naive_time_as_utc(cleanup):
    naive = datetime.datetime(2026, 12, 1, 3, 0)
    assert cleanup.end_time(Run("1", None, naive)) == datetime.datetime(
        2026, 12, 1, 3, 0, tzinfo=datetime.timezone.utc)
    assert cleanup.end_time(Run("1", None, None)) is None
    assert cleanup.end_time(Run("1", None, "2026-12-01")) is None


def test_select_expired_takes_only_finished_and_old(cleanup):
    cutoff = utc(2026, 12, 20)
    runs = [
        Run("old-completed", State("COMPLETED"), utc(2026, 12, 1)),
        Run("old-failed", State("FAILED"), utc(2026, 12, 2)),
        Run("old-crashed", State("CRASHED"), utc(2026, 12, 3)),
        Run("old-cancelled", State("CANCELLED"), utc(2026, 12, 4)),
        Run("fresh", State("COMPLETED"), utc(2026, 12, 25)),
        Run("running", State("RUNNING"), utc(2026, 12, 1)),
        Run("scheduled", State("SCHEDULED"), utc(2026, 12, 1)),
        Run("no-end", State("COMPLETED"), None),
        Run("on-cutoff", State("COMPLETED"), cutoff),
    ]
    picked = [r.id for r in cleanup.select_expired(runs, cutoff)]
    assert picked == ["old-completed", "old-failed", "old-crashed", "old-cancelled"]


def test_select_expired_handles_an_empty_history(cleanup):
    assert cleanup.select_expired([], utc(2026, 12, 20)) == []
    assert cleanup.select_expired(None, utc(2026, 12, 20)) == []


def test_flow_is_named_after_the_deployment(cleanup):
    assert cleanup.perpl_history_cleanup.name == "perpl-history-cleanup"


def test_zero_days_is_rejected_before_any_deletion(cleanup):
    from prefect.logging import disable_run_logger

    with disable_run_logger():
        with pytest.raises(ValueError, match="от 1 до 3650"):
            asyncio.run(cleanup.perpl_history_cleanup.fn(0))
        with pytest.raises(ValueError, match="от 1 до 3650"):
            asyncio.run(cleanup.perpl_history_cleanup.fn(3651))
        with pytest.raises(ValueError, match="от 1 до 5000"):
            asyncio.run(cleanup.perpl_history_cleanup.fn(14, 0))


def test_pages_are_read_until_exhausted(cleanup):
    # Находка аудита CODE 3: сервер Prefect 3.9.8 отдаёт не больше 200 записей за
    # выборку и на 500 отвечает 422, поэтому история читается страницами.
    class Client:
        def __init__(self, pages):
            self.pages = list(pages)
            self.calls = []

        async def read_flow_runs(self, limit=None, offset=0):
            self.calls.append((limit, offset))
            return self.pages.pop(0) if self.pages else []

    client = Client([[1, 2, 3], [4, 5, 6], [7]])
    assert asyncio.run(cleanup.read_all_flow_runs(client, 3)) == [1, 2, 3, 4, 5, 6, 7]
    assert client.calls == [(3, 0), (3, 3), (3, 6)]


def test_full_last_page_stops_on_the_empty_one(cleanup):
    # Ровное число страниц: обход останавливается на пустой странице, а не
    # зацикливается на последней полной.
    class Client:
        def __init__(self, pages):
            self.pages = list(pages)
            self.calls = []

        async def read_flow_runs(self, limit=None, offset=0):
            self.calls.append((limit, offset))
            return self.pages.pop(0) if self.pages else []

    client = Client([[1, 2], [3, 4], []])
    assert asyncio.run(cleanup.read_all_flow_runs(client, 2)) == [1, 2, 3, 4]
    assert len(client.calls) == 3


def test_page_limit_never_exceeds_the_server_limit(cleanup):
    import inspect

    assert cleanup.SERVER_MAX_LIMIT == 200
    default = inspect.signature(cleanup.perpl_history_cleanup.fn).parameters["limit"].default
    assert default == cleanup.SERVER_MAX_LIMIT
    with open(cleanup.__file__, "r", encoding="utf-8") as f:
        text = f.read()
    assert "limit > SERVER_MAX_LIMIT" in text
    assert "read_flow_runs(limit=page_limit, offset=offset)" in text
    assert "read_flow_runs(limit=limit)" not in text
