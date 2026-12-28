# 4200: worker wrapper probe under LocalSystem while the server is anonymous.
# Reads no secret values. Prints presence, length, ASCII flag and health codes only.
$ErrorActionPreference = 'Stop'
$out = 'C:\Perpl_onprem\state\ops\4200-worker-probe.txt'
$res = New-Object System.Collections.Generic.List[string]
$res.Add('WHO ' + [System.Security.Principal.WindowsIdentity]::GetCurrent().Name)
$res.Add('UTC ' + (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ'))
$res.Add('API_URL ' + [Environment]::GetEnvironmentVariable('PREFECT_API_URL'))
$res.Add('HOME ' + [Environment]::GetEnvironmentVariable('PREFECT_HOME'))
$url = 'http://127.0.0.1:4200/api/health'
$a = [Environment]::GetEnvironmentVariable('PREFECT_API_AUTH_STRING')
$b = [Environment]::GetEnvironmentVariable('PREFECT_SERVER_API_AUTH_STRING')
$res.Add('AUTH_PRESENT ' + [bool]$a)
if ($a) {
  $res.Add('AUTH_LEN ' + $a.Length)
  $res.Add('AUTH_ASCII ' + [bool]($a -cmatch '^[\x20-\x7E]+$'))
}
$res.Add('SRV_PRESENT ' + [bool]$b)
if ($b) { $res.Add('SRV_LEN ' + $b.Length) }
$res.Add('EQ ' + [bool]($a -and $b -and ($a -ceq $b)))
try {
  $r = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 10
  $res.Add('HEALTH_ANON ' + [string]$r.StatusCode)
} catch {
  if ($_.Exception.Response) { $res.Add('HEALTH_ANON ' + [string][int]$_.Exception.Response.StatusCode) } else { $res.Add('HEALTH_ANON ERR') }
}
if ($a) {
  try {
    $r2 = Invoke-WebRequest -Uri $url -Headers @{ Authorization = $a } -UseBasicParsing -TimeoutSec 10
    $res.Add('HEALTH_AUTH ' + [string]$r2.StatusCode)
  } catch {
    if ($_.Exception.Response) { $res.Add('HEALTH_AUTH ' + [string][int]$_.Exception.Response.StatusCode) } else { $res.Add('HEALTH_AUTH ERR') }
  }
} else {
  $res.Add('HEALTH_AUTH SKIP')
}
Set-Content -Path $out -Value $res -Encoding ascii
Get-Content -Path $out
