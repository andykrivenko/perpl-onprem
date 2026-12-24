"""Шаг 3: регистрация бинарника у демона, с замерами до и после."""
import os, subprocess, datetime

def procs():
    ps = ["powershell", "-NoProfile", "-Command",
          "Get-CimInstance Win32_Process -Filter \"Name='keychain-auth.exe'\" | ForEach-Object { \"$($_.ProcessId)|$($_.ParentProcessId)|$($_.ExecutablePath)\" }"]
    r = subprocess.run(ps, capture_output=True)
    txt = (r.stdout or b"").decode("cp866", "replace")
    rows = [x.strip() for x in txt.splitlines() if x.strip() and "|" in x]
    return rows

def now():
    return datetime.datetime.utcnow().strftime("%H:%M:%S")

TARGET = r"C:\Users\pplx_svc\.agentsecrets\bin\agentsecrets.exe_3.4.0"
print("TARGET_EXISTS=" + str(os.path.exists(TARGET)) + " SIZE=" + str(os.path.getsize(TARGET)))
before = procs()
print("BEFORE t=" + now() + " n=" + str(len(before)))
for x in before:
    print("  " + x.encode("ascii", "replace").decode("ascii")[:80])

KC = r"C:\Perpl_onprem\bin\keychain-auth.exe"
r = subprocess.run([KC, "register", TARGET], capture_output=True)
out = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace")
print("REG t=" + now() + " rc=" + str(r.returncode) + " len=" + str(len(out)))
for ln in out.splitlines()[:6]:
    print("  " + ln.strip().encode("ascii", "replace").decode("ascii")[:80])

after = procs()
print("AFTER n=" + str(len(after)))
for x in after:
    print("  " + x.encode("ascii", "replace").decode("ascii")[:80])