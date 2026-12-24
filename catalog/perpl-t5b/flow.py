import json
import os
import subprocess
from prefect import flow

PLAN = "C:/Perpl_onprem/docs/perpl-plan-dovodki-laptop2.md"
LOGD = "C:/Perpl_onprem/logs"
PAT = "15:34:0"

@flow
def perpl_t5b():
    with open(PLAN, "r", encoding="utf-8") as f:
        p = f.read().splitlines()
    print("P171 " + json.dumps(p[170][:150], ensure_ascii=True))
    print("P400 " + json.dumps(p[399][:150], ensure_ascii=True))
    found = 0
    for fn in sorted(os.listdir(LOGD)):
        if not fn.endswith(".log"):
            continue
        fp = os.path.join(LOGD, fn)
        try:
            if os.path.getsize(fp) > 3000000:
                continue
            with open(fp, "r", encoding="utf-8", errors="replace") as f:
                ls = f.read().splitlines()
        except Exception:
            continue
        hit = [ln for ln in ls[-4000:] if PAT in ln]
        if hit:
            found += 1
            if found <= 6:
                print("C " + fn + " n=" + str(len(hit)) + " " + json.dumps(hit[-1][:62], ensure_ascii=True))
    print("CFOUND " + str(found))
    try:
        out = subprocess.run(["schtasks", "/query", "/fo", "LIST"], capture_output=True, text=True, timeout=40)
        txt = (out.stdout or "") + (out.returncode and str(out.returncode) or "")
        print("SCH " + json.dumps(txt[:80], ensure_ascii=True))
    except Exception as e:
        print("SCHERR " + type(e).__name__)

if __name__ == "__main__":
    perpl_t5b()
