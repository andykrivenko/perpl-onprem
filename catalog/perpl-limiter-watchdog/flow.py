import os, json, time, calendar, hashlib, shutil, subprocess, urllib.request, urllib.error, contextlib, threading
# Имена взяты напрямую: имя http в этом файле занято функцией сетевого вызова,
# и обращение http.server внутри модуля попадало бы в неё.
from http.server import BaseHTTPRequestHandler as _BaseHandler, HTTPServer as _HTTPServer
from prefect import flow
ROOT = "C:/Perpl_onprem"
MAN = ROOT + "/state/params/limiter-watchdog-manifest.json"
LG = ROOT + "/state/params/limiter-last-good.json"
STF = ROOT + "/state/ops/limiter-watchdog-state.json"
JRN = ROOT + "/state/ops/limiter-watchdog.jsonl"
ALM = ROOT + "/state/ops/limiter-watchdog-alarm.txt"
DRY = ROOT + "/state/ops/watchdog-dryrun.flag"
LIVE = ROOT + "/tools/mcp-limit.js"
NODE = ROOT + "/releases/node/node-v22.24.0-win-x64/node.exe"
NSSM = ROOT + "/releases/nssm/nssm.exe"
POL = ROOT + "/state/params/access-policy.json"
TPOL = ROOT + "/state/tmp/watchdog-test-policy.json"
TACC = ROOT + "/state/tmp/watchdog-test-access.jsonl"
PING = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"})
@contextlib.contextmanager
def state_lock(p):
    """Исключительная блокировка вокруг одного цикла сторожа.

    Запуски могут наложиться: расписание срабатывает, пока прошлый цикл ещё
    идёт, и живой перезапуск может совпасть с расписанием. Без блокировки два
    цикла читают одно состояние, второй затирает то, что записал первый, а
    чтение во время стирания файла видит пустой или неполный JSON, ловит
    исключение и обнуляет счётчик отказов вместе со списком перезапусков —
    то есть теряется память анти-осцилляции, которая не даёт перезапускать
    лимитер слишком часто. POSIX берёт flock, Windows msvcrt.locking.
    """
    lp = p + ".lock"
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
def write_state_json(p, obj):
    """Заменить файл состояния за один шаг: читатель не увидит его пустым.

    Запись идёт во временный файл рядом, сбрасывается на диск и подменяет
    целевой через os.replace, поэтому прежние счётчики исчезают только
    вместе с появлением новых.
    """
    d = os.path.dirname(p)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    tmp = p + ".tmp-" + str(os.getpid())
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(json.dumps(obj, ensure_ascii=False, indent=2))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, p)
def esc(s):
    return str(s).encode("unicode_escape").decode("ascii")
def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest().upper()
def now_s():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
def ts_sec(s):
    try:
        return calendar.timegm(time.strptime(str(s), "%Y-%m-%dT%H:%M:%SZ"))
    except Exception:
        return 0
def http(method, url, body=None, timeout=4, ua="perpl-watchdog-1"):
    r = urllib.request.Request(url, data=(body.encode("utf-8") if body is not None else None), method=method)
    r.add_header("Content-Type", "application/json")
    r.add_header("User-Agent", ua)
    try:
        resp = urllib.request.urlopen(r, timeout=timeout)
        return resp.status, resp.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")
    except Exception as e:
        return 0, "EXC " + str(e)[:70]
def syntax(p):
    r = subprocess.run(NODE + " --check " + p, shell=True, capture_output=True)
    return r.returncode
