"""Проба системного бинарника."""
import subprocess, time

BS = chr(92)
Q = chr(34)
SYSBIN = "C:" + BS + "Windows" + BS + "System32" + BS + "config" + BS + "systemprofile" + BS + ".agentsecrets" + BS + "bin" + BS + "agentsecrets.exe_3.4.0"

def cnt():
    ps = ["powershell", "-NoProfile", "-Command",
          "Get-CimInstance Win32_Process -Filter " + Q + "Name='keychain-auth.exe'" + Q + " | ForEach-Object { " + Q + "$($_.ProcessId)" + Q + " }"]
    rr = subprocess.run(ps, capture_output=True)
    return [x.strip() for x in (rr.stdout or b"").decode("cp866", "replace").splitlines() if x.strip().isdigit()]

b = cnt()
print("BEFORE n=" + str(len(b)))
try:
    r = subprocess.run([SYSBIN, "env", "--", "cmd", "/c", "echo TEST-OK"], capture_output=True, timeout=70)
    out = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace")
    print("RC=" + str(r.returncode) + " len=" + str(len(out)))
    for ln in [x.strip() for x in out.splitlines() if x.strip()][:5]:
        print("  O " + ln.encode("ascii", "replace").decode("ascii")[:72])
except subprocess.TimeoutExpired:
    print("PROBE TIMEOUT")
time.sleep(3)
a = cnt()
print("AFTER n=" + str(len(a)) + " " + ",".join(a))
