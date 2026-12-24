import json
from prefect import flow

CF = "C:/Perpl_onprem/config/opencode.jsonc"
DOC = "C:/Perpl_onprem/docs/perpl-paket-repozitoriya-6-1.md"

@flow
def perpl_t51b():
    with open(CF, "r", encoding="utf-8", errors="replace") as f:
        txt = f.read()
    print("CFGLEN " + str(len(txt)))
    for i, ln in enumerate(txt.splitlines()):
        print("CF " + str(i + 1) + " " + ln.strip()[:60].encode("ascii", "replace").decode("ascii"))
    with open(DOC, "r", encoding="utf-8", errors="replace") as f:
        ls = f.read().splitlines()
    for i, ln in enumerate(ls):
        if ln.startswith("#"):
            print("H " + str(i + 1) + " " + json.dumps(ln[:58], ensure_ascii=True))

if __name__ == "__main__":
    perpl_t51b()
