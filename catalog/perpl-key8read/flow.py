import json
from prefect import flow

SPECS = [
("plan", "C:/Perpl_onprem/docs/perpl-plan-dovodki-laptop2.md", [(494, 516), (655, 700)]),
("karta", "C:/Perpl_onprem/docs/perpl-karta-rabot.md", [(40, 46)]),
("admin", "C:/Perpl_onprem/docs/perpl-paket-admin-laptop2.md", [(58, 96)]),
("appx", "C:/Perpl_onprem/docs/perpl-flow-appendix.md", [(70, 78)]),
("plan2", "C:/Perpl_onprem/docs/perpl-plan-dovodki-laptop2.md", [(780, 792)]),
]

@flow
def perpl_key8read():
    for tag, p, ranges in SPECS:
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
        except Exception:
            print("ERR " + tag)
            continue
        for a, b in ranges:
            for i in range(a, min(b, len(lines)) + 1):
                print("T " + tag + ":" + str(i) + " " + json.dumps(lines[i - 1], ensure_ascii=True))

if __name__ == "__main__":
    perpl_key8read()
