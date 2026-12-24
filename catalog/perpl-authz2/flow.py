"""Права на AgentSecrets и повторная проба."""
import os, subprocess, time

BS = chr(92)
Q = chr(34)
KC = "C:" + BS + "Perpl_onprem" + BS + "bin" + BS + "keychain-auth.exe"
TARGET = "C:" + BS + "Users" + BS + "pplx_svc" + BS + ".agentsecrets" + BS + "bin" + BS + "agentsecrets.exe_3.4.0"
NODE = "C:" + BS + "Perpl_onprem" + BS + "releases" + BS + "node" + BS + "node-v22.24.0-win-x64" + BS + "node.exe"
ASI = "C:" + BS + "Perpl_onprem" + BS + "releases" + BS + "agentsecrets-cli" + BS + "node_modules" + BS + "@the-17" + BS + "agentsecrets" + BS + "bin" + BS + "agentsecrets.js"
HOME = "C:" + BS + "Users" + BS + "pplx_svc"

r = subprocess.run([KC, "authorize", TARGET, "AgentSecrets"], capture_output=True)
print("AUTHZ rc=" + str(r.returncode) + " :: " + " ".join(((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace").split())[:80].encode("ascii", "replace").decode("ascii"))
r2 = subprocess.run([KC, "check", TARGET, "AgentSecrets"], capture_output=True)
first = [x.strip() for x in ((r2.stdout or b"") + (r2.stderr or b"")).decode("utf-8", "replace").splitlines() if x.strip()]
print("CHECK rc=" + str(r2.returncode) + " :: " + (first[0] if first else "").encode("ascii", "replace").decode("ascii")[:84])

def cnt():
    ps = ["powershell", "-NoProfile", "-Command",
          "Get-CimInstance Win32_Process -Filter " + Q + "Name='keychain-auth.exe'" + Q + " | ForEach-Object { " + Q + "$($_.ProcessId)" + Q + " }"]
    rr = subprocess.run(ps, capture_output=True)
    return [x.strip() for x in (rr.stdout or b"").decode("cp866", "replace").splitlines() if x.strip().isdigit()]

env = dict(os.environ)
env["USERPROFILE"] = HOME
env["APPDATA"] = HOME + BS + "AppData" + BS + "Roaming"
env["LOCALAPPDATA"] = HOME + BS + "AppData" + BS + "Local"
b = cnt()
print("BEFORE n=" + str(len(b)))
r3 = subprocess.run([NODE, ASI, "env", "--", "cmd", "/c", "echo TEST-OK"], capture_output=True, env=env, cwd="C:" + BS + "Perpl_onprem")
out = ((r3.stdout or b"") + (r3.stderr or b"")).decode("utf-8", "replace")
print("PROBE rc=" + str(r3.returncode) + " len=" + str(len(out)))
for ln in out.splitlines()[:4]:
    if ln.strip():
        print("  O " + ln.strip().encode("ascii", "replace").decode("ascii")[:70])
time.sleep(3)
a = cnt()
print("AFTER n=" + str(len(a)) + " " + ",".join(a))
