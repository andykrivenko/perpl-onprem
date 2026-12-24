import os, sys, subprocess

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:165]

def runps(cmd):
    o = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
    return o.stdout.decode("cp1251", "replace")

SV = ["perpl-engine","perpl-bridge","perpl-limit","perpl-prefect","perpl-worker","ngrok","AgentSecretsKeychain","AgentSecretsPostgres","AgentSecretsAPI","AgentSecretsOpaque"]
w = runps("Get-CimInstance Win32_Service | Where-Object { $_.Name -in @('" + "','".join(SV) + "') } | ForEach-Object { $_.Name + '~' + $_.StartMode + '~' + $_.State + '~' + $_.PathName }")
print("WIN32")
for l in w.strip().splitlines()[:12]:
    print("W|" + cl(l))

print("FAILURE")
for n in SV:
    r = runps("sc.exe qfailure " + n)
    keep = [x for x in r.splitlines() if any(k in x for k in ("RESET_PERIOD","FAILURE_ACTIONS","RESTART","RUN"))]
    print("F|" + n + " :: " + cl(" | ".join(x.strip() for x in keep)))
