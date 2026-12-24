import subprocess
from prefect import flow
B = chr(92)
D = "C:" + B + "Perpl_onprem" + B + "catalog" + B + "perpl-regexchk"

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

@flow(name="perpl-regexchk")
def perpl_regexchk():
    script = "$re = 'GATE keylen=([0-9]+) nosecrets=([A-Za-z]+) reauth=([A-Za-z]+) denied=([A-Za-z]+) verdict=([A-Za-z]+)'\n$line = 'GATE keylen=35 nosecrets=False reauth=True denied=False verdict=OK vaultkey=48'\nif ($line -match $re) {\n  Write-Output ('MATCH keylen=' + $matches[1] + ' nosecrets=' + $matches[2] + ' reauth=' + $matches[3] + ' denied=' + $matches[4] + ' verdict=' + $matches[5])\n} else {\n  Write-Output 'NOMATCH'\n}\n$bad = 'GATE keylen=0 nosecrets=False reauth=True denied=True verdict=FAIL vaultkey=0'\nif ($bad -match $re) { Write-Output ('BADMATCH verdict=' + $matches[5] + ' keylen=' + $matches[1]) } else { Write-Output 'BADNOMATCH' }\n$noverdict = 'GATE keylen=35 nosecrets=False reauth=True denied=False vaultkey=48'\nif ($noverdict -match $re) { Write-Output 'NOVERDICT-MATCH' } else { Write-Output 'NOVERDICT-REJECT' }"
    path = D + B + "chk.ps1"
    with open(path, "w", encoding="ascii", newline="") as f:
        f.write(script)
    p = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", path], capture_output=True, timeout=40)
    o = ((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace")
    for ln in o.splitlines():
        if ln.strip():
            print("RX " + san(ln)[:200])

if __name__ == "__main__":
    perpl_regexchk()
