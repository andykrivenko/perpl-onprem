import subprocess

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

say('=== SYSTEM EVENTS Id 105/42/107/1 20:45-21:25 ===')
cmd = ("$s=Get-Date '2026-12-22 20:45:00'; $f=Get-Date '2026-12-22 21:25:00'; "
       "try{ Get-WinEvent -FilterHashtable @{LogName='System'; Id=105,42,107,1; StartTime=$s; EndTime=$f} -ErrorAction Stop | "
       "Sort-Object TimeCreated | ForEach-Object { (Get-Date $_.TimeCreated -Format 'HH:mm:ss') + ' id=' + $_.Id + ' prov=' + $_.ProviderName + ' | ' + ((($_.Message -replace [char]13,' ' -replace [char]10,' ') -replace ' +',' ')) } }"
       "catch{ 'NONE_OR_ERR ' + $_.Exception.Message }")
rc, o, e = run(['powershell', '-NoProfile', '-Command', cmd])
say('RC|%d' % rc)
n = 0
for ln in o.splitlines():
    s = ln.strip()
    if not s:
        continue
    n += 1
    say('  E|' + s[:210])
say('LINES|%d' % n)

say('=== CURRENT POWER ===')
rc, o, e = run(['powershell', '-NoProfile', '-Command',
    "Add-Type -AssemblyName System.Windows.Forms; [System.Windows.Forms.SystemInformation]::PowerStatus | Select-Object PowerLineStatus,BatteryChargeStatus | Format-List"])
for ln in o.splitlines():
    if ln.strip():
        say('  P|' + ln.strip()[:160])
for ln in e.splitlines():
    if ln.strip():
        say('  PE|' + ln.strip()[:160])
say('DONE')
print('RC 0')
