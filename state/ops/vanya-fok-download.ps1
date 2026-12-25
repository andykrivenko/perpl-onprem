$ErrorActionPreference = 'Stop'
$h = @{ Authorization = ('Bearer ' + $env:GITHUB_REPO_TOKEN); Accept = 'application/vnd.github.raw' }
$base = 'https://api.github.com/repos/andykrivenko/perpl-onprem/contents/state/ops/'
foreach ($f in @('vanya-fok-setup-template.ps1', 'vanya-fok-gen.ps1')) {
    Invoke-WebRequest -Uri ($base + $f) -Headers $h -OutFile ('C:\Perpl_onprem\state\ops\' + $f) -UseBasicParsing
}
Write-Output ('tpl_sha=' + (Get-FileHash 'C:\Perpl_onprem\state\ops\vanya-fok-setup-template.ps1' -Algorithm SHA256).Hash)
Write-Output ('gen_sha=' + (Get-FileHash 'C:\Perpl_onprem\state\ops\vanya-fok-gen.ps1' -Algorithm SHA256).Hash)
Write-Output 'expect_tpl=8F4CA9AA57697BC8E752EB41894AA6AA3FDEB33EE7188CCA40815999037B355D'
Write-Output 'expect_gen=A1C960610B65FD95DE3EA86DA35D9C715001C8FBC3EFF4683AF505F335EB96F3'
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:\Perpl_onprem\state\ops\vanya-fok-gen.ps1
