import subprocess

PS = (
 "$id=[Security.Principal.WindowsIdentity]::GetCurrent(); "
 "$p=New-Object Security.Principal.WindowsPrincipal($id); "
 "'WHO='+$id.Name; "
 "'ADMIN='+$p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator); "
 "'GROUPS='+(($id.Groups|ForEach-Object{ try{ $_.Translate([Security.Principal.NTAccount]).Value }catch{ '' } }|Where-Object{$_ -match 'Admin|SYSTEM|Service'}) -join ','); "
 "try{ $s=Get-Service -Name 'perpl-bridge'; $s.PSObject.Methods['Stop'].Invoke($null); 'STOPTRY=ok' }catch{ 'STOPTRY=' + $_.Exception.Message.Substring(0,[Math]::Min(120,$_.Exception.Message.Length)) }; "
 "try{ $h=(Get-Item 'C:\Perpl_onprem\bin\start-mcp-bridge.cmd'); 'WRITE_TEST_SKIP=1' }catch{} ; "
 "'CANCTL='+(Test-Path 'C:\Perpl_onprem\bin\start-mcp-bridge.cmd')"
)
p = subprocess.run(["powershell","-NoProfile","-NonInteractive","-Command",PS], capture_output=True, text=True, timeout=120)
print(((p.stdout or "")+(p.stderr or "")).strip()[:1500].encode("ascii","replace").decode("ascii"))
print("RC", p.returncode)
