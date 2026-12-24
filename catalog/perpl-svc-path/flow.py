"""Командная строка службы и повторная проверка прав."""
import subprocess

BS = chr(92)
Q = chr(34)
ps = ["powershell", "-NoProfile", "-Command",
      "Get-CimInstance Win32_Service -Filter " + Q + "Name='perpl-engine'" + Q + " | ForEach-Object { " + Q + "$($_.PathName)" + Q + " }"]
r = subprocess.run(ps, capture_output=True)
txt = (r.stdout or b"").decode("cp866", "replace").strip()
print("PATH=" + " ".join(txt.split()).encode("ascii", "replace").decode("ascii")[:150])

KC = "C:" + BS + "Perpl_onprem" + BS + "bin" + BS + "keychain-auth.exe"
TARGET = "C:" + BS + "Users" + BS + "pplx_svc" + BS + ".agentsecrets" + BS + "bin" + BS + "agentsecrets.exe_3.4.0"
r2 = subprocess.run([KC, "check", TARGET, "secrets"], capture_output=True)
t2 = ((r2.stdout or b"") + (r2.stderr or b"")).decode("utf-8", "replace")
first = [x.strip() for x in t2.splitlines() if x.strip()]
print("CHECK rc=" + str(r2.returncode) + " :: " + (first[0] if first else "").encode("ascii", "replace").decode("ascii")[:90])
