import subprocess

def say(s):
    try:
        print(str(s).encode('ascii', 'replace').decode('ascii'), flush=True)
    except Exception:
        pass

def run(args, timeout=60):
    try:
        p = subprocess.run(args, capture_output=True, timeout=timeout)
        o = p.stdout.decode('utf-8', 'replace') if p.stdout else ''
        e = p.stderr.decode('utf-8', 'replace') if p.stderr else ''
        return p.returncode, o, e
    except Exception as ex:
        return -1, '', str(ex)

say('=== TIMER TASK SETTINGS ===')
rc, o, e = run(['powershell', '-NoProfile', '-Command',
    "Get-ScheduledTask -TaskName 'perpl-rollback-timer' -ErrorAction SilentlyContinue | Select-Object TaskName,State | Format-List; "
    "(Get-ScheduledTask -TaskName 'perpl-rollback-timer' -ErrorAction SilentlyContinue).Settings | Select-Object AllowDemandStart,DisallowStartIfOnBatteries,StopIfGoingOnBatteries,StartWhenAvailable,ExecutionTimeLimit,MultipleInstances,Enabled,RunOnlyIfIdle,RunOnlyIfNetworkAvailable | Format-List; "
    "(Get-ScheduledTask -TaskName 'perpl-rollback-timer' -ErrorAction SilentlyContinue).Principal | Select-Object UserId,LogonType,RunLevel | Format-List; "
    "(Get-ScheduledTask -TaskName 'perpl-rollback-timer' -ErrorAction SilentlyContinue).Triggers | Format-List"])
for ln in o.splitlines():
    if ln.strip():
        say('  T|' + ln.strip())
for ln in e.splitlines():
    if ln.strip():
        say('  TE|' + ln.strip()[:200])

say('=== POWER STATE ===')
rc, o, e = run(['powershell', '-NoProfile', '-Command',
    "Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue | Select-Object BatteryStatus,EstimatedChargeRemaining | Format-List; (Get-CimInstance Win32_ComputerSystem).PowerSupplyState | ForEach-Object { 'PowerSupplyState=' + $_ }"])
for ln in o.splitlines():
    if ln.strip():
        say('  P|' + ln.strip())
for ln in e.splitlines():
    if ln.strip():
        say('  PE|' + ln.strip()[:200])

say('=== MIGRATE TASK SETTINGS ===')
rc, o, e = run(['powershell', '-NoProfile', '-Command',
    "(Get-ScheduledTask -TaskName 'perpl-limit-migrate' -ErrorAction SilentlyContinue).Settings | Select-Object DisallowStartIfOnBatteries,StartWhenAvailable,ExecutionTimeLimit,Enabled | Format-List"])
for ln in o.splitlines():
    if ln.strip():
        say('  M|' + ln.strip())

say('DONE')
print('RC 0')