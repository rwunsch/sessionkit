@echo off
rem sessionview, the voice services, then the speech servers.
set "PY=%~dp0..\..\.venv-win\Scripts\python.exe"
psmux -L sessionview-frame kill-server >nul 2>&1
"%PY%" "%~dp0kit.py" stop
"%PY%" "%~dp0speech.py" stop
pause
