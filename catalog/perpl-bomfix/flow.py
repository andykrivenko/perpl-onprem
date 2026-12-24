import subprocess, codecs, hashlib, shutil, time
B = "C:/Perpl_onprem/state/ops/"
fn = "operator-profile-cleanup.ps1"
p = B + fn
raw = open(p, "rb").read()
s0 = hashlib.sha256(raw).hexdigest().upper()
bak = p + ".bak-" + time.strftime("%Y%m%d-%H%M%S")
shutil.copy2(p, bak)
if not raw.startswith(codecs.BOM_UTF8):
    open(p, "wb").write(codecs.BOM_UTF8 + raw)
s1 = hashlib.sha256(open(p, "rb").read()).hexdigest().upper()
print("BAK", bak.split("/")[-1], "S0", s0[:16], "S1", s1[:16], "SIZE", len(open(p, "rb").read()))
cmd = "$e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile('" + p + "',[ref]$null,[ref]$e); 'ERRC ' + $e.Count"
r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True)
print("PARSE", (r.stdout.decode("cp1251", "replace")).strip()[:40])
