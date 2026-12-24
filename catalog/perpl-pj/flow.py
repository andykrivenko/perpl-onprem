import json
from prefect import flow

PLAN = "C:/Perpl_onprem/docs/perpl-plan-dovodki-laptop2.md"

@flow
def perpl_pj():
    with open(PLAN, "r", encoding="utf-8") as f:
        p = f.read().splitlines()
    for i in range(923, 937):
        if i < len(p):
            print("J" + str(i + 1) + " " + json.dumps(p[i][:100], ensure_ascii=True))

if __name__ == "__main__":
    perpl_pj()
