"""Перенос записи changelog в начало со стандартным заголовком. Тело записи не меняется."""
import datetime
import hashlib
import os
import shutil

CHG = r"C:\Perpl_onprem\docs\perpl-docs-changelog.md"
BAKD = r"C:\Perpl_onprem\state\backup"
OLDH = "## 23.12.2026"
NEWH = "## [perpl-plan-dovodki-laptop2 1.1.0] - 2026-12-23"


def fh(t):
    return str(len(t)) + "/" + hashlib.sha256(t.encode("utf-8")).hexdigest()[:16].upper()


t = open(CHG, encoding="utf-8").read()
print("PRE " + fh(t))
j = t.rfind(OLDH)
blk = t[j:] if j >= 0 else ""
print("J=" + str(j) + " IN=" + str("perpl-plan-dovodki-laptop2" in blk))
if j < 0 or "perpl-plan-dovodki-laptop2" not in blk:
    print("ABORT no block")
else:
    body = blk[len(OLDH):].lstrip("\n")
    newblk = NEWH + "\n\n" + body
    rest = t[:j].rstrip("\n")
    k = rest.find("\n## [")
    print("K=" + str(k))
    if k > 0:
        out = rest[:k + 1] + newblk + "\n" + rest[k + 1:] + "\n"
    else:
        out = rest + "\n\n" + newblk
    st = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S")
    shutil.copyfile(CHG, os.path.join(BAKD, "perpl-docs-changelog.md." + st + ".bak"))
    open(CHG, "w", encoding="utf-8", newline="\n").write(out)
    n = open(CHG, encoding="utf-8").read()
    print("POST " + fh(n))
    print("CNT=" + str(n.count(NEWH)) + " OLDC=" + str(n.count(OLDH)))
    print("POS=" + str(n.find(NEWH)) + " LINES=" + str(n.count("\n")))
    print("FIRST=" + str(n.find("## [")))
