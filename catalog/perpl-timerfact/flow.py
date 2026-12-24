import subprocess, os

def say(s):
    try:
        print(str(s).encode('ascii', 'replace').decode('ascii'), flush=True)
    except Exception:
        pass

def run(args, timeout=180):
    try:
        p = subprocess.run(args, capture_output=True, timeout=timeout)
        o = p.stdout.decode('utf-8', 'replace') if p.stdout else ''
        e = p.stderr.decode('utf-8', 'replace') if p.stderr else ''
        return p.returncode, o, e
    except Exception as ex:
        return -1, '', str(ex)

def ps(cmd, timeout=180):
    return run(['powershell', '-NoProfile', '-Command', cmd], timeout)

S = 'C:\\Perpl_onprem\\state\\'

say('=== TIMER TASK INFO ===')
cmd = ("$n='perpl-rollback-timer'; $t=Get-ScheduledTask -TaskName $n; $i=Get-ScheduledTaskInfo -TaskName $n; "
       "'state=' + [string]$t.State; 'last=' + [string]$i.LastRunTime; 'rc=' + [string]$i.LastTaskResult; "
       "'next=' + [string]$i.NextRunTime; 'missed=' + [string]$i.NumberOfMissedRuns; "
       "'trig=' + [string]$t.Triggers[0].StartBoundary; 'act=' + [string]$t.Actions[0].Execute + ' ' + [string]$t.Actions[0].Arguments")
rc, o, e = ps(cmd)
for ln in o.splitlines():
    if ln.strip():
        say('  A|' + ln.strip()[:300])
for ln in e.splitlines():
    if ln.strip():
        say('  AE|' + ln.strip()[:200])

say('=== TIMER STATE FILES ===')
files = ['rollback-timer.log', 'rollback-timer-report.json', 'migrate.json', 'migrate-abort.json', 'migrate-ok.json', 'limit-migrate-report.json', 'limit-migrate.log']
for f in files:
    p = S + f
    try:
        if os.path.exists(p):
            st = os.stat(p)
            import datetime
            mt = datetime.datetime.fromtimestamp(st.st_mtime).strftime('%Y-%m-%d %H:%M:%S')
            say('  F|' + f + ' size=' + str(st.st_size) + ' mtime=' + mt)
        else:
            say('  F|' + f + ' ABSENT')
    except Exception as ex:
        say('  F|' + f + ' ERR ' + str(ex)[:80])

say('=== ROLLBACK TIMER LOG TAIL ===')
p = S + 'rollback-timer.log'
if os.path.exists(p):
    try:
        data = open(p, 'rb').read().decode('utf-8', 'replace')
        lines = [x for x in data.splitlines() if x.strip()]
        for ln in lines[-25:]:
            say('  L|' + ln[:240])
    except Exception as ex:
        say('  L|ERR ' + str(ex)[:100])
else:
    say('  L|ABSENT')

say('=== REPORT JSONS ===')
for f in ['rollback-timer-report.json', 'migrate.json', 'migrate-abort.json']:
    p = S + f
    if os.path.exists(p):
        try:
            d = open(p, 'rb').read().decode('utf-8', 'replace')
            say('  J|' + f + ' = ' + d.strip().replace(chr(10), ' ')[:500])
        except Exception as ex:
            say('  J|' + f + ' ERR')

say('=== BRIDGE NOW ===')
rc, o, e = ps("$s=Get-Service perpl-bridge -ErrorAction SilentlyContinue; if($s){ 'svc=' + [string]$s.Status } else { 'svc=ABSENT' }; try { $r=Invoke-WebRequest -Uri 'http://127.0.0.1:8099/health' -UseBasicParsing -TimeoutSec 8; 'http8099=' + [string]$r.StatusCode } catch { 'http8099=ERR ' + $_.Exception.Message.Substring(0,[Math]::Min(80,$_.Exception.Message.Length)) }")
for ln in o.splitlines():
    if ln.strip():
        say('  B|' + ln.strip()[:200])

say('DONE')
print('RC 0')
