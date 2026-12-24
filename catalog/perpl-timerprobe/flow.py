import os, subprocess, time, json

BASE = r'C:\Perpl_onprem'
PROBE = os.path.join(BASE, 'state', 'ops', 'timer-probe.ps1')
LOG = os.path.join(BASE, 'state', 'timer-probe.log')
REP = os.path.join(BASE, 'state', 'timer-probe-report.json')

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

def ps(cmd, timeout=90):
    return run(['powershell', '-NoProfile', '-Command', cmd], timeout)

probe_body = "$p = '" + LOG + "'" + chr(10) + \
             "$u = [string]([Security.Principal.WindowsIdentity]::GetCurrent().Name)" + chr(10) + \
             "$m = (Get-Date -Format o) + ' fired run-as=' + $u" + chr(10) + \
             "Add-Content -Path $p -Value $m -Encoding ascii" + chr(10)
with open(PROBE, 'w', encoding='ascii') as f:
    f.write(probe_body)
say('PROBE written')

for n in ('perpl-timer-probe-a', 'perpl-timer-probe-b'):
    ps("Unregister-ScheduledTask -TaskName '" + n + "' -Confirm:$false -ErrorAction SilentlyContinue | Out-Null")
if os.path.exists(LOG):
    try:
        os.remove(LOG)
    except Exception:
        pass

def reg(name, with_settings, seconds):
    arg = '-NoProfile -ExecutionPolicy Bypass -File ' + PROBE
    parts = []
    parts.append("$a=New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '" + arg + "'")
    parts.append("$t=New-ScheduledTaskTrigger -Once -At (Get-Date).AddSeconds(" + str(seconds) + ")")
    parts.append("$p=New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest")
    if with_settings:
        parts.append("$s=New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 10)")
        parts.append("Register-ScheduledTask -TaskName '" + name + "' -Action $a -Trigger $t -Principal $p -Settings $s -Force | Out-Null")
    else:
        parts.append("Register-ScheduledTask -TaskName '" + name + "' -Action $a -Trigger $t -Principal $p -Force | Out-Null")
    parts.append("'REGISTERED ' + [string]((Get-ScheduledTask -TaskName '" + name + "').Triggers[0].StartBoundary)")
    return ps('; '.join(parts))

def info(name):
    rc, o, e = ps("Get-ScheduledTaskInfo -TaskName '" + name + "' -ErrorAction SilentlyContinue | Select-Object LastRunTime,LastTaskResult,NextRunTime | Format-List")
    return ' | '.join([x.strip() for x in o.splitlines() if x.strip()])

def settings(name):
    rc, o, e = ps("(Get-ScheduledTask -TaskName '" + name + "').Settings | Select-Object DisallowStartIfOnBatteries,StartWhenAvailable,AllowDemandStart | Format-List")
    return ' | '.join([x.strip() for x in o.splitlines() if x.strip()])

res = {}

say('=== A: registration identical to failed timer (no settings) ===')
rc, o, e = reg('perpl-timer-probe-a', False, 45)
say('REG_A rc=%d out=%s err=%s' % (rc, o.strip()[:160], e.strip()[:160]))
say('SET_A|' + settings('perpl-timer-probe-a'))
time.sleep(100)
say('INFO_A|' + info('perpl-timer-probe-a'))
a_log = ''
if os.path.exists(LOG):
    a_log = open(LOG, 'r', encoding='utf-8', errors='replace').read().strip()
say('LOG_AFTER_A|' + a_log.replace(chr(10), ' || ')[:400])
res['a'] = {'registered': o.strip()[:120], 'settings': settings('perpl-timer-probe-a'), 'info': info('perpl-timer-probe-a'), 'log': a_log[:400]}

say('=== B: registration with explicit settings ===')
rc, o, e = reg('perpl-timer-probe-b', True, 45)
say('REG_B rc=%d out=%s err=%s' % (rc, o.strip()[:160], e.strip()[:160]))
say('SET_B|' + settings('perpl-timer-probe-b'))
time.sleep(100)
say('INFO_B|' + info('perpl-timer-probe-b'))
b_log = ''
if os.path.exists(LOG):
    b_log = open(LOG, 'r', encoding='utf-8', errors='replace').read().strip()
say('LOG_AFTER_B|' + b_log.replace(chr(10), ' || ')[:600])
res['b'] = {'registered': o.strip()[:120], 'settings': settings('perpl-timer-probe-b'), 'info': info('perpl-timer-probe-b'), 'log': b_log[:600]}

try:
    with open(REP, 'w', encoding='ascii') as f:
        json.dump(res, f, indent=2)
    say('REPORT written ' + REP)
except Exception as ex:
    say('REPORT write failed ' + str(ex))

for n in ('perpl-timer-probe-a', 'perpl-timer-probe-b'):
    ps("Unregister-ScheduledTask -TaskName '" + n + "' -Confirm:$false -ErrorAction SilentlyContinue | Out-Null")
say('CLEANED probe tasks')
say('DONE')
print('RC 0')
