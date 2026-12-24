import hashlib, os, shutil, datetime, json, subprocess

P = r"C:\Perpl_onprem\tools\watchdog-engine.ps1"
SNAP = r"C:\Perpl_onprem\state\engine-lastgood.json"

def sha(b):
    return hashlib.sha256(b).hexdigest().upper()

data = open(P, "rb").read()
print("BEFORE_SIZE=%d BEFORE_SHA=%s" % (len(data), sha(data)))
text = data.decode("latin-1")

NEW_GS = r'''function Get-Snapshot {
  if(-not(Test-Path $snapFile)){ return $null }
  try{
    $raw=[string](Get-Content $snapFile -Raw)
    if($raw.IndexOf([char]0) -ge 0){ WLog 'SNAPSHOT_RAW_NUL'; return $null }
    $j=$raw | ConvertFrom-Json
    $q=Clean-Params ([string]$j.params)
    if($q){ return $q }
  }catch{ }
  return $null
}
'''
OLD_BRANCH = "  if($snap -ne $act){ WLog 'SNAPSHOT update reason=healthy_params_differ'; Save-Snapshot $act | Out-Null } else { WLog 'SNAPSHOT match' }"
NEW_BRANCH = r'''  $alen=0; if($act){ $alen=$act.Length }
  if($Init){ WLog ('SNAPSHOT update reason=init_rewrite act_len='+$alen); Save-Snapshot $act | Out-Null }
  elseif($snap -ne $act){ WLog ('SNAPSHOT update reason=healthy_params_differ act_len='+$alen); Save-Snapshot $act | Out-Null }
  else { WLog ('SNAPSHOT match act_len='+$alen) }'''

i = text.find("function Get-Snapshot {")
j = text.find("function Save-Snapshot($p){", i)
if i < 0 or j < 0:
    raise SystemExit("MARKER_GS_MISSING")
text = text[:i] + NEW_GS + text[j:]

if text.count(OLD_BRANCH) != 1:
    raise SystemExit("BRANCH_COUNT=%d" % text.count(OLD_BRANCH))
text = text.replace(OLD_BRANCH, NEW_BRANCH)

ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
bak = P + ".bak4-" + ts
shutil.copy2(P, bak)
open(P, "wb").write(text.encode("latin-1"))
d2 = open(P, "rb").read()
print("BACKUP=%s" % os.path.basename(bak))
print("AFTER_SIZE=%d AFTER_SHA=%s" % (len(d2), sha(d2)))
print("MARK_NUL=%d MARK_INIT=%d" % (d2.count(b"SNAPSHOT_RAW_NUL"), d2.count(b"init_rewrite")))

ps = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
      r"$e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile('C:\Perpl_onprem\tools\watchdog-engine.ps1',[ref]$null,[ref]$e); if($e.Count -eq 0){'SYNTAX_OK'}else{'SYNTAX_ERR '+$e[0].Message}"]
o = subprocess.run(ps, capture_output=True)
syn = o.stdout.decode("cp1251", "replace").strip()
print("SYNTAX=%r" % syn)
if "SYNTAX_OK" not in syn:
    shutil.copy2(bak, P)
    rb = open(P, "rb").read()
    print("ROLLBACK=done SIZE=%d SHA=%s" % (len(rb), sha(rb)))
    raise SystemExit(2)

LOG = r"C:\Perpl_onprem\logs\watchdog-engine.log"
def tail(n):
    try:
        ls = open(LOG, "rb").read().decode("latin-1").splitlines()
    except Exception:
        return []
    return ["".join(c if 32 <= ord(c) < 127 else "." for c in x) for x in ls[-n:]]

for mode in ["-Init", "-Check"]:
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", P, mode], capture_output=True)
    print("RUN %s RC=%d" % (mode, r.returncode))
    for l in tail(2):
        print("L|" + l)

b = open(SNAP, "rb").read()
print("SNAP_LEN=%d SNAP_NUL=%d" % (len(b), b.count(0)))
try:
    obj = json.loads(b.decode("utf-8-sig"))
    print("JSON_OK P=%r PLEN=%d" % (obj.get("params"), len(obj.get("params") or "")))
except Exception as ex:
    print("JSON_ERR=%r" % str(ex))
