"""Шаг 4: имена секретов и наличие ключа, плюс состояние служб."""
import subprocess, time

BS = chr(92)
Q = chr(34)
SYSBIN = "C:" + BS + "Windows" + BS + "System32" + BS + "config" + BS + "systemprofile" + BS + ".agentsecrets" + BS + "bin" + BS + "agentsecrets.exe_3.4.0"
print("UTC=" + time.strftime("%H:%M:%S", time.gmtime()))

ps = ["powershell", "-NoProfile", "-Command",
      "Get-CimInstance Win32_Service -Filter " + Q + "Name='perpl-engine' or Name='perpl-bridge'" + Q + " | ForEach-Object { " + Q + "$($_.Name)|$($_.State)|$($_.ProcessId)" + Q + " }"]
r = subprocess.run(ps, capture_output=True)
for ln in (r.stdout or b"").decode("cp866", "replace").splitlines():
    if ln.strip():
        print("  S " + ln.strip().encode("ascii", "replace").decode("ascii")[:60])

r2 = subprocess.run([SYSBIN, "secrets", "list"], capture_output=True, timeout=70)
out = ((r2.stdout or b"") + (r2.stderr or b"")).decode("utf-8", "replace")
names = []
for ln in out.splitlines():
    s = ln.strip()
    if not s:
        continue
    tok = s.split()[0].split("=")[0]
    if tok.upper() == tok and len(tok) > 3 and ("_" in tok or tok.isalpha()):
        names.append(tok)
print("LIST rc=" + str(r2.returncode) + " names=" + str(len(names)))
print("  N " + ",".join(names).encode("ascii", "replace").decode("ascii")[:150])

try:
    r3 = subprocess.run([SYSBIN, "env", "--", "cmd", "/c", "if defined DEEPSEEK_API_KEY (echo HASKEY) else (echo NOKEY)"], capture_output=True, timeout=70)
    o3 = ((r3.stdout or b"") + (r3.stderr or b"")).decode("utf-8", "replace")
    print("KEY rc=" + str(r3.returncode) + " :: " + " / ".join([x.strip() for x in o3.splitlines() if x.strip()][:2]).encode("ascii", "replace").decode("ascii")[:80])
except subprocess.TimeoutExpired:
    print("KEY TIMEOUT")
