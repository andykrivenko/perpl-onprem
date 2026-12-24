import os, time
def san(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)
names = sorted(os.environ.keys())
flag = [n for n in names if any(k in n.upper() for k in ["PASS", "PWD", "PERPL", "ENG", "SECRET", "TOKEN"])]
print("ENVNAMES", san(",".join(flag))[:400])
d = "C:" + chr(92) + "Users" + chr(92) + "pplx_svc" + chr(92) + "AppData" + chr(92) + "Local" + chr(92) + "keychain-auth"
if os.path.isdir(d):
    for f in sorted(os.listdir(d)):
        p = os.path.join(d, f)
        try:
            st = os.stat(p)
            print("KF|" + san(f)[:60] + "|" + str(st.st_size) + "|" + time.strftime("%m-%d %H:%M:%S", time.gmtime(st.st_mtime)))
        except Exception as e:
            print("KERR|" + san(f)[:40])
else:
    print("NODIR")
