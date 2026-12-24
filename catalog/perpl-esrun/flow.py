"""Разбор синтаксиса и запуск перевода движка."""
import hashlib, os, subprocess

P = "C:/Perpl_onprem/state/ops/engine-switch-vault.ps1"
h = hashlib.sha256(open(P, "rb").read()).hexdigest()[:16].upper()
print("FILE size=" + str(os.path.getsize(P)) + " sha=" + h)

parse = "$t=$null;$e=$null;[void][System.Management.Automation.Language.Parser]::ParseFile('" + P + "',[ref]$t,[ref]$e); if($e.Count -eq 0){'PARSE-OK'}else{('ERRS ' + $e.Count + ' :: ' + $e[0].Message)}"
r = subprocess.run(["powershell", "-NoProfile", "-Command", parse], capture_output=True)
out = ((r.stdout or b"") + (r.stderr or b"")).decode("cp866", "replace")
res = " ".join(out.split())
print("PARSE " + res.encode("ascii", "replace").decode("ascii")[:140])
if "PARSE-OK" not in res:
    print("STOP no run")
else:
    rr = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", P], capture_output=True, timeout=840)
    o = ((rr.stdout or b"") + (rr.stderr or b"")).decode("cp866", "replace")
    print("RUN rc=" + str(rr.returncode))
    for ln in [x.strip() for x in o.splitlines() if x.strip()][:22]:
        print("  " + ln.encode("ascii", "replace").decode("ascii")[:96])
