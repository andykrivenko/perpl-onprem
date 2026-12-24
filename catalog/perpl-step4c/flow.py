"""Какие из известных имён подставлены и окружение в конфиге."""
import json, os, subprocess

BS = chr(92)
SYSBIN = "C:" + BS + "Windows" + BS + "System32" + BS + "config" + BS + "systemprofile" + BS + ".agentsecrets" + BS + "bin" + BS + "agentsecrets.exe_3.4.0"
CFG = "C:" + BS + "Windows" + BS + "System32" + BS + "config" + BS + "systemprofile" + BS + ".agentsecrets" + BS + "config.json"
KNOWN = ["DEEPSEEK_API_KEY", "MCP_BEARER", "MCP_PROXY_AUTH_TOKEN", "NGROK_AUTHTOKEN", "OPENCODE_PASSWORD", "OPENCODE_SERVER_PASSWORD", "PERPL_ENG_PASSWORD", "PERPL_SVC_PASSWORD", "PPLX_SVC_PASSWORD", "STAGING"]

r = subprocess.run([SYSBIN, "env", "--", "cmd", "/c", "set"], capture_output=True, timeout=70)
out = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace")
present = set()
for ln in out.splitlines():
    if "=" in ln:
        present.add(ln.split("=", 1)[0].strip())
hit = [k for k in KNOWN if k in present]
miss = [k for k in KNOWN if k not in present]
print("PRESENT n=" + str(len(hit)) + " :: " + ",".join(hit).encode("ascii", "replace").decode("ascii")[:140])
print("MISSING n=" + str(len(miss)) + " :: " + ",".join(miss).encode("ascii", "replace").decode("ascii")[:80])

if os.path.exists(CFG):
    d = json.load(open(CFG, encoding="utf-8"))
    print("CFG_KEYS " + ",".join(sorted(d.keys())).encode("ascii", "replace").decode("ascii")[:110])
    for k, v in d.items():
        sv = str(v)
        if sv in ("staging", "production", "development"):
            print("  ENV " + k + "=" + sv)
