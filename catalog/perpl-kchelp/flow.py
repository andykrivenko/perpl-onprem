import subprocess
def clean(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)
def ps(cmd):
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True)
    return (r.stdout.decode("cp1251", "replace") + r.stderr.decode("cp1251", "replace"))
p = ps("(Get-CimInstance Win32_Process -Filter " + chr(34) + "ProcessId=4236" + chr(34) + ").ExecutablePath").strip()
print("EXE", clean(p)[:120])
r = subprocess.run([p, "--help"], capture_output=True)
out = (r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")).splitlines()
print("RC", r.returncode, "N", len(out))
for l in out[:30]:
    print("O|" + clean(l.strip())[:95])
