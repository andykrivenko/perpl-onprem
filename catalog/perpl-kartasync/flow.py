import datetime
import hashlib
import json
import os
import shutil
import time
from prefect import flow

B = chr(92)
D = "C:" + B + "Perpl_onprem" + B + "docs" + B
DOC = D + "perpl-karta-rabot.md"
REG = D + "perpl-docs-registry.json"
CHG = D + "perpl-docs-changelog.md"
L7 = "- L7 / \u043e\u0431\u043d\u043e\u0432\u043b\u0435\u043d\u0438\u0435 baseline \u043f\u0430\u043d\u0435\u043b\u0438 \u043f\u043e \u0444\u0430\u043a\u0442\u0443 \u0441\u0435\u0433\u043e\u0434\u043d\u044f / \u0441\u0434\u0435\u043b\u0430\u043d\u043e / - / baseline \u0432\u0435\u0440\u0441\u0438\u044f 3, \u0438\u0441\u0442\u043e\u0447\u043d\u0438\u043a\u043e\u0432 47, \u0443\u0440\u043e\u0432\u043d\u0435\u0439 71; \u0432\u0438\u0442\u0440\u0438\u043d\u0430 \u043f\u0435\u0440\u0435\u0441\u043e\u0431\u0440\u0430\u043d\u0430, \u0432\u0441\u0435\u0433\u043e 86 \u0441\u0442\u0440\u043e\u043a, \u0436\u0430\u043b\u043e\u0431 \u043d\u0430 \u043d\u043e\u0432\u044b\u0435 \u043f\u043e\u043b\u044f \u043d\u0435\u0442"
NEW1 = "- L8 / \u043c\u0430\u0442\u0440\u0438\u0446\u0430 \u0437\u0430\u0432\u0438\u0441\u0438\u043c\u043e\u0441\u0442\u0435\u0439 \u0441\u043b\u0443\u0436\u0431 / \u0441\u0434\u0435\u043b\u0430\u043d\u043e / \u043f\u0435\u0440\u0435\u043d\u0435\u0441\u0442\u0438 \u043f\u0440\u0435\u0434\u043b\u043e\u0436\u0435\u043d\u0438\u0435 \u043e \u0441\u0442\u043e\u0440\u043e\u0436\u0430\u0445 \u0441\u043b\u0443\u0436\u0431 \u0432 \u043f\u043b\u0430\u043d / \u0434\u043e\u043a\u0443\u043c\u0435\u043d\u0442 perpl-matrica-zavisimostei-sluzhb 1.0.0, \u0441\u043d\u0438\u043c\u043e\u043a \u0441\u043b\u0443\u0436\u0431 24.12.2026"
DOC1 = "- R-perpl-karta-rabot / \u0440\u0435\u0435\u0441\u0442\u0440, \u0432\u0435\u0440\u0441\u0438\u044f 1.1.0 / \u0437\u0430\u0440\u0435\u0433\u0438\u0441\u0442\u0440\u0438\u0440\u043e\u0432\u0430\u043d / - / perpl-docs-registry.json"
DOC2 = "- R-perpl-matrica-zavisimostei-sluzhb / \u0440\u0435\u0435\u0441\u0442\u0440, \u0432\u0435\u0440\u0441\u0438\u044f 1.0.0 / \u0437\u0430\u0440\u0435\u0433\u0438\u0441\u0442\u0440\u0438\u0440\u043e\u0432\u0430\u043d / - / perpl-docs-registry.json"

@flow(name="perpl-kartasync")
def perpl_kartasync():
    ts = time.strftime("%Y%m%d-%H%M%S")
    shutil.copy2(DOC, DOC + ".bak-" + ts)
    with open(DOC, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    out = []
    hitL7 = 0
    hitR = 0
    for l in lines:
        if l.startswith("- L7 /"):
            out.append(L7)
            hitL7 += 1
        elif l.startswith("- R-perplexity-requirements"):
            out.append(l)
            out.append(DOC1)
            out.append(DOC2)
            hitR += 1
        elif l.startswith("\u0412\u0435\u0440\u0441\u0438\u044f 1.0.0."):
            out.append(l.replace("1.0.0", "1.1.0", 1))
        else:
            out.append(l)
    if hitL7 == 1:
        for i, l in enumerate(out):
            if l.startswith("- L7 /"):
                out.insert(i + 1, NEW1)
                break
    data = (chr(10).join(out) + chr(10)).encode("utf-8")
    with open(DOC, "wb") as f:
        f.write(data)
    print("DOC hitL7=" + str(hitL7) + " hitR=" + str(hitR) + " lines=" + str(len(out)) + " size=" + str(len(data)))
    with open(DOC, "r", encoding="utf-8") as f:
        t = f.read()
    print("CHK l7done=" + str("L7 / \u043e\u0431\u043d\u043e\u0432\u043b\u0435\u043d\u0438\u0435 baseline" in t) + " l8=" + str("- L8 /" in t) + " ver=" + str("1.1.0" in t))
    shutil.copy2(REG, REG + ".bak-" + ts)
    with open(REG, "r", encoding="utf-8") as f:
        reg = json.load(f)
    for d in reg.get("documents", []):
        if d.get("id") == "perpl-karta-rabot":
            d["version"] = "1.1.0"
            d["revised"] = "2026-12-24"
            d["size"] = len(data)
            d["sha256"] = hashlib.sha256(data).hexdigest().upper()
    reg["registry_version"] = "2.14.1"
    reg["generated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    tmp = REG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, REG)
    print("REG 2.14.1")
    shutil.copy2(CHG, CHG + ".bak-" + ts)
    with open(CHG, "r", encoding="utf-8") as f:
        cl = f.read().splitlines()
    entry = ["## [perpl-karta-rabot 1.1.0] - 2026-12-24", "", "- perpl-karta-rabot.md: \u0432\u0435\u0440\u0441\u0438\u044f 1.1.0. \u041b\u0438\u043d\u0438\u044f L7 \u043f\u0435\u0440\u0435\u0432\u0435\u0434\u0435\u043d\u0430 \u0432 \u0441\u0434\u0435\u043b\u0430\u043d\u043e \u043f\u043e \u0444\u0430\u043a\u0442\u0443 baseline 3 \u0438 \u0432\u0438\u0442\u0440\u0438\u043d\u044b, \u0434\u043e\u0431\u0430\u0432\u043b\u0435\u043d\u0430 \u043b\u0438\u043d\u0438\u044f \u043c\u0430\u0442\u0440\u0438\u0446\u044b \u0441\u043b\u0443\u0436\u0431, \u0432 \u0440\u0430\u0437\u0434\u0435\u043b \u0434\u043e\u043a\u0443\u043c\u0435\u043d\u0442\u043e\u0432 \u0434\u043e\u0431\u0430\u0432\u043b\u0435\u043d\u044b \u0434\u0432\u0430 \u043d\u043e\u0432\u044b\u0445 \u0434\u043e\u043a\u0443\u043c\u0435\u043d\u0442\u0430.", ""]
    idx = 0
    for i, l in enumerate(cl):
        if l.startswith("## ["):
            idx = i
            break
    new = cl[:idx] + entry + cl[idx:]
    with open(CHG, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(chr(10).join(new) + chr(10))
    print("CHG " + str(len(cl)) + " -> " + str(len(new)))

if __name__ == "__main__":
    perpl_kartasync()
