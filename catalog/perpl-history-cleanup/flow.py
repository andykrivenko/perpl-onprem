r"""Уборка истории прогонов Prefect.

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

Чтение идёт страницами до исчерпания истории, и это не перестраховка: сервер
Prefect 3.9.8 ограничивает предел одной выборки. Проверено по исходникам
установленного на узле сервера 30.12.2026:
releases\prefect-venv\Lib\site-packages\prefect\server\api\dependencies.py,
строка 128 `default_limit = PREFECT_SERVER_API_DEFAULT_LIMIT.value()`, строка 136
`if limit > default_limit:`, а само значение — prefect\settings\models\server\api.py,
строки 40-41 `default_limit: int = Field(` / `default=200,`. На превышение сервер
отвечает 422: dependencies.py, строки 137-140, `raise HTTPException(`,
`status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,`,
`detail=f"Invalid limit: must be less than or equal to {default_limit}."`. Поэтому
запрос на 500 прогонов одной выборкой падал на первом же запуске, а история
оставалась неубранной. Страницы собираются целиком до первого удаления: удаление
внутри обхода сдвигало бы смещение и часть прогонов оставалась непросмотренной.
"""
import datetime

from prefect import flow, get_run_logger

TERMINAL = ("COMPLETED", "FAILED", "CANCELLED", "CRASHED")
DEFAULT_DAYS = 14
# Предел одной выборки сервера Prefect 3.9.8: 200 (исходники сервера и строка
# ответа 422 названы в шапке модуля). Больше сервер не отдаёт, поэтому предел
# страницы и предел параметра потока — одно и то же число.
SERVER_MAX_LIMIT = 200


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


async def read_all_flow_runs(client, page_limit):
    """Прочитать всю историю страницами по page_limit до исчерпания.

    Клиент отдаёт не больше page_limit записей за вызов, а сервер не принимает
    предел выше 200, поэтому история читается страницами со смещением, пока
    очередная страница не окажется неполной. Список собирается целиком до
    первого удаления: удаление внутри обхода сдвигает смещение.
    """
    runs = []
    offset = 0
    while True:
        page = await client.read_flow_runs(limit=page_limit, offset=offset)
        page = list(page or [])
        runs.extend(page)
        if len(page) < page_limit:
            return runs
        offset += len(page)


@flow(name="perpl-history-cleanup")
async def perpl_history_cleanup(days: int = DEFAULT_DAYS, limit: int = SERVER_MAX_LIMIT):
    """Удалить завершённые прогоны старше срока и вернуть счётчики."""
    log = get_run_logger()
    if days < 1 or days > 3650:
        log.error("срок хранения истории вне допустимых границ: " + str(days))
        raise ValueError("срок хранения истории должен быть от 1 до 3650 дней")
    if limit < 1 or limit > 5000:
        log.error("предел выборки вне допустимых границ: " + str(limit))
        raise ValueError("предел выборки должен быть от 1 до 5000")
    # Запрошенный предел — это сколько прогонов брать за одну страницу; сервер
    # больше 200 не отдаёт, поэтому страница сужается до его предела, а чтение
    # идёт страницами до исчерпания истории. Сужение видно в журнале: молча
    # подменять число, которое назвал вызывающий, нельзя.
    page_limit = limit
    if page_limit > SERVER_MAX_LIMIT:
        log.info("предел выборки " + str(limit) + " выше предела сервера "
                 + str(SERVER_MAX_LIMIT) + ": страница читается по " + str(SERVER_MAX_LIMIT))
        page_limit = SERVER_MAX_LIMIT
    cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)

    from prefect.client.orchestration import get_client

    deleted = 0
    failed = []
    considered = 0
    async with get_client() as client:
        runs = await read_all_flow_runs(client, page_limit)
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
