@echo off
setlocal
set "ROOT=%~dp0.."
set "PREFECT_HOME=%ROOT%\state\prefect-home"
set "PREFECT_API_URL=http://127.0.0.1:4200/api"
set "PY=%ROOT%\releases\prefect-venv\Scripts\python.exe"
if "%~1"=="" goto usage
if /I "%~1"=="flow" goto flow
if /I "%~1"=="test" goto test
goto usage
:flow
if "%~2"=="" goto usage
if not exist "%ROOT%\catalog\%~2\flow.py" ( echo FLOW_NOT_FOUND %~2 & exit /b 3 )
shift
call "%ROOT%\bin\prefect-vault.cmd" "%PY%" "%ROOT%\catalog\%~1\flow.py"
exit /b %ERRORLEVEL%
:test
if "%~2"=="" goto usage
if not exist "%ROOT%\catalog\%~2" ( echo FLOW_NOT_FOUND %~2 & exit /b 3 )
"%PY%" -m unittest discover -s "%ROOT%\catalog\%~2" -p "test_*.py" -v
exit /b %ERRORLEVEL%
:usage
echo usage: prefect-run.cmd flow ^<name^> ^| test ^<name^>
exit /b 2
