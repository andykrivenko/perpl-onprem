import hashlib, subprocess

P = r"C:\Perpl_onprem\tools\install-watchdog-engine.ps1"
EXP = "0809CB7EE1218FE4E42A6009AD41CB31D9CDC77A1501F427CB9312BC0E33406D"

b = open(P, "rb").read()
h = hashlib.sha256(b).hexdigest().upper()
print("SIZE=%d SHA=%s MATCH=%s" % (len(b), h, str(h == EXP)))
if h != EXP:
    print("REFUSE=content_mismatch")
    raise SystemExit(3)

ps = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
      r"$e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile('C:\Perpl_onprem\tools\install-watchdog-engine.ps1',[ref]$null,[ref]$e); if($e.Count -eq 0){'SYNTAX_OK'}else{'SYNTAX_ERR '+$e[0].Message}"]
o = subprocess.run(ps, capture_output=True)
syn = o.stdout.decode("cp1251", "replace").strip()
print("SYNTAX=%r" % syn)
if "SYNTAX_OK" not in syn:
    raise SystemExit(4)

def cl(l):
    return "".join(c if 32 <= ord(c) < 127 else "." for c in l)

def runps(args):
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", P] + args, capture_output=True)
    return r.returncode, r.stdout.decode("cp1251", "replace")

rc, out = runps(["-VerifyOnly"])
print("PRE_RC=%d" % rc)
for l in out.splitlines()[-3:]:
    print("PRE|" + cl(l))

rc, out = runps([])
print("INSTALL_RC=%d" % rc)
for l in out.splitlines():
    print("I|" + cl(l))

rc, out = runps(["-VerifyOnly"])
print("POST_RC=%d" % rc)
for l in out.splitlines()[:4]:
    print("P|" + cl(l))
