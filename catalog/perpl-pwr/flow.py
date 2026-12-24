import os, subprocess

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

say('=== CLEANUP PROBE TASKS ===')
rc, o, e = ps("Unregister-ScheduledTask -TaskName 'perpl-timer-probe-a' -Confirm:$false -ErrorAction SilentlyContinue; Unregister-ScheduledTask -TaskName 'perpl-timer-probe-b' -Confirm:$false -ErrorAction SilentlyContinue; Get-ScheduledTask -TaskName 'perpl-timer-probe-a','perpl-timer-probe-b' -ErrorAction SilentlyContinue | Select-Object TaskName | Format-Table -AutoSize; 'CLEANUP_DONE'")
for ln in o.splitlines():
    if ln.strip():
        say('  C|' + ln.strip()[:160])

say('=== TASKSCHED LOG STATUS ===')
rc, o, e = ps("Get-WinEvent -ListLog 'Microsoft-Windows-TaskScheduler/Operational' -ErrorAction SilentlyContinue | Select-Object LogName,IsEnabled,RecordCount | Format-List")
for ln in o.splitlines():
    if ln.strip():
        say('  T|' + ln.strip()[:160])

say('=== POWER EVENTS 20:50-21:15 ===')
cmd = ("$s=Get-Date '2026-12-22 20:50:00'; $f=Get-Date '2026-12-22 21:15:00'; "
       "foreach($p in @('Microsoft-Windows-Kernel-Power','Microsoft-Windows-Power-Troubleshooter')){ "
       "try{ Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName=$p; StartTime=$s; EndTime=$f} -ErrorAction Stop | "
       "Sort-Object TimeCreated | ForEach-Object { (Get-Date $_.TimeCreated -Format 'HH:mm:ss') + ' ' + $p + ' id=' + $_.Id } }catch{ 'NONE ' + $p } }")
rc, o, e = ps(cmd)
say('PWR_RC|%d' % rc)
for ln in o.splitlines():
    if ln.strip():
        say('  W|' + ln.strip()[:160])

say('=== BOOT AND SCHEDULER SERVICE ===')
rc, o, e = ps("(Get-CimInstance Win32_OperatingSystem).LastBootUpTime; $svc=Get-CimInstance Win32_Service -Filter \"Name='Schedule'\"; 'SchedulePid=' + $svc.ProcessId; Get-Process -Id $svc.ProcessId | Select-Object Id,StartTime | Format-List")
for ln in o.splitlines():
    if ln.strip():
        say('  B|' + ln.strip()[:160])

say('DONE')
print('RC 0')
