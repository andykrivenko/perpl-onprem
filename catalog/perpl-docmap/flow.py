import os, base64
d = "C:/Perpl_onprem/docs"
for n in sorted(os.listdir(d)):
    p = os.path.join(d, n)
    if os.path.isfile(p):
        print(n.encode("ascii", "replace").decode("ascii")[:70] + " SIZE=" + str(os.path.getsize(p)))
print("==STATE-REG==")
for n in sorted(os.listdir("C:/Perpl_onprem/state")):
    p = "C:/Perpl_onprem/state/" + n
    if os.path.isfile(p) and ("doc" in n.lower() or "reg" in n.lower() or "snap" in n.lower()):
        print(n.encode("ascii", "replace").decode("ascii")[:70] + " SIZE=" + str(os.path.getsize(p)))
print("==PLAN-HEAD-B64==")
b = open(d + "/perpl-plan-dovodki-laptop2.md", "rb").read()[:1500]
print(base64.b64encode(b).decode("ascii"))
