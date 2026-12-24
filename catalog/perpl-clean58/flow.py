B = "C:/Perpl_onprem/state/ops/"
raw = open(B + "operator-profile-cleanup.ps1", "rb").read()
ls = raw.split(b"\n")
print("L58", ls[57][:100])
nonascii = sum(1 for b in raw if b > 127)
print("NONASCII", nonascii, "OF", len(raw))
u = raw.decode("utf-8", "replace")
print("UTF8OK", u.count(chr(65533)))
