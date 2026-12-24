import json
import os
from prefect import flow

CFG = "C:/Perpl_onprem/config"
DOC = "C:/Perpl_onprem/docs/perpl-paket-repozitoriya-6-1.md"

@flow
def perpl_t51a():
    if os.path.isdir(CFG):
        for fn in sorted(os.listdir(CFG))[:8]:
            p = os.path.join(CFG, fn)
            print("C " + fn[:28] + " " + str(os.path.getsize(p)))
        for fn in os.listdir(CFG):
            p = os.path.join(CFG, fn)
            if not os.path.isfile(p) or os.path.getsize(p) > 300000:
                continue
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                for i, ln in enumerate(f.read().splitlines()):
                    low = ln.lower()
                    if "8000" in ln or "baseurl" in low or "v1/models" in low:
                        print("G " + fn[:16] + ":" + str(i + 1) + " " + ln.strip()[:54].encode("ascii", "replace").decode("ascii"))
    else:
        print("NOCFG")
    if os.path.exists(DOC):
        print("DOCSZ " + str(os.path.getsize(DOC)))
        with open(DOC, "r", encoding="utf-8", errors="replace") as f:
            ls = f.read().splitlines()
        print("DOCN " + str(len(ls)))
        for i in range(min(8, len(ls))):
            print("DL " + str(i + 1) + " " + json.dumps(ls[i][:64], ensure_ascii=True))
    else:
        print("NODOC")

if __name__ == "__main__":
    perpl_t51a()
