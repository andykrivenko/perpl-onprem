"""Проверка результата добавления: размер, отпечаток, хвост в ASCII, резерв."""
import glob
import hashlib
import os

PLAN = r"C:\Perpl_onprem\docs\perpl-plan-dovodki-laptop2.md"
BAKD = r"C:\Perpl_onprem\state\backup"

b = open(PLAN, "rb").read()
print("SZ=" + str(len(b)) + " SHA=" + hashlib.sha256(b).hexdigest()[:16].upper())
t = b.decode("utf-8", "replace")
print("TAIL=" + t[-46:].encode("unicode_escape").decode("ascii"))
i = t.find("23.12.2026")
print("FOUND=" + str(i) + " N=" + str(t.count("23.12.2026")))
print("LR=" + str(b.count(b"\r\n")) + " LF=" + str(b.count(b"\n")))
baks = sorted(glob.glob(os.path.join(BAKD, "perpl-plan-dovodki-laptop2.md.*.bak")))
print("BAKS=" + str(len(baks)) + " " + (os.path.basename(baks[-1]) if baks else "-"))
