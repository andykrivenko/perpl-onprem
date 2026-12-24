"""Параметры приложения службы движка."""
import subprocess

NSSM = "C:" + chr(92) + "Perpl_onprem" + chr(92) + "tools" + chr(92) + "nssm.exe"
for key in ("Application", "AppParameters", "AppDirectory"):
    r = subprocess.run([NSSM, "get", "perpl-engine", key], capture_output=True)
    v = ((r.stdout or b"") + (r.stderr or b"")).decode("cp866", "replace").strip().replace(chr(13), " ").replace(chr(10), " ")
    print(key + "=" + " ".join(v.split()).encode("ascii", "replace").decode("ascii")[:110])
