import os, json, datetime, glob

d = r'C:\Perpl_onprem'
rp = os.path.join(d, 'state', 'janitor-dry-report.txt')
fh = open(rp, 'w', encoding='utf-8')

def p(s):
    s = str(s).encode('ascii', 'backslashreplace').decode('ascii')
    print(s)
    fh.write(s + '\n')
    fh.flush()

try:
    now = datetime.datetime.now(datetime.timezone.utc)
    p('J|NOW_UTC|' + now.isoformat())
    base = json.load(open(os.path.join(d, 'state', 'params', 'baseline.json'), 'rb'))
    days = base['retention'].get('limitguard_journal_days')
    p('J|RETENTION_DAYS|' + str(days))
    cutoff = now - datetime.timedelta(days=int(days))
    p('J|CUTOFF_UTC|' + cutoff.isoformat())
    total_old = 0
    total_bytes = 0
    for name in ['limitguard.jsonl', 'limitguard-test.jsonl']:
        f = os.path.join(d, 'state', name)
        if not os.path.exists(f):
            p('J|' + name + '|ABSENT')
            continue
        raw = open(f, 'rb').read()
        lines = raw.split(b'\n')
        n = 0
        old = 0
        oldb = 0
        first_ts = last_ts = ''
        for ln in lines:
            if not ln.strip():
                continue
            n += 1
            ts = None
            try:
                o = json.loads(ln.decode('utf-8', 'replace'))
                t = o.get('ts')
                if t:
                    ts = datetime.datetime.fromisoformat(t.replace('Z', '+00:00'))
            except Exception:
                ts = None
            if ts:
                if not first_ts:
                    first_ts = ts.isoformat()
                last_ts = ts.isoformat()
                if ts < cutoff:
                    old += 1
                    oldb += len(ln) + 1
            else:
                old += 0
        p('J|' + name + '|SIZE=' + str(len(raw)) + '|LINES=' + str(n) + '|OLD=' + str(old) + '|OLD_BYTES=' + str(oldb))
        p('J|' + name + '|FIRST=' + (first_ts or 'na') + '|LAST=' + (last_ts or 'na'))
        total_old += old
        total_bytes += oldb
    p('J|TOTAL_OLD|' + str(total_old))
    p('J|TOTAL_OLD_BYTES|' + str(total_bytes))
    p('J|ACTION|NONE_dry_run_only')
    p('J|DONE|1')
except Exception as ex:
    p('J|EXC|' + type(ex).__name__ + ' ' + str(ex)[:80])
fh.close()
print('RC 0')
