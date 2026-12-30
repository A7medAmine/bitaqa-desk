@echo off
rem Lets an Android phone on a USB cable reach this PC without Wi-Fi: 8779 for the camera page, 8778 for the app.
set ADB=adb
where adb >nul 2>nul || set ADB="%LOCALAPPDATA%\Android\Sdk\platform-tools\adb.exe"
%ADB% reverse tcp:8778 tcp:8778
%ADB% reverse tcp:8779 tcp:8779
if errorlevel 1 (
  echo.
  echo  Phone not found. Plug it in, turn on "USB debugging" on the phone and accept the question it shows.
) else (
  echo.
  echo  Ready. The Bitaqa app connects by itself once it knows this PC.
  echo  First time, or without the app: in Bitaqa Desk choose "USB cable" and scan the QR code.
)
pause
