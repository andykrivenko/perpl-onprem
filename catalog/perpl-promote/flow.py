import os, subprocess, shutil

BASE = r'C:\Perpl_onprem'
OPS = os.path.join(BASE, 'state', 'ops')
NEXT = os.path.join(OPS, 'limit-migrate-next.ps1')
LIVE = os.path.join(OPS, 'limit-migrate.ps1')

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

def parse(path):
    cmd = ("$errs=$null; $tok=$null; "
           "[void][System.Management.Automation.Language.Parser]::ParseFile('" + path + "',[ref]$tok,[ref]$errs); "
           "if($errs.Count -eq 0){ 'PARSE_OK ' + '" + os.path.basename(path) + "' } else { "
           "foreach($e in $errs){ 'PARSE_ERR line=' + $e.Extent.StartLineNumber + ' text=' + ($e.Message -replace [char]13 -replace [char]10,' ') } }")
    rc, o, e = run(['powershell', '-NoProfile', '-Command', cmd])
    return o.strip()

say('=== PARSE NEXT ===')
say(parse(NEXT))
say('=== PARSE LIVE ===')
say(parse(LIVE))

say('=== SIZES ===')
for p in (NEXT, LIVE):
    say('%s %s' % (os.path.basename(p), os.path.getsize(p) if os.path.exists(p) else -1))

say('=== PROMOTE ===')
res = parse(NEXT)
if 'PARSE_OK' in res:
    shutil.copyfile(NEXT, LIVE)
    say('PROMOTED next -> limit-migrate.ps1')
    say('=== PARSE LIVE AFTER ===')
    say(parse(LIVE))
else:
    say('PROMOTE REFUSED, parse errors present')

say('DONE')
print('RC 0')
