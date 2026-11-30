@echo off
rem Daylight digest tag check: double-click this file. It runs tools\national\tag_probe.py --inspect from this repository.
rem Read-only: it lists the subscribers, reads each team inbox by id and compares the tags of both reads, masked.
rem It posts nothing and changes nothing, and asks for no address and no yes.
rem Python asks once for the Buttondown key, typed hidden. This file never reads, shows or stores the key.
rem Needs Python 3.12 from python.org (the usual per-user install) and, once: python -m pip install -r requirements.txt
setlocal
cd /d "%~dp0..\.."
if not exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" goto nopython
"%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -I tools\national\tag_probe.py --inspect
goto end
:nopython
echo Python 3.12 was not found in AppData\Local\Programs\Python\Python312. Nothing was read or changed.
:end
echo.
endlocal
pause
