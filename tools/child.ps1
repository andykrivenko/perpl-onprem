$v=$env:PERPL_TEST_PROBE
if(-not $v){ 'NOVAL'; exit }
$b=[Text.Encoding]::UTF8.GetBytes($v)
$h=[Security.Cryptography.SHA256]::Create().ComputeHash($b)
(($h|ForEach-Object{ '{0:x2}' -f $_ }) -join '')