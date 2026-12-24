<#
.SYNOPSIS
    Perpl_onprem - generate a dedicated Ed25519 keypair for laptop_2 access.
.DESCRIPTION
    Generates a NEW Ed25519 keypair. The private key is NEVER printed; only the
    public key path and its fingerprint are shown. The public key (.pub) is what
    you pass to bootstrap-access.ps1 via -InstallPublicKey.

    Empty passphrase: the key is generated WITHOUT a passphrase. The empty -N is
    passed via an argument array (splatting), which avoids the PowerShell/native
    argument-quoting ambiguity with -N '""'. This is the documented reliable way
    to pass an empty argument to a native command in PowerShell.

    ACL: the key files are restricted to the CURRENT identity, SYSTEM and
    Administrators (by SID), with inheritance removed. A passphrase-less key is
    only acceptable because of this narrow ACL.

    Usage (on the install station):
      powershell -NoProfile -ExecutionPolicy Bypass -File .\generate-access-key.ps1 -OutDir C:\Perpl_onprem\state\access
#>
[CmdletBinding()]
param(
    [string]$OutDir = "C:\Perpl_onprem\state\access",
    [string]$KeyName = "perpl_laptop2_ed25519"
)

$ErrorActionPreference = 'Stop'

if (-not (Get-Command ssh-keygen -ErrorAction SilentlyContinue)) {
    Write-Error "ssh-keygen not found. Install OpenSSH Client first."
    exit 1
}

$createdDir = $false
if (-not (Test-Path $OutDir)) {
    New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
    $createdDir = $true
}

$priv = Join-Path $OutDir $KeyName
$pub = "$priv.pub"

if (Test-Path $priv) {
    Write-Error "Key already exists: $priv. Refusing to overwrite."
    exit 2
}

# narrow ACL helpers (SIDs: current identity, SYSTEM, Administrators)
$currentSid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value

if ($createdDir) {
    icacls.exe $OutDir /inheritance:r /grant "*${currentSid}:(OI)(CI)F" /grant "*S-1-5-18:(OI)(CI)F" /grant "*S-1-5-32-544:(OI)(CI)F" | Out-Null
}

# generate ed25519, EMPTY passphrase (file ACL provides the protection)
$keygenArgs = @('-t', 'ed25519', '-f', $priv, '-N', '', '-C', 'perpl_laptop2_access')
& ssh-keygen @keygenArgs | Out-Null
if ($LASTEXITCODE -ne 0 -or -not (Test-Path $priv)) {
    Write-Error "ssh-keygen failed."
    exit 3
}

# narrow ACL on key files (current identity + SYSTEM + Administrators)
icacls.exe $priv /inheritance:r /grant "*${currentSid}:(F)" /grant "*S-1-5-18:(F)" /grant "*S-1-5-32-544:(F)" | Out-Null
icacls.exe $pub  /inheritance:r /grant "*${currentSid}:(F)" /grant "*S-1-5-18:(F)" /grant "*S-1-5-32-544:(F)" | Out-Null

# fingerprint (public) only; NEVER print the private key
$fp = (& ssh-keygen -lf $pub 2>$null) -join ' '

Write-Host "Keypair generated."
Write-Host ("  public key : {0}" -f $pub)
Write-Host ("  private key: {0} (NOT printed; keep protected)" -f $priv)
Write-Host ("  fingerprint: {0}" -f $fp)
Write-Host "Pass the PUBLIC key (.pub) to bootstrap-access.ps1 -InstallPublicKey."
