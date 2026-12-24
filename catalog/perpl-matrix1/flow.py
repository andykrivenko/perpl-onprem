import os, sys, subprocess

ROOT = r"C:\Perpl_onprem"

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)[:170]

def runps(cmd):
    o = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True)
    return o.stdout.decode("cp1251", "replace")

print("SERVICES")
s = runps("Get-Service | Where-Object { $_.Name -match 'perpl|agentsec|ngrok|postgres|keychain' } | ForEach-Object { $_.Name + '=' + $_.Status }")
for l in s.strip().splitlines()[:14]:
    print("S|" + cl(l))

print("PORTS")
p = runps("Get-NetTCPConnection -State Listen | Where-Object { $_.LocalPort -in 4096,4200,4040,8099,8000,8702,5432 } | ForEach-Object { [string]$_.LocalPort + '=' + [string]$_.OwningProcess }")
for l in sorted(set(p.strip().splitlines()))[:14]:
    print("T|" + cl(l))

print("TASKS")
t = runps("Get-ScheduledTask | Where-Object { $_.TaskName -match 'perpl|watchdog' } | ForEach-Object { $_.TaskName + '=' + $_.State }")
for l in t.strip().splitlines()[:16]:
    print("K|" + cl(l))

print("HTTP")
for port, path in ((8099, "/"), (4040, "/api/tunnels"), (4200, "/api/health"), (4096, "/")):
    c = runps("try { $r = Invoke-WebRequest -Uri 'http://127.0.0.1:" + str(port) + path + "' -UseBasicParsing -TimeoutSec 6; 'code=' + [string]$r.StatusCode + ' len=' + [string]$r.Content.Length } catch { 'ERR=' + $_.Exception.Message.Substring(0,[Math]::Min(60,$_.Exception.Message.Length)) }")
    print("H|" + str(port) + " " + cl(c.strip()))
