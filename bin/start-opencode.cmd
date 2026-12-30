@echo off
rem The model key comes from the service environment (optional marker
rem vault:DEEPSEEK_API_KEY). The vault wrapper is not part of the engine start:
rem the inner wrapper is called directly.
cd /d C:\Perpl_onprem
cmd /c C:\Perpl_onprem\bin\start-opencode-inner.cmd
