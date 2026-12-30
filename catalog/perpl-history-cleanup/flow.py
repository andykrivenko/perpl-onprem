"""Уборка истории прогонов Prefect.

Причина появления потока: история прогонов росла без предела — расписания
плодят прогоны, а штатного срока хранения у самостоятельно размещённого
сервера Prefect нет (срок хранения есть только у облачных тарифов). Журнал
стека держит срок хранения вызовов, у истории планировщика своего срока не
было, и база сервера росла молча.

Поток удаляет прогоны, завершившиеся раньше срока, через клиент Prefect
(read_flow_runs и delete_flow_run — документированный интерфейс), а не прямыми
запросами к базе: сервер остаётся единственным писателем своей базы.

Отбор вынесен в чистую функцию select_expired: она не знает ни клиента, ни
сети и проверяется тестом на простых записях.
"""
import datetime

from prefect import flow, get_run_logger

TERMINAL = ("COMPLETED", "FAILED", "CANCELLED", "CRASHED")
DEFAULT_DAYS = 14


def state_type(run):
    """Тип состояния прогона строкой: у клиента это перечисление."""
    state = getattr(run, "state", None)
    if isinstance(state, str):
        return state
    t = getattr(state, "type", None)
    if t is None:
        return ""
    return str(getattr(t, "value", t))


def end_time(run):
    """Время завершения прогона; без зоны считается временем UTC."""
    t = getattr(run, "end_time", None)
    if not isinstance(t, datetime.datetime):
        return None
    if t.tzinfo is None:
        return t.replace(tzinfo=datetime.timezone.utc)
    return t


def select_expired(runs, cutoff):
    """Прогоны, которые пора удалить: завершены, в терминальном состоянии, раньше срока."""
    out = []
    for run in runs or []:
        if state_type(run) not in TERMINAL:
            continue
        t = end_time(run)
        if t is None or t >= cutoff:
            continue
        out.append(run)
    return out


@flow(name="perpl-history-cleanup")
async def perpl_history_cleanup(days: int = DEFAULT_DAYS, limit: int = 500):
    """Удалить завершённые прогоны старше срока и вернуть счётчики."""
    log = get_run_logger()
    if days < 1 or days > 3650:
        log.error("срок хранения истории вне допустимых границ: " + str(days))
        raise ValueError("срок хранения истории должен быть от 1 до 3650 дней")
    if limit < 1 or limit > 5000:
        log.error("предел выборки вне допустимых границ: " + str(limit))
        raise ValueError("предел выборки должен быть от 1 до 5000")
    cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)

    from prefect.client.orchestration import get_client

    deleted = 0
    failed = []
    considered = 0
    async with get_client() as client:
        runs = await client.read_flow_runs(limit=limit)
        considered = len(runs)
        for run in select_expired(runs, cutoff):
            try:
                await client.delete_flow_run(run.id)
                deleted += 1
            except Exception as e:
                failed.append(str(run.id))
                log.warning("прогон " + str(run.id) + " не удалён: " + e.__class__.__name__)
    log.info("история: просмотрено " + str(considered) + ", удалено " + str(deleted)
             + ", отказов " + str(len(failed)) + ", срок " + str(days) + " дней")
    if failed:
        raise RuntimeError("часть прогонов не удалена: " + str(len(failed)))
    return {"considered": considered, "deleted": deleted, "failed": failed, "days": days}
