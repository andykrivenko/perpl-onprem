import datetime
import hashlib
import json
import os
import re
import shutil
from prefect import flow

BASE = "C:/Perpl_onprem/state/params/baseline.json"
MIRROR = "C:/Perpl_onprem/docs/perpl-laptop2-params-baseline.json"
MX = "C:/Perpl_onprem/docs/perpl-matrica-zavisimostei-sluzhb.md"
REG = "C:/Perpl_onprem/docs/perpl-docs-registry.json"
CHG = "C:/Perpl_onprem/docs/perpl-docs-changelog.md"
HB = "C:/Perpl_onprem/state/ops/session-heartbeat.txt"

CHGB = "- perpl-laptop2-params-baseline.json: \u0432\u043d\u0443\u0442\u0440\u0435\u043d\u043d\u044f\u044f \u0432\u0435\u0440\u0441\u0438\u044f \u0441\u043e\u0434\u0435\u0440\u0436\u0438\u043c\u043e\u0433\u043e \u043f\u043e\u0434\u043d\u044f\u0442\u0430 \u0434\u043e 4, \u043f\u043e\u0442\u043e\u043c\u0443 \u0447\u0442\u043e \u043c\u0435\u0441\u0442\u0430 \u0438 \u0443\u0440\u043e\u0432\u043d\u0438 \u043f\u0440\u0430\u0432\u0438\u043b\u0438\u0441\u044c \u043f\u043e\u0441\u043b\u0435 \u0442\u0440\u0435\u0442\u044c\u0435\u0439 \u0432\u0435\u0440\u0441\u0438\u0438."
CHGM = "- perpl-matrica-zavisimostei-sluzhb.md: \u0432\u0435\u0440\u0441\u0438\u044f 1.4.0, \u0441\u0441\u044b\u043b\u043a\u0430 \u043d\u0430 baseline \u043f\u0440\u0438\u0432\u0435\u0434\u0435\u043d\u0430 \u043a \u0432\u0435\u0440\u0441\u0438\u0438 4."

@flow
def perpl_versync():
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    with open(BASE, "r", encoding="utf-8") as f:
        raw = f.read()
    indent = 2 if raw.splitlines()[1].startswith('  "') else 1
    data = json.loads(raw)
    old = data.get("version")
    data["version"] = 4
    out = json.dumps(data, ensure_ascii=False, indent=indent) + chr(10)
    shutil.copy2(BASE, BASE + ".bak-" + ts)
    with open(BASE, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(out)
    with open(BASE, "r", encoding="utf-8") as f:
        back = f.read()
    print("BASE old=" + str(old) + " ok=" + str(back == out))
    if back != out:
        return
    shutil.copy2(MIRROR, MIRROR + ".bak-" + ts)
    with open(MIRROR, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(out)
    with open(MIRROR, "r", encoding="utf-8") as f:
        mraw = f.read()
    print("MIRROR eq=" + str(mraw == out))
    with open(MX, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    fixed = 0
    for i, l in enumerate(lines):
        if l.startswith("Версия 1."):
            lines[i] = re.sub(r"1\.\d+\.\d+", "1.4.0", l, count=1)
        elif "версия 3 от" in l:
            lines[i] = l.replace("версия 3 от", "версия 4 от", 1)
            fixed += 1
    mout = chr(10).join(lines) + chr(10)
    shutil.copy2(MX, MX + ".bak-" + ts)
    with open(MX, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(mout)
    with open(MX, "r", encoding="utf-8") as f:
        mb = f.read()
    print("MX fixed=" + str(fixed) + " ok=" + str(mb == mout))
    if mb != mout:
        return
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(REG, "r", encoding="utf-8") as f:
        reg = json.load(f)
    hb2 = 0
    hm2 = 0
    for d in reg.get("documents", []):
        if d.get("id") == "perpl-laptop2-params-baseline":
            d["version"] = "1.6.0"
            d["revised"] = "2026-12-24"
            d["size"] = len(back.encode("utf-8"))
            d["sha256"] = hashlib.sha256(back.encode("utf-8")).hexdigest().upper()
            hb2 += 1
        if d.get("file") == "perpl-matrica-zavisimostei-sluzhb.md":
            d["version"] = "1.4.0"
            d["revised"] = "2026-12-24"
            d["size"] = len(mb.encode("utf-8"))
            d["sha256"] = hashlib.sha256(mb.encode("utf-8")).hexdigest().upper()
            hm2 += 1
    reg["registry_version"] = "2.24.0"
    reg["generated"] = now
    tmp = REG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, REG)
    print("REG base=" + str(hb2) + " mx=" + str(hm2) + " ver=2.24.0")
    shutil.copy2(CHG, CHG + ".bak-" + ts)
    with open(CHG, "r", encoding="utf-8") as f:
        cl = f.read().splitlines()
    entry = ["## [perpl-laptop2-params-baseline 1.6.0] - 2026-12-24", "", CHGB, "",
             "## [perpl-matrica-zavisimostei-sluzhb 1.4.0] - 2026-12-24", "", CHGM, ""]
    ci = 0
    for i, l in enumerate(cl):
        if l.startswith("## ["):
            ci = i
            break
    nn = cl[:ci] + entry + cl[ci:]
    with open(CHG, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(chr(10).join(nn) + chr(10))
    print("CHG " + str(len(cl)) + " -> " + str(len(nn)))
    with open(HB, "r", encoding="utf-8") as f:
        hbv = f.read()
    prev = hbv.splitlines()[0].split()[0] if hbv.splitlines() else ""
    hbnew = now + " working" + chr(10) + "auto_prev=" + prev + chr(10) + "agent=" + now + " status=working note=version-sync" + chr(10)
    shutil.copy2(HB, HB + ".bak-" + ts)
    with open(HB, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(hbnew)
    print("HB ok=" + str(open(HB, encoding="utf-8").read() == hbnew))

if __name__ == "__main__":
    perpl_versync()
