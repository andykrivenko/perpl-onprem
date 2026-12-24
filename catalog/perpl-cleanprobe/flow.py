import subprocess

def say(s):
    try:
        print(str(s).encode('ascii', 'replace').decode('ascii'), flush=True)
    except Exception:
        pass

def run(args, timeout=120):
    try:
        p = subprocess.run(args, capture_output=True, timeout=timeout)
        o = p.stdout.decode('utf-8', 'replace') if p.stdout else ''
        e = p.stderr.decode('utf-8', 'replace') if p.stderr else ''
        return p.returncode, o, e
    except Exception as ex:
        return -1, '', str(ex)

def ps(cmd, timeout=120):
    return run(['powershell', '-NoProfile', '-Command', cmd], timeout)

tests = ['perpl-timer-probe-a', 'perpl-timer-probe-b', 'perpl-timer-ctl', 'perpl-timer-mir', 'perpl-timer-mirror', 'perpl-markertest']

say('=== REMOVE TEST TASKS ===')
for n in tests:
    rc, o, e = ps("$t=Get-ScheduledTask -TaskName '" + n + "' -ErrorAction SilentlyContinue; if($t){ Unregister-ScheduledTask -TaskName '" + n + "' -Confirm:$false -ErrorAction SilentlyContinue; 'REMOVED " + n + "' } else { 'ABSENT " + n + "' }")
    say('  ' + ' '.join([x.strip() for x in o.splitlines() if x.strip()])[:160])

say('=== REMAINING PERPL TASKS ===')
cmd = ("Get-ScheduledTask | Where-Object { $_.TaskName -like 'perpl*' -or $_.TaskName -like 'Perpl*' } | ForEach-Object { "
       "$i=Get-ScheduledTaskInfo -TaskName $_.TaskName; $tr=''; if($_.Triggers -and $_.Triggers.Count -gt 0){ $tr=[string]$_.Triggers[0].StartBoundary }; "
       "$_.TaskName + ' state=' + [string]$_.State + ' last=' + [string]$i.LastRunTime + ' rc=' + [string]$i.LastTaskResult + ' next=' + [string]$i.NextRunTime + ' trig=' + $tr }")
rc, o, e = ps(cmd)
for ln in o.splitlines():
    if ln.strip():
        say('  T|' + ln.strip()[:220])
for ln in e.splitlines():
    if ln.strip():
        say('  TE|' + ln.strip()[:160])
say('DONE')
print('RC 0')
