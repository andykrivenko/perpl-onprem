import hashlib, os, shutil, datetime, json, subprocess

P = r"C:\Perpl_onprem\tools\watchdog-engine.ps1"
SNAP = r"C:\Perpl_onprem\state\engine-lastgood.json"

def sha(b):
    return hashlib.sha256(b).hexdigest().upper()

data = open(P, "rb").read()
print("BEFORE_SIZE=%d BEFORE_SHA=%s" % (len(data), sha(data)))
text = data.decode("latin-1")

NEW_GP = r'''function Clean-Params($s){
  if($null -eq $s){ return $null }
  $t=[string]$s
  if($t.IndexOf([char]0) -ge 0){ $t=$t.Replace([string][char]0,'') }
  $t=$t.Trim()
  if($t.Length -eq 0){ return $null }
  if($t -notmatch '^[ -~]+$'){ return $null }
  return $t
}
function Get-Params {
  $v=$null
  try{ $k=Get-ItemProperty -Path ('HKLM:SYSTEMCurrentControlSetServices'+$svc+'Parameters') -Name 'AppParameters' -ErrorAction Stop; $v=Clean-Params $k.AppParameters }catch{ $v=$null }
  if($v){ return $v }
  return (Clean-Params ([string](& $nssm get $svc AppParameters)))
}
'''
NEW_GS = r'''function Get-Snapshot {
  if(-not(Test-Path $snapFile)){ return $null }
  try{ $j=Get-Content $snapFile -Raw | ConvertFrom-Json; $q=Clean-Params ([string]$j.params); if($q){ return $q } }catch{ }
  return $null
}
'''
NEW_SS = r'''function Save-Snapshot($p){
  if($Check){ WLog ('WOULDSAVE snapshot_len='+$p.Length); return $false }
  $cp=Clean-Params $p
  if(-not $cp -or $cp -ne $p){ WLog 'SNAPSAVE_REFUSED bad_params'; return $false }
  $sha=[BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($p))).Replace('-','')
  $json=([ordered]@{ params=$p; savedAt=((Get-Date).ToString('o')); sha256=$sha } | ConvertTo-Json -Compress)
  Set-Content -Path $snapFile -Value $json -Encoding UTF8
  $back=''
  try{ $back=[string](Get-Content $snapFile -Raw | ConvertFrom-Json).params }catch{ }
  if($back -ne $p){ WLog 'SNAPSAVE_READBACK_FAIL'; return $false }
  WLog ('SNAPSAVE_OK params='+$p+' sha='+$sha)
  return $true
}
'''
def rep_span(t, a, b, new):
    i = t.find(a)
    if i < 0:
        raise Exception("missing start marker: " + a)
    j = t.find(b, i)
    if j < 0:
        raise Exception("missing end marker: " + b)
    if t.find(a, i + 1) > -1 and t.find(a, i + 1) < j:
        raise Exception("duplicate marker: " + a)
    return t[:i] + new + t[j:]

text = rep_span(text, "function Get-Params {", "function Set-ParamsChecked", NEW_GP)
text = rep_span(text, "function Get-Snapshot {", "function Save-Snapshot($p){", NEW_GS)
text = rep_span(text, "function Save-Snapshot($p){", "function Can-Act {", NEW_SS)

ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
bak = P + ".bak3-" + ts
shutil.copy2(P, bak)
open(P, "wb").write(text.encode("latin-1"))
data2 = open(P, "rb").read()
print("BACKUP=%s" % os.path.basename(bak))
print("AFTER_SIZE=%d AFTER_SHA=%s" % (len(data2), sha(data2)))
print("HAS_HELPER=%d HAS_SNAPJSON=%d HAS_OLDESC=%d" % (data2.count(b"Clean-Params"), data2.count(b"ConvertTo-Json -Compress"), data2.count(b"$esc=$p.Replace")))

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

for mode in ["-Init", "-Check"]:
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", P, mode], capture_output=True)
    print("RUN %s RC=%d" % (mode, r.returncode))

d = open(SNAP, "rb").read()
print("SNAP_LEN=%d SNAP_NUL=%d" % (len(d), d.count(0)))
try:
    obj = json.loads(d.decode("utf-8-sig"))
    print("JSON_OK P=%r" % obj.get("params"))
    print("JSON_SHA=%r" % str(obj.get("sha256"))[:16])
except Exception as ex:
    print("JSON_ERR=%r" % str(ex))
