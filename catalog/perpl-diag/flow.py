import os, socket, subprocess

BASE = r'C:\Perpl_onprem'

def say(s):
    try:
        print(str(s).encode('ascii', 'replace').decode('ascii'), flush=True)
    except Exception:
        pass

def run(args, timeout=40):
    try:
        p = subprocess.run(args, capture_output=True, timeout=timeout)
        o = p.stdout.decode('utf-8', 'replace') if p.stdout else ''
        e = p.stderr.decode('utf-8', 'replace') if p.stderr else ''
        return p.returncode, o, e
    except Exception as ex:
        return -1, '', str(ex)

say('=== TASK INFO ===')
for tn in ('perpl-rollback-timer', 'perpl-limit-migrate'):
    rc, o, e = run(['powershell', '-NoProfile', '-Command',
        "Get-ScheduledTaskInfo -TaskName '" + tn + "' -ErrorAction SilentlyContinue | Select-Object LastRunTime,LastTaskResult,NextRunTime,NumberOfMissedRuns | Format-List"])
    say('INFO|%s|rc=%d' % (tn, rc))
    for ln in o.splitlines():
        if ln.strip():
            say('  I|' + ln.strip())
    for ln in e.splitlines():
        if ln.strip():
            say('  IE|' + ln.strip())

say('=== SERVICES ===')
rc, o, e = run(['powershell', '-NoProfile', '-Command',
    "Get-Service perpl-bridge,perpl-limit,ngrok -ErrorAction SilentlyContinue | Select-Object Name,Status | Format-Table -AutoSize"])
say('SVC_RC|%d' % rc)
for ln in o.splitlines():
    if ln.strip():
        say('  S|' + ln.strip())

say('=== BRIDGE PROCESSES ===')
rc, o, e = run(['powershell', '-NoProfile', '-Command',
    "Get-CimInstance Win32_Process -Filter \"Name like '%node%'\" | Select-Object ProcessId,CreationDate,CommandLine | Format-List"])
say('BP_RC|%d' % rc)
for ln in o.splitlines():
    if ln.strip():
        say('  B|' + ln.strip()[:220])

say('=== MIGRATION LOG FULL ===')
p = os.path.join(BASE, 'state', 'limit-migrate.log')
if os.path.exists(p):
    raw = open(p, 'rb').read()
    txt = None
    if raw[:2] in (b'\xff\xfe', b'\xfe\xff'):
        try:
            txt = raw.decode('utf-16')
        except Exception:
            txt = None
    if txt is None:
        for enc in ('utf-8', 'cp1251'):
            try:
                txt = raw.decode(enc)
                break
            except Exception:
                continue
    if txt:
        ls = [x for x in txt.splitlines() if x.strip()]
        say('LOG_N|%d' % len(ls))
        for ln in ls:
            s = ln.strip()
            if 'CategoryInfo' in s or 'FullyQualifiedErrorId' in s or s.startswith('+'):
                continue
            say('  L|' + s[:200])
    else:
        say('LOG_DECODE_FAIL')
else:
    say('LOG_MISSING')

say('DONE')
print('RC 0')
