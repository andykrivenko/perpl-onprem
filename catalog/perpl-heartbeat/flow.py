import os, contextlib, datetime
from prefect import flow

# Файл состояния сердцебиения вынесен в константу модуля, чтобы проверка могла
# направить его во временный каталог и не трогать живой узел.
STATE = os.path.join(r"C:\Perpl_onprem", "state", "ops", "session-heartbeat.txt")
LOCK_SUFFIX = ".lock"


@contextlib.contextmanager
def state_lock(p):
    """Исключительная блокировка вокруг чтения-изменения-записи одного файла.

    Два запуска потока могут наложиться: расписание срабатывает, пока прошлый
    запуск ещё пишет. Без блокировки поздняя запись молча теряет то, что
    записала ранняя, а чтение во время стирания видит пустой файл и обнуляет
    цепочку предыдущих отметок. POSIX берёт flock, Windows msvcrt.locking —
    та же пара, что у журнала сессий.
    """
    lp = p + LOCK_SUFFIX
    d = os.path.dirname(lp)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    f = open(lp, "a+b")
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    finally:
        f.close()


def read_state(p):
    """Прочитать файл состояния; отсутствие файла — это пустое состояние."""
    if not os.path.isfile(p):
        return ""
    with open(p, "r") as f:
        return f.read()


def heartbeat_state(text):
    """Разобрать состояние: метка предыдущего запуска и строка agent."""
    prev = ""
    agent = "agent=unknown"
    for l in text.splitlines():
        if l.startswith("agent="):
            agent = l
        elif l.startswith("auto_prev="):
            pass
        elif l and not prev:
            prev = l.split(" ")[0]
    return prev, agent


def heartbeat_body(now, prev, agent):
    """Тело файла в прежнем формате: отметка, предыдущая отметка, agent."""
    return now + " working\nauto_prev=" + prev + "\n" + agent + "\n"


def write_state(p, text):
    """Заменить файл состояния за один шаг: читатель не увидит его стёртым.

    Запись идёт во временный файл рядом, сбрасывается на диск и подменяет
    целевой через os.replace, поэтому прежнее содержимое исчезает только
    вместе с появлением нового.
    """
    d = os.path.dirname(p)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    tmp = p + ".tmp-" + str(os.getpid())
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, p)


def heartbeat_update(now):
    """Один цикл сердцебиения под блокировкой: прочитать, собрать, записать."""
    with state_lock(STATE):
        prev, agent = heartbeat_state(read_state(STATE))
        body = heartbeat_body(now, prev, agent)
        write_state(STATE, body)
    return body


@flow(name="perpl-heartbeat")
def perpl_heartbeat():
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    body = heartbeat_update(now)
    print("HB_WRITE=" + repr(body))
