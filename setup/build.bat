@echo off
rem Makes build\BitaqaDesk-Setup-<version>.exe. Needs Python 3.10+, Inno Setup 6 and the internet.
cd /d "%~dp0.."
if not exist build\venv python -m venv build\venv || exit /b 1
set PY=build\venv\Scripts\python
%PY% -m pip install -q -r setup\requirements.txt || exit /b 1
%PY% -m pip install -q --no-deps rapidocr==3.10.1 || exit /b 1
rem Downloads the reading models once, so the installed program never needs the internet.
%PY% -m app.selftest || exit /b 1
%PY% -m PyInstaller setup\BitaqaDesk.spec --noconfirm --distpath build\dist --workpath build\work || exit /b 1
set ISCC="%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist %ISCC% set ISCC="%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
for /f %%v in ('%PY% -c "import app; print(app.VERSION)"') do set VERSION=%%v
%ISCC% /Q /DVersion=%VERSION% setup\installer.iss || exit /b 1
echo.
dir /b build\*.exe
