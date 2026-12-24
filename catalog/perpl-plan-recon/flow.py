"""Разведка структуры документов плана: файлы, размеры, журнал, хвост changelog, реестр."""
import hashlib
import json
import os

DOCS = r"C:\Perpl_onprem\docs"
PLAN = os.path.join(DOCS, "perpl-plan-dovodki-laptop2.md")
CHG = os.path.join(DOCS, "perpl-docs-changelog.md")
REG = os.path.join(DOCS, "perpl-docs-registry.json")


def ac(t, w):
    return t.encode("ascii", "replace").decode("ascii").strip()[:w]


for p in (PLAN, CHG, REG):
    if os.path.exists(p):
        b = open(p, "rb").read()
        print("F " + os.path.basename(p) + " " + str(len(b)) + " " + hashlib.sha256(b).hexdigest()[:16].upper())
    else:
        print("F " + os.path.basename(p) + " MISSING")

if os.path.exists(DOCS):
    m = [x for x in os.listdir(DOCS) if "registry" in x or "index" in x or "changelog" in x]
    print("DOCS=" + ",".join(sorted(m))[:180])

if os.path.exists(PLAN):
    rows = open(PLAN, encoding="utf-8", errors="replace").read().splitlines()
    print("PLANL=" + str(len(rows)))
    for i, r in enumerate(rows, 1):
        low = r.lower()
        if "журнал" in low and (r.startswith("#") or r.startswith("**")):
            print("H" + str(i) + ">" + ac(r, 70))
    for i, r in enumerate(rows[-6:], len(rows) - 5):
        print("E" + str(i) + ">" + ac(r, 100))

if os.path.exists(CHG):
    rows = open(CHG, encoding="utf-8", errors="replace").read().splitlines()
    print("CHGL=" + str(len(rows)))
    for r in rows[-5:]:
        print("C>" + ac(r, 100))
