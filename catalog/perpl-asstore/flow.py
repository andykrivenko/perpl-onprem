import subprocess

PS = r"""
$ErrorActionPreference='SilentlyContinue'
$paths = @(
 'C:\Users\pplx_svc\AppData\Local\Microsoft\Credentials',
 'C:\Users\perpl_eng\AppData\Local\Microsoft\Credentials',
 'C:\Users\pplx_svc\AppData\Roaming\Microsoft\Protect',
 'C:\Windows\System32\config\systemprofile\AppData\Local\Microsoft\Credentials',
 'C:\Users\pplx_svc\AppData\Local\keychain-auth',
 'C:\ProgramData\keychain-auth'
)
foreach ($p in $paths) {
  Write-Output ("=== " + $p)
  if (Test-Path $p) {
    Get-ChildItem -Path $p -Force -ErrorAction SilentlyContinue | Select-Object -First 25 | ForEach-Object { "  E " + $_.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss') + " | " + $(if ($_.PSIsContainer) { "DIR " } else { "FILE " + $_.Length + " " }) + $_.Name }
  } else { Write-Output "  absent" }
}
Write-Output "=== keychain-verified file"
$kv = Get-Item 'C:\Users\pplx_svc\.agentsecrets\keychain-verified' -ErrorAction SilentlyContinue
if ($kv) { Write-Output ("  KV size=" + $kv.Length + " lw=" + $kv.LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss')) } else { Write-Output "  KV absent" }
Write-Output "=== DONE"
"""

try:
    r = subprocess.run(["powershell","-NoProfile","-ExecutionPolicy","Bypass","-Command",PS],
                       capture_output=True, text=True, errors="replace", timeout=300)
    body = (r.stdout or "") + (r.stderr or "")
    for line in body.splitlines():
        print("  " + line.encode("ascii","replace").decode("ascii")[:300])
    print("RC " + str(r.returncode))
except Exception as e:
    print("EXC " + repr(e).encode("ascii","replace").decode("ascii"))
    print("RC 9")
