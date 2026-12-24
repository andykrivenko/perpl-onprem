import subprocess
exe = "C:/Perpl_onprem/releases/agentsecrets-cli/agentsecrets.cmd"
r = subprocess.run([exe, "--help"], capture_output=True)
out = (r.stdout.decode("utf-8", "replace") + r.stderr.decode("utf-8", "replace")).splitlines()
print("RC", r.returncode, "LINES", len(out))
for l in out[:40]:
    print("O|" + l.strip()[:100])
