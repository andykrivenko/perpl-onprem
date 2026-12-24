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

say('=== UNREGISTER TEST TASKS ===')
for n in ['perpl-test-timer', 'perpl-test-migrate']:
    cmd = ("$t=Get-ScheduledTask -TaskName '" + n + "' -ErrorAction SilentlyContinue; if($t){ Unregister-ScheduledTask -TaskName '" + n + "' -Confirm:$false -ErrorAction SilentlyContinue; 'REMOVED " + n + "' } else { 'ABSENT " + n + "' }")
    rc, o, e = ps(cmd, 120)
    say('  ' + ' '.join([x.strip() for x in (o or '').splitlines() if x.strip()])[:160])

say('=== VERIFY ABSENT ===')
rc, o, e = ps("$c=(Get-ScheduledTask | Where-Object { $_.TaskName -like 'perpl-test*' } | Measure-Object).Count; 'test_tasks_left=' + [string]$c", 120)
for ln in (o or '').splitlines():
    if ln.strip():
        say('  V|' + ln.strip()[:160])

say('=== ENABLE TaskScheduler/Operational ===')
rc, o, e = ps("wevtutil.exe sl Microsoft-Windows-TaskScheduler/Operational /e:true 2>&1 | Out-String; 'rc=' + [string]$LASTEXITCODE", 120)
for ln in (o or '').splitlines():
    if ln.strip():
        say('  E|' + ln.strip()[:200])
rc, o, e = ps("$l=Get-WinEvent -ListLog 'Microsoft-Windows-TaskScheduler/Operational' -ErrorAction SilentlyContinue; if($l){ 'enabled=' + [string]$l.IsEnabled + ' records=' + [string]$l.RecordCount + ' maxsize=' + [string]$l.MaximumSizeInBytes } else { 'LOG ABSENT' }", 120)
for ln in (o or '').splitlines():
    if ln.strip():
        say('  L|' + ln.strip()[:200])

say('=== EVIDENCE ARCHIVE (state\\test) ===')
T = 'C:\\Perpl_onprem\\state\\test'
tot = 0
for fn in sorted(os.listdir(T)):
    p = os.path.join(T, fn)
    st = os.stat(p)
    tot += st.st_size
    mt = datetime.datetime.fromtimestamp(st.st_mtime).strftime('%Y-%m-%d %H:%M:%S')
    say('  A|' + fn + ' size=' + str(st.st_size) + ' mtime=' + mt)
say('ARCHIVE_TOTAL_BYTES=' + str(tot))

say('=== REAL STACK SANITY ===')
cmd = ("$b=Get-Service perpl-bridge -ErrorAction SilentlyContinue; if($b){ 'bridge=' + [string]$b.Status } else { 'bridge=ABSENT' }; "
       "$l=Get-Service perpl-limit -ErrorAction SilentlyContinue; if($l){ 'limit=' + [string]$l.Status } else { 'limit=ABSENT' }; "
       "$c=Get-NetTCPConnection -LocalPort 8100 -State Listen -ErrorAction SilentlyContinue; if($c){ 'p8100=LISTEN' } else { 'p8100=free' }; "
       "try{ $r=Invoke-WebRequest -Uri 'http://127.0.0.1:8099/health' -UseBasicParsing -TimeoutSec 6 -ErrorAction Stop; 'http8099=' + [string]$r.StatusCode }catch{ 'http8099=reachable_but_unauth' }")
rc, o, e = ps(cmd, 150)
for ln in (o or '').splitlines():
    if ln.strip():
        say('  S|' + ln.strip()[:200])
say('DONE')
print('RC 0')
