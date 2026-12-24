import os, shutil, subprocess, json, glob

d = r'C:\Perpl_onprem'
rp = os.path.join(d, 'state', 'cleantest-report.txt')
fh = open(rp, 'w', encoding='utf-8')

def p(s):
    s = str(s).encode('ascii', 'backslashreplace').decode('ascii')
    print(s)
    fh.write(s + '\n')
    fh.flush()

MODS = ['perpl-asbguard', 'perpl-asbrestore', 'perpl-asbbranch', 'perpl-asbdiag', 'perpl-asbdiag2',
        'perpl-asbtask', 'perpl-asbtask2', 'perpl-asbrun', 'perpl-asbe2e', 'perpl-asbinv',
        'perpl-asbabs', 'perpl-asbfix', 'perpl-dumpchk']
try:
    p('W|NOW|' + __import__('datetime').datetime.now().isoformat())
    S = "Get-ScheduledTask | ForEach-Object { $_.Actions | ForEach-Object { $_.Execute + ' ' + $_.Arguments } } | ConvertTo-Json -Compress"
    pr = subprocess.Popen([r'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', S],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
    o, e = pr.communicate(timeout=90)
    acts = o.decode('utf-8', 'replace').lower()
    p('W|TASK_ACTIONS_LEN|' + str(len(acts)))
    freed = 0
    removed = []
    skipped = []
    for m in MODS:
        if m.replace('-', '-') in acts or m in acts:
            skipped.append(m + ':referenced')
            continue
        dd = os.path.join(d, 'catalog', m)
        if not os.path.isdir(dd):
            skipped.append(m + ':absent')
            continue
        sz = 0
        for root, dirs, files in os.walk(dd):
            for f in files:
                try:
                    sz += os.path.getsize(os.path.join(root, f))
                except Exception:
                    pass
        shutil.rmtree(dd)
        freed += sz
        removed.append(m + ':' + str(sz))
    p('W|REMOVED|' + (' ; '.join(removed) if removed else 'none'))
    p('W|SKIPPED|' + (' ; '.join(skipped) if skipped else 'none'))
    p('W|FREED_BYTES|' + str(freed))
    baks = sorted(glob.glob(os.path.join(d, 'state', 'backup', 'baseline.json.*.pretest.bak')))
    bsz = 0
    for b in baks:
        bsz += os.path.getsize(b)
    p('W|PRETEST_BAKS|' + str(len(baks)) + '|bytes=' + str(bsz))
    for b in baks:
        os.remove(b)
    p('W|PRETEST_BAKS_REMOVED|' + str(len(baks)))
    keep = sorted(os.path.basename(x) for x in glob.glob(os.path.join(d, 'state', '*.txt')))
    p('W|STATE_TXT_KEPT|' + str(len(keep)) + '|' + ' ; '.join(keep)[:200])
    p('W|DONE|1')
except Exception as ex:
    p('W|EXC|' + type(ex).__name__ + ' ' + str(ex)[:80])
fh.close()
print('RC 0')
