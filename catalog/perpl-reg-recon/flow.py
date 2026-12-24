"""Устройство реестра: ключи записи плана, версия и отпечатки. Без изменений."""
import json
import os

DOCS = r"C:\Perpl_onprem\docs"
REG = os.path.join(DOCS, "perpl-docs-registry.json")
IDX = os.path.join(DOCS, "perpl-docs-index.md")
CHG = os.path.join(DOCS, "perpl-docs-changelog.md")
NAME = "perpl-plan-dovodki-laptop2"


def ac(t, w):
    return t.encode("ascii", "replace").decode("ascii").strip()[:w]


d = json.load(open(REG, encoding="utf-8", errors="replace"))
hits = []


def walk(o, path):
    if isinstance(o, dict):
        for v in o.values():
            if isinstance(v, str) and NAME in v:
                hits.append(o)
                break
        for k, v in o.items():
            walk(v, path + "/" + str(k))
    elif isinstance(o, list):
        for x in o:
            walk(x, path)


walk(d, "")
print("HITS=" + str(len(hits)))
for h in hits[:2]:
    ks = ",".join(sorted(h.keys()))
    print("K=" + ks.encode("unicode_escape").decode("ascii")[:150])
    for k, v in sorted(h.items()):
        if not isinstance(v, (dict, list)):
            print("V " + k.encode("ascii", "replace").decode("ascii")[:14] + "=" + ac(str(v), 46))

for p, tag in ((IDX, "IDX"), (CHG, "CHG")):
    if os.path.exists(p):
        rows = open(p, encoding="utf-8", errors="replace").read().splitlines()
        n = sum(1 for r in rows if r.startswith("## "))
        m = sum(1 for r in rows if NAME in r)
        print(tag + " L=" + str(len(rows)) + " H2=" + str(n) + " MENT=" + str(m))
        for r in rows:
            if NAME in r:
                print("  R=" + r.encode("unicode_escape").decode("ascii")[:150])
    else:
        print(tag + " MISSING")
