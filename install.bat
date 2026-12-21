@echo off
setlocal
set "ROOT=%~dp0"
set "PY="
if exist "%ROOT%runtime\windows-x64\python\python.exe" call :try_python "%ROOT%runtime\windows-x64\python\python.exe"
if not defined PY if exist "%ROOT%dist\runtime\windows-x64\python\python.exe" call :try_python "%ROOT%dist\runtime\windows-x64\python\python.exe"
if not defined PY (
  echo Bundled Python runtime not found or unusable. Use a release bundle or run scripts/package_runtime.py first. 1>&2
  exit /b 1
)
"%PY%" -I "%ROOT%scripts\install_client.py" %*
exit /b %ERRORLEVEL%

:try_python
if defined PY exit /b 0
if not exist "%~1" exit /b 0
set "PROBE_EXE=%~1"
powershell -NoProfile -NonInteractive -Command "$p=Start-Process -FilePath $env:PROBE_EXE -ArgumentList '-I','-c','__import__(''websockets'')' -PassThru -WindowStyle Hidden; if($p.WaitForExit(5000)){exit $p.ExitCode}; try{$p.Kill()}catch{}; exit 1" >nul 2>&1
if not errorlevel 1 set "PY=%~1"
exit /b 0
