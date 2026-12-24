import subprocess
def clean(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)
r = subprocess.run(["taskkill.exe", "/F", "/PID", "10460"], capture_output=True)
print("RC", r.returncode, clean((r.stdout + r.stderr).decode("cp1251", "replace")).strip()[:90])
