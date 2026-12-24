@echo off
cd /d C:\Perpl_onprem
set "NODE=C:\Perpl_onprem\releases\node\node-v22.24.0-win-x64\node.exe"
set "ASI=C:\Perpl_onprem\releases\agentsecrets-cli\node_modules\@the-17\agentsecrets\bin\agentsecrets.js"
"%NODE%" "%ASI%" env -- cmd /c C:\Perpl_onprem\bin\start-opencode-inner.cmd
