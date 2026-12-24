import json
from prefect import flow

B = chr(92)
P = "C:" + B + "Perpl_onprem" + B + "state" + B + "params" + B + "baseline.json"

@flow(name="perpl-baseread2")
def perpl_baseread2():
    with open(P, "r", encoding="utf-8") as f:
        d = json.load(f)
    print("TYPE " + type(d).__name__)
    if isinstance(d, dict):
        print("TOPKEYS " + ",".join([str(k) for k in list(d.keys())]))
        for k in list(d.keys()):
            v = d[k]
            s = json.dumps(v, ensure_ascii=True)
            print("KEY " + str(k) + " size=" + str(len(s)))
            print("  " + s[:700])

if __name__ == "__main__":
    perpl_baseread2()
