@echo off
rem Lets an Android phone on a USB cable open the camera page, without Wi-Fi.
set ADB=adb
where adb >nul 2>nul || set ADB="%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe"
%ADB% reverse tcp:8779 tcp:8779
if errorlevel 1 (
  echo.
  echo  Phone not found. Plug it in, turn on "USB debugging" on the phone and accept the question it shows.
) else (
  echo.
  echo  Ready. In Bitaqa Desk choose "USB cable" and scan the QR code.
)
pause
