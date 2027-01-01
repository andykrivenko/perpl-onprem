"""Манифест развёртываний и состояние постоянного сервера Prefect.

Нужен установщику и приёмке: шаг регистрации обязан доказать, что на постоянном
сервере лежит ровно то, что объявлено манифестом, а приёмка окна 8.2 — что у
периодических задач есть расписания и что пул обслуживает живой работник.
Своего разбора YAML и своих запросов к базе инструмент не пишет: манифест
читается готовой библиотекой PyYAML, состояние сервера — клиентом Prefect
(документированный интерфейс prefect.client.orchestration). Поэтому разбор
состояния сервера не зависит от формата таблиц командной строки.

Подкоманды:
    snapshot <prefect.yaml>   манифест в плоском виде (нужен только PyYAML)
    registered                развёртывания на сервере (нужен клиент Prefect)
    pool <NAME>               пул работы и его работники
    delete --names a,b        удалить развёртывания по именам (откат шага);
                              --except c,d оставляет названные имена

Без подкоманды первый аргумент считается путём манифеста: так инструмент
работает и как простая проверка файла. Печать — JSON одной строкой.

Коды возврата: 0 — успех, 2 — файла нет, 3 — нет PyYAML, 4 — файл не разобран,
5 — в манифесте нет деплойментов, 6 — нет клиента Prefect, 7 — сервер не
ответил или ответил отказом, 8 — неверные аргументы.
"""
import json
import sys

COMMANDS = ("snapshot", "registered", "pool", "delete")


def extract(doc):
    """Список деплойментов манифеста в плоском виде для сверки."""
    out = []
    items = doc.get("deployments") if isinstance(doc, dict) else None
    for d in items or []:
        if not isinstance(d, dict):
            continue
        pool = d.get("work_pool") or {}
        schedules = d.get("schedules") or []
        cron = []
        for s in schedules:
            if isinstance(s, dict) and s.get("cron"):
                cron.append(str(s.get("cron")))
        out.append({
            "name": str(d.get("name") or ""),
            "entrypoint": str(d.get("entrypoint") or ""),
            "pool": str(pool.get("name") or "") if isinstance(pool, dict) else "",
            "schedules": len(schedules),
            "cron": cron,
        })
    return out


def summarise(doc):
    rows = extract(doc)
    return {"count": len(rows), "deployments": rows}


def schedule_crons(schedules):
    """Расписания развёртывания в виде списка: cron как есть, интервал в секундах."""
    out = []
    for s in schedules or []:
        sch = getattr(s, "schedule", None)
        if sch is None:
            continue
        cron = getattr(sch, "cron", None)
        if cron:
            out.append({"cron": str(cron)})
            continue
        interval = getattr(sch, "interval", None)
        if interval is not None:
            out.append({"interval": int(interval)})
    return out


def deployment_rows(deployments):
    """Развёртывания сервера в том же плоском виде, что и манифест."""
    out = []
    for d in deployments or []:
        out.append({
            "name": str(getattr(d, "name", "") or ""),
            "flow": str(getattr(d, "flow_name", "") or ""),
            "pool": str(getattr(d, "work_pool_name", "") or ""),
            "paused": bool(getattr(d, "paused", False)),
            "schedules": schedule_crons(getattr(d, "schedules", None)),
        })
    return out


def _fail(message, code):
    sys.stderr.write(message + "\n")
    return code


