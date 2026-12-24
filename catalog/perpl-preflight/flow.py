import os, subprocess, datetime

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

B = 'C:\\Perpl_onprem'
say('=== NODE TIME ===')
rc, o, e = ps("Get-Date -Format o", 60)
say('  NOW|' + (o or '').strip()[:40])

say('=== PORTS AND SERVICES ===')
cmd = ("$c=Get-NetTCPConnection -LocalPort 8100 -State Listen -ErrorAction SilentlyContinue; if($c){ 'p8100=LISTEN' } else { 'p8100=free' }; "
       "$c9=Get-NetTCPConnection -LocalPort 8099 -State Listen -ErrorAction SilentlyContinue; if($c9){ 'p8099=LISTEN' } else { 'p8099=free' }; "
       "foreach($n in @('perpl-bridge','perpl-limit','ngrok')){ $s=Get-Service -Name $n -ErrorAction SilentlyContinue; if($s){ $n + '=' + [string]$s.Status + '/' + [string]$s.StartType } else { $n + '=ABSENT' } }")
rc, o, e = ps(cmd, 120)
for ln in (o or '').splitlines():
    if ln.strip():
        say('  S|' + ln.strip()[:160])

say('=== LAUNCHER PORT LINE ===')
p = B + '\\bin\\start-mcp-bridge.cmd'
if os.path.exists(p):
    d = open(p, 'rb').read().decode('utf-8', 'replace')
    for ln in d.splitlines():
        if '--port' in ln:
            say('  L|' + ln.strip()[:200])
    import hashlib
    say('  SHA|' + hashlib.sha256(open(p, 'rb').read()).hexdigest().upper())

say('=== STATE FILES ===')
for f in ['migrate.json', 'migrate-abort.json', 'migrate-ok.json', 'limit-migrate-report.json', 'limit-migrate.log', 'rollback-timer.log', 'rollback-timer-report.json']:
    p = B + '\\state\\' + f
    if os.path.exists(p):
        st = os.stat(p)
        mt = datetime.datetime.fromtimestamp(st.st_mtime).strftime('%Y-%m-%d %H:%M:%S')
        content = ''
        if st.st_size < 400:
            content = open(p, 'rb').read().decode('utf-8', 'replace').strip().replace(chr(10), ' ')
        say('  F|' + f + ' size=' + str(st.st_size) + ' mtime=' + mt + ' | ' + content[:200])
    else:
        say('  F|' + f + ' ABSENT')

say('=== TASKS OF INTEREST ===')
cmd = ("foreach($n in @('perpl-limit-migrate','perpl-rollback-timer')){ $t=Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue; "
       "if($t){ $i=Get-ScheduledTaskInfo -TaskName $n; $n + ' state=' + [string]$t.State + ' last=' + [string]$i.LastRunTime + ' rc=' + [string]$i.LastTaskResult + ' trig=' + [string]([string]$t.Triggers[0].StartBoundary) } else { $n + ' ABSENT' } }")
rc, o, e = ps(cmd, 120)
for ln in (o or '').splitlines():
    if ln.strip():
        say('  T|' + ln.strip()[:240])

say('=== LIMITER ARTEFACTS ===')
for f in ['limitguard-test.jsonl', 'limitguard.jsonl']:
    p = B + '\\state\\' + f
    say('  A|' + f + (' size=' + str(os.path.getsize(p)) if os.path.exists(p) else ' ABSENT'))
say('DONE')
print('RC 0')
