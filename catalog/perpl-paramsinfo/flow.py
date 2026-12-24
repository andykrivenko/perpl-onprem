import hashlib
import json
import os
import time

BASE = r"C:\Perpl_onprem\state\params"


def info(p):
    name = os.path.basename(p)
    try:
        st = os.stat(p)
    except FileNotFoundError:
        print("F|" + name + " ABSENT")
        return None
    with open(p, "rb") as f:
        b = f.read()
    print("F|" + name + " size=" + str(len(b)) + " mtime=" + time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime)) + " sha=" + hashlib.sha256(b).hexdigest().upper()[:16])
    try:
        d = json.loads(b.decode("utf-8-sig"))
    except Exception as e:
        print("E|" + name + " parse " + str(e))
        return None
    if isinstance(d, dict):
        print("K|" + name + " top=" + ",".join([str(k) for k in list(d.keys())]))
        props = d.get("properties")
        if isinstance(props, dict):
            print("P|" + name + " properties=" + ",".join([str(k) for k in list(props.keys())]))
    return d


sd = info(os.path.join(BASE, "schema.json"))
bd = info(os.path.join(BASE, "baseline.json"))
if isinstance(bd, dict):
    for k in list(bd.keys()):
        v = bd[k]
        print("B|" + str(k) + " type=" + type(v).__name__)
print("RC 0")
