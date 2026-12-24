import json
from prefect import flow

PLAN = "C:/Perpl_onprem/docs/perpl-plan-dovodki-laptop2.md"
DOC = "C:/Perpl_onprem/docs/perpl-plaginy-dokumenty-tokeny.md"
APX = "C:/Perpl_onprem/docs/perpl-flow-appendix.md"

@flow
def perpl_mon3():
    with open(PLAN, "r", encoding="utf-8") as f:
        p = f.read().splitlines()
    print("P508 " + json.dumps(p[507][:300], ensure_ascii=True))
    with open(DOC, "r", encoding="utf-8") as f:
        d = f.read().splitlines()
    print("D38 " + json.dumps(d[37][:240], ensure_ascii=True))
    print("D51 " + json.dumps(d[50][:240], ensure_ascii=True))
    with open(APX, "r", encoding="utf-8") as f:
        a = f.read().splitlines()
    print("A74 " + json.dumps(a[73][:180], ensure_ascii=True))

if __name__ == "__main__":
    perpl_mon3()
