import subprocess
src = "C:/Perpl_onprem/tools/watchdog-engine.ps1"
log = "C:/Perpl_onprem/logs/watchdog-engine.log"
snap = "C:/Perpl_onprem/state/engine-lastgood.json"
def ps(args, t=180):
    p = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass"] + list(args), capture_output=True, text=True, timeout=t)
    return p.returncode
def snapraw():
    return repr(open(snap, "rb").read()[:150])
def logtail(n=600):
    return repr(open(log, "rb").read()[-n:])
print("SNAP_BEFORE=" + snapraw())
try:
    open(snap, "wb").write(b'{"params":"/","savedAt":"test","sha256":"none"}')
    print("SIMDIFF RC=" + str(ps(["-File", src, "-Check", "-Simulate", "port", "-FailMinutes", "0"])))
    print("SIMDIFF_LOG=" + logtail(420))
finally:
    print("REPAIR RC=" + str(ps(["-File", src, "-Init"])))
print("SNAP_AFTER=" + snapraw())
print("FINAL_LOG=" + logtail(700))
