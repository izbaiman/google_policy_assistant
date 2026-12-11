@echo off
rem Opens the playaudit web UI at http://127.0.0.1:8765
setlocal
set "HERE=%~dp0"
set "PY=%HERE%.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%HERE%ui\server.py" %*
exit /b %ERRORLEVEL%
