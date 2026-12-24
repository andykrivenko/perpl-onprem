import os, subprocess

BASE = r'C:\Perpl_onprem'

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

say('=== PROBE TASK REMNANTS ===')
rc, o, e = run(['powershell', '-NoProfile', '-Command',
    "Get-ScheduledTask -TaskName 'perpl-timer-probe-a','perpl-timer-probe-b','perpl-rollback-timer','perpl-limit-migrate' -ErrorAction SilentlyContinue | Select-Object TaskName,State | Format-Table -AutoSize"])
for ln in o.splitlines():
    if ln.strip():
        say('  R|' + ln.strip()[:160])

say('=== TASK SCHEDULER EVENTS 20:50-21:40 ===')
cmd = ("$s=Get-Date '2026-12-22 20:50:00'; "
       "try{ Get-WinEvent -FilterHashtable @{LogName='Microsoft-Windows-TaskScheduler/Operational'; StartTime=$s} -ErrorAction Stop | "
       "Where-Object { $_.Message -match 'perpl-rollback-timer' -or $_.Message -match 'perpl-limit-migrate' -or $_.Message -match 'perpl-timer-probe' } | "
       "Sort-Object TimeCreated | Select-Object -First 60 | ForEach-Object { (Get-Date $_.TimeCreated -Format 'HH:mm:ss') + ' id=' + $_.Id + ' ' + ($_.Message -replace [char]13 -replace [char]10,' ') } }catch{ 'EVLOG_ERR ' + $_.Exception.Message }")
rc, o, e = run(['powershell', '-NoProfile', '-Command', cmd])
say('EV_RC|%d' % rc)
n = 0
for ln in o.splitlines():
    s = ln.strip()
    if not s:
        continue
    n += 1
    say('  E|' + s[:230])
say('EV_LINES|%d' % n)
for ln in e.splitlines():
    if ln.strip():
        say('  EE|' + ln.strip()[:160])

say('=== FILES ===')
for f in ('state\\timer-probe.ps1', 'state\\timer-probe.log', 'state\\timer-probe-report.json', 'state\\ops\\rollback-timer.ps1'):
    p = os.path.join(BASE, f)
    say('F|%s|%s' % (f, os.path.exists(p)))

say('DONE')
print('RC 0')
