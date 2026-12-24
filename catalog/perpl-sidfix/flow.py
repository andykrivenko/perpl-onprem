import io, os, hashlib, shutil, subprocess, time, codecs
B = "C:/Perpl_onprem/state/ops/"
BS = chr(92)
NL = chr(10)
TS = time.strftime("%Y%m%d-%H%M%S")
def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest().upper()
def load(p):
    raw = open(p, "rb").read()
    bom = raw.startswith(codecs.BOM_UTF8)
    return raw.decode("utf-8-sig"), bom
def save(p, t, bom):
    d = t.encode("utf-8")
    if bom:
        d = codecs.BOM_UTF8 + d
    open(p, "wb").write(d)
def repl(t, old, new, tag):
    n = t.count(old)
    print("CNT", tag, n)
    if n != 1:
        return t, False
    return t.replace(old, new), True
def patch(fn):
    p = B + fn
    t, bom = load(p)
    s0 = sha(p)
    z0 = os.path.getsize(p)
    bak = p + ".bak-" + TS
    shutil.copy2(p, bak)
    print("F", fn, "size=" + str(z0), "sha=" + s0[:16], "bak=" + os.path.basename(bak))
    ok = True
    o1 = "        $owner = 'unknown'" + NL
    n1 = o1 + "        $sid = 'unknown'" + NL
    t, a = repl(t, o1, n1, "siddecl")
    ok = ok and a
    mk = "            if ($o.User) { $owner = $o.Domain + '" + BS + "' + $o.User }" + NL + "        } catch { }" + NL
    ins = "        try {" + NL + "            $s = Invoke-CimMethod -InputObject $p -MethodName GetOwnerSid" + NL + "            if ($s.Sid) { $sid = [string]$s.Sid }" + NL + "        } catch { }" + NL
    t, a = repl(t, mk, mk + ins, "sidfetch")
    ok = ok and a
    p1 = "$_.Owner -notlike '*" + BS + "SYSTEM'"
    print("CNT foreign", t.count(p1))
    t = t.replace(p1, "$_.Sid -ne 'S-1-5-18'")
    p2 = "$d[0].Owner -notlike '*" + BS + "SYSTEM'"
    print("CNT sole", t.count(p2))
    t = t.replace(p2, "$d[0].Sid -ne 'S-1-5-18'")
    p3 = "Owner = $owner; Path = [string]$p.ExecutablePath }"
    print("CNT obj1", t.count(p3))
    t = t.replace(p3, "Owner = $owner; Sid = $sid; Path = [string]$p.ExecutablePath }")
    p4 = "Owner = $owner }"
    print("CNT obj2", t.count(p4))
    t = t.replace(p4, "Owner = $owner; Sid = $sid }")
    print("LEFT", t.count("Owner -"))
    save(p, t, bom)
    s1 = sha(p)
    print("A", fn, "size=" + str(os.path.getsize(p)), "sha=" + s1[:16], "changed=" + str(s0 != s1), "ok=" + str(ok))
patch("as-restore-login.ps1")
patch("as-restore-system.ps1")
def ps(cmd):
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True)
    return r.stdout.decode("cp1251", "replace") + r.stderr.decode("cp1251", "replace")
for fn in ["as-restore-login.ps1", "as-restore-system.ps1", "operator-engine-switch.ps1", "operator-profile-cleanup.ps1"]:
    cmd = "$e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile('" + B + fn + "',[ref]$null,[ref]$e); if($e.Count -eq 0){'PARSE OK'}else{'PARSE ERR ' + $e.Count}"
    out = ps(cmd).strip().replace(NL, " ")
    print("PARSE", fn, out[:100])
cmd2 = "Get-CimInstance Win32_Process -Filter " + chr(34) + "Name='keychain-auth.exe'" + chr(34) + " | ForEach-Object { $o=Invoke-CimMethod -InputObject $_ -MethodName GetOwner; $s=Invoke-CimMethod -InputObject $_ -MethodName GetOwnerSid; 'D ' + $_.ProcessId + '|' + $o.Domain + '|' + $o.User + '|' + $s.Sid }"
ds = [x.strip() for x in ps(cmd2).splitlines() if x.strip().startswith("D ")]
print("DAEMONS", len(ds))
for d in ds[:8]:
    print(d[:110])
al = ps("if (Get-Process -Id 6080 -ErrorAction SilentlyContinue) {'P6080 yes'} else {'P6080 no'}").strip()
print(al[:60])
for fn in ["operator-engine-switch.ps1", "operator-profile-cleanup.ps1"]:
    t, _ = load(B + fn)
    hits = [x.strip()[:100] for x in t.splitlines() if ("owner" in x.lower()) or ("-sid" in x.lower()) or ("whoami" in x.lower())]
    print("HITS", fn, len(hits))
    for h in hits[:5]:
        print("H|" + h)
