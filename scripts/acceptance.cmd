@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "ERRORLEVEL="
set "atPython=%SHOGI_AT_PYTHON%"
if not defined atPython set "atPython=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not "%atPython:~1,2%"==":\" goto missing
if /i not "%atPython:~-4%"==".exe" goto missing
if /i not "%atPython:\WindowsApps\=%"=="%atPython%" goto missing
if not exist "%atPython%" goto missing
"%atPython%" -I -S -B "%~dp0acceptance" %*
exit /b %errorlevel%

:missing
echo Set SHOGI_AT_PYTHON to the full path of an installed Python 3.12 python.exe. Store aliases are unsupported. 1>&2
exit /b 3
