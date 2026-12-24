paths = [
    r"C:\Users\pplx_svc\.agentsecrets\bin\agentsecrets.exe_3.4.0",
    r"C:\Perpl_onprem\state\ops\as.exe",
]
needles = [b"AGENTSECRETS_TOKEN", b"AS_AGENT_TOKEN", b"identity issue", b"agent token issue", b"AGENTSECRETS_"]
for p in paths:
    try:
        with open(p, "rb") as f:
            data = f.read()
        print("FILE " + p + " size=" + str(len(data)))
        for n in needles:
            print("  N " + n.decode("ascii") + " count=" + str(data.count(n)))
    except Exception as e:
        print("FILE " + p + " ERR " + repr(e).encode("ascii", "replace").decode("ascii"))
print("RC 0")
