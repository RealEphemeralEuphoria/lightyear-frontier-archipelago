@echo off
setlocal
set "ROOT=%~dp0"
set "PY="
if exist "%ROOT%runtime\windows-x64\python\python.exe" set "PY=%ROOT%runtime\windows-x64\python\python.exe"
if not defined PY if exist "%ROOT%dist\runtime\windows-x64\python\python.exe" set "PY=%ROOT%dist\runtime\windows-x64\python\python.exe"
if not defined PY (
  echo Bundled Python runtime not found. Use a release bundle or run scripts/package_runtime.py first. 1>&2
  exit /b 1
)
"%PY%" "%ROOT%scripts\install_client.py" %*
exit /b %ERRORLEVEL%
