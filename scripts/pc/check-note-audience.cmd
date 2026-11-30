@echo off
rem Daylight morning note audience check: double-click this file. It runs "python -m sender audience-check --ask-key".
rem Read-only (GET only, sender/listing-tags-empty): it lists the subscribers, reads each one by id, and prints counts
rem and a verdict (OK, NO-TAGS, NO-LIST-TAGS or EMPTY). No address, id or metadata is shown. It sends and changes nothing.
rem Python asks once for the Buttondown key, typed hidden. This file never reads, shows or stores the key.
rem Needs Python 3.12 from python.org (the usual per-user install) and, once: python -m pip install -r requirements.txt
setlocal
cd /d "%~dp0..\.."
if not exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" goto nopython
"%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -m sender audience-check --ask-key
goto end
:nopython
echo Python 3.12 was not found in AppData\Local\Programs\Python\Python312. Nothing was read or changed.
:end
echo.
endlocal
pause
