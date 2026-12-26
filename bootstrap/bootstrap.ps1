<#
.SYNOPSIS
    Perpl_onprem bootstrap — Windows PowerShell entry (no Python required yet).
.DESCRIPTION
    Diagnose (read-only) by default. With -Apply: explicit confirm, download the
    pinned portable CPython (python-build-standalone), verify its SHA-256 against
    the pinned digest BEFORE extraction, unpack into releases\python, then hand
    off to the Python installer (which verifies checksums of all other pinned
    components before executing). No MSI (it fails with exit 1601 in a
    non-interactive SSH/no-desktop session). No unverified-bypass exists anywhere.
.PARAMETER Root
    Install root (default C:\Perpl_onprem). Use a path without spaces.
.PARAMETER Apply
    Actually apply (default: diagnose only).
.PARAMETER Yes
    Skip the interactive confirmation.
#>
[CmdletBinding()]
param(
    [string]$Root = "C:\Perpl_onprem",
    [switch]$Apply,
    [switch]$Yes
)

$ErrorActionPreference = 'Stop'
# Portable CPython (python-build-standalone, astral-sh). No MSI: the MSI installer
# fails with exit 1601 in a non-interactive (SSH / no logged-on desktop) session.
$PyVersion = '3.13.18'
$PyBuildDate = '20261215'
$PyAsset = "cpython-${PyVersion}+${PyBuildDate}-x86_64-pc-windows-msvc-install_only.tar.gz"
$PyUrl = "https://github.com/astral-sh/python-build-standalone/releases/download/${PyBuildDate}/${PyAsset}"
$PySha256 = '92289fa6f7d1a60d0f2d16518af4e18061a6a2f9408876ff8b74a7c7e87c212b'
$pkgRoot = Split-Path $PSScriptRoot -Parent

function Write-Diag {
    $os = Get-CimInstance Win32_OperatingSystem -ErrorAction SilentlyContinue
    $cs = Get-CimInstance Win32_ComputerSystem -ErrorAction SilentlyContinue
    [pscustomobject]@{
        os          = $os.Caption
        arch        = $cs.SystemType
        powershell  = $PSVersionTable.PSVersion.ToString()
        root        = $Root
        package_root = $pkgRoot
        python_on_path = [bool](Get-Command python -ErrorAction SilentlyContinue)
    }
}

# --- diagnose (default: NO changes) ---
$diag = Write-Diag
$diag | Format-List
if (-not $Apply) {
    Write-Output "No changes made (diagnose only). Use -Apply -Yes to install."
    exit 0
}

# --- explicit confirmation ---
if (-not $Yes) {
    $ans = Read-Host "Type YES to apply (anything else aborts)"
    if ($ans -ne 'YES') { Write-Output 'Aborted by user.'; exit 4 }
}

# --- download pinned portable CPython (python-build-standalone) ---
$release = Join-Path $Root 'releases\python'
New-Item -ItemType Directory -Force -Path $release | Out-Null
$archive = Join-Path $Root "releases\$PyAsset"
Write-Output "Downloading portable CPython $PyVersion (python-build-standalone) ..."
Invoke-WebRequest -Uri $PyUrl -OutFile $archive -UseBasicParsing

# --- download the published SHA256SUMS and verify it agrees with the pin ---
$sumsUrl = "https://github.com/astral-sh/python-build-standalone/releases/download/${PyBuildDate}/SHA256SUMS"
$sumsPath = Join-Path $Root 'releases\SHA256SUMS'
Invoke-WebRequest -Uri $sumsUrl -OutFile $sumsPath -UseBasicParsing
$entry = Select-String -LiteralPath $sumsPath -Pattern ([regex]::Escape($PyAsset)) | Select-Object -First 1
if (-not $entry) {
    Write-Error "SHA256SUMS has no entry for $PyAsset. Aborting."
    exit 3
}
$publishedHash = ($entry.Line -split '\s+')[0]
if ($publishedHash -ne $PySha256) {
    Write-Error "Published SHA256 for $PyAsset does not match pin (expected $PySha256, published $publishedHash). Aborting."
    exit 3
}
Write-Output "Published SHA256 matches pin."

# --- verify the downloaded archive against the pinned SHA-256 (before extraction) ---
$actualHash = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash
if ($actualHash -ne $PySha256) {
    Write-Error "Python archive SHA256 mismatch: expected $PySha256 got $actualHash. Aborting."
    exit 3
}
Write-Output "Python archive SHA256 OK."

# --- extract via bsdtar into a temp dir, then move the python tree into releases\python ---
$tempDir = Join-Path $Root 'releases\python-tmp'
if (Test-Path $tempDir) { Remove-Item -Path $tempDir -Recurse -Force }
New-Item -ItemType Directory -Force -Path $tempDir | Out-Null
$prevEap = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
tar.exe -xzf $archive -C $tempDir 2>$null
$tarExit = $LASTEXITCODE
$ErrorActionPreference = $prevEap
if ($tarExit -ne 0) {
    Write-Error "tar extraction failed (exit $tarExit). Aborting."
    exit 1
}

$pyExe = Get-ChildItem -LiteralPath $tempDir -Recurse -Filter 'python.exe' -File | Select-Object -First 1
if (-not $pyExe) { Write-Error "python.exe not found in extracted archive. Aborting."; exit 1 }
$pyRoot = $pyExe.DirectoryName
Get-ChildItem -LiteralPath $pyRoot -Force | Copy-Item -Destination $release -Recurse -Force
Remove-Item -Path $tempDir -Recurse -Force -ErrorAction SilentlyContinue

$py = Join-Path $release 'python.exe'
if (-not (Test-Path $py)) { Write-Error "python.exe not found after extract. Aborting."; exit 1 }

# --- quick check: venv + pip modules present (no venv creation) ---
$prevEap = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
& $py -c "import venv, ensurepip" 2>$null
$pyCheckExit = $LASTEXITCODE
$ErrorActionPreference = $prevEap
if ($pyCheckExit -ne 0) {
    Write-Error "python -c 'import venv, ensurepip' failed (exit $pyCheckExit). Aborting."
    exit 1
}
Write-Output "Python $PyVersion ready (venv + pip available)."

# --- hand off to the Python installer (verifies + applies all other components) ---
Push-Location $pkgRoot
try {
    & $py -m installer --root $Root --apply --yes
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
