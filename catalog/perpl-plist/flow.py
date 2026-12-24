import subprocess
def clean(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)
exe = "C:/Users/pplx_svc/.agentsecrets/bin/agentsecrets.exe_3.4.0"
for args in [["project", "list"], ["secrets", "list", "--help"]]:
    r = subprocess.run([exe] + args, capture_output=True, timeout=40)
    out = (r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")).splitlines()
    print("CMD", " ".join(args), "RC", r.returncode, "N", len(out))
    for l in out[-14:]:
        print("O|" + clean(l.strip())[:95])
