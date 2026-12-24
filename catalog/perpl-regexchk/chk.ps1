$re = 'GATE keylen=([0-9]+) nosecrets=([A-Za-z]+) reauth=([A-Za-z]+) denied=([A-Za-z]+) verdict=([A-Za-z]+)'
$line = 'GATE keylen=35 nosecrets=False reauth=True denied=False verdict=OK vaultkey=48'
if ($line -match $re) {
  Write-Output ('MATCH keylen=' + $matches[1] + ' nosecrets=' + $matches[2] + ' reauth=' + $matches[3] + ' denied=' + $matches[4] + ' verdict=' + $matches[5])
} else {
  Write-Output 'NOMATCH'
}
$bad = 'GATE keylen=0 nosecrets=False reauth=True denied=True verdict=FAIL vaultkey=0'
if ($bad -match $re) { Write-Output ('BADMATCH verdict=' + $matches[5] + ' keylen=' + $matches[1]) } else { Write-Output 'BADNOMATCH' }
$noverdict = 'GATE keylen=35 nosecrets=False reauth=True denied=False vaultkey=48'
if ($noverdict -match $re) { Write-Output 'NOVERDICT-MATCH' } else { Write-Output 'NOVERDICT-REJECT' }