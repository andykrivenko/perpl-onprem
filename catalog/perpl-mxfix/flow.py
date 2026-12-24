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
NEW = "- \u041c\u043e\u0441\u0442 \u0438 \u043e\u0433\u0440\u0430\u043d\u0438\u0447\u0438\u0442\u0435\u043b\u044c: \u0437\u0430\u043c\u0435\u0440 24.12.2026 \u043f\u043e\u043a\u0430\u0437\u0430\u043b \u043f\u043e \u043e\u0434\u043d\u043e\u043c\u0443 \u0441\u043b\u0443\u0448\u0430\u0442\u0435\u043b\u044e \u043d\u0430 \u043f\u043e\u0440\u0442: 8099 \u0434\u0435\u0440\u0436\u0438\u0442 \u043f\u0440\u043e\u0446\u0435\u0441\u0441 node, 8100 \u0434\u0435\u0440\u0436\u0438\u0442 \u043f\u0440\u043e\u0446\u0435\u0441\u0441 python. \u0417\u043d\u0430\u0447\u0438\u0442, \u0437\u0430\u043f\u0438\u0441\u0438 baseline \u043f\u0440\u043e 8099 \u0438 8100 \u043e\u043f\u0438\u0441\u044b\u0432\u0430\u044e\u0442 \u043e\u0434\u043d\u0443 \u0446\u0435\u043f\u043e\u0447\u043a\u0443, \u0430 \u043d\u0435 \u0434\u0432\u0435 \u0441\u043b\u0443\u0436\u0431\u044b \u043d\u0430 \u043e\u0434\u043d\u043e\u043c \u043f\u043e\u0440\u0442\u0435. \u041a\u0430\u043a\u043e\u0439 \u0438\u043c\u0435\u043d\u043d\u043e \u0441\u043b\u0443\u0436\u0431\u0435 \u043f\u0440\u0438\u043d\u0430\u0434\u043b\u0435\u0436\u0438\u0442 \u043a\u0430\u0436\u0434\u044b\u0439 \u043f\u0440\u043e\u0446\u0435\u0441\u0441, \u043d\u0435 \u0441\u043e\u043f\u043e\u0441\u0442\u0430\u0432\u043b\u0435\u043d\u043e: \u0434\u043b\u044f \u0441\u0442\u043e\u0440\u043e\u0436\u0435\u0439 \u044d\u0442\u043e \u043d\u0430\u0434\u043e \u0434\u043e\u0431\u0430\u0432\u0438\u0442\u044c \u043e\u0442\u0434\u0435\u043b\u044c\u043d\u043e."
PROOF = "- \u0417\u0430\u043c\u0435\u0440 \u043f\u043e\u0440\u0442\u043e\u0432 24.12.2026: 8099 node, 8100 python, 4096 opencode, 4040 ngrok, 4200 python, 8702 python; \u043d\u0430 \u043a\u0430\u0436\u0434\u043e\u043c \u043f\u043e\u0440\u0442\u0443 \u0440\u043e\u0432\u043d\u043e \u043e\u0434\u0438\u043d \u0441\u043b\u0443\u0448\u0430\u0442\u0435\u043b\u044c."

@flow(name="perpl-mxfix")
def perpl_mxfix():
    ts = time.strftime("%Y%m%d-%H%M%S")
    shutil.copy2(MX, MX + ".bak-" + ts)
    with open(MX, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    out = []
    hit = 0
    for l in lines:
        if l.startswith("- \u041c\u043e\u0441\u0442: \u0432 baseline \u0437\u0430\u043f\u0438\u0441\u0430\u043d \u043f\u043e\u0440\u0442 8099"):
            out.append(NEW)
            hit += 1
        elif l.startswith("- \u0421\u0442\u043e\u0440\u043e\u0436 \u0434\u0432\u0438\u0436\u043a\u0430: \u0436\u0443\u0440\u043d\u0430\u043b"):
            out.append(l)
            out.append(PROOF)
        elif l.startswith("\u0412\u0435\u0440\u0441\u0438\u044f 1.0.0."):
            out.append(l.replace("1.0.0", "1.1.0", 1))
        else:
            out.append(l)
    data = (chr(10).join(out) + chr(10)).encode("utf-8")
    with open(MX, "wb") as f:
        f.write(data)
    print("MX hit=" + str(hit) + " lines=" + str(len(out)) + " size=" + str(len(data)))
    shutil.copy2(REG, REG + ".bak-" + ts)
    with open(REG, "r", encoding="utf-8") as f:
        reg = json.load(f)
    for d in reg.get("documents", []):
        if d.get("id") == "perpl-matrica-zavisimostei-sluzhb":
            d["version"] = "1.1.0"
            d["revised"] = "2026-12-24"
            d["size"] = len(data)
            d["sha256"] = hashlib.sha256(data).hexdigest().upper()
    reg["registry_version"] = "2.15.1"
    reg["generated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    tmp = REG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, REG)
    print("REG 2.15.1")
    shutil.copy2(CHG, CHG + ".bak-" + ts)
    with open(CHG, "r", encoding="utf-8") as f:
        cl = f.read().splitlines()
    entry = ["## [perpl-matrica-zavisimostei-sluzhb 1.1.0] - 2026-12-24", "", "- perpl-matrica-zavisimostei-sluzhb.md: \u0432\u0435\u0440\u0441\u0438\u044f 1.1.0. \u0417\u0430\u043c\u0435\u0440 \u043f\u043e\u0440\u0442\u043e\u0432 \u043f\u043e\u043a\u0430\u0437\u0430\u043b \u043f\u043e \u043e\u0434\u043d\u043e\u043c\u0443 \u0441\u043b\u0443\u0448\u0430\u0442\u0435\u043b\u044e \u043d\u0430 8099 \u0438 8100: \u0441\u0442\u043e\u043b\u043a\u043d\u043e\u0432\u0435\u043d\u0438\u044f \u043d\u0435\u0442, \u0444\u043e\u0440\u043c\u0443\u043b\u0438\u0440\u043e\u0432\u043a\u0430 \u043f\u0440\u043e \u0441\u0442\u044b\u043a \u0438\u0441\u043f\u0440\u0430\u0432\u043b\u0435\u043d\u0430.", ""]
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
    perpl_mxfix()
