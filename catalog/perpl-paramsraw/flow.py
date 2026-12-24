import json
import os

BASE = r"C:\Perpl_onprem\state\params"
for name in ["schema.json", "baseline.json"]:
    with open(os.path.join(BASE, name), "rb") as f:
        raw = f.read()
    print("HDR|" + name + " bom=" + str(raw[:3] == b"\xef\xbb\xbf") + " crlf=" + str(b"\r\n" in raw))
    print("HEAD|" + repr(raw[:260]))
    for anchor in [b'"retention"', b'"logs_retention"', b'"change_semantics"']:
        print("CNT|" + name + " " + anchor.decode() + "=" + str(raw.count(anchor)))
    idx = raw.find(b'"retention"')
    if idx > 0:
        print("CTX|" + name + " " + repr(raw[max(0, idx - 90):idx + 60]))
print("RC 0")
