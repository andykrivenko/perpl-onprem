import json
from prefect import flow

DOC = "C:/Perpl_onprem/docs/perpl-paket-repozitoriya-6-1.md"

@flow
def perpl_t6b():
    with open(DOC, "r", encoding="utf-8", errors="replace") as f:
        ls = f.read().splitlines()
    for i in range(33, 50):
        if i < len(ls):
            print("D " + str(i + 1) + " " + json.dumps(ls[i][:60], ensure_ascii=True))

if __name__ == "__main__":
    perpl_t6b()
