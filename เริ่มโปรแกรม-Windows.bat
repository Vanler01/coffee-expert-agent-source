@echo off
rem Coffee Expert Agent - run from source code on Windows 10/11 (needs Python 3.10+)
rem For people without Python, use CoffeeExpertAgent.exe instead.
rem ASCII-only with CRLF line endings on purpose: cmd.exe misreads UTF-8/LF batch files.

cd /d "%~dp0"
set "PY="
where py >nul 2>&1 && set "PY=py -3"
if not defined PY where python >nul 2>&1 && set "PY=python"
if not defined PY (
    echo Python 3.10 or newer was not found.
    echo Install it from the Microsoft Store ^(search "Python 3.13"^) or python.org
    echo and tick "Add python.exe to PATH", then run this file again.
    pause
    exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
    echo First run: installing libraries, this takes 1-2 minutes...
    %PY% -m venv .venv
    if errorlevel 1 goto fail
    ".venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
    ".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt
    if errorlevel 1 goto fail
)
".venv\Scripts\python.exe" server.py
pause
exit /b 0

:fail
echo Setup failed. Check the internet connection and try again.
pause
exit /b 1
