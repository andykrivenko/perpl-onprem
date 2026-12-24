import datetime
import hashlib
import json
import os
import shutil
from prefect import flow

MAP = "C:/Perpl_onprem/docs/perpl-karta-rabot.md"
REG = "C:/Perpl_onprem/docs/perpl-docs-registry.json"
CHG = "C:/Perpl_onprem/docs/perpl-docs-changelog.md"
HB = "C:/Perpl_onprem/state/ops/session-heartbeat.txt"

NEWD09 = "- D09 / \u043f\u043b\u0430\u043d, \u0434\u043e\u043b\u0433\u0438 \u043f.9 / \u0441\u0434\u0435\u043b\u0430\u043d\u043e / - / \u0432\u0438\u0442\u0440\u0438\u043d\u0430 86 \u0441\u0442\u0440\u043e\u043a: \u0431\u0435\u0437 \u043c\u0435\u0441\u0442\u0430 \u0437\u0430\u0434\u0430\u043d\u0438\u044f 0, \u0431\u0435\u0437 \u0443\u0440\u043e\u0432\u043d\u044f 0, \u0437\u0430\u043c\u0435\u0440 24.12 13:00, baseline 1.4.0"
CHGLINE = "- perpl-karta-rabot.md: \u0432\u0435\u0440\u0441\u0438\u044f 1.3.0. D09 \u0437\u0430\u043a\u0440\u044b\u0442: \u0432\u0438\u0442\u0440\u0438\u043d\u0430 86 \u0441\u0442\u0440\u043e\u043a, \u0431\u0435\u0437 \u043c\u0435\u0441\u0442\u0430 \u0437\u0430\u0434\u0430\u043d\u0438\u044f 0, \u0431\u0435\u0437 \u0443\u0440\u043e\u0432\u043d\u044f 0, \u043c\u0435\u0441\u0442\u0430 \u0437\u0430\u043f\u0438\u0441\u0430\u043d\u044b \u0434\u043b\u044f 27 \u043f\u0430\u0440\u0430\u043c\u0435\u0442\u0440\u043e\u0432."

@flow
def perpl_mapd09():
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    with open(MAP, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    hit = 0
    for i, l in enumerate(lines):
        if l.startswith("- D09 /"):
            lines[i] = NEWD09
            hit += 1
        elif l.startswith("Версия 1.2.0."):
            lines[i] = l.replace("1.2.0", "1.3.0", 1)
    out = chr(10).join(lines) + chr(10)
    shutil.copy2(MAP, MAP + ".bak-" + ts)
    with open(MAP, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(out)
    with open(MAP, "r", encoding="utf-8") as f:
        back = f.read()
    print("MAP hit=" + str(hit) + " ok=" + str(back == out) + " lines=" + str(len(back.splitlines())) + " bytes=" + str(len(back.encode("utf-8"))))
    if back != out or hit != 1:
        return
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(REG, "r", encoding="utf-8") as f:
        reg = json.load(f)
    rh = 0
    for d in reg.get("documents", []):
        if d.get("file") == "perpl-karta-rabot.md":
            d["version"] = "1.3.0"
            d["revised"] = "2026-12-24"
            d["size"] = len(back.encode("utf-8"))
            d["sha256"] = hashlib.sha256(back.encode("utf-8")).hexdigest().upper()
            rh += 1
    reg["registry_version"] = "2.21.0"
    reg["generated"] = now
    tmp = REG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, REG)
    print("REG hit=" + str(rh) + " ver=2.21.0")
    shutil.copy2(CHG, CHG + ".bak-" + ts)
    with open(CHG, "r", encoding="utf-8") as f:
        cl = f.read().splitlines()
    entry = ["## [perpl-karta-rabot 1.3.0] - 2026-12-24", "", CHGLINE, ""]
    idx = 0
    for i, l in enumerate(cl):
        if l.startswith("## ["):
            idx = i
            break
    nn = cl[:idx] + entry + cl[idx:]
    with open(CHG, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(chr(10).join(nn) + chr(10))
    print("CHG " + str(len(cl)) + " -> " + str(len(nn)))
    with open(HB, "r", encoding="utf-8") as f:
        hb = f.read()
    prev = hb.splitlines()[0].split()[0] if hb.splitlines() else ""
    content = now + " working" + chr(10) + "auto_prev=" + prev + chr(10) + "agent=" + now + " status=working note=d09-closed" + chr(10)
    shutil.copy2(HB, HB + ".bak-" + ts)
    with open(HB, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(content)
    with open(HB, "r", encoding="utf-8") as f:
        hb2 = f.read()
    print("HB ok=" + str(hb2 == content) + " " + json.dumps(hb2.splitlines()[2], ensure_ascii=True))

if __name__ == "__main__":
    perpl_mapd09()
