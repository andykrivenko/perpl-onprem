$dir='C:\Perpl_onprem\state\backup\db'
if(-not (Test-Path $dir)){ New-Item -ItemType Directory -Path $dir -Force | Out-Null }
$stamp=(Get-Date).ToString('yyyyMMdd-HHmm')
$out=Join-Path $dir ('prefect-' + $stamp + '.db')
$py='C:\Perpl_onprem\releases\prefect-venv\Scripts\python.exe'
$code="import sqlite3,sys;src=sqlite3.connect(r'C:\Perpl_onprem\state\prefect-home\prefect.db');dst=sqlite3.connect(sys.argv[1]);src.backup(dst);dst.close();src.close()"
$err=(& cmd.exe /c ('"' + $py + '" -c "' + $code + '" "' + $out + '" 2>&1') | Out-String)
$rc=$LASTEXITCODE
$sz=0
if(Test-Path $out){ $sz=(Get-Item $out).Length }
$log='C:\Perpl_onprem\state\backup\db-backup.log'
Add-Content -Path $log -Value ((Get-Date).ToString('yyyy-MM-dd HH:mm:ss') + ' rc=' + $rc + ' size=' + $sz + ' file=' + (Split-Path $out -Leaf))
if($rc -ne 0){ Add-Content -Path $log -Value ('ERR=' + (($err -replace '[^\x20-\x7E]',' ') -replace '\s+',' ').Trim()) }
Get-ChildItem -Path $dir -Filter 'prefect-*.db' | Sort-Object LastWriteTime -Descending | Select-Object -Skip 7 | Remove-Item -Force -ErrorAction SilentlyContinue
