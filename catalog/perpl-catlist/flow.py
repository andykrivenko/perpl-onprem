import json
import os
from prefect import flow

CAT = "C:/Perpl_onprem/catalog"

@flow
def perpl_catlist():
    names = sorted(os.listdir(CAT))
    print("TOTAL " + str(len(names)))
    for n in names:
        low = n.lower()
        if any(k in low for k in ["probe", "pong", "ping", "channel", "kanal", "mcp", "bridge", "smoke", "check"]):
            print("HIT " + n)
    print("ALL " + json.dumps(names, ensure_ascii=True)[:2500])

if __name__ == "__main__":
    perpl_catlist()
