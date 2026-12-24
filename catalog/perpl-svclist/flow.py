import json, subprocess, sys

PS = (
 "$out=@(); "
 "Get-Service | Where-Object { $_.Name -like '*perpl*' -or $_.Name -like '*mcp*' -or $_.Name -like '*ngrok*' } | ForEach-Object { "
 "  $k='HKLM:\\SYSTEM\\CurrentControlSet\\Services\\'+$_.Name+'\\Parameters'; "
 "  $img=''; $par=''; "
 "  try { $img=(Get-ItemProperty -Path ('HKLM:\\SYSTEM\\CurrentControlSet\\Services\\'+$_.Name) -Name ImagePath -ErrorAction Stop).ImagePath } catch {} "
 "  try { $par=(Get-ItemProperty -Path $k -Name AppParameters -ErrorAction Stop).AppParameters } catch {} "
 "  $out += ('SVC|'+$_.Name+'|'+$_.Status+'|'+$_.StartType+'|'+$img+'|'+$par) }; "
 "(Get-ScheduledTask | Where-Object { $_.TaskName -like '*perpl*' -or $_.TaskName -like '*bridge*' } | ForEach-Object { "
 "  $a=($_.Actions | ForEach-Object { $_.Execute+' '+$_.Arguments }) -join ' ;; '; "
 "  $out += ('TASK|'+$_.TaskName+'|'+$_.State+'|'+$a) }) | Out-Null; "
 "$out -join \"\n\""
)
p = subprocess.run(["powershell","-NoProfile","-NonInteractive","-Command",PS], capture_output=True, text=True, timeout=240)
txt = ((p.stdout or "") + (p.stderr or "")).strip()
print(txt[:6000].encode("ascii","replace").decode("ascii"))
print("RC", p.returncode)
