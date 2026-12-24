import os, subprocess, time, json

BASE = r'C:\Perpl_onprem'
REP = os.path.join(BASE, 'state', 'mirror-report.json')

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

def write_rep(obj):
    try:
        with open(REP, 'w', encoding='ascii') as f:
            json.dump(obj, f, indent=1)
    except Exception as ex:
        say('REPWRITE_ERR ' + str(ex))

def mkprobe(path):
    body = "$p = '" + path + "'" + chr(10) + \
           "Add-Content -Path $p -Value ((Get-Date -Format o) + ' fired run-as=' + [string]([Security.Principal.WindowsIdentity]::GetCurrent().Name)) -Encoding ascii" + chr(10)
    with open(path.replace('.log', '.ps1'), 'w', encoding='ascii') as f:
        f.write(body)
    if os.path.exists(path):
        try:
            os.remove(path)
        except Exception:
            pass
    return path.replace('.log', '.ps1')

def reg(name, script, minutes, seconds):
    arg = '-NoProfile -ExecutionPolicy Bypass -File ' + script
    cmd = ("$a=New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '" + arg + "'; "
           "$t=New-ScheduledTaskTrigger -Once -At (Get-Date).AddSeconds(" + str(minutes * 60 + seconds) + "); "
           "$p=New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest; "
           "Register-ScheduledTask -TaskName '" + name + "' -Action $a -Trigger $t -Principal $p -Force | Out-Null; "
           "'REG ' + '" + name + "' + ' next=' + [string]((Get-ScheduledTask -TaskName '" + name + "').Triggers[0].StartBoundary)")
    rc, o, e = ps(cmd)
    return o.strip()[:150], e.strip()[:120]

def snap(name):
    cmd = ("$t=Get-ScheduledTask -TaskName '" + name + "' -ErrorAction SilentlyContinue; "
           "if($t){ $i=Get-ScheduledTaskInfo -TaskName '" + name + "'; "
           "'exists=1 state=' + [string]$t.State + ' trig=' + [string]$t.Triggers[0].StartBoundary + ' last=' + [string]$i.LastRunTime + ' rc=' + [string]$i.LastTaskResult + ' next=' + [string]$i.NextRunTime + ' miss=' + [string]$i.NumberOfMissedRuns } else { 'exists=0' }")
    rc, o, e = ps(cmd)
    return ' '.join([x.strip() for x in o.splitlines() if x.strip()])[:260]

ctl_script = mkprobe(os.path.join(BASE, 'state', 'ctl-probe.log'))
mir_script = mkprobe(os.path.join(BASE, 'state', 'mir-probe.log'))
for n in ('perpl-timer-ctl', 'perpl-timer-mir'):
    ps("Unregister-ScheduledTask -TaskName '" + n + "' -Confirm:$false -ErrorAction SilentlyContinue")

out = {'ctl': {}, 'mir': {}, 'polls': []}
o, e = reg('perpl-timer-ctl', ctl_script, 0, 45)
out['ctl']['reg'] = o
o2, e2 = reg('perpl-timer-mir', mir_script, 6, 0)
out['mir']['reg'] = o2
say('REG_CTL ' + o)
say('REG_MIR ' + o2)
write_rep(out)

start = time.time()
ctl_fired_at = None
mir_fired_at = None
while time.time() - start < 450:
    time.sleep(20)
    el = int(time.time() - start)
    ctl_log = os.path.exists(os.path.join(BASE, 'state', 'ctl-probe.log'))
    mir_log = os.path.exists(os.path.join(BASE, 'state', 'mir-probe.log'))
    if ctl_log and ctl_fired_at is None:
        ctl_fired_at = el
    if mir_log and mir_fired_at is None:
        mir_fired_at = el
    p = {'t': el, 'ctl_log': ctl_log, 'mir_log': mir_log, 'ctl': snap('perpl-timer-ctl'), 'mir': snap('perpl-timer-mir')}
    out['polls'].append(p)
    out['ctl']['fired_at'] = ctl_fired_at
    out['mir']['fired_at'] = mir_fired_at
    write_rep(out)
    say('POLL %d ctl_log=%s mir_log=%s' % (el, ctl_log, mir_log))
    say('  CTL ' + p['ctl'])
    say('  MIR ' + p['mir'])
    if ctl_fired_at is not None and mir_fired_at is not None:
        break

out['ctl']['fired_at'] = ctl_fired_at
out['mir']['fired_at'] = mir_fired_at
write_rep(out)
for n in ('perpl-timer-ctl', 'perpl-timer-mir'):
    ps("Unregister-ScheduledTask -TaskName '" + n + "' -Confirm:$false -ErrorAction SilentlyContinue")
say('CLEANED ctl_fired_at=%s mir_fired_at=%s' % (ctl_fired_at, mir_fired_at))
say('DONE')
print('RC 0')
