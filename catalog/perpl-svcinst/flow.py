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

say('=== SERVICE INSTALL EVENTS 7045 TODAY 19:00-21:40 ===')
cmd = ("$s=Get-Date '2026-12-22 19:00:00'; $f=Get-Date '2026-12-22 21:40:00'; "
       "try{ Get-WinEvent -FilterHashtable @{LogName='System'; Id=7045; StartTime=$s; EndTime=$f} -ErrorAction Stop | "
       "Sort-Object TimeCreated | ForEach-Object { (Get-Date $_.TimeCreated -Format 'HH:mm:ss') + ' | ' + (($_.Message -replace [char]13,' ' -replace [char]10,' ') -replace ' +',' ') } }"
       "catch{ 'NONE_OR_ERR ' + $_.Exception.Message }")
rc, o, e = run(['powershell', '-NoProfile', '-Command', cmd])
say('RC|%d' % rc)
n = 0
for ln in o.splitlines():
    s = ln.strip()
    if not s:
        continue
    n += 1
    say('  S|' + s[:200])
say('LINES|%d' % n)

say('=== SERVICE CONTROL EVENTS 7040/7036 for perpl 20:50-21:10 ===')
cmd2 = ("$s=Get-Date '2026-12-22 20:50:00'; $f=Get-Date '2026-12-22 21:10:00'; "
        "try{ Get-WinEvent -FilterHashtable @{LogName='System'; Id=7040; StartTime=$s; EndTime=$f} -ErrorAction Stop | "
        "Where-Object { $_.Message -match 'perpl' } | Sort-Object TimeCreated | ForEach-Object { (Get-Date $_.TimeCreated -Format 'HH:mm:ss') + ' | ' + (($_.Message -replace [char]13,' ' -replace [char]10,' ') -replace ' +',' ') } }"
        "catch{ 'NONE_OR_ERR ' + $_.Exception.Message }")
rc, o, e = run(['powershell', '-NoProfile', '-Command', cmd2])
m = 0
for ln in o.splitlines():
    s = ln.strip()
    if not s:
        continue
    m += 1
    say('  C|' + s[:200])
say('CLINES|%d' % m)
say('DONE')
print('RC 0')
