import base64, gzip, hashlib, os
exp = "250DBAFCA92ECF827D8A2C39AB60BC947927300E146B3BD145F4D5525C82BC2C"
raw = b""
for n in ["g0", "g1", "g2"]:
    raw += open("C:/Perpl_onprem/state/stage/" + n + ".b64", "rb").read().strip()
data = gzip.decompress(base64.b64decode(raw))
h = hashlib.sha256(data).hexdigest().upper()
print("DECODED_SIZE=" + str(len(data)) + " SHA=" + h + " MATCH=" + str(h == exp))
dst = "C:/Perpl_onprem/tools/watchdog-engine.ps1"
print("EXISTS=" + str(os.path.exists(dst)))
if h != exp:
    print("REFUSE hash mismatch")
elif os.path.exists(dst):
    print("REFUSE target exists")
else:
    open(dst, "wb").write(data)
    back = open(dst, "rb").read()
    print("WROTE_SIZE=" + str(len(back)) + " SHA=" + hashlib.sha256(back).hexdigest().upper())
