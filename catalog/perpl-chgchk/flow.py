import json
from prefect import flow

CHG = "C:/Perpl_onprem/docs/perpl-docs-changelog.md"

@flow
def perpl_chgchk():
    with open(CHG, "r", encoding="utf-8") as f:
        cl = f.read().splitlines()
    print("N " + str(len(cl)))
    for i in range(3, 8):
        if i < len(cl):
            print("L" + str(i + 1) + " " + json.dumps(cl[i][:55], ensure_ascii=True))

if __name__ == "__main__":
    perpl_chgchk()
