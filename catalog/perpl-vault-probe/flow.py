"""Проба пути лаунчера с хранилищем."""
import os, subprocess, time

BS = chr(92)
Q = chr(34)
NODE = "C:" + BS + "Perpl_onprem" + BS + "releases" + BS + "node" + BS + "node-v22.24.0-win-x64" + BS + "node.exe"
ASI = "C:" + BS + "Perpl_onprem" + BS + "releases" + BS + "agentsecrets-cli" + BS + "node_modules" + BS + "@the-17" + BS + "agentsecrets" + BS + "bin" + BS + "agentsecrets.js"
HOME = "C:" + BS + "Users" + BS + "pplx_svc"

def cnt():
    ps = ["powershell", "-NoProfile", "-Command",
          "Get-CimInstance Win32_Process -Filter " + Q + "Name='keychain-auth.exe'" + Q + " | ForEach-Object { " + Q + "$($_.ProcessId)" + Q + " }"]
    r = subprocess.run(ps, capture_output=True)
    return [x.strip() for x in (r.stdout or b"").decode("cp866", "replace").splitlines() if x.strip().isdigit()]

env = dict(os.environ)
env["USERPROFILE"] = HOME
env["APPDATA"] = HOME + BS + "AppData" + BS + "Roaming"
env["LOCALAPPDATA"] = HOME + BS + "AppData" + BS + "Local"
print("NODE=" + str(os.path.exists(NODE)) + " ASI=" + str(os.path.exists(ASI)))
b = cnt()
print("BEFORE n=" + str(len(b)) + " " + ",".join(b))
r = subprocess.run([NODE, ASI, "env", "--", "cmd", "/c", "echo TEST-OK"], capture_output=True, env=env, cwd="C:" + BS + "Perpl_onprem")
out = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace")
print("RC=" + str(r.returncode) + " LEN=" + str(len(out)))
for ln in out.splitlines()[:6]:
    if ln.strip():
        print("  O " + ln.strip().encode("ascii", "replace").decode("ascii")[:72])
time.sleep(3)
a = cnt()
print("AFTER n=" + str(len(a)) + " " + ",".join(a))