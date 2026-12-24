import json
from prefect import flow

B = chr(92)
P = "C:" + B + "Perpl_onprem" + B + "state" + B + "params" + B + "baseline.json"

@flow(name="perpl-baseread")
def perpl_baseread():
    with open(P, "r", encoding="utf-8") as f:
        d = json.load(f)
    print("TYPE " + type(d).__name__)
    if isinstance(d, dict):
        for k in list(d.keys()):
            v = d[k]
            s = json.dumps(v, ensure_ascii=True)
            print("KEY " + str(k) + " type=" + type(v).__name__ + " size=" + str(len(s)))
            print("  " + s[:900])

if __name__ == "__main__":
    perpl_baseread()
