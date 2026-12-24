import json, os, subprocess

BASE = r"C:\Perpl_onprem"
REQ = os.path.join(BASE, "state", "migrate.json")
OPS = os.path.join(BASE, "state", "ops")
MARKER = os.path.join(BASE, "state", "migrate-abort.json")
TIMER_MINUTES = 6
SCRIPTS = {"start": (os.path.join(OPS, "limit-migrate.ps1"), "perpl-limit-migrate"),
           "rollback": (os.path.join(OPS, "bridge-rollback.ps1"), "perpl-bridge-rollback"),
           "rolltest": (os.path.join(OPS, "rollback-branch-test.ps1"), "perpl-rolltest"),
           "timer": (os.path.join(OPS, "rollback-timer.ps1"), "perpl-rollback-timer-run"),
           "markertest": (os.path.join(OPS, "limit-migrate.ps1"), "perpl-markertest")}

def say(t):
    print(str(t).encode("ascii", "replace").decode("ascii")[:1800])

action = "report"
try:
    with open(REQ, "r", encoding="utf-8") as f:
        action = json.load(f).get("action", "report")
except Exception:
    pass
say("ACTION " + action)

def run_ps(ps, to=180):
    p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                       capture_output=True, text=True, timeout=to)
    return ((p.stdout or "") + (p.stderr or "")).strip()

def register_run(taskname, scriptpath):
    ps = ("$a=New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '-NoProfile -ExecutionPolicy Bypass -File " + scriptpath + "'; "
          "$p=New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest; "
          "Register-ScheduledTask -TaskName '" + taskname + "' -Action $a -Principal $p -Force | Out-Null; "
          "Start-ScheduledTask -TaskName '" + taskname + "'; 'STARTED " + taskname + "'")
    return run_ps(ps, 120)

if action == "check":
    for name in ("limit-migrate.ps1", "bridge-rollback.ps1", "rollback-branch-test.ps1", "rollback-timer.ps1"):
        path = os.path.join(OPS, name)
        ps = ("$errs=$null; $tok=$null; "
              "[System.Management.Automation.Language.Parser]::ParseFile('" + path + "',[ref]$tok,[ref]$errs) | Out-Null; "
              "if($errs.Count -eq 0){ 'PARSE OK " + name + "' } else { $errs | ForEach-Object { 'PARSE ERR " + name + ": ' + $_.Message } }")
        say(run_ps(ps))
elif action == "start":
    try:
        if os.path.exists(MARKER):
            os.remove(MARKER)
            say("MARKER cleared")
    except Exception as e:
        say("MARKER clear failed: " + str(e)[:120])
    timerpath = os.path.join(OPS, "rollback-timer.ps1")
    ps = ("$a=New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '-NoProfile -ExecutionPolicy Bypass -File " + timerpath + "'; "
          "$t=New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(" + str(TIMER_MINUTES) + "); "
          "$p=New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest; "
          "Register-ScheduledTask -TaskName 'perpl-rollback-timer' -Action $a -Trigger $t -Principal $p -Force | Out-Null; "
          "'TIMER REGISTERED in " + str(TIMER_MINUTES) + " min'")
    say(run_ps(ps, 120))
    path, name = SCRIPTS["start"]
    say(register_run(name, path))
elif action == "markertest":
    mj = '{"ts":"manual","by":"markertest","note":"dry run: marker present before migration"}'
    with open(MARKER, "w", encoding="utf-8") as f:
        f.write(mj)
    say("MARKER written for dry run")
    path, name = SCRIPTS["markertest"]
    say(register_run(name, path))
elif action in SCRIPTS:
    path, name = SCRIPTS[action]
    say(register_run(name, path))
else:
    for f in ["limit-migrate-report.json", "bridge-rollback-report.json", "rollback-branch-test-report.json", "rollback-timer-report.json"]:
        path = os.path.join(BASE, "state", f)
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                say(f + ": " + fh.read()[:2500])
    for f in ["limit-migrate.log", "bridge-rollback.log", "rollback-branch-test.log", "rollback-timer.log"]:
        path = os.path.join(BASE, "state", f)
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                lines = [l.strip() for l in fh if l.strip()]
                say(f + " LINES " + str(len(lines)))
                for l in lines[-14:]:
                    say(l)
    say("MARKER present: " + str(os.path.exists(MARKER)))
print("RC 0")
