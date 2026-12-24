import datetime
import hashlib
import json
import os
import shutil
import time
from prefect import flow

B = chr(92)
D = "C:" + B + "Perpl_onprem" + B + "docs" + B
S = "C:" + B + "Perpl_onprem" + B + "state" + B + "params" + B
DOC = D + "perpl-karta-rabot.md"
BASE = S + "baseline.json"
MIRR = D + "perpl-laptop2-params-baseline.json"
REG = D + "perpl-docs-registry.json"
CHG = D + "perpl-docs-changelog.md"

@flow(name="perpl-baseset")
def perpl_baseset():
    with open(DOC, "r", encoding="utf-8") as f:
        head = f.read().splitlines()[:3]
    for i, l in enumerate(head, 1):
        esc = json.dumps(l, ensure_ascii=True)
        print("DOCH" + str(i) + " " + esc[:160])
    ts = time.strftime("%Y%m%d-%H%M%S")
    shutil.copy2(BASE, BASE + ".bak-" + ts)
    with open(BASE, "r", encoding="utf-8") as f:
        b = json.load(f)
    oldn = len(b.keys())
    u = {}
    u["note"] = "\u041f\u0440\u0430\u0432\u043a\u0438 \u043f\u043e \u0444\u0430\u043a\u0442\u0443 24.12.2026, \u043f\u043e\u0434\u0442\u0432\u0435\u0440\u0436\u0434\u0451\u043d\u043d\u044b\u0435 \u0436\u0438\u0432\u044b\u043c\u0438 \u043f\u0440\u043e\u0432\u0435\u0440\u043a\u0430\u043c\u0438 \u043d\u0430 \u0443\u0437\u043b\u0435. \u041a\u0430\u0436\u0434\u0430\u044f \u0441\u0442\u0440\u043e\u043a\u0430 \u0438\u043c\u0435\u0435\u0442 \u0438\u0441\u0442\u043e\u0447\u043d\u0438\u043a \u043f\u0440\u043e\u0432\u0435\u0440\u043a\u0438."
    u["engine_key_source"] = {
        "param": "DEEPSEEK_API_KEY",
        "before": "\u043c\u0430\u0448\u0438\u043d\u043d\u0430\u044f \u043f\u0435\u0440\u0435\u043c\u0435\u043d\u043d\u0430\u044f Windows",
        "now": "AgentSecrets, \u0447\u0442\u0435\u043d\u0438\u0435 \u0438\u0437 \u043a\u0430\u0442\u0430\u043b\u043e\u0433\u0430 C:\\Perpl_onprem \u0447\u0435\u0440\u0435\u0437 \u0441\u0442\u0440\u043e\u043a\u0443 2 \u043b\u043e\u043d\u0447\u0435\u0440\u0430 cd /d C:\\Perpl_onprem",
        "place": ["C:\\Perpl_onprem\\bin\\start-opencode.cmd \u0441\u0442\u0440\u043e\u043a\u0430 2", "C:\\Perpl_onprem\\state\\backup\\start-opencode.vault.cmd \u0441\u0442\u0440\u043e\u043a\u0430 2"],
        "saved_value_file": "C:\\Perpl_onprem\\state\\backup\\machine-var-deepseek.saved",
        "proof": "SWITCH OK 10:20:42, \u043a\u043e\u043d\u0442\u0440\u043e\u043b\u044c\u043d\u044b\u0439 \u0432\u044b\u0437\u043e\u0432 \u043f\u043b\u0430\u0442\u043d\u043e\u0439 \u043c\u043e\u0434\u0435\u043b\u0438 \u0432\u0435\u0440\u043d\u0443\u043b READY, \u0433\u0435\u0439\u0442 verdict=OK lcwd=OK",
    }
    u["obsolete_paths"] = [{
        "path": "C:\\Perpl_onprem\\state\\engine-env",
        "reason": "\u0438\u0437 \u044d\u0442\u043e\u0433\u043e \u043a\u0430\u0442\u0430\u043b\u043e\u0433\u0430 \u043e\u0431\u043e\u043b\u043e\u0447\u043a\u0430 \u0445\u0440\u0430\u043d\u0438\u043b\u0438\u0449\u0430 \u043d\u0435 \u0432\u0438\u0434\u0438\u0442 \u043a\u043b\u044e\u0447\u0438: deep=False, ngrok=False, mcp=False, \u0441\u0435\u043a\u0440\u0435\u0442\u043e\u0432 47 \u0432\u043c\u0435\u0441\u0442\u043e 54",
        "proof": "\u043f\u0440\u043e\u0433\u043e\u043d \u0433\u0435\u0439\u0442\u0430 \u0438\u0437 \u044d\u0442\u043e\u0433\u043e \u043a\u0430\u0442\u0430\u043b\u043e\u0433\u0430: verdict=FAIL",
    }]
    u["watchdog_live"] = {
        "task": "\\perpl-watchdog-engine",
        "period_minutes": 2,
        "period_source": "\u043f\u043b\u0430\u043d\u0438\u0440\u043e\u0432\u0449\u0438\u043a \u0437\u0430\u0434\u0430\u0447, \u0438\u043d\u0442\u0435\u0440\u0432\u0430\u043b PT2M",
        "boot_grace_minutes": 5,
        "grace_source": "\u043f\u0430\u0440\u0430\u043c\u0435\u0442\u0440 watchdog.boot_grace_minutes \u0432 \u044d\u0442\u043e\u043c \u0436\u0435 baseline",
        "repeat_protection": "\u043f\u043e\u0432\u0442\u043e\u0440\u043d\u044b\u0439 \u043f\u0435\u0440\u0435\u0437\u0430\u043f\u0443\u0441\u043a \u043d\u0435 \u0440\u0430\u043d\u044c\u0448\u0435 \u0444\u0430\u0439\u043b\u0430 \u043e\u0445\u043b\u0430\u0436\u0434\u0435\u043d\u0438\u044f, cooldown_minutes",
        "cooldown_minutes": 3,
        "log": "C:\\Perpl_onprem\\logs\\watchdog-engine.log",
        "proof": "\u0442\u0438\u043a\u0438 10:28:18 \u0438 10:30:19 CHECK state=ok, SNAPSHOT match act_len=41, \u0432\u043c\u0435\u0448\u0430\u0442\u0435\u043b\u044c\u0441\u0442\u0432\u0430 \u043d\u0435\u0442",
    }
    u["heartbeat_live"] = {
        "file": "C:\\Perpl_onprem\\state\\ops\\session-heartbeat.txt",
        "interval_minutes": 10,
        "interval_source": "\u0440\u0430\u0437\u043d\u0438\u0446\u0430 \u043c\u0435\u0442\u043e\u043a auto_prev 07:19:59Z \u0438 07:30:00Z \u0432 \u0444\u0430\u0439\u043b\u0435",
        "stale_after_minutes": 25,
        "proof": "\u0432\u043e\u0437\u0440\u0430\u0441\u0442 4 \u043c\u0438\u043d\u0443\u0442\u044b \u043d\u0430 \u043f\u0440\u043e\u0432\u0435\u0440\u043a\u0435 10:34",
    }
    u["inventory_places"] = {
        "count": 14,
        "source": "\u0437\u0430\u0434\u0430\u0447\u0430 \u0430\u0440\u0445\u0438\u0442\u0435\u043a\u0442\u043e\u0440\u0430 \u043e\u0442 24.12.2026 \u0438 \u0434\u043e\u043a\u0443\u043c\u0435\u043d\u0442 perpl-parametry-inventarizaciya 1.0.0",
        "note": "\u043c\u0435\u0441\u0442\u0430 \u0437\u0430\u0434\u0430\u043d\u0438\u044f \u043f\u0430\u0440\u0430\u043c\u0435\u0442\u0440\u043e\u0432 \u043f\u0435\u0440\u0435\u0447\u0438\u0441\u043b\u0435\u043d\u044b \u0432 \u0434\u043e\u043a\u0443\u043c\u0435\u043d\u0442\u0435 \u0438\u043d\u0432\u0435\u043d\u0442\u0430\u0440\u0438\u0437\u0430\u0446\u0438\u0438, \u0437\u0434\u0435\u0441\u044c \u0442\u043e\u043b\u044c\u043a\u043e \u0441\u0441\u044b\u043b\u043a\u0430 \u0438 \u0441\u0447\u0451\u0442",
    }
    b["live_updates_2026_12_24"] = u
    b["captured"] = "2026-12-24T10:45:00+03:00"
    b["captured_from"] = "live node laptop_2, code and config files, scheduler API; \u0434\u043e\u043f\u043e\u043b\u043d\u0435\u043d\u043e 24.12.2026 \u043f\u043e \u0436\u0438\u0432\u044b\u043c \u043f\u0440\u043e\u0432\u0435\u0440\u043a\u0430\u043c"
    b["version"] = 3
    raw = json.dumps(b, ensure_ascii=False, indent=1).encode("utf-8")
    with open(BASE, "wb") as f:
        f.write(raw)
    print("BASE keys " + str(oldn) + " -> " + str(len(b.keys())) + " size=" + str(len(raw)) + " sha=" + hashlib.sha256(raw).hexdigest()[:16])
    with open(BASE, "r", encoding="utf-8") as f:
        chk = json.load(f)
    print("BASE reread ok=" + str("live_updates_2026_12_24" in chk) + " version=" + str(chk.get("version")))
    shutil.copy2(MIRR, MIRR + ".bak-" + ts)
    shutil.copy2(BASE, MIRR)
    with open(MIRR, "rb") as f:
        mraw = f.read()
    ms = hashlib.sha256(mraw).hexdigest().upper()
    print("MIRROR size=" + str(len(mraw)) + " same=" + str(mraw == raw))
    shutil.copy2(REG, REG + ".bak-" + ts)
    with open(REG, "r", encoding="utf-8") as f:
        reg = json.load(f)
    rv = reg.get("registry_version")
    hit = None
    for d in reg.get("documents", []):
        if d.get("id") == "perpl-laptop2-params-baseline":
            hit = d
            d["version"] = "1.2.0"
            d["revised"] = "2026-12-24"
            d["size"] = len(mraw)
            d["sha256"] = ms
    reg["registry_version"] = "2.13.0"
    reg["generated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    tmp = REG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, REG)
    print("REG baseline_doc=" + str(hit is not None) + " " + str(rv) + " -> 2.13.0")
    shutil.copy2(CHG, CHG + ".bak-" + ts)
    with open(CHG, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    entry = ["## [perpl-laptop2-params-baseline 1.2.0] - 2026-12-24", "", "- perpl-laptop2-params-baseline.json: \u0432\u0435\u0440\u0441\u0438\u044f 1.2.0. \u041e\u0431\u043d\u043e\u0432\u043b\u0451\u043d \u043f\u043e \u0444\u0430\u043a\u0442\u0443 24.12.2026: \u043a\u043b\u044e\u0447 \u0434\u0432\u0438\u0436\u043a\u0430 \u0438\u0437 \u0445\u0440\u0430\u043d\u0438\u043b\u0438\u0449\u0430 \u0447\u0435\u0440\u0435\u0437 \u0441\u0442\u0440\u043e\u043a\u0443 2 \u043b\u043e\u043d\u0447\u0435\u0440\u0430, \u043a\u0430\u0442\u0430\u043b\u043e\u0433 state/engine-env \u043f\u0440\u0438\u0437\u043d\u0430\u043d \u043d\u0435\u0433\u043e\u0434\u043d\u044b\u043c, \u0441\u0442\u043e\u0440\u043e\u0436 \u0434\u0432\u0438\u0436\u043a\u0430 \u0438 \u0441\u0435\u0440\u0434\u0446\u0435\u0431\u0438\u0435\u043d\u0438\u0435 \u0437\u0430\u043f\u0438\u0441\u0430\u043d\u044b \u0436\u0438\u0432\u044b\u043c\u0438 \u0437\u043d\u0430\u0447\u0435\u043d\u0438\u044f\u043c\u0438.", ""]
    idx = 0
    for i, l in enumerate(lines):
        if l.startswith("## ["):
            idx = i
            break
    new = lines[:idx] + entry + lines[idx:]
    with open(CHG, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(chr(10).join(new) + chr(10))
    print("CHG " + str(len(lines)) + " -> " + str(len(new)))

if __name__ == "__main__":
    perpl_baseset()
