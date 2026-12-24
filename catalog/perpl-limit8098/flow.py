import subprocess, os, time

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

def show(tag, rc, o, e, lim=300):
    say('  ' + tag + ' rc=' + str(rc))
    for ln in (o or '').splitlines():
        if ln.strip():
            say('    O|' + ln.strip()[:lim])
    for ln in (e or '').splitlines():
        if ln.strip():
            say('    E|' + ln.strip()[:lim])

BASE = 'C:\\Perpl_onprem'
NSSM = BASE + '\\tools\\nssm.exe'
NODE = BASE + '\\releases\\node\\node-v22.24.0-win-x64\\node.exe'
JS = BASE + '\\tools\\mcp-limit.js'

say('=== PRE-CHECKS ===')
rc, o, e = ps("$c=Get-NetTCPConnection -LocalPort 8098 -State Listen -ErrorAction SilentlyContinue; if($c){ 'p8098=LISTEN' } else { 'p8098=free' }; "
              "$s=Get-Service perpl-limit-test -ErrorAction SilentlyContinue; if($s){ 'svc=PRESENT' } else { 'svc=ABSENT' }; "
              "'node=' + [string](Test-Path '" + NODE + "') + ' js=' + [string](Test-Path '" + JS + "') + ' params=' + [string](Test-Path '" + BASE + "\\state\\params\\baseline.json')", 120)
show('pre', rc, o, e)

say('=== INSTALL TEST SERVICE ===')
rc, o, e = ps("& '" + NSSM + "' install perpl-limit-test '" + NODE + "' '" + JS + "' 2>&1 | Out-String; 'rc=' + [string]$LASTEXITCODE", 150)
show('install', rc, o, e)

say('=== CONFIGURE ===')
steps = [
    "AppDirectory '" + BASE + "'",
    "AppEnvironmentExtra LIMIT_LISTEN=8098 LIMIT_UPSTREAM_PORT=8099 LIMIT_MODE=count LIMIT_JOURNAL=" + BASE + "\\state\\limitguard-test.jsonl LIMIT_PARAMS=" + BASE + "\\state\\params\\baseline.json",
    "AppStdout " + BASE + "\\logs\\nssm-limittest.out.log",
    "AppStderr " + BASE + "\\logs\\nssm-limittest.err.log",
    "AppRotateFiles 1",
    "Start SERVICE_DEMAND_START",
    "AppExit Default Restart",
    "AppRestartDelay 5000",
]
for st in steps:
    rc, o, e = ps("& '" + NSSM + "' set perpl-limit-test " + st + " 2>&1 | Out-String; 'rc=' + [string]$LASTEXITCODE", 120)
    show('set ' + st.split(' ')[0], rc, o, e, 160)

say('=== START ===')
rc, o, e = ps("try{ Start-Service -Name 'perpl-limit-test' -ErrorAction Stop; 'START issued' }catch{ 'START failed: ' + $_.Exception.Message; & '" + NSSM + "' start perpl-limit-test 2>&1 | Out-String }; Start-Sleep -Seconds 5; $s=Get-Service perpl-limit-test -ErrorAction SilentlyContinue; 'state=' + [string]$s.Status", 150)
show('start', rc, o, e)

say('=== PORT 8098 ===')
rc, o, e = ps("$end=(Get-Date).AddSeconds(30); $up=$false; while((Get-Date) -lt $end){ $c=Get-NetTCPConnection -LocalPort 8098 -State Listen -ErrorAction SilentlyContinue; if($c){ $up=$true; break }; Start-Sleep -Seconds 2 }; 'p8098_up=' + [string]$up", 120)
show('port', rc, o, e)

say('=== HTTP THROUGH LIMITER (read-only) ===')
rc, o, e = ps("try{ $r=Invoke-WebRequest -Uri 'http://127.0.0.1:8098/' -UseBasicParsing -TimeoutSec 10; 'root_status=' + [string][int]$r.StatusCode }catch{ if($_.Exception.Response){ 'root_status=' + [string][int]$_.Exception.Response.StatusCode } else { 'root_err=' + $_.Exception.Message.Substring(0,[Math]::Min(120,$_.Exception.Message.Length)) } }", 120)
show('http-root', rc, o, e)

rc, o, e = ps("try{ $r=Invoke-WebRequest -Uri 'http://127.0.0.1:8098/__limit/health' -UseBasicParsing -TimeoutSec 10; 'health_status=' + [string][int]$r.StatusCode + ' body=' + $r.Content }catch{ if($_.Exception.Response){ 'health_status=' + [string][int]$_.Exception.Response.StatusCode } else { 'health_err=' + $_.Exception.Message.Substring(0,[Math]::Min(120,$_.Exception.Message.Length)) } }", 120)
show('http-health', rc, o, e)

say('=== LIMITER LOG FILES ===')
for f in ['nssm-limittest.out.log', 'nssm-limittest.err.log']:
    p = BASE + '\\logs\\' + f
    if os.path.exists(p):
        d = open(p, 'rb').read().decode('utf-8', 'replace')
        say('  F|' + f + ' size=' + str(len(d)))
        for ln in [x for x in d.splitlines() if x.strip()][-8:]:
            say('    L|' + ln[:240])
    else:
        say('  F|' + f + ' ABSENT')

say('=== TEARDOWN: STOP AND REMOVE ===')
rc, o, e = ps("& '" + NSSM + "' stop perpl-limit-test 2>&1 | Out-String; Start-Sleep -Seconds 4; $s=Get-Service perpl-limit-test -ErrorAction SilentlyContinue; 'state_after_stop=' + [string]$s.Status", 150)
show('stop', rc, o, e)
rc, o, e = ps("& '" + NSSM + "' remove perpl-limit-test confirm 2>&1 | Out-String; Start-Sleep -Seconds 3; $s=Get-Service perpl-limit-test -ErrorAction SilentlyContinue; if($s){ 'svc=STILL_PRESENT' } else { 'svc=ABSENT' }; $c=Get-NetTCPConnection -LocalPort 8098 -State Listen -ErrorAction SilentlyContinue; if($c){ 'p8098=LISTEN' } else { 'p8098=free' }", 180)
show('remove', rc, o, e)

say('=== FINAL SANITY ===')
rc, o, e = ps("$b=Get-Service perpl-bridge -ErrorAction SilentlyContinue; 'bridge=' + [string]$b.Status; $l=Get-Service perpl-limit -ErrorAction SilentlyContinue; if($l){ 'limit=' + [string]$l.Status } else { 'limit=ABSENT' }; 'autostart_left=' + [string](Get-Service perpl-limit-test -ErrorAction SilentlyContinue -ErrorVariable x 2>$null | Measure-Object).Count", 120)
show('final', rc, o, e)
say('DONE')
print('RC 0')
