import subprocess
def clean(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)
exe = "C:/Perpl_onprem/releases/agentsecrets-cli/agentsecrets.cmd"
for args in [["--help"]]:
    r = subprocess.run([exe] + args, capture_output=True)
    out = (r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")).splitlines()
    print("RC", r.returncode, "LINES", len(out))
    for l in out[:36]:
        print("O|" + clean(l.strip())[:100])
