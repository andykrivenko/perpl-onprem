# 04-nssm.ps1 — releases\nssm\nssm.exe. Все службы стека создаются только через
# NSSM и только под служебными учётками (правило: ни одной задачи от SYSTEM).

Invoke-PerplStep -Name 'nssm' -Body {
    $e = $m.manifest.entries.nssm
    Assert-PerplManifestEntry -Entry $e -Name 'nssm' -NeedUrl
    $nssmDir = Join-Path $script:Root 'releases\nssm'
    $nssmPath = Join-Path $nssmDir 'nssm.exe'
    if (Test-Path $nssmPath) {
        if ($e.sha256) {
            $actual = (Get-FileHash -LiteralPath $nssmPath -Algorithm SHA256).Hash
            if ($actual -ne $e.sha256) { throw "nssm.exe sha256 mismatch: expected $($e.sha256), got $actual" }
        }
        $r0 = Invoke-PerplProcess -FilePath $nssmPath -Arguments 'version' -WorkingDirectory $nssmDir -TimeoutSec 30
        if ($r0.stdout -match [regex]::Escape($e.version)) {
            return @{ skipped = $true; version = $e.version }
        }
    }
    $zip = Join-Path $env:TEMP 'perpl-nssm.zip'
    Invoke-PerplDownload -Url $e.source_url -OutFile $zip -ExpectedSize $e.size_bytes -ExpectedSha256 $e.sha256
    New-Item -ItemType Directory -Path $nssmDir -Force | Out-Null
    Expand-Archive -Path $zip -DestinationPath $nssmDir -Force
    Remove-Item $zip -Force -ErrorAction SilentlyContinue
    Register-PerplRollback -Undo { param($d) if (Test-Path $d) { Remove-Item $d -Recurse -Force } } -UndoArgs @($nssmDir)

    if (-not (Test-Path $nssmPath)) { throw "nssm.exe не появился: $nssmPath" }
    $r = Invoke-PerplProcess -FilePath $nssmPath -Arguments 'version' -WorkingDirectory $nssmDir -TimeoutSec 30
    if ($r.stdout -notmatch [regex]::Escape($e.version)) { throw "версия nssm не совпала: манифест $($e.version), живой ответ $($r.stdout.Trim())" }
    return @{ version = $e.version; path = $nssmPath }
}
