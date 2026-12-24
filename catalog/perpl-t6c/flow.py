import json
import os
from prefect import flow

ROOT = "C:/Perpl_onprem"
INCL = ["catalog", "docs", "tools", "installer", "bootstrap", "config", "manifests", "roles", "server", "tests", "instructions", "plans", "build", "bin"]
OUT = "C:/Perpl_onprem/state/ops/repo-registry.json"

@flow
def perpl_t6c():
    reg = {"measured": "2026-12-24", "root": ROOT, "dirs": [], "root_files": []}
    total_n = 0
    total_b = 0
    big = []
    for d in INCL:
        p = os.path.join(ROOT, d)
        if not os.path.isdir(p):
            continue
        files = []
        nb = 0
        for dp, dn, fns in os.walk(p):
            for fn in fns:
                fp = os.path.join(dp, fn)
                try:
                    sz = os.path.getsize(fp)
                except Exception:
                    continue
                files.append({"p": os.path.relpath(fp, ROOT).replace(chr(92), "/"), "b": sz})
                nb += sz
        reg["dirs"].append({"d": d, "n": len(files), "bytes": nb, "files": files})
        total_n += len(files)
        total_b += nb
        print("S " + d + " n=" + str(len(files)) + " b=" + str(nb))
        for f in files:
            if f["b"] > 1048576:
                big.append((f["b"], f["p"]))
    try:
        for fn in sorted(os.listdir(ROOT)):
            fp = os.path.join(ROOT, fn)
            if os.path.isfile(fp):
                reg["root_files"].append({"p": fn, "b": os.path.getsize(fp)})
                if len(reg["root_files"]) <= 10:
                    print("RF " + fn[:30] + " " + str(os.path.getsize(fp)))
    except Exception:
        pass
    reg["total_files"] = total_n
    reg["total_bytes"] = total_b
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(reg, f, ensure_ascii=False)
    print("TOT n=" + str(total_n) + " b=" + str(total_b))
    big.sort(reverse=True)
    print("BIGN " + str(len(big)))
    for sz, pth in big[:6]:
        print("BIG " + pth[-40:] + " " + str(sz))

if __name__ == "__main__":
    perpl_t6c()
