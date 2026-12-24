import subprocess
from prefect import flow

def san(s):
    return " ".join("".join(ch if 32 <= ord(ch) < 127 else "." for ch in s).split())

@flow(name="perpl-kcown")
def perpl_kcown():
    ps = "Get-CimInstance Win32_Process -Filter \"Name='keychain-auth.exe'\" | ForEach-Object { $o = Invoke-CimMethod -InputObject $_ -MethodName GetOwnerSid; Write-Output ('P|' + $_.ProcessId + '|' + $o.Sid + '|' + $_.ExecutablePath) }"
    p = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=35)
    o = ((p.stdout or b"") + (p.stderr or b"")).decode("cp1251", "replace")
    print("OWN " + san(o)[:600])

if __name__ == "__main__":
    perpl_kcown()
