import os
from prefect import flow
B = chr(92)
LG = "C:" + B + "Perpl_onprem" + B + "logs" + B + "as-restore-login.log"

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

@flow(name="perpl-lastlogin")
def perpl_lastlogin():
    t = open(LG, "r", encoding="utf-8", errors="replace").read().split(chr(10))
    rows = [x for x in t if x.strip()][-22:]
    for l in rows:
        print("L|" + san(l)[:150])

if __name__ == "__main__":
    perpl_lastlogin()
