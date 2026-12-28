@echo off
setlocal
set "PYTHONUTF8=1"
where py.exe >nul 2>&1
if errorlevel 1 goto use_python
py -3 -B "%~dp0." %*
exit /b %errorlevel%
:use_python
python -B "%~dp0." %*
exit /b %errorlevel%
