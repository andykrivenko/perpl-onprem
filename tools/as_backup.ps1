$d='C:\Perpl_onprem'
$L=Get-Content "$d\releases\as-server-src\agentsecrets-server-main\.env"
function V($n){ $m=$L|Where-Object{$_ -match ('^'+$n+'=')}|Select-Object -First 1; if($m){return $m.Substring($n.Length+1).Trim('"').Trim("'")};return '' }
$keep=7
$keepSrc='default'
try {
  $sch=Get-Content "$d\state\params\schema.json" -Raw -ErrorAction Stop|ConvertFrom-Json
  $base=Get-Content "$d\state\params\baseline.json" -Raw -ErrorAction Stop|ConvertFrom-Json
  $node=$sch.properties.retention.properties.db_backup_copies
  $val=$base.retention.db_backup_copies
  if($null -eq $node -or $null -eq $val){ $keepSrc='absent' }
  else {
    $ok=$true
    if($node.type -and $node.type -ne 'integer'){ $ok=$false }
    if($null -ne $node.minimum -and [double]$val -lt [double]$node.minimum){ $ok=$false }
    if($null -ne $node.maximum -and [double]$val -gt [double]$node.maximum){ $ok=$false }
    if([double]$val -ne [math]::Floor([double]$val)){ $ok=$false }
    if($ok){ $keep=[int]$val; $keepSrc='baseline' } else { $keepSrc='invalid' }
  }
} catch { $keepSrc='error' }
$env:PGPASSWORD=(V 'POSTGRES_PASSWORD')
$b="$d\releases\pgsql\bin"
$dir="$d\state\backups"
New-Item -ItemType Directory -Force -Path $dir|Out-Null
$f="$dir\as-"+[DateTime]::Now.ToString('yyyyMMdd')+'.dump'
& "$b\pg_dump.exe" -h 127.0.0.1 -p 5432 -U (V 'POSTGRES_USER') -d (V 'POSTGRES_DB') -Fc -f $f
$rc=$LASTEXITCODE
$ek=(V 'ENCRYPTION_KEY')
$ekFile=$f+'.encryption_key'
if($ek){ [System.IO.File]::WriteAllText($ekFile, $ek+"`r`n", (New-Object System.Text.ASCIIEncoding)) }
$ekOk=0; if($ek -and (Test-Path $ekFile)){ $ekOk=1 }
$toc=(& "$b\pg_restore.exe" -l $f 2>&1|Measure-Object -Line).Lines
$env:PGPASSWORD=''
Get-ChildItem $dir -Filter *.dump|Sort-Object LastWriteTime -Descending|Select-Object -Skip $keep|Remove-Item -Force
Get-ChildItem $dir -Filter *.encryption_key|Where-Object{ $dump=$_.FullName -replace '\.encryption_key$',''; -not (Test-Path $dump) }|Remove-Item -Force
$sz=0; if(Test-Path $f){ $sz=(Get-Item $f).Length }
$st='BACKUP_FAIL'; if($rc -eq 0 -and $toc -gt 100 -and $ekOk -eq 1){ $st='BACKUP_OK' }
Add-Content "$d\logs\as-backup.log" ($st+' '+[DateTime]::Now.ToString('s')+' size='+$sz+' toc='+$toc+' keep='+$keep+' src='+$keepSrc+' key='+$ekOk)
$st