import json
import os

BASE = r"C:\Perpl_onprem\state\params"
p = os.path.join(BASE, "baseline.json")
with open(p, "rb") as f:
    d = json.loads(f.read().decode("utf-8-sig"))

lv = d.get("levels") or {}
print("levels_count=" + str(len(lv)))
sample = list(lv.items())[:6]
for k, v in sample:
    print("LV|" + str(k) + "=" + str(v))

print("RET|" + json.dumps(d.get("retention"), ensure_ascii=False))
print("SES|" + json.dumps(d.get("sessions"), ensure_ascii=False))
print("TOPKEYS|" + json.dumps(list(d.keys()), ensure_ascii=False))
print("HAS_LIMITGUARD=" + str("limitguard" in d))
print("RC 0")
