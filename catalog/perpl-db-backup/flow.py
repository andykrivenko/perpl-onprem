"""Резервная копия базы хранилища AgentSecrets.

Причина появления потока: в prefect.yaml не было ни одной задачи резервного
копирования, а база AgentSecrets — единственное место, где лежат ключи стека.
Живая практика узла laptop_2 описана в tools/as_backup.ps1: pg_dump в
state\\backups, проверка оглавления через pg_restore -l и хранение последних
семи копий. Здесь то же поведение выражено потоком планировщика, чтобы узел
FOK получал копию без задачи планировщика Windows и без ручного запуска.

Значения секретов не печатаются и в журнал прогона не попадают: пароль базы
передаётся только окружению дочернего процесса pg_dump, а в отчёт уходят имя
файла, его размер, код возврата и число снятых оглавлений.
"""
import datetime
import os
import subprocess

from prefect import flow, get_run_logger

ROOT = r"C:\Perpl_onprem"
ENV_FILE = os.path.join(ROOT, "releases", "as-server-src", "agentsecrets-server-main", ".env")
PG_DUMP = os.path.join(ROOT, "releases", "pgsql", "bin", "pg_dump.exe")
PG_RESTORE = os.path.join(ROOT, "releases", "pgsql", "bin", "pg_restore.exe")
BACKUP_DIR = os.path.join(ROOT, "state", "backups")
SCHEMA = os.path.join(ROOT, "state", "params", "schema.json")
BASELINE = os.path.join(ROOT, "state", "params", "baseline.json")
DEFAULT_KEEP = 7
MIN_TOC_LINES = 100
KEY_SUFFIX = ".encryption_key"


def parse_env(text):
    """Разобрать файл .env в словарь: KEY=VALUE, кавычки снимаются."""
    out = {}
    for line in (text or "").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        key, value = s.split("=", 1)
        key = key.strip()
        if not key:
            continue
        out[key] = value.strip().strip('"').strip("'")
    return out


def backup_name(now):
    """Имя файла копии по дате: as-ГГГГММДД.dump, как в живой практике узла."""
    return "as-" + now.strftime("%Y%m%d") + ".dump"


def retention_keep(schema, baseline, default=DEFAULT_KEEP):
    """Сколько копий держать: значение из baseline, иначе значение по умолчанию.

    Возвращается пара (число, источник). Источник нужен отчёту: «default» значит,
    что параметров узла нет и взято документированное умолчание, а не что кто-то
    задал семь копий.
    """
    try:
        node = (schema or {}).get("properties", {}).get("retention", {}).get("properties", {}).get("db_backup_copies")
        value = (baseline or {}).get("retention", {}).get("db_backup_copies")
    except AttributeError:
        return default, "error"
    if node is None or value is None:
        return default, "absent"
    if not isinstance(value, int) or isinstance(value, bool):
        return default, "invalid"
    if not isinstance(node, dict) or node.get("type", "integer") != "integer":
        return default, "invalid"
    if value < int(node.get("minimum", 1)) or value > int(node.get("maximum", 365)):
        return default, "invalid"
    return value, "baseline"


def prune_plan(entries, keep):
    """Какие файлы копий удалить: entries — пары (имя, время изменения).

    Остаются `keep` самых свежих, остальные попадают в список на удаление.
    Возвращается список имён, порядок — от старых к новым.
    """
    ordered = sorted(entries, key=lambda e: (e[1], e[0]))
    if keep < 0:
        keep = 0
    drop = ordered[:max(0, len(ordered) - keep)]
    return [name for name, _ in drop]


def dump_command(host, port, user, database, target):
    """Аргументы pg_dump. Пароля среди них нет: он уходит окружением процесса."""
    return [PG_DUMP, "-h", host, "-p", port, "-U", user, "-d", database, "-Fc", "-f", target]


def _child_env(password):
    """Окружение pg_dump: системное плюс пароль, только для этого процесса."""
    env = dict(os.environ)
    env["PGPASSWORD"] = password
    return env


def _read_json(path):
    import json

    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _run(cmd, password, timeout=3600):
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace",
                       timeout=timeout, env=_child_env(password))
    return r.returncode, (r.stdout or ""), (r.stderr or "")


