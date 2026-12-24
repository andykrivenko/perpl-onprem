"""Обновление записи реестра без регулярок: версия, отпечаток, размер, дата."""
import datetime
import hashlib
import json
import os
import shutil

DOCS = r"C:\Perpl_onprem\docs"
BAKD = r"C:\Perpl_onprem\state\backup"
PLAN = os.path.join(DOCS, "perpl-plan-dovodki-laptop2.md")
REG = os.path.join(DOCS, "perpl-docs-registry.json")
NAME = "perpl-plan-dovodki-laptop2"
NEWV = "1.1.0"

b = open(PLAN, "rb").read()
SH = hashlib.sha256(b).hexdigest().upper()
SZ = str(len(b))
NOW = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def setq(seg, key, val):
    j = seg.find('"' + key + '"')
    if j < 0:
        return seg, "NOKEY"
    k = seg.find(":", j)
    q1 = seg.find('"', k)
    q2 = seg.find('"', q1 + 1)
    if q1 < 0 or q2 < 0:
        return seg, "NOQ"
    old = seg[q1 + 1:q2]
    return seg[:q1 + 1] + val + seg[q2:], old[:24]


def setnum(seg, key, val):
    j = seg.find('"' + key + '"')
    if j < 0:
        return seg, "NOKEY"
    k = seg.find(":", j)
    s = k + 1
    while s < len(seg) and seg[s] in " \t":
        s += 1
    e = s
    while e < len(seg) and seg[e].isdigit():
        e += 1
    if e == s:
        return seg, "NONUM"
    return seg[:s] + val + seg[e:], seg[s:e]


raw = open(REG, encoding="utf-8").read()
i = raw.find('"id": "' + NAME + '"')
if i < 0:
    i = raw.find(NAME)
seg = raw[i:i + 1500]
seg, a1 = setq(seg, "version", NEWV)
print("VER old=" + a1)
seg, a2 = setq(seg, "sha256", SH)
print("SHA old=" + a2[:16] + " new=" + SH[:16])
seg, a3 = setnum(seg, "size", SZ)
print("SIZE old=" + a3 + " new=" + SZ)
seg, a4 = setq(seg, "revised", NOW)
print("REV old=" + a4 + " new=" + NOW)
raw2 = raw[:i] + seg + raw[i + 1500:]
try:
    json.loads(raw2)
    ok = True
except Exception as ex:
    ok = False
    print("JERR " + str(ex)[:70])
print("JSON=" + str(ok))
if ok:
    shutil.copyfile(REG, os.path.join(BAKD, "perpl-docs-registry.json.pre110.bak"))
    open(REG, "w", encoding="utf-8", newline="").write(raw2)
    d = json.load(open(REG, encoding="utf-8"))
    found = []


    def walk(o):
        if isinstance(o, dict):
            if o.get("file") == NAME + ".md":
                found.append(o)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for x in o:
                walk(x)


    walk(d)
    e = found[0]
    print("BACK v=" + str(e.get("version")) + " sz=" + str(e.get("size")) + " sha=" + str(e.get("sha256"))[:16] + " rev=" + str(e.get("revised")))
