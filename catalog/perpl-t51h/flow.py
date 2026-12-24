import os
from prefect import flow

CANDS = [
    "C:/Users/pplx_svc/.config/opencode/opencode.json",
    "C:/Users/pplx_svc/.config/opencode/opencode.jsonc",
    "C:/Perpl_onprem/opencode.json",
    "C:/Perpl_onprem/opencode.jsonc",
]

@flow
def perpl_t51h():
    for p in CANDS:
        if not os.path.exists(p):
            print("NO " + p[14:58])
            continue
        sz = os.path.getsize(p)
        print("Y " + p[14:58] + " sz=" + str(sz))
        if sz > 20000:
            continue
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            for i, ln in enumerate(f.read().splitlines()):
                low = ln.lower()
                if "8000" in ln or "baseurl" in low or "provider" in low:
                    print("G " + str(i + 1) + " " + ln.strip()[:62].encode("ascii", "replace").decode("ascii"))

if __name__ == "__main__":
    perpl_t51h()
