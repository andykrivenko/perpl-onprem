"""Структура счётчика после подмены и записи двух журналов. Без значений секретов."""
import json
import os

ROOT = r"C:\Perpl_onprem"
ST = os.path.join(ROOT, "state", "limit-state.json")
JI = os.path.join(ROOT, "state", "limitguard.jsonl")
MK = os.path.join(ROOT, "state", "limitguard-mark.jsonl")


def ac(t, w):
    return t.encode("ascii", "replace").decode("ascii").strip()[:w]


d = json.load(open(ST, encoding="utf-8", errors="replace"))
for k, v in d.items():
    if isinstance(v, (dict, list, str)):
        print("K " + k + " " + type(v).__name__ + "=" + str(len(v)))
    else:
        print("K " + k + "=" + ac(str(v), 30))
p = d.get("peaks")
if isinstance(p, dict):
    print("PEAKS " + ac(json.dumps(p, ensure_ascii=True), 150))
for name, path, n in (("JL", JI, 3), ("MK", MK, 2)):
    if os.path.exists(path):
        rows = [x.rstrip() for x in open(path, encoding="utf-8", errors="replace") if x.strip()]
        print(name + " N=" + str(len(rows)))
        for r in rows[-n:]:
            print("  " + ac(r, 105))
    else:
        print(name + " MISSING")
