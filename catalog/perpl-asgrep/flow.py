import os, subprocess, re

NODE = r"C:\Perpl_onprem\releases\node\node-v22.24.0-win-x64\node.exe"
ASI = r"C:\Perpl_onprem\releases\agentsecrets-cli\node_modules\@the-17\agentsecrets\bin\agentsecrets.js"
ROOT = r"C:\Perpl_onprem\releases\agentsecrets-cli\node_modules\@the-17\agentsecrets"

needles = ["AGENTSECRETS_TOKEN", "AS_AGENT_TOKEN", "AGENTSECRETS_API", "AGENTSECRETS_SERVER"]
hits = {n: [] for n in needles}
scanned = 0
for dirpath, dirs, files in os.walk(ROOT):
    for fn in files:
        if not fn.lower().endswith((".js", ".cjs", ".mjs", ".json")):
            continue
        p = os.path.join(dirpath, fn)
        try:
            if os.path.getsize(p) > 8 * 1024 * 1024:
                continue
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                data = f.read()
        except Exception:
            continue
        scanned += 1
        for n in needles:
            i = data.find(n)
            if i >= 0 and len(hits[n]) < 6:
                snippet = data[max(0, i - 60): i + 80].replace("\n", " ")
                hits[n].append(p[-70:] + " :: " + snippet)
print("SCANNED " + str(scanned))
for n in needles:
    print("NEEDLE " + n + " count_shown=" + str(len(hits[n])))
    for h in hits[n]:
        print("  H " + h.encode("ascii", "replace").decode("ascii")[:240])

def run(args):
    try:
        r = subprocess.run([NODE, ASI] + args, capture_output=True, text=True, errors="replace", timeout=120)
        out = ((r.stdout or "") + (r.stderr or "")).encode("ascii", "replace").decode("ascii")
        print("CMD " + " ".join(args) + " rc=" + str(r.returncode))
        for line in out.splitlines()[:28]:
            print("  " + line[:200])
    except Exception as e:
        print("CMD " + " ".join(args) + " EXC " + repr(e).encode("ascii", "replace").decode("ascii"))

run(["env", "--help"])
run(["login", "--help"])
run(["server", "--help"])
print("RC 0")
