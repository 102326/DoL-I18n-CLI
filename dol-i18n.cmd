@echo off
setlocal
set "PYTHONUTF8=1"
where py.exe >nul 2>&1
if errorlevel 1 goto use_python
py -3 -c "import sys; sys.exit(sys.version_info < (3,9))" >nul 2>&1
if errorlevel 1 goto use_python
py -3 -B "%~dp0__main__.py" %*
exit /b %errorlevel%
:use_python
python -c "import sys; sys.exit(sys.version_info < (3,9))" >nul 2>&1
if errorlevel 1 goto missing
python -B "%~dp0__main__.py" %*
exit /b %errorlevel%
:missing
echo Python 3.9+ required. Check py -3 --version or python --version. 1>&2
exit /b 2
