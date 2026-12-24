import subprocess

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

say('=== TIMER TASK XML ===')
rc, o, e = run(['schtasks', '/query', '/tn', 'perpl-rollback-timer', '/xml'])
say('RC|%d' % rc)
for ln in o.splitlines():
    s = ln.strip()
    if s:
        say('  X|' + s[:200])
for ln in e.splitlines():
    if ln.strip():
        say('  XE|' + ln.strip()[:160])
say('DONE')
print('RC 0')