import hashlib, subprocess, os, datetime

ROOT = r"C:\Perpl_onprem"
OPS = os.path.join(ROOT, "state", "ops")
HB = os.path.join(OPS, "session-heartbeat.txt")
SRC = os.path.join(ROOT, "tools", "install-watchdog.ps1")
DST = os.path.join(ROOT, "tools", "install-watchdog-engine.ps1")

if not os.path.isdir(OPS):
    os.makedirs(OPS)
now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
f = open(HB, "w")
f.write(now + " working")
f.close()
print("HB_OK=%r" % open(HB, "r").read())

src = open(SRC, "rb").read().decode("latin-1")
pairs = [
    ("$taskName = 'perpl-watchdog'", "$taskName = 'perpl-watchdog-engine'"),
    ("watchdog.ps1'", "watchdog-engine.ps1'"),
    ("'watchdog task removed'", "'engine watchdog task removed'"),
    ("-ExecutionTimeLimit (New-TimeSpan -Minutes 5)", "-ExecutionTimeLimit (New-TimeSpan -Minutes 10)"),
    ("Start-Sleep -Seconds 12", "Start-Sleep -Seconds 20"),
    ("logs\\watchdog.log' -Tail 10", "logs\\watchdog-engine.log' -Tail 12"),
    ("'--- watchdog.log tail ---'", "'--- watchdog-engine.log tail ---'"),
    ("'no watchdog log yet'", "'no engine watchdog log yet'"),
]
t = src
for a, b in pairs:
    n = t.count(a)
    print("PATCH n=%d %r" % (n, a[:40]))
    if n != 1:
        raise SystemExit(2)
    t = t.replace(a, b)
data = t.encode("latin-1")
open(DST, "wb").write(data)
print("DST_SIZE=%d DST_SHA=%s" % (len(data), hashlib.sha256(data).hexdigest().upper()))

ps = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
      r"$e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile('C:\Perpl_onprem\tools\install-watchdog-engine.ps1',[ref]$null,[ref]$e); if($e.Count -eq 0){'SYNTAX_OK'}else{'SYNTAX_ERR '+$e[0].Message}"]
o = subprocess.run(ps, capture_output=True)
syn = o.stdout.decode("cp1251", "replace").strip()
print("SYNTAX=%r" % syn)
if "SYNTAX_OK" not in syn:
    os.remove(DST)
    print("REMOVED=bad_syntax")
    raise SystemExit(3)

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)

q = "$t=Get-ScheduledTask -TaskName 'perpl-watchdog-engine' -ErrorAction SilentlyContinue; if($t){'PRESENT '+$t.State}else{'ABSENT'}"
o2 = subprocess.run(["powershell", "-NoProfile", "-Command", q], capture_output=True)
print("PRE=%r" % o2.stdout.decode("cp1251", "replace").strip())

r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", DST], capture_output=True)
print("INSTALL_RC=%d" % r.returncode)
for l in r.stdout.decode("cp1251", "replace").splitlines():
    print("I|" + cl(l))
