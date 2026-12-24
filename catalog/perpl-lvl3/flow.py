import importlib.util
import json
from prefect import flow

PANEL = "C:/Perpl_onprem/catalog/perpl-params-view/flow.py"
BASE = "C:/Perpl_onprem/state/params/baseline.json"

@flow
def perpl_lvl3():
    spec = importlib.util.spec_from_file_location("pvmod", PANEL)
    pv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pv)
    with open(BASE, "r", encoding="utf-8") as f:
        data = json.load(f)
    lev = data.get("levels", {})
    src = data.get("sources", {})
    skip = getattr(pv, "SKIP_TOP", set())
    keys = [k for k, v in pv.flatten({k: v for k, v in data.items() if k not in skip})]
    nogr = [k for k in keys if k not in lev]
    print("TOTAL " + str(len(keys)) + " NOLEVEL " + str(len(nogr)) + " NOPLACE " + str(len([k for k in keys if k not in src])))
    for k in nogr:
        print("MISS " + k + " || place=" + json.dumps(src.get(k, ""), ensure_ascii=True))

if __name__ == "__main__":
    perpl_lvl3()
