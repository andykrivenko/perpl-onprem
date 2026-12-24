import hashlib
P = r"C:\Perpl_onprem\tools\install-watchdog.ps1"
b = open(P, "rb").read()
print("SIZE=%d SHA=%s" % (len(b), hashlib.sha256(b).hexdigest().upper()))
print(b.decode("latin-1"))
