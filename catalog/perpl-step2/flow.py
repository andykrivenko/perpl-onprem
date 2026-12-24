"""Шаг 2: снятие лишнего демона с проверкой до и после."""
import os, subprocess, time

BS = chr(92)
Q = chr(34)
SYSBIN = "C:" + BS + "Windows" + BS + "System32" + BS + "config" + BS + "systemprofile" + BS + ".agentsecrets" + BS + "bin" + BS + "agentsecrets.exe_3.4.0"

def cnt():
    ps = ["powershell", "-NoProfile", "-Command",
          "Get-CimInstance Win32_Process -Filter " + Q + "Name='keychain-auth.exe'" + Q + " | ForEach-Object { " + Q + "$($_.ProcessId)|$($_.ParentProcessId)|$($_.ExecutablePath)" + Q + " }"]
    rr = subprocess.run(ps, capture_output=True)
    return [x.strip() for x in (rr.stdout or b"").decode("cp866", "replace").splitlines() if x.strip() and "|" in x]

def probe():
    try:
        r = subprocess.run([SYSBIN, "env", "--", "cmd", "/c", "echo OK2"], capture_output=True, timeout=70)
        out = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace")
        lines = [x.strip() for x in out.splitlines() if x.strip()]
        return str(r.returncode) + " | " + " / ".join(lines[:2]).encode("ascii", "replace").decode("ascii")[:90]
    except subprocess.TimeoutExpired:
        return "TIMEOUT"

b = cnt()
print("BEFORE n=" + str(len(b)))
for x in b:
    print("  D " + x.encode("ascii", "replace").decode("ascii")[:70])
print("PROBE0 " + probe())
ps = ["powershell", "-NoProfile", "-Command", "Stop-Process -Id 20564 -Force -ErrorAction Stop; 'stopped'"]
r = subprocess.run(ps, capture_output=True)
print("STOP rc=" + str(r.returncode) + " :: " + " ".join(((r.stdout or b"") + (r.stderr or b"")).decode("cp866", "replace").split())[:70].encode("ascii", "replace").decode("ascii"))
time.sleep(6)
a = cnt()
print("AFTER n=" + str(len(a)))
for x in a:
    print("  D " + x.encode("ascii", "replace").decode("ascii")[:70])
print("PROBE1 " + probe())
