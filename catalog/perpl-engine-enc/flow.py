import subprocess, json

NSSM = r"C:\Perpl_onprem\tools\nssm.exe"
SNAP = r"C:\Perpl_onprem\state\engine-lastgood.json"

def run(cmd):
    p = subprocess.Popen(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    o, e = p.communicate()
    return p.returncode, o, e

rc, out, err = run('"' + NSSM + '" get perpl-engine AppParameters')
print("NSSM_RC=%d OUTLEN=%d NUL=%d" % (rc, len(out), out.count(0)))
print("NSSM_HEAD=%r" % out[:48])
print("NSSM_TAIL=%r" % out[-24:])
print("NSSM_AS_UTF16=%r" % out.decode("utf-16-le", "replace").strip())
print("NSSM_AS_UTF8=%r" % out.decode("utf-8", "replace").strip())

try:
    import winreg
    k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, "SYSTEM\\CurrentControlSet\\Services\\perpl-engine\\Parameters")
    v, t = winreg.QueryValueEx(k, "AppParameters")
    print("REG_TYPE=%d REG_LEN=%d REG_NUL=%d" % (t, len(v), v.count(chr(0))))
    print("REG_VAL=%r" % v)
except Exception as ex:
    print("REG_ERR=%r" % str(ex))

d = open(SNAP, "rb").read()
print("SNAP_LEN=%d SNAP_NUL=%d" % (len(d), d.count(0)))
print("SNAP_HEAD=%r" % d[:40])
try:
    obj = json.loads(d.decode("utf-8-sig"))
    p = obj.get("params")
    print("JSON_OK PLEN=%d PNUL=%d P=%r" % (len(p), p.count(chr(0)), p))
    print("JSON_KEY_SHA=%r SAVED=%r" % (obj.get("sha256"), obj.get("savedAt")))
except Exception as ex:
    print("JSON_ERR=%r" % str(ex))
