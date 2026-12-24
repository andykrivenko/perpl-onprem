import os, subprocess

BASE = r'C:\Perpl_onprem'
LIVE = os.path.join(BASE, 'state', 'ops', 'limit-migrate.ps1')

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
           "if($errs.Count -eq 0){ 'PARSE_OK' } else { foreach($e in $errs){ 'PARSE_ERR line=' + $e.Extent.StartLineNumber + ' text=' + ($e.Message -replace [char]13 -replace [char]10,' ') } }")
    rc, o, e = run(['powershell', '-NoProfile', '-Command', cmd])
    return o.strip()

txt = open(LIVE, 'r', encoding='utf-8', errors='replace').read()
say('LEN_BEFORE|%d' % len(txt))
say('HAS_EXEBEGIN|%s' % ('EXEBEGIN' in txt))

needle = "function RunExe($exe,[string[]]$a){ $tmp="
repl = "function RunExe($exe,[string[]]$a){ L ('EXEBEGIN ' + ([string]$exe) + ' ' + ($a -join ' ')); $tmp="
if 'EXEBEGIN' not in txt and needle in txt:
    txt = txt.replace(needle, repl, 1)
    with open(LIVE, 'w', encoding='utf-8') as f:
        f.write(txt)
    say('PATCHED')
elif 'EXEBEGIN' in txt:
    say('ALREADY_PATCHED')
else:
    say('NEEDLE_NOT_FOUND')

say('LEN_AFTER|%d' % len(txt))
say('PARSE|' + parse(LIVE))
say('DONE')
print('RC 0')
