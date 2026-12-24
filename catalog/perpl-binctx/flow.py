import io
p = "C:/Perpl_onprem/docs/perpl-plan-dovodki-laptop2.md"
ls = io.open(p, "r", encoding="utf-8", errors="replace").read().splitlines()
print("LINES", len(ls))
idx = [i for i, l in enumerate(ls) if "бинарн" in l]
print("IDX", idx[:10])
for i in idx[:4]:
    for j in range(max(0, i - 2), min(len(ls), i + 3)):
        print(str(j + 1) + ":" + ls[j][:150])
    print("---")
