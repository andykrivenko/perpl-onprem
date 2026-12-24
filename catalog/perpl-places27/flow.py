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
    "limitguard.requests_per_minute": "\u0437\u043d\u0430\u0447\u0435\u043d\u0438\u044f \u043f\u043e \u0443\u043c\u043e\u043b\u0447\u0430\u043d\u0438\u044e \u0432 \u043a\u043e\u0434\u0435 \u043e\u0433\u0440\u0430\u043d\u0438\u0447\u0438\u0442\u0435\u043b\u044f, tools/mcp-limit.js",
    "limitguard.burst": "\u0437\u043d\u0430\u0447\u0435\u043d\u0438\u044f \u043f\u043e \u0443\u043c\u043e\u043b\u0447\u0430\u043d\u0438\u044e \u0432 \u043a\u043e\u0434\u0435 \u043e\u0433\u0440\u0430\u043d\u0438\u0447\u0438\u0442\u0435\u043b\u044f, tools/mcp-limit.js",
    "limitguard.call_bytes": "\u0437\u043d\u0430\u0447\u0435\u043d\u0438\u044f \u043f\u043e \u0443\u043c\u043e\u043b\u0447\u0430\u043d\u0438\u044e \u0432 \u043a\u043e\u0434\u0435 \u043e\u0433\u0440\u0430\u043d\u0438\u0447\u0438\u0442\u0435\u043b\u044f, tools/mcp-limit.js",
    "limitguard.concurrent": "\u0437\u043d\u0430\u0447\u0435\u043d\u0438\u044f \u043f\u043e \u0443\u043c\u043e\u043b\u0447\u0430\u043d\u0438\u044e \u0432 \u043a\u043e\u0434\u0435 \u043e\u0433\u0440\u0430\u043d\u0438\u0447\u0438\u0442\u0435\u043b\u044f, tools/mcp-limit.js",
    "limitguard.mode": "\u0437\u043d\u0430\u0447\u0435\u043d\u0438\u044f \u043f\u043e \u0443\u043c\u043e\u043b\u0447\u0430\u043d\u0438\u044e \u0432 \u043a\u043e\u0434\u0435 \u043e\u0433\u0440\u0430\u043d\u0438\u0447\u0438\u0442\u0435\u043b\u044f, tools/mcp-limit.js",
    "limitguard.listen_port": "\u043f\u043e \u0438\u043c\u0435\u043d\u0438 \u0432 \u043a\u043e\u0434\u0435 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u043e, \u043f\u043e\u0434\u0442\u0432\u0435\u0440\u0436\u0434\u0435\u043d\u043e \u0437\u0430\u043c\u0435\u0440\u043e\u043c \u043f\u0440\u043e\u0441\u043b\u0443\u0448\u0438\u0432\u0430\u043d\u0438\u044f 8099",
    "limitguard.upstream_port": "\u043f\u043e \u0438\u043c\u0435\u043d\u0438 \u0432 \u043a\u043e\u0434\u0435 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u043e, \u043f\u043e\u0434\u0442\u0432\u0435\u0440\u0436\u0434\u0435\u043d\u043e \u0437\u0430\u043c\u0435\u0440\u043e\u043c \u043c\u043e\u0441\u0442\u0430 8100",
    "limitguard.journal_path": "\u043f\u043e \u0438\u043c\u0435\u043d\u0438 \u0432 \u043a\u043e\u0434\u0435 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u043e, \u043e\u043f\u0438\u0441\u0430\u043d\u043e \u0442\u043e\u043b\u044c\u043a\u043e \u0432 \u043e\u043f\u0438\u0441\u0438",
    "limitguard.state_path": "\u043f\u043e \u0438\u043c\u0435\u043d\u0438 \u0432 \u043a\u043e\u0434\u0435 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u043e, \u043e\u043f\u0438\u0441\u0430\u043d\u043e \u0442\u043e\u043b\u044c\u043a\u043e \u0432 \u043e\u043f\u0438\u0441\u0438",
    "retention.db_backup_copies": "\u0441\u0432\u043e\u0439\u0441\u0442\u0432\u0430 \u0437\u0430\u0434\u0430\u0447\u0438 \u0440\u0435\u0437\u0435\u0440\u0432\u043d\u043e\u0433\u043e \u043a\u043e\u043f\u0438\u0440\u043e\u0432\u0430\u043d\u0438\u044f, \u0447\u0438\u0442\u0430\u0435\u0442 tools/as_backup.ps1",
    "retention.db_backup_copies_note": "\u043f\u043e\u044f\u0441\u043d\u0435\u043d\u0438\u0435 \u0432 \u043e\u043f\u0438\u0441\u0438, \u043d\u0435 \u043e\u0442\u0434\u0435\u043b\u044c\u043d\u044b\u0439 \u043f\u0430\u0440\u0430\u043c\u0435\u0442\u0440",
    "retention.limitguard_journal_days": "\u0447\u0438\u0442\u0430\u0435\u0442 \u043f\u043e\u0442\u043e\u043a perpl-janitordry \u0438\u0437 \u043e\u043f\u0438\u0441\u0438",
    "timeouts_seconds.as_cli_default": "\u043f\u043e \u0438\u043c\u0435\u043d\u0438 \u0432 \u043a\u043e\u0434\u0435 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u043e, \u043e\u043f\u0438\u0441\u0430\u043d\u043e \u0442\u043e\u043b\u044c\u043a\u043e \u0432 \u043e\u043f\u0438\u0441\u0438",
    "timeouts_seconds.as_cli_list_set_delete": "\u043f\u043e \u0438\u043c\u0435\u043d\u0438 \u0432 \u043a\u043e\u0434\u0435 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u043e, \u043e\u043f\u0438\u0441\u0430\u043d\u043e \u0442\u043e\u043b\u044c\u043a\u043e \u0432 \u043e\u043f\u0438\u0441\u0438",
    "timeouts_seconds.as_cli_doctor": "\u043f\u043e \u0438\u043c\u0435\u043d\u0438 \u0432 \u043a\u043e\u0434\u0435 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u043e, \u043e\u043f\u0438\u0441\u0430\u043d\u043e \u0442\u043e\u043b\u044c\u043a\u043e \u0432 \u043e\u043f\u0438\u0441\u0438",
    "timeouts_seconds.as_cli_version": "\u043f\u043e \u0438\u043c\u0435\u043d\u0438 \u0432 \u043a\u043e\u0434\u0435 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u043e, \u043e\u043f\u0438\u0441\u0430\u043d\u043e \u0442\u043e\u043b\u044c\u043a\u043e \u0432 \u043e\u043f\u0438\u0441\u0438",
    "timeouts_seconds.panel_stop": "\u043f\u043e \u0438\u043c\u0435\u043d\u0438 \u0432 \u043a\u043e\u0434\u0435 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u043e, \u043e\u043f\u0438\u0441\u0430\u043d\u043e \u0442\u043e\u043b\u044c\u043a\u043e \u0432 \u043e\u043f\u0438\u0441\u0438",
    "timeouts_seconds.panel_diag": "\u043f\u043e \u0438\u043c\u0435\u043d\u0438 \u0432 \u043a\u043e\u0434\u0435 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u043e, \u043e\u043f\u0438\u0441\u0430\u043d\u043e \u0442\u043e\u043b\u044c\u043a\u043e \u0432 \u043e\u043f\u0438\u0441\u0438",
    "timeouts_seconds.panel_health": "\u043f\u043e \u0438\u043c\u0435\u043d\u0438 \u0432 \u043a\u043e\u0434\u0435 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u043e, \u043e\u043f\u0438\u0441\u0430\u043d\u043e \u0442\u043e\u043b\u044c\u043a\u043e \u0432 \u043e\u043f\u0438\u0441\u0438",
    "timeouts_seconds.panel_status": "\u043f\u043e \u0438\u043c\u0435\u043d\u0438 \u0432 \u043a\u043e\u0434\u0435 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u043e, \u043e\u043f\u0438\u0441\u0430\u043d\u043e \u0442\u043e\u043b\u044c\u043a\u043e \u0432 \u043e\u043f\u0438\u0441\u0438",
    "timeouts_seconds.panel_form": "\u043f\u043e \u0438\u043c\u0435\u043d\u0438 \u0432 \u043a\u043e\u0434\u0435 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u043e, \u043e\u043f\u0438\u0441\u0430\u043d\u043e \u0442\u043e\u043b\u044c\u043a\u043e \u0432 \u043e\u043f\u0438\u0441\u0438",
    "probe.alive_status_codes": "\u043f\u043e \u0438\u043c\u0435\u043d\u0438 \u0432 \u043a\u043e\u0434\u0435 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u043e, \u043e\u043f\u0438\u0441\u0430\u043d\u043e \u0442\u043e\u043b\u044c\u043a\u043e \u0432 \u043e\u043f\u0438\u0441\u0438",
    "probe.failure_threshold": "\u043f\u043e \u0438\u043c\u0435\u043d\u0438 \u0432 \u043a\u043e\u0434\u0435 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u043e, \u043e\u043f\u0438\u0441\u0430\u043d\u043e \u0442\u043e\u043b\u044c\u043a\u043e \u0432 \u043e\u043f\u0438\u0441\u0438",
    "flow_retries.retries": "\u0434\u0435\u043a\u043e\u0440\u0430\u0442\u043e\u0440\u044b \u043f\u043e\u0442\u043e\u043a\u043e\u0432, \u043d\u0430\u043f\u0440\u0438\u043c\u0435\u0440 catalog/perpl-public-probe/flow.py",
    "flow_retries.retry_delay_seconds": "\u0434\u0435\u043a\u043e\u0440\u0430\u0442\u043e\u0440\u044b \u043f\u043e\u0442\u043e\u043a\u043e\u0432, \u043d\u0430\u043f\u0440\u0438\u043c\u0435\u0440 catalog/perpl-public-probe/flow.py",
    "change_semantics.hot": "\u043e\u043f\u0438\u0441\u0430\u043d\u0438\u0435 \u0441\u043c\u044b\u0441\u043b\u0430 \u0432 docs/perpl-params-schema.json",
    "change_semantics.restart_required": "\u043e\u043f\u0438\u0441\u0430\u043d\u0438\u0435 \u0441\u043c\u044b\u0441\u043b\u0430 \u0432 docs/perpl-params-schema.json",
}

