import json, os, subprocess

BASE = r"C:\Perpl_onprem"
REQ = os.path.join(BASE, "state", "taskrun.json")

PS_LIST = r"""$ErrorActionPreference='Continue'
$t = Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object { $_.Actions -and ($_.Actions | ForEach-Object { "" + $_.Arguments + "" + $_.Execute }) -match 'as_backup' }
if ($t) {
  foreach ($x in $t) {
    Write-Output ('TASK ' + $x.TaskName + ' | path=' + $x.TaskPath + ' | state=' + $x.State + ' | user=' + $x.Principal.UserId + ' | logon=' + $x.Principal.LogonType)
    foreach ($a in $x.Actions) { Write-Output ('  ACT ' + $a.Execute + ' ' + $a.Arguments) }
  }
} else { Write-Output 'TASK none' }
"""

def say(t):
    print(t.encode("ascii","replace").decode("ascii")[:400])

req = {}
if os.path.exists(REQ):
    with open(REQ,"r",encoding="utf-8") as f:
        req = json.load(f)
act = (req.get("action") or "list").strip().lower()
say("ACTION " + act)

ps = PS_LIST
if act == "run":
    name = (req.get("name") or "").strip()
    say("NAME " + name)
    ps = PS_LIST + "\ntry { Start-ScheduledTask -TaskName '" + name + "' -ErrorAction Stop; Write-Output 'START OK' } catch { Write-Output ('START FAIL ' + $_.Exception.Message) }\nStart-Sleep -Seconds 3\n$i = Get-ScheduledTaskInfo -TaskName '" + name + "' -ErrorAction SilentlyContinue\nif ($i) { Write-Output ('INFO lastRun=' + $i.LastRunTime + ' result=' + $i.LastTaskResult) }"

r = subprocess.run(["powershell","-NoProfile","-ExecutionPolicy","Bypass","-Command",ps],
                   capture_output=True, text=True, errors="replace", timeout=240)
for line in ((r.stdout or "") + (r.stderr or "")).splitlines():
    say(line)
print("RC 0")