def closed_ok(mode, fault, code, body):
    """Закрыт ли вход запросом без токена в этом режиме правил.

    Поручение архитектора 30.12.2026, пункт П30. Режим берётся из health
    ограничителя (поля policy_mode и policy_fault), а не угадывается по коду
    ответа: одна и та же цифра значит разное в разных режимах.

    1. Режим none (наблюдение): закрытость даёт отказ вообще — 401 от моста или
       403 от ограничителя. В наблюдении решения пишутся, но не применяются,
       поэтому отказ приходит от моста.
    2. Режим enforce и любой отказ правил (policy_fault): строго 403 с кодом
       -32003, отказ самого ограничителя. Мягкий ответ в этих режимах значит,
       что закрытость потеряна.
    3. Незнакомый режим без отказа правил — красный: классифицировать его
       нельзя, а тихое «наверное, наблюдение» пропустило бы открытый вход.

    Возвращается пара (годен, пояснение). Пояснение идёт в журнал и в текст
    отказа, чтобы разбор не гадал по одному коду ответа.
    """
    deny = (code == 403) and ("-32003" in str(body))
    tag = str(mode)
    if fault:
        tag = tag + "/" + str(fault)
    if fault or str(mode) == "enforce":
        return deny, tag + " deny" if deny else tag + " not_closed"
    if str(mode) == "none":
        ok = code in (401, 403)
        return ok, "none " + str(code) + ("" if ok else " not_closed")
    return False, tag + " mode_unknown " + str(code)
class StubUpstream:
    """Заглушка моста на тестовом порту: отвечает 401 на любой запрос.

    Нужна потому, что в режиме наблюдения ограничитель не отказывает сам:
    отказ приходит от моста. Без заглушки тестовый порт в режиме none видел бы
    ошибку соединения и объявлял бы закрытость непроверенной, хотя причина —
    отсутствие моста на стенде, а не открытый вход.
    """
    def __init__(self, port):
        self.port = port
        self.httpd = None
        self.thread = None
    def __enter__(self):
        def refuse(h, *a):
            # Отказ заглушки — тот же, что даёт мост без токена: 401.
            try:
                h.send_response(401)
                h.send_header("Content-Type", "application/json")
                h.end_headers()
                h.wfile.write(b'{"error":"stub bridge requires token"}')
            except Exception:
                pass
        handler = type("H", (_BaseHandler,), {
            "do_POST": refuse,
            "do_GET": refuse,
            "log_message": lambda *a, **k: None,
        })
        try:
            self.httpd = _HTTPServer(("127.0.0.1", self.port), handler)
        except OSError:
            # Порт занят — значит на нём уже кто-то слушает, и на живом узле это
            # настоящий мост. Заглушка тогда не нужна и не должна мешать пробе.
            self.httpd = None
            return self
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return self
    def __exit__(self, *a):
        try:
            self.httpd.shutdown()
            self.httpd.server_close()
        except Exception:
            pass
        return False
def health_mode(body):
    """Режим правил и отказ правил из тела health.

    Пустая строка означает «поля нет»: это не то же самое, что режим none.
    Отсутствие поля не превращается в наблюдение — иначе опечатка или старая
    версия ограничителя выглядели бы разрешённым режимом.
    """
    try:
        d = json.loads(body)
    except Exception:
        return "", ""
    if not isinstance(d, dict):
        return "", ""
    mode = d.get("policy_mode")
    fault = d.get("policy_fault")
    return ("" if mode is None else str(mode)), ("" if fault is None else str(fault))