@flow(name="perpl-db-backup")
def perpl_db_backup(keep: int = 0):
    """Снять копию базы хранилища, проверить оглавление и убрать лишние копии."""
    log = get_run_logger()
    if not os.path.isfile(ENV_FILE):
        log.error("нет файла настроек базы хранилища: " + ENV_FILE)
        raise RuntimeError("файл .env хранилища не найден: " + ENV_FILE)
    with open(ENV_FILE, "r", encoding="utf-8", errors="replace") as f:
        cfg = parse_env(f.read())
    user = cfg.get("POSTGRES_USER", "")
    database = cfg.get("POSTGRES_DB", "")
    password = cfg.get("POSTGRES_PASSWORD", "")
    if not user or not database or not password:
        missing = [n for n, v in (("POSTGRES_USER", user), ("POSTGRES_DB", database),
                                 ("POSTGRES_PASSWORD", password)) if not v]
        log.error("в настройках базы нет обязательных значений: " + ", ".join(missing))
        raise RuntimeError("настройки базы неполные: " + ", ".join(missing))
    # Ключ шифрования хранилища идёт в копию рядом с дампом: строками базы
    # зашифрованы секреты, и дамп без ключа нерасшифровывается. Отсутствие ключа
    # в настройках — именованный отказ, а не копия без него.
    encryption_key = cfg.get("ENCRYPTION_KEY", "")
    if not encryption_key:
        log.error("в настройках базы нет ключа шифрования: ENCRYPTION_KEY")
        raise RuntimeError("в настройках нет ENCRYPTION_KEY: копия секретов без ключа нерасшифровывается")
    if not os.path.isfile(PG_DUMP):
        log.error("нет pg_dump: " + PG_DUMP)
        raise RuntimeError("pg_dump не найден: " + PG_DUMP)

    planned_keep, keep_src = retention_keep(_read_json(SCHEMA), _read_json(BASELINE))
    if keep and keep > 0:
        planned_keep, keep_src = keep, "argument"

    os.makedirs(BACKUP_DIR, exist_ok=True)
    now = datetime.datetime.now()
    target = os.path.join(BACKUP_DIR, backup_name(now))
    port = cfg.get("POSTGRES_PORT", "5432") or "5432"
    host = cfg.get("POSTGRES_HOST", "127.0.0.1") or "127.0.0.1"
    cmd = dump_command(host, port, user, database, target)
    rc, out, err = _run(cmd, password)
    size = os.path.getsize(target) if os.path.isfile(target) else 0
    if rc != 0:
        log.error("pg_dump вернул " + str(rc) + ", размер файла " + str(size))
        raise RuntimeError("pg_dump вернул " + str(rc))
    if size <= 0:
        log.error("копия пустая: " + target)
        raise RuntimeError("копия пустая: " + target)
    key_target = target + KEY_SUFFIX
    with open(key_target, "w", encoding="ascii") as f:
        f.write(encryption_key + "\n")
    key_size = os.path.getsize(key_target) if os.path.isfile(key_target) else 0
    if key_size <= 0:
        log.error("файл ключа копии не записан: " + key_target)
        raise RuntimeError("файл ключа копии не записан: " + key_target)

    toc = 0
    if os.path.isfile(PG_RESTORE):
        trc, tout, terr = _run([PG_RESTORE, "-l", target], password, timeout=900)
        toc = len([l for l in (tout or "").splitlines() if l.strip()])
        if trc != 0:
            log.error("pg_restore -l вернул " + str(trc) + ": оглавление копии не читается")
            raise RuntimeError("оглавление копии не читается: pg_restore вернул " + str(trc))
        if toc < MIN_TOC_LINES:
            log.error("оглавление копии короткое: строк " + str(toc) + ", ожидалось не меньше " + str(MIN_TOC_LINES))
            raise RuntimeError("оглавление копии короткое: " + str(toc))
    else:
        log.warning("pg_restore не найден: оглавление копии не проверялось")

    entries = []
    for name in os.listdir(BACKUP_DIR):
        if not name.endswith(".dump"):
            continue
        full = os.path.join(BACKUP_DIR, name)
        try:
            entries.append((name, os.path.getmtime(full)))
        except OSError:
            continue
    removed = []
    for name in prune_plan(entries, planned_keep):
        try:
            os.remove(os.path.join(BACKUP_DIR, name))
            removed.append(name)
        except OSError as e:
            log.warning("не удалось удалить старую копию " + name + ": " + str(e))
    removed_keys = []
    for name in os.listdir(BACKUP_DIR):
        if not name.endswith(KEY_SUFFIX):
            continue
        dump_name = name[:-len(KEY_SUFFIX)]
        if os.path.isfile(os.path.join(BACKUP_DIR, dump_name)):
            continue
        try:
            os.remove(os.path.join(BACKUP_DIR, name))
            removed_keys.append(name)
        except OSError as e:
            log.warning("не удалось удалить файл ключа без копии " + name + ": " + str(e))
    log.info("копия " + os.path.basename(target) + ": размер " + str(size) + ", строк оглавления "
             + str(toc) + ", хранить " + str(planned_keep) + " (источник " + keep_src + "), удалено "
             + str(len(removed)))
    log.info("ключ копии рядом с дампом: " + os.path.basename(key_target) + ", размер "
             + str(key_size) + ", убрано файлов ключей без копий " + str(len(removed_keys)))
    return {"status": "ok", "file": target, "size": size, "toc_lines": toc,
            "keep": planned_keep, "keep_source": keep_src, "removed": removed,
            "encryption_key": key_target, "encryption_key_size": key_size,
            "removed_keys": removed_keys}
