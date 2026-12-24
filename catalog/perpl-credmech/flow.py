import subprocess, os
B = chr(92)
f = "C:" + B + "Perpl_onprem" + B + "state" + B + "ops" + B + "as-cred-probe.tmp"
enc = "New-Object System.Text.UTF8Encoding($false)"
w = "[IO.File]::WriteAllText('" + f + "', 'probe.invalid@example.invalid' + [char]13 + [char]10 + 'placeholder' + [char]13 + [char]10, (" + enc + "))"
p = subprocess.run('powershell -NoProfile -Command "' + w + '"', shell=True, capture_output=True)
print("SEQ1 write rc=" + str(p.returncode))
a = subprocess.run('icacls "' + f + '" /inheritance:r /grant:r "SYSTEM:(R,W)" "Administrators:(F)" "perpl_eng:(R)"', shell=True, capture_output=True)
print("SEQ2 acl rc=" + str(a.returncode))
def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())
if os.path.exists(f):
    raw = open(f, "rb").read()
    print("SEQ3 size=" + str(len(raw)) + " bom=" + str(raw[:3] == b"\xef\xbb\xbf"))
    t = raw.decode("utf-8", "replace")
    ln = t.replace(chr(13), "").split(chr(10))
    print("SEQ4 lines=" + str(len([x for x in ln if x])) + " first=" + san(ln[0])[:40] + " second_len=" + str(len(ln[1]) if len(ln) > 1 else -1))
    os.remove(f)
    print("SEQ5 removed=" + str(not os.path.exists(f)))
else:
    print("SEQ3 MISSING")
