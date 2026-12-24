def clean(s):
    return "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)
p = "C:/Perpl_onprem/bin/start-opencode.cmd"
ls = open(p, "r", errors="replace").read().splitlines()
print("N", len(ls))
for l in ls[:40]:
    print("O|" + clean(l.strip())[:110])
