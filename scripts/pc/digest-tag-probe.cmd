@echo off
rem Daylight tag probe (Q2, risk R-A): double-click this file. It runs tools\national\tag_probe.py from this repository.
rem It picks the team inbox itself (--pick) and shows it masked with its tags. It posts only after you type yes.
rem Python asks once for the Buttondown key, typed hidden. This file never reads, shows or stores the key.
rem Needs Python 3.12 from python.org (the usual per-user install) and, once: python -m pip install -r requirements.txt
setlocal
cd /d "%~dp0..\.."
if not exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" goto nopython
"%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -I tools\national\tag_probe.py --pick
goto end
:nopython
echo Python 3.12 was not found in AppData\Local\Programs\Python\Python312. Nothing was posted or changed.
:end
echo.
endlocal
pause
