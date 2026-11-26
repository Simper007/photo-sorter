@echo off
setlocal
cd /d "%~dp0"

if not exist "photo_sorter_web.py" goto nofile

set "PYW="
where pyw >nul 2>nul && set "PYW=pyw"
if not defined PYW if exist "%SystemRoot%\pyw.exe" set "PYW=%SystemRoot%\pyw.exe"
if not defined PYW (
    where pythonw >nul 2>nul && set "PYW=pythonw"
)
if not defined PYW goto nopython

start "" %PYW% "photo_sorter_web.py"
exit /b 0

:nofile
echo photo_sorter_web.py was not found next to this launcher.
echo Keep all Photo Sorter files in one folder and try again.
pause
exit /b 1

:nopython
echo Python was not found. Install Python 3 from python.org and try again.
pause
exit /b 1
