@echo off
rem Daylight tag probe (Q2, risk R-A): double-click this file. It runs tools\national\tag_probe.py from this repository.
rem First a dry run that changes nothing; the real run starts only if the dry run ended well.
rem Both pick the team inbox themselves (--pick) and show it masked. The real run posts only after you type yes.
rem Each run asks for the Buttondown key, typed hidden by Python. This file never reads, shows or stores the key.
rem Needs Python 3.12 from python.org (the usual per-user install) and, once: python -m pip install -r requirements.txt
setlocal
cd /d "%~dp0..\.."
if not exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" goto nopython
echo Step 1 of 2: dry run (nothing is posted or changed)
"%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -I tools\national\tag_probe.py --dry-run --pick
if not "%ERRORLEVEL%"=="0" goto dryfail
echo.
echo Step 2 of 2: the real run (it asks for the key again, then shows the inbox and waits for yes)
"%LOCALAPPDATA%\Programs\Python\Python312\python.exe" -I tools\national\tag_probe.py --pick
goto end
:nopython
echo Python 3.12 was not found in AppData\Local\Programs\Python\Python312. Nothing was posted or changed.
goto end
:dryfail
echo The dry run stopped (see the message above), so the real run was not started. Nothing was posted or changed.
:end
echo.
endlocal
pause
