import os, subprocess, json, datetime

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

T = 'C:\\Perpl_onprem\\state\\test\\'

say('=== NODE TIME ===')
rc, o, e = ps("Get-Date -Format o", 60)
say('  NOW|' + (o or '').strip()[:60])

say('=== TASK STATES ===')
cmd = ("foreach($n in @('perpl-test-timer','perpl-test-migrate')){ $t=Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue; "
       "if($t){ $i=Get-ScheduledTaskInfo -TaskName $n; $n + ' state=' + [string]$t.State + ' last=' + [string]$i.LastRunTime + ' rc=' + [string]$i.LastTaskResult + ' next=' + [string]$i.NextRunTime } else { $n + ' ABSENT' } }")
rc, o, e = ps(cmd, 120)
for ln in (o or '').splitlines():
    if ln.strip():
        say('  T|' + ln.strip()[:240])

say('=== ARTIFACT LIST ===')
for f in ['timer.log', 'timer-report.json', 'migrate-abort.json', 'bridge-rollback-report.json', 'test-rollback.log', 'limit-migrate-report.json', 'fake-migrate.log']:
    p = T + f
    if os.path.exists(p):
        st = os.stat(p)
        mt = datetime.datetime.fromtimestamp(st.st_mtime).strftime('%Y-%m-%d %H:%M:%S')
        say('  A|' + f + ' size=' + str(st.st_size) + ' mtime=' + mt)
    else:
        say('  A|' + f + ' ABSENT')

say('=== TIMER LOG ===')
p = T + 'timer.log'
if os.path.exists(p):
    d = open(p, 'rb').read().decode('utf-8', 'replace')
    for ln in [x for x in d.splitlines() if x.strip()]:
        say('  TL|' + ln[:300])

say('=== TIMER REPORT ===')
p = T + 'timer-report.json'
if os.path.exists(p):
    say('  TR|' + open(p, 'rb').read().decode('utf-8', 'replace').strip().replace(chr(10), ' ')[:600])

say('=== MARKER ===')
p = T + 'migrate-abort.json'
if os.path.exists(p):
    say('  MK|' + open(p, 'rb').read().decode('utf-8', 'replace').strip().replace(chr(10), ' ')[:400])

say('=== TEST ROLLBACK REPORT ===')
p = T + 'bridge-rollback-report.json'
if os.path.exists(p):
    say('  RB|' + open(p, 'rb').read().decode('utf-8', 'replace').strip().replace(chr(10), ' ')[:500])

say('=== TEST ROLLBACK LOG ===')
p = T + 'test-rollback.log'
if os.path.exists(p):
    d = open(p, 'rb').read().decode('utf-8', 'replace')
    for ln in [x for x in d.splitlines() if x.strip()]:
        say('  RL|' + ln[:240])

say('=== FAKE MIGRATE LOG TAIL (did it stop?) ===')
p = T + 'fake-migrate.log'
if os.path.exists(p):
    d = open(p, 'rb').read().decode('utf-8', 'replace')
    lines = [x for x in d.splitlines() if x.strip()]
    say('  FG|lines=' + str(len(lines)))
    for ln in lines[-5:]:
        say('  FL|' + ln[:200])
    say('  FN|FINISHED_PRESENT=' + str('FINISHED' in d))

say('=== LIVE PROCESS SCAN ===')
rc, o, e = ps("$k=Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*fake-migrate.ps1*' }; 'fake_proc_count=' + [string](($k | Measure-Object).Count)", 120)
for ln in (o or '').splitlines():
    if ln.strip():
        say('  PS|' + ln.strip()[:160])

say('=== REAL BRIDGE SANITY ===')
rc, o, e = ps("$s=Get-Service perpl-bridge -ErrorAction SilentlyContinue; if($s){ 'svc=' + [string]$s.Status } else { 'svc=ABSENT' }", 120)
for ln in (o or '').splitlines():
    if ln.strip():
        say('  BS|' + ln.strip()[:160])
say('DONE')
print('RC 0')
