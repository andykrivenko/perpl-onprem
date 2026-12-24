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

SRC = {
    "limitguard.listen_port": "\u043f\u0435\u0440\u0435\u043c\u0435\u043d\u043d\u0430\u044f LIMIT_LISTEN, \u0443\u043c\u043e\u043b\u0447\u0430\u043d\u0438\u0435 8099, tools/mcp-limit.js:6",
    "limitguard.upstream_port": "\u043f\u0435\u0440\u0435\u043c\u0435\u043d\u043d\u0430\u044f LIMIT_UPSTREAM_PORT, \u0443\u043c\u043e\u043b\u0447\u0430\u043d\u0438\u0435 8100, tools/mcp-limit.js:8",
    "limitguard.journal_path": "\u043f\u0435\u0440\u0435\u043c\u0435\u043d\u043d\u0430\u044f LIMIT_JOURNAL, \u0443\u043c\u043e\u043b\u0447\u0430\u043d\u0438\u0435 \u0432 state, tools/mcp-limit.js:10",
    "limitguard.state_path": "\u043f\u0435\u0440\u0435\u043c\u0435\u043d\u043d\u0430\u044f LIMIT_STATE, \u0443\u043c\u043e\u043b\u0447\u0430\u043d\u0438\u0435 \u0432 state, tools/mcp-limit.js:13",
}
CHGLINE = "- perpl-laptop2-params-baseline.json: \u0443\u0442\u043e\u0447\u043d\u0435\u043d\u044b \u043c\u0435\u0441\u0442\u0430 \u0447\u0435\u0442\u044b\u0440\u0451\u0445 \u043f\u0430\u0440\u0430\u043c\u0435\u0442\u0440\u043e\u0432 \u043e\u0433\u0440\u0430\u043d\u0438\u0447\u0438\u0442\u0435\u043b\u044f, \u043e\u043d\u0438 \u0437\u0430\u0434\u0430\u044e\u0442\u0441\u044f \u043f\u0435\u0440\u0435\u043c\u0435\u043d\u043d\u044b\u043c\u0438 \u043e\u043a\u0440\u0443\u0436\u0435\u043d\u0438\u044f \u0441 \u0443\u043c\u043e\u043b\u0447\u0430\u043d\u0438\u044f\u043c\u0438 \u0432 tools/mcp-limit.js."

@flow
def perpl_places4():
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    with open(BASE, "r", encoding="utf-8") as f:
        raw = f.read()
    indent = 2 if raw.splitlines()[1].startswith('  "') else 1
    data = json.loads(raw)
    sources = data.setdefault("sources", {})
    upd = 0
    for k, v in SRC.items():
        sources[k] = v
        upd += 1
    data["sources"] = dict(sorted(sources.items()))
    out = json.dumps(data, ensure_ascii=False, indent=indent) + chr(10)
    shutil.copy2(BASE, BASE + ".bak-" + ts)
    with open(BASE, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(out)
    with open(BASE, "r", encoding="utf-8") as f:
        back = f.read()
    print("UPD " + str(upd) + " SRC " + str(len(data["sources"])) + " baseok=" + str(back == out))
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
            d["version"] = "1.5.0"
            d["revised"] = "2026-12-24"
            d["size"] = len(out.encode("utf-8"))
            d["sha256"] = hashlib.sha256(out.encode("utf-8")).hexdigest().upper()
            hit += 1
    reg["registry_version"] = "2.22.0"
    reg["generated"] = now
    tmp = REG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, REG)
    print("REG hit=" + str(hit) + " ver=2.22.0")
    shutil.copy2(CHG, CHG + ".bak-" + ts)
    with open(CHG, "r", encoding="utf-8") as f:
        cl = f.read().splitlines()
    entry = ["## [perpl-laptop2-params-baseline 1.5.0] - 2026-12-24", "", CHGLINE, ""]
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
    perpl_places4()
