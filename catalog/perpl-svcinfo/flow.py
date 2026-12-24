import subprocess
p = subprocess.run("sc qc perpl-engine", shell=True, capture_output=True)
o = (p.stdout or b"") + (p.stderr or b"")
s = o.decode("cp1251", "replace")
s = "".join(ch if 32 <= ord(ch) < 127 else "." for ch in s)
print(s.strip()[:900])
