import datetime
import hashlib
import json
import os
import shutil
import time
from prefect import flow

B = chr(92)
D = "C:" + B + "Perpl_onprem" + B + "docs" + B
MX = D + "perpl-matrica-zavisimostei-sluzhb.md"
REG = D + "perpl-docs-registry.json"
CHG = D + "perpl-docs-changelog.md"
HB = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "session-heartbeat.txt"
SEC = [
 "",
 "## 1\u0430. \u0421\u043b\u0443\u0436\u0431\u0430 \u0438 \u0435\u0451 \u043f\u0440\u043e\u0446\u0435\u0441\u0441",
 "",
 "\u0417\u0430\u043c\u0435\u0440 24.12.2026. \u0424\u043e\u0440\u043c\u0430\u0442: \u0441\u043b\u0443\u0436\u0431\u0430 | \u043f\u0440\u043e\u0446\u0435\u0441\u0441 \u0441\u043b\u0443\u0436\u0431\u044b | \u0447\u0442\u043e \u0432\u0438\u0434\u043d\u043e \u043f\u043e \u043f\u043e\u0440\u0442\u0430\u043c \u0438 \u0434\u043e\u0447\u0435\u0440\u043d\u0438\u043c \u043f\u0440\u043e\u0446\u0435\u0441\u0441\u0430\u043c.",
 "",
 "- perpl-engine | pid 15048 | \u043f\u043e\u0440\u0442 4096 \u0434\u0435\u0440\u0436\u0438\u0442 \u043f\u0440\u043e\u0446\u0435\u0441\u0441 opencode, \u0434\u043e\u0447\u0435\u0440\u043d\u0438\u0439 \u043a \u0441\u043b\u0443\u0436\u0431\u0435",
 "- perpl-bridge | pid 1648 | \u0434\u043e\u0447\u0435\u0440\u043d\u0438\u0439 \u043f\u0440\u043e\u0446\u0435\u0441\u0441 \u043d\u0435 \u0441\u043e\u043f\u043e\u0441\u0442\u0430\u0432\u043b\u0435\u043d",
 "- perpl-limit | pid 13876 | \u0434\u043e\u0447\u0435\u0440\u043d\u0438\u0439 \u043f\u0440\u043e\u0446\u0435\u0441\u0441 \u043d\u0435 \u0441\u043e\u043f\u043e\u0441\u0442\u0430\u0432\u043b\u0435\u043d",
 "- perpl-prefect | pid 13888 | \u0434\u043e\u0447\u0435\u0440\u043d\u0438\u0435 python \u0441 \u043a\u043e\u043c\u0430\u043d\u0434\u043e\u0439 prefect server start, \u043f\u043e\u0440\u0442 4200 \u0434\u0435\u0440\u0436\u0438\u0442 \u043e\u0434\u0438\u043d \u0438\u0437 \u043d\u0438\u0445",
 "- perpl-worker | pid 6540 | \u0434\u043e\u0447\u0435\u0440\u043d\u0438\u0435 python \u0441 \u043a\u043e\u043c\u0430\u043d\u0434\u043e\u0439 prefect worker start",
 "- ngrok | pid 5376 | \u043f\u0440\u043e\u0446\u0435\u0441\u0441 ngrok, \u043f\u043e\u0440\u0442 4040 \u0435\u0433\u043e",
 "- AgentSecretsPostgres | pid 19736 | pg_ctl, \u0434\u043e\u0447\u0435\u0440\u043d\u0438\u0439 postgres pid 2924 \u0441\u043e \u0441\u0432\u043e\u0438\u043c\u0438 \u0440\u0430\u0431\u043e\u0447\u0438\u043c\u0438 \u043f\u0440\u043e\u0446\u0435\u0441\u0441\u0430\u043c\u0438",
 "- AgentSecretsAPI | pid 11000 | \u0434\u043e\u0447\u0435\u0440\u043d\u0438\u0439 \u043f\u0440\u043e\u0446\u0435\u0441\u0441 \u043d\u0435 \u0441\u043e\u043f\u043e\u0441\u0442\u0430\u0432\u043b\u0435\u043d",
 "- AgentSecretsOpaque | pid 17800 | \u0434\u043e\u0447\u0435\u0440\u043d\u0438\u0439 \u043f\u0440\u043e\u0446\u0435\u0441\u0441 \u043d\u0435 \u0441\u043e\u043f\u043e\u0441\u0442\u0430\u0432\u043b\u0435\u043d",
 "- AgentSecretsKeychain | pid 2364 | \u0434\u043e\u0447\u0435\u0440\u043d\u0438\u0439 \u043f\u0440\u043e\u0446\u0435\u0441\u0441 \u043d\u0435 \u0441\u043e\u043f\u043e\u0441\u0442\u0430\u0432\u043b\u0435\u043d",
 "",
 "\u0412\u0430\u0436\u043d\u043e \u0434\u043b\u044f \u0441\u0442\u043e\u0440\u043e\u0436\u0435\u0439: \u0441\u043b\u0443\u0436\u0431\u044b \u0437\u0430\u043f\u0443\u0449\u0435\u043d\u044b \u0447\u0435\u0440\u0435\u0437 nssm, \u043f\u043e\u044d\u0442\u043e\u043c\u0443 \u043d\u043e\u043c\u0435\u0440 \u043f\u0440\u043e\u0446\u0435\u0441\u0441\u0430 \u0441\u043b\u0443\u0436\u0431\u044b \u0438 \u043d\u043e\u043c\u0435\u0440 \u043f\u0440\u043e\u0446\u0435\u0441\u0441\u0430, \u043a\u043e\u0442\u043e\u0440\u044b\u0439 \u0434\u0435\u0440\u0436\u0438\u0442 \u043f\u043e\u0440\u0442, \u0440\u0430\u0437\u043b\u0438\u0447\u0430\u044e\u0442\u0441\u044f. \u0421\u0442\u043e\u0440\u043e\u0436 \u0434\u043e\u043b\u0436\u0435\u043d \u0441\u0443\u0434\u0438\u0442\u044c \u043e \u0437\u0434\u043e\u0440\u043e\u0432\u044c\u0435 \u043f\u043e \u043f\u0440\u0438\u0437\u043d\u0430\u043a\u0443 \u0436\u0438\u0437\u043d\u0438 \u043d\u0430 \u043f\u043e\u0440\u0442\u0443 \u0438\u043b\u0438 \u043a\u0430\u043d\u0430\u043b\u0435, \u0430 \u043f\u0435\u0440\u0435\u0437\u0430\u043f\u0443\u0441\u043a\u0430\u0442\u044c \u0441\u043b\u0443\u0436\u0431\u0443 \u043f\u043e \u0438\u043c\u0435\u043d\u0438.",
 "",
 ]