@flow
def perpl_places27():
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    with open(BASE, "r", encoding="utf-8") as f:
        raw = f.read()
    indent = 2 if raw.splitlines()[1].startswith('  "') else 1
    data = json.loads(raw)
    sources = data.setdefault("sources", {})
    added = 0
    skipped = 0
    for k, v in SRC.items():
        if k in sources:
            skipped += 1
        else:
            sources[k] = v
            added += 1
    data["sources"] = dict(sorted(sources.items()))
    out = json.dumps(data, ensure_ascii=False, indent=indent) + chr(10)
    shutil.copy2(BASE, BASE + ".bak-" + ts)
    with open(BASE, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(out)
    with open(BASE, "r", encoding="utf-8") as f:
        back = f.read()
    print("ADDED " + str(added) + " SKIP " + str(skipped) + " SRC " + str(len(data["sources"])))
    print("BASE ok=" + str(back == out) + " bytes=" + str(len(back.encode("utf-8"))))
    if back != out:
        return
    shutil.copy2(MIRROR, MIRROR + ".bak-" + ts)
    with open(MIRROR, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(out)
    with open(MIRROR, "r", encoding="utf-8") as f:
        mraw = f.read()
    print("MIRROR eq=" + str(mraw == out) + " bytes=" + str(len(mraw.encode("utf-8"))))
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(REG, "r", encoding="utf-8") as f:
        reg = json.load(f)
    hit = 0
    for d in reg.get("documents", []):
        if d.get("id") == "perpl-laptop2-params-baseline":
            d["version"] = "1.3.0"
            d["revised"] = "2026-12-24"
            d["size"] = len(out.encode("utf-8"))
            d["sha256"] = hashlib.sha256(out.encode("utf-8")).hexdigest().upper()
            hit += 1
    reg["registry_version"] = "2.19.0"
    reg["generated"] = now
    tmp = REG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, REG)
    with open(REG, "r", encoding="utf-8") as f:
        chk = json.load(f)
    print("REG hit=" + str(hit) + " ver=" + str(chk.get("registry_version")) + " docs=" + str(len(chk.get("documents", []))))
    shutil.copy2(CHG, CHG + ".bak-" + ts)
    with open(CHG, "r", encoding="utf-8") as f:
        cl = f.read().splitlines()
    entry = ["## [perpl-laptop2-params-baseline 1.3.0] - 2026-12-24", "", "- perpl-laptop2-params-baseline.json: \u0437\u0430\u043f\u0438\u0441\u0430\u043d\u044b \u043c\u0435\u0441\u0442\u0430 \u0437\u0430\u0434\u0430\u043d\u0438\u044f \u0434\u043b\u044f 27 \u043f\u0430\u0440\u0430\u043c\u0435\u0442\u0440\u043e\u0432, \u043a\u043e\u0442\u043e\u0440\u044b\u0435 \u0432\u0438\u0442\u0440\u0438\u043d\u0430 \u043f\u043e\u043a\u0430\u0437\u044b\u0432\u0430\u043b\u0430 \u0431\u0435\u0437 \u043c\u0435\u0441\u0442\u0430; \u0437\u0430\u043f\u0438\u0441\u0435\u0439 \u043c\u0435\u0441\u0442\u0430 \u0441\u0442\u0430\u043b\u043e 74.", ""]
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
    perpl_places27()