def testport(src):
    try:
        pol = json.loads(open(POL, "r", encoding="utf-8").read())
        open(TPOL, "w", encoding="utf-8", newline="").write(json.dumps(pol, ensure_ascii=False, indent=2))
    except Exception as e:
        return False, "policy_copy_fail"
    for p in [TACC]:
        if os.path.isfile(p):
            os.remove(p)
    env = os.environ.copy()
    env["LIMIT_LISTEN"] = "8098"
    env["LIMIT_UPSTREAM_PORT"] = "8100"
    env["LIMIT_POLICY"] = TPOL
    env["LIMIT_ACCESS_JOURNAL"] = TACC
    env["LIMIT_MARK_JOURNAL"] = TACC
    # Заглушка моста на тестовом порту: в режиме наблюдения ограничитель не
    # отказывает сам, отказ приходит от моста. Если порт занят настоящим мостом,
    # заглушка не поднимается и проба идёт с живым мостом.
    stub = StubUpstream(8100)
    stub.__enter__()
    pr = None
    try:
        pr = subprocess.Popen([NODE, src], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        up = False
        for i in range(20):
            time.sleep(0.5)
            c, b = http("GET", "http://127.0.0.1:8098/__limit/health", None, 2)
            if c == 200:
                up = True
                break
        if not up:
            return False, "not_started"
        c1, b1 = http("GET", "http://127.0.0.1:8098/__limit/health", None, 3)
        pmode, pfault = health_mode(b1)
        c2, b2 = http("POST", "http://127.0.0.1:8098/mcp", PING, 4)
        okh = (c1 == 200)
        okd, dnote = closed_ok(pmode, pfault, c2, b2)
        return (okh and okd), "health=" + str(c1) + " deny=" + str(c2) + " mode=" + (pmode or "-") + " " + dnote
    finally:
        if pr is not None:
            pr.terminate()
            try:
                pr.wait(timeout=8)
            except Exception:
                pass
        stub.__exit__()
def pick_copy(lg):
    for r in reversed(lg.get("records", [])):
        src = ROOT + "/" + str(r.get("source"))
        if os.path.isfile(src) and sha(src) == str(r.get("sha256")):
            return src, r
    return None, None
def nssm_restart():
    # Результат перезапуска проверяется: NSSM отдаёт ненулевой код, когда служба
    # не перезапустилась, и молчаливый пропуск оставил бы ограничитель на старом
    # файле либо на новом без живой проверки. Находка аудита 30.12.2026.
    p = subprocess.run([NSSM, "restart", "perpl-limit"], capture_output=True)
    out = (p.stdout or b"") + (p.stderr or b"")
    return p.returncode, out.decode("utf-8", "replace").strip()
def do_restore(dry, stamp):
    lg = json.loads(open(LG, "r", encoding="utf-8").read())
    src, rec = pick_copy(lg)
    if src is None:
        return "no_verified_copy", ""
    # Кандидат готовится рядом с рабочим файлом, а не в state/tmp: ограничитель
    # подключает соседние модули (./bridge-plugin.js с его зависимостями,
    # ./delivery-fields.js, ./delivery-attempts.js) по своему каталогу, и копия в
    # state/tmp падала на первом же require, хотя проверку синтаксиса проходила.
    # Расширение .js сохраняется: node --check файлов без него не принимает.
    # Находка P4E 30.12.2026 (жёлтое F, П34).
    stage = os.path.dirname(LIVE) + "/mcp-limit.watchdog-cand-" + stamp + ".js"
    try:
        shutil.copy2(src, stage)
        if sha(stage) != str(rec.get("sha256")):
            return "stage_mismatch", os.path.basename(src)
        if syntax(stage) != 0:
            return "copy_syntax_fail", os.path.basename(src)
        okp, det = testport(stage)
        if not okp:
            return "test_port_fail:" + det, os.path.basename(src)
        if dry:
            return "dryrun_ok", os.path.basename(src) + " " + det
        bak = ROOT + "/tools/mcp-limit.js.bak-watchdog-" + stamp

        def drop_bak():
            """Убрать бэкап и назвать исход уборки: пустая строка — убран.

            Прежняя уборка шла через cmd /c del, а прямые слэши в пути del
            принимает за ключи: файл оставался в tools, и результат никто не
            проверял. Здесь удаление своим вызовом, а отказ уборки виден в
            подробностях, а не теряется. Находка P4E 30.12.2026.
            """
            try:
                os.remove(bak)
            except FileNotFoundError:
                return ""
            except OSError as e:
                return " backup_cleanup_failed:" + str(e)[:80]
            return ""

        def revert(code, detail):
            shutil.copy2(bak, LIVE)
            return code, detail + drop_bak()

        shutil.copy2(LIVE, bak)
        if sha(bak) != sha(LIVE):
            return "backup_fail", os.path.basename(bak) + drop_bak()
        shutil.copy2(stage, LIVE)
        if sha(LIVE) != str(rec.get("sha256")):
            return revert("copy_mismatch_reverted", os.path.basename(bak))
        if syntax(LIVE) != 0:
            return revert("syntax_fail_reverted", os.path.basename(bak))
        rc, nout = nssm_restart()
        if rc != 0:
            return revert("restart_fail_reverted", (os.path.basename(bak) + " rc=" + str(rc) + " " + nout)[:200])
        d = None
        for i in range(12):
            time.sleep(1)
            c, b = http("GET", "http://127.0.0.1:8099/__limit/health", None, 3)
            if c == 200:
                try:
                    d = json.loads(b)
                    break
                except Exception:
                    pass
        ua = "perpl-wdrestore-" + stamp
        c2, b2 = http("POST", "http://127.0.0.1:8099/mcp", PING, 5, ua)
        # Та же режимная проверка, что в цикле и в тестовом порту: после возврата
        # файла вход обязан быть закрыт так, как требует режим правил, а не так, как
        # случайно совпал код ответа.
        dmode = str(d.get("policy_mode") or "") if d is not None else ""
        dfault = str(d.get("policy_fault") or "") if d is not None else ""
        closed, dnote = closed_ok(dmode, dfault, c2, b2)
        good = (d is not None) and (d.get("ok") is True) and closed
        if not good:
            shutil.copy2(bak, LIVE)
            rc, nout = nssm_restart()
            if rc != 0:
                return "restore_failed_restart_failed", (os.path.basename(bak) + " rc=" + str(rc) + " " + nout + " " + dnote)[:200] + drop_bak()
            return "restore_failed_reverted", (os.path.basename(bak) + " " + dnote)[:200] + drop_bak()
        return "restore_applied", os.path.basename(src) + drop_bak()
    finally:
        # Кандидат убирается на любом исходе: в каталоге модулей он не должен
        # оставаться ни после пробы, ни после отказа, ни после возврата файла.
        try:
            os.remove(stage)
        except OSError:
            pass
def read_doc(path, what):
    """Прочитать документ цикла с проверкой наличия и разбора.

    Возвращает пару: документ и пустую строку либо причину отказа вида
    manifest_missing, manifest_unreadable, last_good_missing,
    last_good_unreadable. Причина машинная, а не текст трейса: по ней
    разбирают журнал и доклад, не гадая по стеку.

    Живой повод 30.12.2026: и манифест, и эталон читались без проверки, и
    пропажа любого из них давала трейс вместо названного отказа. Манифест
    кладёт установка, поэтому его отсутствие — отказ развёртывания, а не
    свойство цикла.
    """
    if not os.path.isfile(path):
        return None, what + "_missing"
    try:
        with open(path, "r", encoding="utf-8") as f:
            doc = json.loads(f.read())
    except Exception:
        return None, what + "_unreadable"
    if not isinstance(doc, dict):
        return None, what + "_unreadable"
    return doc, ""


def _run_cycle():
    man, man_err = read_doc(MAN, "manifest")
    if man_err:
        # Красный отказ с явным текстом вместо трейса: без манифеста цикл не
        # начинается, и владельцу нужен код отказа и путь, а не стек.
        reason = man_err + ": " + MAN
        print("RESULT fail " + man_err)
        raise RuntimeError("limiter watchdog refused: " + reason + ". Манифест создаётся установкой, модуль 09-limit, по шаблону config/limiter-watchdog-manifest.example.json.")
    st = {"consecutive": 0, "cycles": 0, "restores": []}
    if os.path.isfile(STF):
        try:
            st = json.loads(open(STF, "r", encoding="utf-8").read())
        except Exception:
            pass
    checks = []
    ok = True
    c1, b1 = http("GET", "http://127.0.0.1:8099/__limit/health", None, 4)
    h_ok = False
    mode = ""
    pmode = ""
    pfault = ""
    if c1 == 200:
        try:
            d = json.loads(b1)
            h_ok = (d.get("ok") is True) and ("mode" in d) and ("policy_mode" in d)
            mode = str(d.get("mode"))
            pmode, pfault = health_mode(b1)
        except Exception:
            h_ok = False
    checks.append({"id": "health", "status": c1, "ok": h_ok})
    if not h_ok:
        ok = False
    # Отказ правил — отказ цикла сам по себе, независимо от кодов ответов:
    # испорченный файл правил или незнакомый режим не должны прятаться за
    # цифрами, которые в этом режиме совпали случайно (пункт П30).
    pf_ok = (pfault == "")
    checks.append({"id": "policy_fault", "status": pfault, "ok": pf_ok})
    if not pf_ok:
        ok = False
    # Режимная проверка закрытости: в наблюдении закрытость даёт отказ вообще
    # (401 от моста или 403 от ограничителя), в проверке и при отказе правил —
    # строго 403 с кодом -32003.
    c2, b2 = http("POST", "http://127.0.0.1:8099/mcp", PING, 4)
    d_ok, d_note = closed_ok(pmode, pfault, c2, b2)
    checks.append({"id": "deny_path", "status": c2, "ok": d_ok, "mode": pmode, "note": d_note})
    if not d_ok:
        ok = False
    lsha = sha(LIVE)
    lg, lg_err = read_doc(LG, "last_good")
    if lg_err:
        # Первый цикл после установки: эталона ещё нет. Это состояние, а не
        # отказ: сверка помечается несостоявшейся, запись журнала и состояния
        # остаются, чтобы отсутствие эталона было видно в наблюдении.
        match = False
        match_note = lg_err + ": эталона ещё нет"
    else:
        match = any(str(r.get("sha256")) == lsha for r in lg.get("records", []))
        match_note = "" if match else "live_sha_not_in_last_good"
    st["consecutive"] = 0 if ok else int(st.get("consecutive", 0)) + 1
    st["cycles"] = int(st.get("cycles", 0)) + 1
    ts = now_s()
    action = "none"
    detail = ""
    thr = int(man.get("consecutive_failures_to_restore", 3))
    if (not ok) and st["consecutive"] >= thr:
        if man.get("restore_enabled") is not True:
            action = "alarm_only_restore_disabled"
        else:
            nowx = ts_sec(ts)
            rs = [t for t in st.get("restores", []) if ts_sec(t) > nowx - 3600]
            per15 = len([t for t in rs if ts_sec(t) > nowx - 900])
            if per15 >= 1 or len(rs) >= 2:
                action = "alarm_anti_oscillation"
            else:
                dry = os.path.isfile(DRY)
                act, detail = do_restore(dry, time.strftime("%Y%m%d-%H%M%S", time.gmtime()))
                action = act
                if act in ("restore_applied", "dryrun_ok"):
                    st.setdefault("restores", []).append(ts)
        try:
            open(ALM, "a", encoding="utf-8", newline="").write(ts + " consecutive=" + str(st["consecutive"]) + " action=" + action + " detail=" + detail + chr(10))
        except Exception:
            pass
    st["last_ts"] = ts
    st["last_status"] = "ok" if ok else "fail"
    st["last_live_sha"] = lsha
    rec = {"ts": ts, "status": "ok" if ok else "fail", "checks": checks, "live_sha": lsha, "live_size": os.path.getsize(LIVE), "last_good_match": match, "last_good_note": match_note, "consecutive": st["consecutive"], "cycle": st["cycles"], "action": action, "restore_detail": detail, "restore_enabled": bool(man.get("restore_enabled")), "dryrun": os.path.isfile(DRY), "manifest_version": man.get("version")}
    with open(JRN, "a", encoding="utf-8", newline="") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + chr(10))
    write_state_json(STF, st)
    print("WD cycle=" + str(st["cycles"]) + " status=" + rec["status"] + " consec=" + str(st["consecutive"]) + " match=" + str(match) + " action=" + action + " restore_enabled=" + str(rec["restore_enabled"]) + " dry=" + str(rec["dryrun"]))
    print("RESULT " + ("ok" if ok else "fail"))
    if not ok:
        # Красный цикл обязан быть падением прогона в Prefect, а не только
        # строкой в журнале: иначе сторож молча копит отказы, а расписание
        # остаётся зелёным. Строка RESULT остаётся для журнала и разбора.
        raise RuntimeError("limiter watchdog cycle failed: " + " ".join([str(c.get("id")) + "=" + str(c.get("status")) for c in checks]))
@flow
def perpl_limiter_watchdog():
    """Один цикл сторожа под блокировкой: наложившиеся запуски не теряют счётчики."""
    with state_lock(STF):
        _run_cycle()
if __name__ == "__main__":
    perpl_limiter_watchdog()
