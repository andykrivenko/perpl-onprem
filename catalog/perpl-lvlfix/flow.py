import datetime
import hashlib
import json
import os
import shutil
from prefect import flow

BASE = "C:/Perpl_onprem/state/params/baseline.json"
MIRROR = "C:/Perpl_onprem/docs/perpl-laptop2-params-baseline.json"
REG = "C:/Perpl_onprem/docs/perpl-docs-registry.json"
CHG = "C:/Perpl_onprem/docs/perpl-docs-changelog.md"

ADD = ["limitguard.state_path", "change_semantics.hot", "change_semantics.restart_required"]

@flow
def perpl_lvlfix():
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    with open(BASE, "r", encoding="utf-8") as f:
        raw = f.read()
    indent = 2 if raw.splitlines()[1].startswith('  "') else 1
    data = json.loads(raw)
    lev = data.setdefault("levels", {})
    added = 0
    for k in ADD:
        if k not in lev:
            lev[k] = "core"
            added += 1
    data["levels"] = dict(sorted(lev.items()))
    out = json.dumps(data, ensure_ascii=False, indent=indent) + chr(10)
    shutil.copy2(BASE, BASE + ".bak-" + ts)
    with open(BASE, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(out)
    with open(BASE, "r", encoding="utf-8") as f:
        back = f.read()
    print("LEVELS added=" + str(added) + " total=" + str(len(data["levels"])) + " baseok=" + str(back == out))
    if back != out:
        return
    shutil.copy2(MIRROR, MIRROR + ".bak-" + ts)
    with open(MIRROR, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(out)
    with open(MIRROR, "r", encoding="utf-8") as f:
        mraw = f.read()
    print("MIRROR eq=" + str(mraw == out))
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(REG, "r", encoding="utf-8") as f:
        reg = json.load(f)
    hit = 0
    for d in reg.get("documents", []):
        if d.get("id") == "perpl-laptop2-params-baseline":
            d["version"] = "1.4.0"
            d["revised"] = "2026-12-24"
            d["size"] = len(out.encode("utf-8"))
            d["sha256"] = hashlib.sha256(out.encode("utf-8")).hexdigest().upper()
            hit += 1
    reg["registry_version"] = "2.20.0"
    reg["generated"] = now
    tmp = REG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, REG)
    print("REG hit=" + str(hit) + " ver=2.20.0")
    shutil.copy2(CHG, CHG + ".bak-" + ts)
    with open(CHG, "r", encoding="utf-8") as f:
        cl = f.read().splitlines()
    entry = ["## [perpl-laptop2-params-baseline 1.4.0] - 2026-12-24", "", "- perpl-laptop2-params-baseline.json: уровень core проставлен трём параметрам, которые витрина показывала без уровня; всего уровней 74.", ""]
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
    perpl_lvlfix()
