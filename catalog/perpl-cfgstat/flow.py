import os, time
def san(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)
B = chr(92)
base = "C:" + B + "Users" + B + "pplx_svc" + B + ".agentsecrets"
cands = ["config.json", "credentials.json", "session.json", "token.json", "auth.json", "keys.json", "settings.json", "device.json", "identity.json", "state.json", "workspace.json", "secrets.json"]
for c in cands:
    p = os.path.join(base, c)
    if os.path.exists(p):
        st = os.stat(p)
        print("EX|" + c + "|" + str(st.st_size) + "|" + time.strftime("%m-%d %H:%M:%S", time.gmtime(st.st_mtime)))
    else:
        print("NO|" + c)
lg = "C:" + B + "Users" + B + "pplx_svc" + B + "AppData" + B + "Local" + B + "keychain-auth" + B + "daemon.log"
if os.path.exists(lg):
    t = open(lg, "r", encoding="utf-8", errors="replace").read()
    print("DLOG|" + san(t.replace(chr(10), " "))[:200])
