"""Точечное обновление реестра, индекса и changelog под новую версию плана."""
import datetime
import hashlib
import json
import os
import re
import shutil

DOCS = r"C:\Perpl_onprem\docs"
BAKD = r"C:\Perpl_onprem\state\backup"
PLAN = os.path.join(DOCS, "perpl-plan-dovodki-laptop2.md")
REG = os.path.join(DOCS, "perpl-docs-registry.json")
IDX = os.path.join(DOCS, "perpl-docs-index.md")
CHG = os.path.join(DOCS, "perpl-docs-changelog.md")
NAME = "perpl-plan-dovodki-laptop2"
NEWV = "1.1.0"

b = open(PLAN, "rb").read()
SH = hashlib.sha256(b).hexdigest().upper()
SZ = str(len(b))
NOW = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
ST = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S")
print("PLAN " + SZ + "/" + SH[:16])


def bak(p):
    shutil.copyfile(p, os.path.join(BAKD, os.path.basename(p) + "." + ST + ".bak"))


raw = open(REG, encoding="utf-8").read()
i = raw.find('"id": "' + NAME + '"')
if i < 0:
    i = raw.find(NAME)
seg = raw[i:i + 1500]
s2 = re.sub('("version"\\s*:\\s*")[^"]*(")', "\\g<1>" + NEWV + "\\g<2>", seg, count=1)
s2 = re.sub('("sha256"\\s*:\\s*")[^"]*(")', "\\g<1>" + SH + "\\g<2>", s2, count=1)
s2 = re.sub('("size"\\s*:\\s*)\\d+', "\\g<1>" + SZ, s2, count=1)
s2 = re.sub('("revised"\\s*:\\s*")[^"]*(")', "\\g<1>" + NOW + "\\g<2>", s2, count=1)
print("RCHAR=" + str(len(s2) - len(seg)))
raw2 = raw[:i] + s2 + raw[i + 1500:]
try:
    d = json.loads(raw2)
    ok = True
except Exception as ex:
    ok = False
    d = None
print("RJSON=" + str(ok))
if ok:
    bak(REG)
    open(REG, "w", encoding="utf-8", newline="").write(raw2)
    print("RSZ=" + str(len(raw2)))

rows = open(IDX, encoding="utf-8").read().split("\n")
ch = 0
for k, r in enumerate(rows):
    if NAME in r:
        r2 = r.replace("358082", SZ).replace("2E9514048D011D63", SH[:16]).replace("1.0.2", NEWV)
        if r2 != r:
            rows[k] = r2
            ch = 1
        break
print("IDXCH=" + str(ch))
if ch:
    bak(IDX)
    open(IDX, "w", encoding="utf-8", newline="\n").write("\n".join(rows))

ENT = """
## 23.12.2026

- perpl-plan-dovodki-laptop2.md: версия 1.1.0. Правило оператора: этапы идут по готовности, окна не планируются. Замена ограничителя исполнена 23.12 в 09:53:20-09:53:25 UTC. Источник суточной сводки — limitguard-mark.jsonl с пометкой частичного охвата с 09:53:25Z. Снимок: 359724 байта, отпечаток 91EF8C034B8705B3.
"""
c = open(CHG, encoding="utf-8").read()
bak(CHG)
open(CHG, "w", encoding="utf-8", newline="\n").write(c + ENT)
print("CHGSZ=" + str(len(c) + len(ENT)))
print("BAKS=" + str(len([x for x in os.listdir(BAKD) if ST in x])))
