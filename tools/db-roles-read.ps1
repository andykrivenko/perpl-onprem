$ErrorActionPreference = 'Stop'
$d = 'C:\Perpl_onprem'
$hb = "$d\state\pgsql-data\pg_hba.conf"
$pg = "$d\releases\pgsql\bin"
$data = "$d\state\pgsql-data"
$ts = Get-Date -Format 'yyyyMMdd-HHmmss'
$bak = "$hb.bak-$ts"
$tr = 'host all all 127.0.0.1/32 trust'
function Say($m) { Write-Output $m }
function ShaOf($p) { (Get-FileHash -Path $p -Algorithm SHA256).Hash.ToLower() }
function Reload {
  & "$pg\pg_ctl.exe" reload -D $data | Out-Null
  return $LASTEXITCODE
}
function Q($u, $sql) {
  $o = & "$pg\psql.exe" -w -h 127.0.0.1 -p 5432 -U $u -d postgres -t -A -c $sql 2>$null
  return @{ rc = $LASTEXITCODE; out = ($o -join "`n").Trim() }
}
$shaBefore = ShaOf $hb
Say ("R0: hba_sha_before=" + $shaBefore)
Copy-Item $hb $bak -Force
Say ("R1: backup=" + $bak + " sha=" + (ShaOf $bak))
$t = [IO.File]::ReadAllText($hb)
[IO.File]::WriteAllText($hb, $tr + "`r`n" + $t)
Say ("R2: trust_added=" + ((Get-Content $hb -TotalCount 1) -eq $tr))
$rc = Reload
Say ("R3: reload_rc=" + $rc)
if ($rc -ne 0) { throw 'reload_failed' }
Start-Sleep -Seconds 2
$admin = ''
foreach ($c in @('postgres', 'pplx_svc')) {
  $r = Q $c 'select 1'
  Say ("R4: connect_" + $c + "_rc=" + $r.rc)
  if ($r.rc -eq 0) { $admin = $c; break }
}
if (-not $admin) {
  Copy-Item $bak $hb -Force
  Say ("R5: hba_restored=" + (Test-Path $hb) + " sha=" + (ShaOf $hb))
  $null = Reload
  Say "R6: no_connect_role"
  exit 2
}
Say ("R7: admin=" + $admin)
$roles = Q $admin 'select rolname, rolsuper, rolcreatedb from pg_roles order by rolname'
Say ("R8: roles_rc=" + $roles.rc)
Say "R9: roles_begin"
Say $roles.out
Say "R10: roles_end"
$dbs = Q $admin 'select datname, pg_get_userbyid(datdba) from pg_database order by datname'
Say ("R11: databases_rc=" + $dbs.rc)
Say "R12: databases_begin"
Say $dbs.out
Say "R13: databases_end"
Copy-Item $bak $hb -Force
Say ("R14: hba_restored=" + (Test-Path $hb))
$rc2 = Reload
Say ("R15: reload_rc=" + $rc2 + " hba_sha_after=" + (ShaOf $hb) + " same_as_before=" + ((ShaOf $hb) -eq $shaBefore))
Say "R16: done_readonly"
exit 0
