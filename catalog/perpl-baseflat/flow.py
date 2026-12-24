import datetime
import hashlib
import json
import os
import shutil
import subprocess
import time
from prefect import flow

B = chr(92)
D = "C:" + B + "Perpl_onprem" + B + "docs" + B
S = "C:" + B + "Perpl_onprem" + B + "state" + B + "params" + B
BASE = S + "baseline.json"
MIRR = D + "perpl-laptop2-params-baseline.json"
REG = D + "perpl-docs-registry.json"
CHG = D + "perpl-docs-changelog.md"
RUN = "C:" + B + "Perpl_onprem" + B + "bin" + B + "prefect-run.cmd"

@flow(name="perpl-baseflat")
def perpl_baseflat():
    ts = time.strftime("%Y%m%d-%H%M%S")
    shutil.copy2(BASE, BASE + ".bak-" + ts)
    with open(BASE, "r", encoding="utf-8") as f:
        b = json.load(f)
    block = {
        "engine_key_source": "DEEPSEEK_API_KEY: \u0431\u044b\u043b\u043e \u2014 \u043c\u0430\u0448\u0438\u043d\u043d\u0430\u044f \u043f\u0435\u0440\u0435\u043c\u0435\u043d\u043d\u0430\u044f Windows; \u0441\u0442\u0430\u043b\u043e \u2014 AgentSecrets, \u0447\u0442\u0435\u043d\u0438\u0435 \u0438\u0437 \u043a\u0430\u0442\u0430\u043b\u043e\u0433\u0430 C:\\Perpl_onprem \u0447\u0435\u0440\u0435\u0437 \u0441\u0442\u0440\u043e\u043a\u0443 2 \u043b\u043e\u043d\u0447\u0435\u0440\u0430 cd /d C:\\Perpl_onprem. \u041c\u0435\u0441\u0442\u0430: bin\\start-opencode.cmd \u0441\u0442\u0440\u043e\u043a\u0430 2 \u0438 state\\backup\\start-opencode.vault.cmd \u0441\u0442\u0440\u043e\u043a\u0430 2. \u0417\u043d\u0430\u0447\u0435\u043d\u0438\u0435 \u0441\u043e\u0445\u0440\u0430\u043d\u0435\u043d\u043e \u043d\u0430 \u043d\u043e\u0441\u0438\u0442\u0435\u043b\u0435: state\\backup\\machine-var-deepseek.saved. \u0414\u043e\u043a\u0430\u0437\u0430\u0442\u0435\u043b\u044c\u0441\u0442\u0432\u043e: SWITCH OK 10:20:42, \u043a\u043e\u043d\u0442\u0440\u043e\u043b\u044c\u043d\u044b\u0439 \u0432\u044b\u0437\u043e\u0432 \u043f\u043b\u0430\u0442\u043d\u043e\u0439 \u043c\u043e\u0434\u0435\u043b\u0438 \u0432\u0435\u0440\u043d\u0443\u043b READY, \u0433\u0435\u0439\u0442 verdict=OK lcwd=OK.",
        "obsolete_paths": "C:\\Perpl_onprem\\state\\engine-env \u2014 \u043d\u0435\u0433\u043e\u0434\u0435\u043d \u043a\u0430\u043a \u0440\u0430\u0431\u043e\u0447\u0438\u0439 \u043a\u0430\u0442\u0430\u043b\u043e\u0433 \u0434\u0432\u0438\u0436\u043a\u0430: \u0438\u0437 \u043d\u0435\u0433\u043e \u043e\u0431\u043e\u043b\u043e\u0447\u043a\u0430 \u0445\u0440\u0430\u043d\u0438\u043b\u0438\u0449\u0430 \u043d\u0435 \u0432\u0438\u0434\u0438\u0442 \u043a\u043b\u044e\u0447\u0438: deep=False, ngrok=False, mcp=False, \u0441\u0435\u043a\u0440\u0435\u0442\u043e\u0432 47 \u0432\u043c\u0435\u0441\u0442\u043e 54. \u0414\u043e\u043a\u0430\u0437\u0430\u0442\u0435\u043b\u044c\u0441\u0442\u0432\u043e: \u043f\u0440\u043e\u0433\u043e\u043d \u0433\u0435\u0439\u0442\u0430 \u0438\u0437 \u044d\u0442\u043e\u0433\u043e \u043a\u0430\u0442\u0430\u043b\u043e\u0433\u0430 \u0434\u0430\u043b verdict=FAIL.",
        "watchdog_live": "\u0421\u0442\u043e\u0440\u043e\u0436 \u0434\u0432\u0438\u0436\u043a\u0430: \u0437\u0430\u0434\u0430\u0447\u0430 \\perpl-watchdog-engine, \u043f\u0435\u0440\u0438\u043e\u0434 2 \u043c\u0438\u043d\u0443\u0442\u044b (PT2M \u0432 \u043f\u043b\u0430\u043d\u0438\u0440\u043e\u0432\u0449\u0438\u043a\u0435, \u0441\u043e\u0432\u043f\u0430\u0434\u0430\u0435\u0442 \u0441 schedules.watchdog_repeat), \u043b\u044c\u0433\u043e\u0442\u043d\u043e\u0435 \u0432\u0440\u0435\u043c\u044f \u043d\u0430 \u0437\u0430\u043f\u0443\u0441\u043a 5 \u043c\u0438\u043d\u0443\u0442 (watchdog.boot_grace_minutes), \u0437\u0430\u0449\u0438\u0442\u0430 \u043e\u0442 \u043f\u043e\u0432\u0442\u043e\u0440\u043e\u0432 3 \u043c\u0438\u043d\u0443\u0442\u044b (watchdog.cooldown_minutes). \u041b\u043e\u0433: logs\\watchdog-engine.log. \u0414\u043e\u043a\u0430\u0437\u0430\u0442\u0435\u043b\u044c\u0441\u0442\u0432\u043e: \u0442\u0438\u043a\u0438 10:28:18 \u0438 10:30:19 CHECK state=ok, SNAPSHOT match act_len=41.",
        "heartbeat_live": "\u0421\u0435\u0440\u0434\u0446\u0435\u0431\u0438\u0435\u043d\u0438\u0435 \u0440\u0430\u0431\u043e\u0447\u0435\u0439 \u0441\u0435\u0441\u0441\u0438\u0438: \u0444\u0430\u0439\u043b state\\ops\\session-heartbeat.txt, \u0448\u0430\u0433 10 \u043c\u0438\u043d\u0443\u0442 (\u0440\u0430\u0437\u043d\u0438\u0446\u0430 \u043c\u0435\u0442\u043e\u043a auto_prev 07:19:59Z \u0438 07:30:00Z), \u043f\u0440\u0438\u0437\u043d\u0430\u043a \u043e\u0442\u0441\u0442\u0430\u0432\u0430\u043d\u0438\u044f \u2014 \u0432\u043e\u0437\u0440\u0430\u0441\u0442 \u0431\u043e\u043b\u044c\u0448\u0435 25 \u043c\u0438\u043d\u0443\u0442. \u0414\u043e\u043a\u0430\u0437\u0430\u0442\u0435\u043b\u044c\u0441\u0442\u0432\u043e: \u0432\u043e\u0437\u0440\u0430\u0441\u0442 4 \u043c\u0438\u043d\u0443\u0442\u044b \u043d\u0430 \u043f\u0440\u043e\u0432\u0435\u0440\u043a\u0435 10:34.",
        "inventory_places": "\u041c\u0435\u0441\u0442\u0430 \u0437\u0430\u0434\u0430\u043d\u0438\u044f \u043f\u0430\u0440\u0430\u043c\u0435\u0442\u0440\u043e\u0432: 14 \u043c\u0435\u0441\u0442 \u043f\u043e \u0434\u043e\u043a\u0443\u043c\u0435\u043d\u0442\u0443 perpl-parametry-inventarizaciya 1.0.0, \u043f\u0435\u0440\u0435\u0447\u0435\u043d\u044c \u0432\u0435\u0434\u0451\u0442\u0441\u044f \u0442\u0430\u043c, \u0437\u0434\u0435\u0441\u044c \u0441\u0441\u044b\u043b\u043a\u0430 \u0438 \u0441\u0447\u0451\u0442.",
    }
    b["live_updates_2026_12_24"] = block
    src = b.get("sources", {})
    for k in block.keys():
        src["live_updates_2026_12_24." + k] = "\u0436\u0438\u0432\u0430\u044f \u043f\u0440\u043e\u0432\u0435\u0440\u043a\u0430 \u043d\u0430 \u0443\u0437\u043b\u0435 24.12.2026, \u0438\u0441\u0442\u043e\u0447\u043d\u0438\u043a \u0443\u043a\u0430\u0437\u0430\u043d \u0432 \u0441\u0430\u043c\u043e\u043c \u0437\u043d\u0430\u0447\u0435\u043d\u0438\u0438"
    b["sources"] = src
    lv = b.get("levels", {})
    for k in block.keys():
        lv["live_updates_2026_12_24." + k] = "core"
    b["levels"] = lv
    raw = json.dumps(b, ensure_ascii=False, indent=1).encode("utf-8")
    with open(BASE, "wb") as f:
        f.write(raw)
    print("BASE size=" + str(len(raw)) + " keys=" + str(len(b.keys())) + " src=" + str(len(src)) + " lv=" + str(len(lv)))
    shutil.copy2(MIRR, MIRR + ".bak-" + ts)
    shutil.copy2(BASE, MIRR)
    with open(MIRR, "rb") as f:
        mraw = f.read()
    ms = hashlib.sha256(mraw).hexdigest().upper()
    print("MIRROR ok=" + str(mraw == raw))
    shutil.copy2(REG, REG + ".bak-" + ts)
    with open(REG, "r", encoding="utf-8") as f:
        reg = json.load(f)
    for d in reg.get("documents", []):
        if d.get("id") == "perpl-laptop2-params-baseline":
            d["version"] = "1.2.1"
            d["revised"] = "2026-12-24"
            d["size"] = len(mraw)
            d["sha256"] = ms
    reg["registry_version"] = "2.13.1"
    reg["generated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    tmp = REG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, REG)
    print("REG 2.13.1")
    shutil.copy2(CHG, CHG + ".bak-" + ts)
    with open(CHG, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    entry = ["## [perpl-laptop2-params-baseline 1.2.1] - 2026-12-24", "", "- perpl-laptop2-params-baseline.json: \u0432\u0435\u0440\u0441\u0438\u044f 1.2.1. \u0416\u0438\u0432\u044b\u0435 \u0444\u0430\u043a\u0442\u044b 24.12.2026 \u0441\u0432\u0435\u0434\u0435\u043d\u044b \u0432 \u043f\u044f\u0442\u044c \u0442\u0435\u043a\u0441\u0442\u043e\u0432\u044b\u0445 \u043f\u043e\u043b\u0435\u0439 \u0438 \u043e\u0442\u0440\u0430\u0436\u0435\u043d\u044b \u0432 \u0432\u0438\u0442\u0440\u0438\u043d\u0435 \u0441 \u043c\u0435\u0441\u0442\u043e\u043c \u0437\u0430\u0434\u0430\u043d\u0438\u044f \u0438 \u0443\u0440\u043e\u0432\u043d\u0435\u043c core.", ""]
    idx = 0
    for i, l in enumerate(lines):
        if l.startswith("## ["):
            idx = i
            break
    new = lines[:idx] + entry + lines[idx:]
    with open(CHG, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(chr(10).join(new) + chr(10))
    print("CHG " + str(len(lines)) + " -> " + str(len(new)))
    r = subprocess.run([RUN, "flow", "perpl-params-view"], capture_output=True)
    out = r.stdout.decode("utf-8", "replace")
    for line in out.splitlines():
        if ("\u0432\u0438\u0442\u0440\u0438\u043d\u0430" in line) or ("live_updates" in line) or ("Finished" in line):
            print("VIEW " + line.strip()[:260])
    print("VIEW has_live_warn=" + str("live_updates" in out))

if __name__ == "__main__":
    perpl_baseflat()
