import subprocess

PS = r"""
$ErrorActionPreference='SilentlyContinue'
Write-Output ("CTX user=" + $env:USERNAME + " USERPROFILE=" + $env:USERPROFILE)
Write-Output "=== A binaries"
foreach ($p in @('C:\Perpl_onprem\bin\keychain-auth.exe','C:\Users\pplx_svc\.agentsecrets\bin\keychain-auth.exe')) {
  $i = Get-Item $p -ErrorAction SilentlyContinue
  if ($i) { Write-Output ("BIN " + $p + " | " + $i.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss') + " | ver " + $i.VersionInfo.FileVersion + " | len " + $i.Length) } else { Write-Output ("BIN missing " + $p) }
}
Write-Output "=== B kca logs"
foreach ($f in @('C:\Perpl_onprem\logs\kca.err.log','C:\Perpl_onprem\logs\kca.out.log')) {
  Write-Output ("LOG " + $f)
  if (Test-Path $f) {
    $i = Get-Item $f; Write-Output ("  size " + $i.Length + " lw " + $i.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss'))
    Get-Content -Path $f -Tail 40 | ForEach-Object { "  L " + $_ }
  } else { Write-Output "  missing" }
}
Write-Output "=== C processes"
Get-CimInstance Win32_Process -Filter "Name='keychain-auth.exe'" | ForEach-Object {
  $o = Invoke-CimMethod -InputObject $_ -MethodName GetOwner
  Write-Output ("P pid=" + $_.ProcessId + " owner=" + $o.Domain + "\" + $o.User + " start=" + $_.CreationDate + " exe=" + $_.ExecutablePath + " cmd=" + $_.CommandLine)
}
Write-Output "=== D done"
"""

try:
    r = subprocess.run(["powershell","-NoProfile","-ExecutionPolicy","Bypass","-Command",PS],
                       capture_output=True, text=True, errors="replace", timeout=300)
    body = (r.stdout or "") + (r.stderr or "")
    for line in body.splitlines():
        print("  " + line.encode("ascii","replace").decode("ascii")[:400])
    print("RC " + str(r.returncode))
except Exception as e:
    print("EXC " + repr(e).encode("ascii","replace").decode("ascii"))
    print("RC 9")
