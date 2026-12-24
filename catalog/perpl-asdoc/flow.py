import subprocess
def clean(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)
exe = "C:/Users/pplx_svc/.agentsecrets/bin/agentsecrets.exe_3.4.0"
r = subprocess.run([exe, "doctor"], capture_output=True, timeout=45)
out = (r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")).splitlines()
print("RC", r.returncode, "N", len(out))
for l in out[:20]:
    print("O|" + clean(l.strip())[:95])
