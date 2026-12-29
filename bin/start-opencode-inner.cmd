@echo off
cd /d C:\Perpl_onprem
set "NODE=C:\Perpl_onprem\releases\node\node-v22.24.0-win-x64\node.exe"
"C:\Perpl_onprem\releases\opencode\opencode.exe" serve --hostname 127.0.0.1 --port 4096 2>&1 | "%NODE%" C:\Perpl_onprem\tools\stamp-lines.js >> "C:\Perpl_onprem\logs\opencode.log"
