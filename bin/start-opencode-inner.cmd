@echo off
cd /d C:\Perpl_onprem
"C:\Perpl_onprem\releases\opencode\opencode.exe" serve --hostname 127.0.0.1 --port 4096 >> "C:\Perpl_onprem\logs\opencode.log" 2>&1
