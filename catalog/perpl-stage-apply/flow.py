import base64, hashlib
exp = "7C244AEB420DDB13E4D6D3376AB2F4B8B9E0214C20F8A2011FCF815DCF4071DD"
buf = b""
for n in ["p0", "p1", "p2", "p3"]:
    buf += base64.b64decode(open("C:/Perpl_onprem/state/stage/" + n + ".b64", "rb").read(), validate=False)
h = hashlib.sha256(buf).hexdigest().upper()
print("STAGED_SIZE=" + str(len(buf)) + " SHA=" + h + " MATCH=" + str(h == exp))
p = "C:/Perpl_onprem/docs/perpl-plan-dovodki-laptop2.md"
old = open(p, "rb").read()
print("DOC_BEFORE_SIZE=" + str(len(old)) + " SHA=" + hashlib.sha256(old).hexdigest().upper())
if h != exp:
    print("REFUSE hash mismatch, nothing written")
elif buf[:200] in old:
    print("SKIP already present")
else:
    open(p, "ab").write(buf)
    new = open(p, "rb").read()
    print("DOC_AFTER_SIZE=" + str(len(new)) + " SHA=" + hashlib.sha256(new).hexdigest().upper())
