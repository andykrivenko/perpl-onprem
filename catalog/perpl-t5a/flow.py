import json
import os
import subprocess
from prefect import flow

PLAN = "C:/Perpl_onprem/docs/perpl-plan-dovodki-laptop2.md"
MS = ["\u0440\u0430\u0431\u043e\u0447\u0435\u0439 \u0441\u0435\u0441\u0441\u0438\u0438", "\u043e\u0442\u0441\u0442\u0430\u0432\u0430\u043d\u0438\u0435", "25 \u043c\u0438\u043d\u0443\u0442", "\u043f\u0443\u043b\u044c\u0441"]
LOG = "C:/Perpl_onprem/logs/as-api.out.log"
ROOTS = ["C:/Perpl_onprem/catalog", "C:/Perpl_onprem/tools", "C:/Perpl_onprem/bin"]
NEEDLE = "/v1/models"

@flow
def perpl_t5a():
    with open(PLAN, "r", encoding="utf-8") as f:
        p = f.read().splitlines()
    for m in MS:
        hits = [i + 1 for i, ln in enumerate(p) if m in ln]
        print("M " + json.dumps(m, ensure_ascii=True) + " " + str(len(hits)) + " " + ",".join(str(x) for x in hits[:3]))
    if os.path.exists(LOG):
        with open(LOG, "r", encoding="utf-8", errors="replace") as f:
            ls = f.read().splitlines()
        print("LOGN " + str(len(ls)))
        for i in range(max(0, len(ls) - 4), len(ls)):
            print("LT " + json.dumps(ls[i][:70], ensure_ascii=True))
    hits = 0
    for root in ROOTS:
        for dirpath, dirnames, filenames in os.walk(root):
            for fn in filenames:
                if not fn.endswith((".py", ".js", ".cmd", ".ps1", ".json", ".md")):
                    continue
                fp = os.path.join(dirpath, fn)
                try:
                    if os.path.getsize(fp) > 400000:
                        continue
                    with open(fp, "r", encoding="utf-8", errors="replace") as f:
                        for j, ln in enumerate(f.read().splitlines()):
                            if NEEDLE in ln:
                                hits += 1
                                if hits <= 6:
                                    print("F " + os.path.basename(fp) + ":" + str(j + 1) + " " + json.dumps(ln.strip()[:60], ensure_ascii=True))
                except Exception:
                    continue
    print("FHITS " + str(hits))

if __name__ == "__main__":
    perpl_t5a()
