$d='C:\Perpl_onprem\releases\opencode-mcp\node_modules\opencode-mcp\dist'
$bk='C:\Perpl_onprem\state\backup'
Copy-Item "$bk\stage2-dispatcher.js.bak" "$d\dispatcher.js" -Force
Copy-Item "$bk\stage2-session-patched.js.bak" "$d\tools\session.js" -Force
Restart-Service perpl-bridge -Force
Write-Output 'STAGE2_BRIDGE_RESTORED'