import subprocess
def clean(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)
exe = "C:/Users/pplx_svc/.agentsecrets/bin/agentsecrets.exe_3.4.0"
r = subprocess.run([exe, "--help"], capture_output=True)
out = (r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")).splitlines()
for l in out[26:60]:
    print("O|" + clean(l.strip())[:95])
r2 = subprocess.run([exe, "secret", "--help"], capture_output=True)
o2 = (r2.stdout.decode("utf-8", "replace") + r2.stderr.decode("utf-8", "replace")).splitlines()
print("SEC RC", r2.returncode, "N", len(o2))
for l in o2[:18]:
    print("S|" + clean(l.strip())[:95])
