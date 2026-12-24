import subprocess

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:170]

def runps(cmd):
    o = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
    return o.stdout.decode("cp1251", "replace")

SV = ["perpl-bridge","perpl-limit","perpl-prefect","perpl-worker","perpl-engine","AgentSecretsKeychain","AgentSecretsPostgres","AgentSecretsAPI","AgentSecretsOpaque"]
for n in SV:
    c = ("$p='HKLM:\\SYSTEM\\CurrentControlSet\\Services\\" + n + "\\Parameters'; "
         "if (Test-Path $p) { $v=Get-ItemProperty $p; "
         "$out=@(); foreach($k in 'AppExit','AppRestartDelay','AppThrottle','AppStopMethodSkip'){ "
         "if ($v.PSObject.Properties.Name -contains $k) { $sub=$v.$k; if ($sub -is [string]) { $out += $k + '=' + $sub } else { foreach($q in $sub.PSObject.Properties){ $out += $k + '/' + $q.Name + '=' + [string]$q.Value } } } }; "
         "if ($out.Count -eq 0) { 'NONE' } else { $out -join ' ; ' } } else { 'NOKEY' }")
    print("R|" + n + " :: " + cl(runps(c).strip()))

print("NGROK_REC")
for l in runps("sc.exe qfailure ngrok").splitlines()[:8]:
    print("N|" + cl(l))
