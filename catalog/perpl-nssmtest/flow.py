import os, subprocess, uuid

BASE = r'C:\Perpl_onprem'
NSSM = os.path.join(BASE, 'tools', 'nssm.exe')

def say(s):
    try:
        print(str(s).encode('ascii', 'replace').decode('ascii'), flush=True)
    except Exception:
        pass

def RunExe(args):
    tmp = os.path.join(os.environ.get('TEMP', r'C:\Windows\Temp'), 'cmd-' + uuid.uuid4().hex + '.txt')
    rc = None
    out = ''
    err = ''
    try:
        with open(tmp, 'w') as f:
            p = subprocess.run([NSSM] + args, stdout=subprocess.PIPE, stderr=f, timeout=60)
        rc = p.returncode
        out = p.stdout.decode('utf-8', 'replace') if p.stdout else ''
    except Exception as ex:
        err = str(ex)
    if os.path.exists(tmp):
        try:
            raw = open(tmp, 'rb').read()
            try:
                err = raw.decode('utf-8', 'replace')
            except Exception:
                err = raw.decode('mbcs', 'replace')
        except Exception:
            pass
        try:
            os.remove(tmp)
        except Exception:
            pass
    say('EXE nssm %s rc=%s err=%s out=%s' % (' '.join(args), rc, err.strip()[:200].replace(chr(10), ' '), out.strip()[:120].replace(chr(10), ' ')))
    return rc

say('=== nssm stop on nonexistent service ===')
RunExe(['stop', 'perpl-does-not-exist-xyz'])
say('=== nssm status on nonexistent service ===')
RunExe(['status', 'perpl-does-not-exist-xyz'])
say('=== nssm stop on perpl-limit (absent) ===')
RunExe(['stop', 'perpl-limit'])
say('=== nssm remove on nonexistent service ===')
RunExe(['remove', 'perpl-does-not-exist-xyz', 'confirm'])
say('=== nssm get perpl-bridge ImagePath (control) ===')
RunExe(['get', 'perpl-bridge', 'ImagePath'])
say('DONE')
print('RC 0')