@flow(name="perpl-mxproc")
def perpl_mxproc():
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    shutil.copy2(HB, HB + ".bak-" + time.strftime("%Y%m%d-%H%M%S"))
    with open(HB, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(now + " working" + chr(10))
        f.write("auto_prev=" + now + chr(10))
        f.write("agent=" + now + " status=working" + chr(10))
    with open(HB, "r", encoding="utf-8") as f:
        print("HB " + f.read().replace(chr(10), " | ")[:220])
    ts = time.strftime("%Y%m%d-%H%M%S")
    shutil.copy2(MX, MX + ".bak-" + ts)
    with open(MX, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    if any(l.startswith("## 1\u0430.") for l in lines):
        print("SEC already present")
        out = lines
    else:
        out = []
        hit = 0
        for l in lines:
            if l.startswith("## 2."):
                out.extend(SEC)
                hit += 1
            out.append(l)
        print("SEC inserted=" + str(hit))
    data = (chr(10).join(out) + chr(10)).encode("utf-8")
    with open(MX, "wb") as f:
        f.write(data)
    print("MX lines=" + str(len(out)) + " size=" + str(len(data)))
    shutil.copy2(REG, REG + ".bak-" + ts)
    with open(REG, "r", encoding="utf-8") as f:
        reg = json.load(f)
    for d in reg.get("documents", []):
        if d.get("id") == "perpl-matrica-zavisimostei-sluzhb":
            d["version"] = "1.2.0"
            d["revised"] = "2026-12-24"
            d["size"] = len(data)
            d["sha256"] = hashlib.sha256(data).hexdigest().upper()
    reg["registry_version"] = "2.16.0"
    reg["generated"] = now
    tmp = REG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, REG)
    print("REG 2.16.0")
    shutil.copy2(CHG, CHG + ".bak-" + ts)
    with open(CHG, "r", encoding="utf-8") as f:
        cl = f.read().splitlines()
    entry = ["## [perpl-matrica-zavisimostei-sluzhb 1.2.0] - 2026-12-24", "", "- perpl-matrica-zavisimostei-sluzhb.md: \u0432\u0435\u0440\u0441\u0438\u044f 1.2.0. \u0414\u043e\u0431\u0430\u0432\u043b\u0435\u043d \u0440\u0430\u0437\u0434\u0435\u043b 1\u0430 \u0441 \u0437\u0430\u043c\u0435\u0440\u043e\u043c \u0441\u043b\u0443\u0436\u0431\u0430-\u043f\u0440\u043e\u0446\u0435\u0441\u0441 \u0438 \u043f\u0440\u0430\u0432\u0438\u043b\u043e\u043c \u0434\u043b\u044f \u0441\u0442\u043e\u0440\u043e\u0436\u0435\u0439: \u0441\u0443\u0434\u0438\u0442\u044c \u043f\u043e \u043f\u0440\u0438\u0437\u043d\u0430\u043a\u0443 \u0436\u0438\u0437\u043d\u0438, \u0430 \u043f\u0435\u0440\u0435\u0437\u0430\u043f\u0443\u0441\u043a\u0430\u0442\u044c \u0441\u043b\u0443\u0436\u0431\u0443 \u043f\u043e \u0438\u043c\u0435\u043d\u0438.", ""]
    idx = 0
    for i, l in enumerate(cl):
        if l.startswith("## ["):
            idx = i
            break
    nn = cl[:idx] + entry + cl[idx:]
    with open(CHG, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(chr(10).join(nn) + chr(10))
    print("CHG " + str(len(cl)) + " -> " + str(len(nn)))

if __name__ == "__main__":
    perpl_mxproc()
