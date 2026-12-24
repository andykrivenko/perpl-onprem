import subprocess, json
def clean(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)
p = "C:/Users/pplx_svc/AppData/Local/keychain-auth/audit.log"
ls = open(p, "rb").read().decode("utf-8", "replace").splitlines()
acc = [l for l in ls if '"result":"ACCEPTED"' in l or '"result": "ACCEPTED"' in l]
print("ACC", len(acc), "OF", len(ls))
for l in acc[-2:]:
    try:
        d = json.loads(l)
        print("A|" + str(d.get("timestamp"))[:26] + "|" + str(d.get("action"))[:12] + "|" + str(d.get("result"))[:10] + "|" + str(d.get("pid")))
    except Exception:
        print("A|" + clean(l)[:120])
cmd = "$v=[Environment]::GetEnvironmentVariable('DEEPSEEK_API_KEY','Machine'); if ($v) { 'DEEP len=' + $v.Length } else { 'DEEP absent' }"
r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True)
print("ENV", clean((r.stdout.decode("cp1251", "replace") + r.stderr.decode("cp1251", "replace")).strip())[:60])
