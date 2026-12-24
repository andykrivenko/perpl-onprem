@echo off
setlocal
set "ROOT=%~dp0.."
set "PREFECT_HOME=%ROOT%\state\prefect-home"
set "PREFECT_API_URL=http://127.0.0.1:4200/api"
set "PY=%ROOT%\releases\prefect-venv\Scripts\python.exe"
if not exist "%PY%" ( echo PY_NOT_FOUND & exit /b 3 )
"%PY%" "%ROOT%\tools\prefect-schedules.py"
exit /b %ERRORLEVEL%
