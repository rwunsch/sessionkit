@echo off
rem START.cmd AGENT: speech servers, voice services for AGENT, then sessionview. Safe to run again.
if "%~1"=="" (echo usage: START.cmd AGENT & goto failed)
set "PY=%~dp0..\..\.venv-win\Scripts\python.exe"
"%PY%" "%~dp0speech.py" start
if errorlevel 1 goto failed
"%PY%" "%~dp0kit.py" status | findstr /r /c:"keeper *running" >nul
if errorlevel 1 (
  "%PY%" "%~dp0kit.py" start --agent "%~1"
  if errorlevel 1 goto failed
) else (
  echo voice services already running
)
"C:\Program Files\Git\bin\bash.exe" -l "%~dp0start-sessionview.sh"
if errorlevel 1 goto failed
exit /b
:failed
pause
exit /b 1
