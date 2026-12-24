import subprocess

P = r"C:\Perpl_onprem\tools\watchdog-engine.ps1"
T = r"C:\Perpl_onprem\state\wd-engine-fnprobe.ps1"

src = open(P, "rb").read().decode("latin-1")
i = src.index("$bootMin=999")
head = src[:i]
probe = head + """
$p1 = Clean-Params 'abc def'
'P1=[' + [string]$p1 + '] LEN=' + [string]$p1.Length
$p2 = Get-Params
'P2=[' + [string]$p2 + '] LEN=' + [string]$p2.Length
try{ $k=Get-ItemProperty -Path ('HKLM:\SYSTEM\CurrentControlSet\Services\perpl-engine\Parameters') -Name 'AppParameters' -ErrorAction Stop; 'P3=[' + [string]$k.AppParameters + '] LEN=' + [string]$k.AppParameters.Length }catch{ 'P3_ERR=' + $_.Exception.Message }
$p4 = Get-Snapshot
'P4=[' + [string]$p4 + '] LEN=' + [string]$p4.Length
$a = $null
'b1=' + [string]($null -eq $a)
'b2=' + [string]($a -ne 'x')
exit 0
"""
open(T, "wb").write(probe.encode("latin-1"))
r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", T], capture_output=True)
out = r.stdout.decode("cp1251", "replace")
print("PROBE_RC=%d" % r.returncode)
for line in out.splitlines():
    print("O|" + "".join(ch if 32 <= ord(ch) < 127 else "." for ch in line))
e = r.stderr.decode("cp1251", "replace").strip()
if e:
    print("ERR=%r" % e[:200])