def load_manifest(path):
    """Манифест из файла: (данные, код возврата, текст отказа)."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        return None, 2, "не читается " + path + ": " + str(e)
    try:
        import yaml
    except ImportError:
        return None, 3, "нет PyYAML в окружении: разбор манифеста невозможен"
    try:
        doc = yaml.safe_load(text)
    except Exception as e:
        return None, 4, "манифест не разобран: " + e.__class__.__name__ + ": " + str(e)[:200]
    summary = summarise(doc)
    if summary["count"] == 0:
        return None, 5, "в манифесте нет ни одного деплоймента: " + path
    return summary, 0, ""


def _client_module():
    try:
        from prefect.client.orchestration import get_client
    except Exception:
        return None
    return get_client


def command_snapshot(argv):
    if len(argv) < 2:
        return _fail("usage: prefect-deployments.py snapshot <prefect.yaml>", 8)
    summary, code, message = load_manifest(argv[1])
    if code != 0:
        return _fail(message, code)
    sys.stdout.write(json.dumps(summary, ensure_ascii=False) + "\n")
    return 0


# Сервер Prefect 3.9.8 отвечает 422 на limit больше 200 (дефект D59): запрос с
# пределом 500 ломал registered, delete и ворота W82-12. Поэтому страницы по
# 200 и offset до короткой страницы.
_PAGE_SIZE = 200


async def read_deployments_paged(client):
    """Все развёртывания сервера постранично, с пределом страницы 200."""
    out = []
    offset = 0
    while True:
        # Первая страница запрашивается так же, как раньше: без offset. Дальше
        # offset растёт на размер страницы.
        if offset == 0:
            page = list(await client.read_deployments(limit=_PAGE_SIZE) or [])
        else:
            page = list(await client.read_deployments(limit=_PAGE_SIZE, offset=offset) or [])
        out.extend(page)
        if len(page) < _PAGE_SIZE:
            return out
        offset += len(page)


async def registered_rows():
    get_client = _client_module()
    async with get_client() as client:
        return await read_deployments_paged(client)


def command_registered(argv):
    import asyncio

    if _client_module() is None:
        return _fail("нет клиента Prefect в этом окружении: команда запускается питоном venv Prefect", 6)
    try:
        deployments = asyncio.run(registered_rows())
    except Exception as e:
        return _fail("сервер не отдал список развёртываний: " + e.__class__.__name__ + ": " + str(e)[:200], 7)
    rows = deployment_rows(deployments)
    sys.stdout.write(json.dumps({"count": len(rows), "deployments": rows}, ensure_ascii=False) + "\n")
    return 0


def _is_not_found(e):
    """Отсутствие пула на сервере, без зависимости от класса исключения Prefect."""
    return any(cls.__name__ == "ObjectNotFound" for cls in type(e).__mro__)


async def pool_state(name):
    """Состояние пула как JSON. Отсутствие пула — это данные, а не отказ (D58).

    Шаг 08 решает по этому ответу, создавать пул или нет: читать его текстовой
    таблицей CLI нельзя, при ширине 80 имя обрезается.
    """
    get_client = _client_module()
    async with get_client() as client:
        try:
            pool = await client.read_work_pool(name)
        except Exception as e:
            if _is_not_found(e):
                return {
                    "name": name,
                    "exists": False,
                    "type": "",
                    "is_paused": False,
                    "workers": [],
                }
            raise
        workers = await client.read_workers_for_work_pool(name)
        out_workers = []
        for w in workers or []:
            out_workers.append({
                "name": str(getattr(w, "name", "") or ""),
                "status": str(getattr(w, "status", "") or ""),
                "last_heartbeat_time": str(getattr(w, "last_heartbeat_time", "") or ""),
            })
        return {
            "name": str(getattr(pool, "name", name) or name),
            "exists": True,
            "type": str(getattr(pool, "type", "") or ""),
            "is_paused": bool(getattr(pool, "is_paused", False)),
            "workers": out_workers,
        }


def command_pool(argv):
    import asyncio

    if len(argv) < 2:
        return _fail("usage: prefect-deployments.py pool <NAME>", 8)
    if _client_module() is None:
        return _fail("нет клиента Prefect в этом окружении: команда запускается питоном venv Prefect", 6)
    try:
        state = asyncio.run(pool_state(argv[1]))
    except Exception as e:
        return _fail("пул " + argv[1] + " не прочитан: " + e.__class__.__name__ + ": " + str(e)[:200], 7)
    sys.stdout.write(json.dumps(state, ensure_ascii=False) + "\n")
    return 0


async def delete_by_names(client, names, except_names=None):
    """Удалить развёртывания по именам: (удалённые, отсутствующие, пропущенные).

    Имена из except_names не трогаются: так откат шага установки удаляет только
    то, что добавил сам, и не сносит развёртывания, жившие на сервере до него.
    Имя, которого на сервере нет, попадает в absent и отказом не считается:
    откат обязан проходить и после того, как регистрация упала на середине.
    """
    keep = [str(n) for n in (except_names or [])]
    deployments = await read_deployments_paged(client)
    index = {}
    for d in deployments or []:
        index.setdefault(str(getattr(d, "name", "") or ""), d)
    deleted = []
    absent = []
    skipped = []
    for name in names:
        if name in keep:
            skipped.append(name)
            continue
        d = index.get(name)
        if d is None:
            absent.append(name)
            continue
        await client.delete_deployment(deployment_id=d.id)
        deleted.append(name)
    return deleted, absent, skipped


def command_delete(argv):
    import asyncio

    names = []
    keep = []
    i = 1
    while i < len(argv):
        if argv[i] == "--names" and i + 1 < len(argv):
            names += [n.strip() for n in argv[i + 1].split(",") if n.strip()]
            i += 2
            continue
        if argv[i] == "--except" and i + 1 < len(argv):
            keep += [n.strip() for n in argv[i + 1].split(",") if n.strip()]
            i += 2
            continue
        names.append(argv[i].strip())
        i += 1
    names = [n for n in names if n]
    if not names:
        return _fail("usage: prefect-deployments.py delete --names a,b [--except c,d]", 8)
    if _client_module() is None:
        return _fail("нет клиента Prefect в этом окружении: команда запускается питоном venv Prefect", 6)

    async def run():
        get_client = _client_module()
        async with get_client() as client:
            return await delete_by_names(client, names, keep)

    try:
        deleted, absent, skipped = asyncio.run(run())
    except Exception as e:
        return _fail("удаление развёртываний не выполнено: " + e.__class__.__name__ + ": " + str(e)[:200], 7)
    sys.stdout.write(json.dumps({"deleted": deleted, "absent": absent, "skipped": skipped},
                                ensure_ascii=False) + "\n")
    return 0


def main(argv):
    if len(argv) < 2:
        return _fail("usage: prefect-deployments.py <snapshot|registered|pool|delete> ...", 8)
    if argv[1] == "snapshot":
        return command_snapshot(argv[1:])
    if argv[1] == "registered":
        return command_registered(argv[1:])
    if argv[1] == "pool":
        return command_pool(argv[1:])
    if argv[1] == "delete":
        return command_delete(argv[1:])
    return command_snapshot(argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
