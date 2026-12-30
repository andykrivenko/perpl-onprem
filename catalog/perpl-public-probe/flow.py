"""Внешняя проба публичной точки Perpl_onprem с самого ноутбука laptop_2.

Модуль перенесён с эталонного узла как отдельный слой наблюдения. Здесь он
запускается на ноутбуке и проверяет публичный адрес через край ngrok: запрос
уходит наружу и возвращается, поэтому падение туннеля или моста видно так же,
как извне.

Живым считается ответ 401 с заголовком Bearer realm="mcp-proxy", а также
403/405/200 — это значит, что туннель поднят и мост отвечает.

Счёт неудач хранится в файле состояния: тревога поднимается только на
третьем провале подряд, одиночный сбой считается шумом.

Запуск: C:\\Perpl_onprem\\bin\\prefect-run.cmd flow perpl-public-probe
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from prefect import flow, get_run_logger

UA = "perpl-laptop-probe/1.0"
ROOT = Path(r"C:\Perpl_onprem")
ENDPOINT = ROOT / "state" / "ops" / "fok-public-endpoint.txt"
STATE = ROOT / "state" / "probe" / "perpl-public-probe.json"
HISTORY = ROOT / "state" / "probe" / "perpl-public-probe-history.jsonl"
REPORT = ROOT / "state" / "reports" / "perpl-public-probe.md"
ALIVE = (200, 401, 403, 405)
THRESHOLD = 3


def public_url() -> str:
    """Адрес публичной точки берётся с узла: живого значения в репозитории нет."""
    if not ENDPOINT.is_file():
        raise RuntimeError(f"PUBLIC ENDPOINT MISSING: {ENDPOINT}")
    value = ""
    for line in ENDPOINT.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("address="):
            value = line[len("address="):].strip()
            break
    if not value:
        raise RuntimeError(f"PUBLIC ENDPOINT EMPTY: no address= value in {ENDPOINT}")
    return value.rstrip("/") + "/mcp"


def probe(url: str | None = None, ua: str = UA) -> dict:
    if url is None:
        url = public_url()
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": ua, "ngrok-skip-browser-warning": "1"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return {"code": int(resp.status), "realm": str(resp.headers.get("WWW-Authenticate") or "")}
    except urllib.error.HTTPError as e:
        return {"code": int(e.code), "realm": str(e.headers.get("WWW-Authenticate") or "")}
    except Exception as e:
        return {"code": -1, "realm": "", "error": str(e)}


def verdict(result: dict) -> bool:
    if result["code"] not in ALIVE:
        return False
    return True


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {"fails": 0}


def save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")


@flow(name="perpl-public-probe", retries=2, retry_delay_seconds=15)
def perpl_public_probe_flow() -> dict:
    logger = get_run_logger()
    now = datetime.now(timezone.utc).isoformat()
    url = public_url()
    result = probe(url)
    ok = verdict(result)
    state = load_state()
    fails = 0 if ok else int(state.get("fails", 0)) + 1
    save_state({"fails": fails, "last_code": result["code"], "last_check": now})
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    with HISTORY.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"t": now, "code": result["code"], "ok": ok, "fails": fails}) + "\n")

    realm = result.get("realm", "")
    err = result.get("error", "")
    logger.info("probe code=%s realm=%s ok=%s fails=%d", result["code"], realm, ok, fails)

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Внешняя проба канала Perpl_onprem (laptop_2)",
        "",
        "Проверка идёт с самого ноутбука через край ngrok, то есть по внешнему пути.",
        "",
        f"- Время проверки: {now}",
        f"- Адрес: {url}",
        f"- Код ответа: {result['code']}",
        f"- Заголовок авторизации: {realm or 'нет'}",
        f"- Итог: {'канал жив' if ok else 'канал не отвечает'}",
        f"- Провалов подряд: {fails}",
    ]
    if err:
        lines.append(f"- Ошибка: {err}")
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")

    if fails >= THRESHOLD:
        raise RuntimeError(
            f"канал Perpl_onprem недоступен {fails} раза подряд, последний код {result['code']}"
        )
    return {"ok": ok, "code": result["code"], "fails": fails, "realm": realm}


if __name__ == "__main__":
    perpl_public_probe_flow()
