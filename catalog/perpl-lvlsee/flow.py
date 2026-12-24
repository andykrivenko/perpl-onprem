import json
from prefect import flow

BASE = "C:/Perpl_onprem/state/params/baseline.json"

@flow
def perpl_lvlsee():
    with open(BASE, "r", encoding="utf-8") as f:
        data = json.load(f)
    print("LEGEND " + json.dumps(data.get("level_legend", {}), ensure_ascii=True))
    lev = data.get("levels", {})
    for k in sorted(lev):
        if k.split(".")[0] in ("limitguard", "change_semantics", "retention", "probe"):
            print("LV " + k + " = " + json.dumps(lev[k], ensure_ascii=True))

if __name__ == "__main__":
    perpl_lvlsee()
