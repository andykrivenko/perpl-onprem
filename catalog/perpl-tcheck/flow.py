import subprocess

def say(s):
    try:
        print(str(s).encode('ascii', 'replace').decode('ascii'), flush=True)
    except Exception:
        pass

def run(args, timeout=90):
    try:
        p = subprocess.run(args, capture_output=True, timeout=timeout)
        o = p.stdout.decode('utf-8', 'replace') if p.stdout else ''
        e = p.stderr.decode('utf-8', 'replace') if p.stderr else ''
        return p.returncode, o, e
    except Exception as ex:
        return -1, '', str(ex)

say('=== NODE TIME ===')
rc, o, e = run(['powershell', '-NoProfile', '-Command', "Get-Date -Format o"])
say('  NOW|' + o.strip()[:60])

say('=== PERPL TASKS ===')
cmd = ("Get-ScheduledTask | Where-Object { $_.TaskName -like 'perpl*' } | ForEach-Object { "
       "$i=Get-ScheduledTaskInfo -TaskName $_.TaskName; "
       "$_.TaskName + ' state=' + [string]$_.State + ' last=' + [string]$i.LastRunTime + ' rc=' + [string]$i.LastTaskResult + ' next=' + [string]$i.NextRunTime + ' trig=' + [string]$_.Triggers[0].StartBoundary }")
rc, o, e = run(['powershell', '-NoProfile', '-Command', cmd])
for ln in o.splitlines():
    if ln.strip():
        say('  T|' + ln.strip()[:200])
for ln in e.splitlines():
    if ln.strip():
        say('  TE|' + ln.strip()[:160])
say('DONE')
print('RC 0')
