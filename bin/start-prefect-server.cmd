@echo off
setlocal
set "PREFECT_HOME=C:\Perpl_onprem\state\prefect-home"
set "PREFECT_API_URL=http://127.0.0.1:4200/api"
"C:\Perpl_onprem\releases\prefect-venv\Scripts\prefect.exe" server start --host 127.0.0.1 --port 4200
