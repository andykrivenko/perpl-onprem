import json, os, shutil, hashlib, subprocess, datetime

BASE = r"C:\Perpl_onprem"
TARGET = os.path.join(BASE, "tools", "as_backup.ps1")
NEW = os.path.join(BASE, "state", "ops", "as_backup.new.ps1")
REQ = os.path.join(BASE, "state", "asbackup.json")
BAKDIR = os.path.join(BASE, "state", "backup")
LOG = os.path.join(BASE, "logs", "as-backup.log")

PS_PARSE = r"""$ErrorActionPreference='Stop'
$p='__P__'
$e=$null;$t=$null
$ast=[System.Management.Automation.Language.Parser]::ParseFile($p,[ref]$t,[ref]$e)
Write-Output ("ERRS " + $e.Count)
$i=0
foreach($x in $e){ $i++; if($i -le 8){ Write-Output ("E " + $x.Extent.StartLineNumber + " | " + $x.Message) } }
"""

def say(t):
    print(t.encode("ascii","replace").decode("ascii")[:400])

def sha(p):
    h = hashlib.sha256()
    with open(p,"rb") as f:
        for c in iter(lambda: f.read(65536), b""):
            h.update(c)
    return h.hexdigest()

def parse_ok(path):
    ps = PS_PARSE.replace("__P__", path)
    r = subprocess.run(["powershell","-NoProfile","-ExecutionPolicy","Bypass","-Command",ps],
                       capture_output=True, text=True, errors="replace", timeout=180)
    body = (r.stdout or "") + (r.stderr or "")
    for line in body.splitlines():
        say("  " + line)
    return "ERRS 0" in body

req = {}
if os.path.exists(REQ):
    with open(REQ,"r",encoding="utf-8") as f:
        req = json.load(f)
act = (req.get("action") or "").strip().lower()
say("ACTION " + act)

if act == "apply":
    if not os.path.exists(TARGET):
        say("FAIL target missing"); print("RC 3"); raise SystemExit(0)
    if not os.path.exists(NEW):
        say("FAIL new file missing"); print("RC 3"); raise SystemExit(0)
    say("PARSE CHECK NEW")
    if not parse_ok(NEW):
        say("FAIL new file does not parse, nothing written"); print("RC 3"); raise SystemExit(0)
    before = sha(TARGET)
    say("BEFORE " + before + " size=" + str(os.path.getsize(TARGET)))
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    os.makedirs(BAKDIR, exist_ok=True)
    bak = os.path.join(BAKDIR, "as_backup.ps1." + stamp + ".bak")
    shutil.copy2(TARGET, bak)
    bsha = sha(bak)
    say("BACKUP " + bak)
    say("BACKUP SHA " + bsha)
    if bsha != before:
        say("FAIL backup hash mismatch, nothing written"); print("RC 3"); raise SystemExit(0)
    with open(NEW,"rb") as fi:
        data = fi.read()
    with open(TARGET,"wb") as fo:
        fo.write(data)
    after = sha(TARGET)
    say("AFTER " + after + " size=" + str(os.path.getsize(TARGET)))
    say("PARSE CHECK TARGET")
    ok2 = parse_ok(TARGET)
    say("RESULT " + ("APPLIED" if (ok2 and after != before) else "APPLY_UNVERIFIED"))
elif act == "rollback":
    cands = []
    if os.path.isdir(BAKDIR):
        for n in os.listdir(BAKDIR):
            if n.startswith("as_backup.ps1.") and n.endswith(".bak"):
                cands.append(os.path.join(BAKDIR, n))
    if not cands:
        say("FAIL no backup found"); print("RC 3"); raise SystemExit(0)
    cands.sort(key=lambda p: os.path.getmtime(p))
    bak = cands[-1]
    say("BACKUP " + bak)
    say("BACKUP SHA " + sha(bak))
    say("BEFORE " + sha(TARGET))
    shutil.copy2(bak, TARGET)
    say("AFTER " + sha(TARGET))
    say("PARSE CHECK TARGET")
    ok3 = parse_ok(TARGET)
    say("RESULT " + ("ROLLEDBACK" if ok3 else "ROLLBACK_UNVERIFIED"))
elif act == "run":
    r = subprocess.run(["powershell","-NoProfile","-ExecutionPolicy","Bypass","-File",TARGET],
                       capture_output=True, text=True, errors="replace", timeout=900)
    for line in ((r.stdout or "") + (r.stderr or "")).splitlines():
        say("OUT " + line)
    say("RUN RC " + str(r.returncode))
    if os.path.exists(LOG):
        try:
            lines = open(LOG,"r",encoding="utf-8",errors="replace").read().splitlines()
            for line in lines[-4:]:
                say("LOG " + line)
        except Exception as e:
            say("LOG READ EXC " + repr(e))
else:
    say("FAIL unknown action"); print("RC 3"); raise SystemExit(0)
print("RC 0")