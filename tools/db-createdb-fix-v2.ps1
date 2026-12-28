param([string]$Role = 'pplx_svc')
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
$hbaShaBefore = ShaOf $hb
Say ("S0: hba_sha_before=" + $hbaShaBefore)
Copy-Item $hb $bak -Force
Say ("S1: backup=" + $bak + " sha=" + (ShaOf $bak))
$t = [IO.File]::ReadAllText($hb)
[IO.File]::WriteAllText($hb, $tr + "`r`n" + $t)
Say ("S2: trust_added=" + ((Get-Content $hb -TotalCount 1) -eq $tr))
$rc = Reload
Say ("S3: reload_rc=" + $rc)
if ($rc -ne 0) { throw 'reload_failed' }
Start-Sleep -Seconds 2
$admin = ''
foreach ($c in @('postgres', 'pplx_svc')) {
  $r = Q $c 'select 1'
  Say ("S4: connect_" + $c + "_rc=" + $r.rc)
  if ($r.rc -eq 0) { $admin = $c; break }
}
if (-not $admin) { throw 'no_connect_role' }
Say ("S5: admin=" + $admin)
$sup = Q $admin 'select rolname from pg_roles where rolsuper order by rolname'
Say ("S6: superusers=" + ($sup.out -replace "`n", ','))
$before = Q $admin ("select rolname || ' createdb=' || rolcreatedb from pg_roles where rolname = '" + $Role + "'")
Say ("S7: role_before=" + $before.out)
$cnt = Q $admin ("select count(*) from pg_roles where rolname = '" + $Role + "'")
Say ("S8: role_count=" + $cnt.out)
if ($cnt.out -ne '1') {
  Copy-Item $bak $hb -Force
  Say ("S9: hba_restored=" + (Test-Path $hb) + " sha=" + (ShaOf $hb))
  $null = Reload
  Say "S10: role_missing_no_alter"
  exit 2
}
$su = ($sup.out -split "`n")[0].Trim()
Say ("S11: alter_as=" + $su)
$al = Q $su ("ALTER ROLE " + $Role + " CREATEDB")
Say ("S12: alter_rc=" + $al.rc + " out=" + $al.out)
if ($al.rc -ne 0) {
  Copy-Item $bak $hb -Force
  Say ("S13: hba_restored=" + (Test-Path $hb) + " sha=" + (ShaOf $hb))
  $null = Reload
  Say "S14: alter_failed"
  exit 3
}
$after = Q $admin ("select rolname || ' createdb=' || rolcreatedb from pg_roles where rolname = '" + $Role + "'")
Say ("S15: role_after=" + $after.out)
Copy-Item $bak $hb -Force
Say ("S16: hba_restored=" + (Test-Path $hb))
$rc2 = Reload
Say ("S17: reload_rc=" + $rc2 + " hba_sha_after=" + (ShaOf $hb) + " same_as_before=" + ((ShaOf $hb) -eq $hbaShaBefore))
Say "S18: done"
exit 0
