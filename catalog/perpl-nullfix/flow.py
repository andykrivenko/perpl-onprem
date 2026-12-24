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

BASE = 'C:\\Perpl_onprem'
OPS = os.path.join(BASE, 'state', 'ops')
BK = os.path.join(BASE, 'state', 'backup')
ts = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
BAD = "([string]$err).Trim()"
GOOD = "(('' + $err).Trim())"

def parse_ok(path):
    cmd = ("$p='" + path + "'; $tok=$null; $errs=$null; "
           "[void][System.Management.Automation.Language.Parser]::ParseFile($p,[ref]$tok,[ref]$errs); "
           "if($errs.Count -eq 0){ 'PARSE_OK' } else { 'PARSE_ERR ' + [string]$errs.Count + ' first=' + $errs[0].Extent.StartLineNumber + ':' + $errs[0].Message }")
    rc, o, e = run(['powershell', '-NoProfile', '-Command', cmd], 120)
    return (o or '').strip()

say('=== SCAN ' + OPS + ' ===')
cands = []
for fn in sorted(os.listdir(OPS)):
    if not fn.lower().endswith('.ps1'):
        continue
    p = os.path.join(OPS, fn)
    try:
        data = open(p, 'rb').read().decode('utf-8', 'replace')
    except Exception as ex:
        say('  E|' + fn + ' read ' + str(ex)[:60])
        continue
    n_bad = data.count(BAD)
    n_raw = data.count('Get-Content $tmp -Raw')
    n_exe = data.count('function RunExe')
    if n_bad or n_raw or n_exe:
        say('  S|' + fn + ' bad=' + str(n_bad) + ' rawread=' + str(n_raw) + ' runexe=' + str(n_exe) + ' size=' + str(len(data)))
    if n_bad:
        cands.append((fn, p, data, n_bad))

say('=== PATCH ===')
for fn, p, data, n_bad in cands:
    bdir = BK
    if not os.path.isdir(bdir):
        os.makedirs(bdir)
    bpath = os.path.join(bdir, fn + '.' + ts + '.bak')
    try:
        open(bpath, 'wb').write(open(p, 'rb').read())
        say('  B|' + fn + ' backup=' + bpath)
    except Exception as ex:
        say('  B|' + fn + ' BACKUP FAILED ' + str(ex)[:80])
        continue
    new = data.replace(BAD, GOOD)
    open(p, 'wb').write(new.encode('utf-8'))
    say('  P|' + fn + ' replaced=' + str(n_bad) + ' newsize=' + str(len(new)))
    say('  V|' + fn + ' ' + parse_ok(p)[:200])
    chk = open(p, 'rb').read().decode('utf-8', 'replace')
    say('  R|' + fn + ' remaining_bad=' + str(chk.count(BAD)) + ' good=' + str(chk.count(GOOD)))

say('=== FILES WITH RunExe BUT NO BAD PATTERN ===')
for fn in sorted(os.listdir(OPS)):
    if not fn.lower().endswith('.ps1'):
        continue
    p = os.path.join(OPS, fn)
    try:
        data = open(p, 'rb').read().decode('utf-8', 'replace')
    except Exception:
        continue
    if data.count('function RunExe') and not data.count(BAD):
        say('  O|' + fn + ' runexe=' + str(data.count('function RunExe')) + ' bad=0 (needs manual review)')

say('DONE')
print('RC 0')
