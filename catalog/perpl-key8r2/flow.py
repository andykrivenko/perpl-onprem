import json
from prefect import flow

P = "C:/Perpl_onprem/docs/perpl-plan-dovodki-laptop2.md"

@flow
def perpl_key8r2():
    with open(P, "r", encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    print("N " + str(len(lines)))
    for i in range(660, 700):
        if i <= len(lines):
            s = lines[i - 1]
            print("T" + str(i) + " " + json.dumps(s[:260], ensure_ascii=True))

if __name__ == "__main__":
    perpl_key8r2()
