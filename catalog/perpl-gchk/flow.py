import os
for d in ["C:/Perpl_onprem/state/ops", "C:/Perpl_onprem/tools", "C:/Perpl_onprem/bin", "C:/Perpl_onprem"]:
    try:
        ns = sorted(os.listdir(d))
    except Exception:
        continue
    g = [n for n in ns if "gate" in n.lower()]
    print("D", d.split("/")[-1], "all=" + str(len(ns)), "gate=" + str(len(g)))
    for n in g[:10]:
        print("  G", n[:60])
