import subprocess, json
src = "C:/Perpl_onprem/tools/watchdog-engine.ps1"
log = "C:/Perpl_onprem/logs/watchdog-engine.log"
snap = "C:/Perpl_onprem/state/engine-lastgood.json"
def ps(args, t=180):
    p = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass"] + args, capture_output=True, text=True, timeout=t)
    return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()
rc, so, se = ps(["-Command", "[void][scriptblock]::Create((Get-Content -Raw '" + src + "')); 'SYNTAX_OK'"])
print("SYNTAX RC=" + str(rc) + " OUT=" + so[-40:] + " ERR=" + se[-160:])
def tail(n=700):
    try:
        return open(log, encoding="utf-8", errors="replace").read()[-n:].replace(chr(10), " | ")
    except Exception:
        return "nolLog"
for label, a in [("INIT", ["-Init"]), ("CHECK", ["-Check"]), ("SIMPORT", ["-Check", "-Simulate", "port", "-FailMinutes", "0"])]:
    rc, so, se = ps(["-File", src] + a)
    print(label + " RC=" + str(rc) + " OUT=" + so[-80:] + " ERR=" + se[-120:])
print("SNAP1=" + open(snap, encoding="utf-8").read()[:200])
open(snap, "w", encoding="utf-8").write('{"params":"/","savedAt":"test","sha256":"none"}')
rc, so, se = ps(["-File", src, "-Check", "-Simulate", "port", "-FailMinutes", "0"])
print("SIMDIFF RC=" + str(rc) + " OUT=" + so[-80:] + " ERR=" + se[-120:])
rc, so, se = ps(["-File", src, "-Init"])
print("REPAIR RC=" + str(rc))
print("SNAP2=" + open(snap, encoding="utf-8").read()[:200])
print("LOG=" + tail())