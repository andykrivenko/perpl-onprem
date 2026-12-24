import subprocess
import os
from prefect import flow
B = chr(92)
NODE = "C:" + B + "Perpl_onprem" + B + "releases" + B + "node" + B + "node-v22.24.0-win-x64" + B + "node.exe"
ASI = "C:" + B + "Perpl_onprem" + B + "releases" + B + "agentsecrets-cli" + B + "node_modules" + B + "@the-17" + B + "agentsecrets" + B + "bin" + B + "agentsecrets.js"
PS = "Get-ChildItem Env: | ForEach-Object { $_.Name }"

def san(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)

def probe(cwd):
    cmd = [NODE, ASI, "env", "--", "powershell", "-NoProfile", "-Command", PS]
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=60)
    out = ((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace")
    names = [l.strip() for l in out.splitlines() if l.strip() and l.strip() == l.strip().upper() and l.strip().replace("_", "").isalnum()]
    return ("deep=" + str("DEEPSEEK_API_KEY" in names) + " count=" + str(len(names)) + " ngrok=" + str("NGROK_AUTHTOKEN" in names) + " mcp=" + str("MCP_BEARER" in names))

@flow(name="perpl-envcmp")
def perpl_envcmp():
    for cwd in ["C:" + B + "Perpl_onprem", "C:" + B + "Perpl_onprem" + B + "state" + B + "engine-env"]:
        try:
            print("PROBE " + san(cwd) + " " + probe(cwd))
        except Exception as e:
            print("PROBE " + san(cwd) + " ERR " + type(e).__name__)
    for d in ["C:" + B + "Perpl_onprem" + B + "state" + B + "engine-env"]:
        try:
            print("FILES " + san(" ".join(sorted(os.listdir(d))[:12]))[:300])
        except Exception as e:
            print("FILES ERR " + type(e).__name__)

if __name__ == "__main__":
    perpl_envcmp()
