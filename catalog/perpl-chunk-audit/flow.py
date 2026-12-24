import hashlib, base64, os
for n in ["w0", "w1", "w2a"]:
    p = "C:/Perpl_onprem/state/stage/" + n + ".ps1"
    if not os.path.exists(p):
        print(n + " MISSING")
        continue
    d = open(p, "rb").read()
    a = hashlib.sha256(d).hexdigest().upper()
    b = hashlib.sha256(d.rstrip(b"\r\n")).hexdigest().upper()
    c = hashlib.sha256(d.replace(b"\r\n", b"\n").rstrip(b"\r\n")).hexdigest().upper()
    print(n + " SIZE=" + str(len(d)) + " RAW=" + a[:16] + " TRIM=" + b[:16] + " LF=" + c[:16] + " CR=" + str(d.count(b"\r")))
d = open("C:/Perpl_onprem/state/stage/w2a.ps1", "rb").read()
print("B64=" + base64.b64encode(d).decode("ascii"))