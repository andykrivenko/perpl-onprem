import datetime
import hashlib
import json
import os
import re
import shutil
from prefect import flow

MX = "C:/Perpl_onprem/docs/perpl-matrica-zavisimostei-sluzhb.md"
REG = "C:/Perpl_onprem/docs/perpl-docs-registry.json"
CHG = "C:/Perpl_onprem/docs/perpl-docs-changelog.md"
HB = "C:/Perpl_onprem/state/ops/session-heartbeat.txt"

BLOCK = [
    "## 1\u0431. \u0421\u0432\u0435\u0440\u043a\u0430 \u0434\u043e\u0447\u0435\u0440\u043d\u0438\u0445 \u043f\u0440\u043e\u0446\u0435\u0441\u0441\u043e\u0432 \u0441\u043e \u0441\u043b\u0443\u0436\u0431\u0430\u043c\u0438",
    "",
    "- perpl-bridge: \u0441\u043b\u0443\u0436\u0431\u0430 nssm 1648, \u0434\u0430\u043b\u0435\u0435 cmd.exe 4040, \u0434\u0430\u043b\u0435\u0435 mcp-proxy.exe 5184.",
    "- perpl-limit: \u0441\u043b\u0443\u0436\u0431\u0430 nssm 13876, \u0434\u0430\u043b\u0435\u0435 node.exe 6168, \u043e\u043d \u0441\u043b\u0443\u0448\u0430\u0435\u0442 8099.",
    "- perpl-engine: \u0441\u043b\u0443\u0436\u0431\u0430 nssm 15048, \u0434\u0430\u043b\u0435\u0435 cmd.exe 760, \u0434\u0430\u043b\u0435\u0435 node.exe 12616.",
    "- ngrok: ngrok.exe 5376, \u0434\u043e\u0447\u0435\u0440\u043d\u0438\u0445 \u043f\u0440\u043e\u0446\u0435\u0441\u0441\u043e\u0432 \u043d\u0435\u0442.",
    "- AgentSecretsAPI: python.exe 17268, \u0434\u043e\u0447\u0435\u0440\u043d\u0438\u0445 \u043f\u0440\u043e\u0446\u0435\u0441\u0441\u043e\u0432 \u043d\u0435\u0442.",
    "- \u0417\u0430\u043c\u0435\u0440 24.12.2026 \u043f\u043e \u0434\u0435\u0440\u0435\u0432\u0443 \u043f\u0440\u043e\u0446\u0435\u0441\u0441\u043e\u0432 Windows, \u043f\u043e\u043b\u0435 ParentProcessId.",
    "",
]
CHGLINE = "- perpl-matrica-zavisimostei-sluzhb.md: \u0432\u0435\u0440\u0441\u0438\u044f 1.3.0, \u0440\u0430\u0437\u0434\u0435\u043b 1\u0431 \u0441\u043e \u0441\u0432\u0435\u0440\u043a\u043e\u0439 \u0434\u043e\u0447\u0435\u0440\u043d\u0438\u0445 \u043f\u0440\u043e\u0446\u0435\u0441\u0441\u043e\u0432: \u043c\u043e\u0441\u0442 \u0438\u0434\u0451\u0442 \u0447\u0435\u0440\u0435\u0437 cmd \u043a mcp-proxy, \u043e\u0433\u0440\u0430\u043d\u0438\u0447\u0438\u0442\u0435\u043b\u044c \u0447\u0435\u0440\u0435\u0437 node, \u0443 ngrok \u0438 API \u0434\u043e\u0447\u0435\u0440\u043d\u0438\u0445 \u043d\u0435\u0442."

@flow
def perpl_mxchild():
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    with open(MX, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    idx = -1
    for i, l in enumerate(lines):
        if l.startswith("## 2."):
            idx = i
            break
    if idx < 0:
        print("NO ANCHOR")
        return
    for i, l in enumerate(lines):
        if l.startswith("Версия 1."):
            lines[i] = re.sub(r"1\.\d+\.\d+", "1.3.0", l, count=1)
            break
    lines = lines[:idx] + BLOCK + lines[idx:]
    out = chr(10).join(lines) + chr(10)
    shutil.copy2(MX, MX + ".bak-" + ts)
    with open(MX, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(out)
    with open(MX, "r", encoding="utf-8") as f:
        back = f.read()
    print("MX ok=" + str(back == out) + " lines=" + str(len(back.splitlines())) + " bytes=" + str(len(back.encode("utf-8"))))
    if back != out:
        return
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(REG, "r", encoding="utf-8") as f:
        reg = json.load(f)
    hit = 0
    for d in reg.get("documents", []):
        if d.get("file") == "perpl-matrica-zavisimostei-sluzhb.md":
            d["version"] = "1.3.0"
            d["revised"] = "2026-12-24"
            d["size"] = len(back.encode("utf-8"))
            d["sha256"] = hashlib.sha256(back.encode("utf-8")).hexdigest().upper()
            hit += 1
    reg["registry_version"] = "2.23.0"
    reg["generated"] = now
    tmp = REG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, REG)
    print("REG hit=" + str(hit) + " ver=2.23.0")
    shutil.copy2(CHG, CHG + ".bak-" + ts)
    with open(CHG, "r", encoding="utf-8") as f:
        cl = f.read().splitlines()
    entry = ["## [perpl-matrica-zavisimostei-sluzhb 1.3.0] - 2026-12-24", "", CHGLINE, ""]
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
        hb = f.read()
    prev = hb.splitlines()[0].split()[0] if hb.splitlines() else ""
    hbnew = now + " working" + chr(10) + "auto_prev=" + prev + chr(10) + "agent=" + now + " status=working note=matrix-childmap" + chr(10)
    shutil.copy2(HB, HB + ".bak-" + ts)
    with open(HB, "w", encoding="utf-8", newline=chr(10)) as f:
        f.write(hbnew)
    with open(HB, "r", encoding="utf-8") as f:
        hb2 = f.read()
    print("HB ok=" + str(hb2 == hbnew))

if __name__ == "__main__":
    perpl_mxchild()
