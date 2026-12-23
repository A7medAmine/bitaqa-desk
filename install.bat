@echo off
cd /d "%~dp0"
echo.
echo  Installing Bitaqa Desk. This step needs the internet ONCE, to download the reading models.
echo.
set PY=python
where py >nul 2>nul && set PY=py -3
%PY% -c "import sys; sys.exit(sys.version_info < (3,10))" || goto nopython
if not exist .venv %PY% -m venv .venv || goto failed
.venv\Scripts\python -m pip install --upgrade pip -q
.venv\Scripts\python -m pip install -r requirements.txt || goto failed
echo.
echo  Reading a FAKE card to check that everything works...
.venv\Scripts\python -m app.selftest || goto failed
echo.
echo  Installed. From now on use start.bat. It never uses the internet.
pause
exit /b 0
:nopython
echo  Python 3.10 or newer is needed. Get it from python.org, then run this again.
pause
exit /b 1
:failed
echo.
echo  Something failed. Copy the text above and send it to Claude.
pause
exit /b 1
