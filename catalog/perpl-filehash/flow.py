import json, os, hashlib

BASE = r"C:\Perpl_onprem"
REQ = os.path.join(BASE, "state", "filehash.json")

def say(t):
    print(t.encode("ascii","replace").decode("ascii")[:400])

def sha(p):
    h = hashlib.sha256()
    with open(p,"rb") as f:
        for c in iter(lambda: f.read(65536), b""):
            h.update(c)
    return h.hexdigest()

req = {}
if os.path.exists(REQ):
    with open(REQ,"r",encoding="utf-8") as f:
        req = json.load(f)
paths = req.get("paths") or []
say("COUNT " + str(len(paths)))
for p in paths:
    if not os.path.exists(p):
        say("MISSING " + p)
        continue
    try:
        say("FILE " + p + " size=" + str(os.path.getsize(p)) + " sha=" + sha(p))
    except Exception as e:
        say("ERR " + p + " " + repr(e))
print("RC 0")
