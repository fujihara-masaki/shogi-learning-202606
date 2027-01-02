@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "ERRORLEVEL="
set "atTool=%~dp0acceptance"
set "first=%~1"
set "second=%~2"
set "third=%~3"
set "extra=%~4"
if defined extra goto usage
rem Distinguish an empty quoted argument from an omitted argument.
if not [%4]==[] goto usage
if defined third goto argsChecked
if not [%3]==[] goto usage
:argsChecked
set "atChcp=%SystemRoot%\System32\chcp.com"
set "atFile=%LOCALAPPDATA%\ShogiAT\python.txt"
set "atPython="
set "saved="
if not defined SHOGI_AT_PYTHON call :load
if defined SHOGI_AT_PYTHON if "%first%"=="-SetupPython" call :load
setlocal EnableDelayedExpansion
set "source=SHOGI_AT_PYTHON"
if "!first!"=="-SetupPython" (
    if defined second goto usage
    if defined third goto usage
    goto setup
)
if defined SHOGI_AT_PYTHON (
    set "atPython=!SHOGI_AT_PYTHON!"
) else (
    set "source=python.txt"
    set "atPython=!saved!"
)
if not defined atPython (
    echo No usable Python setting at "!atFile!". 1>&2
    echo If already configured, use a trusted SHOGI_AT_PYTHON with -ShowPython to compare locations before repeating setup. 1>&2
    goto missing
)
if "!first!"=="-ShowPython" (
    if defined second goto usage
    if defined third goto usage
    echo Source: !source!
    echo Launcher file: !atFile!
)
call :check
if errorlevel 1 goto missing
if "!first!"=="-ShowPython" (
    "!atPython!" -I -S -B "!atTool!" -ShowPython
) else if "!first!"=="-SetupFolders" (
    if defined second goto usage
    if defined third goto usage
    "!atPython!" -I -S -B "!atTool!" -SetupFolders
) else if defined third (
    "!atPython!" -I -S -B "!atTool!" "!first!" "!second!" "!third!"
) else (
    "!atPython!" -I -S -B "!atTool!" "!first!" "!second!"
)
set "rc=!errorlevel!"
for %%C in (0 2 3 4 5 6 7 8) do if "!rc!"=="%%C" exit /b %%C
echo Python failed to start or stopped unexpectedly. 1>&2
goto missing

:load
if not "%LOCALAPPDATA:~1,2%"==":\" exit /b
if not exist "%atFile%" exit /b
rem Read one UTF-8 line. Restore the console code page before any prompt.
set "cp="
for /f "tokens=2 delims=:" %%C in ('"%atChcp%"') do set "cp=%%C"
if not defined cp exit /b
"%atChcp%" 65001 >nul || exit /b
for /f "usebackq delims=" %%P in ("%atFile%") do (
    set "saved=%%P"
    goto restore
)
:restore
"%atChcp%" %cp% >nul
exit /b

:setup
set /a count=0
set "atPython=!SHOGI_AT_PYTHON!"
call :offer
set "atPython=!saved!"
call :offer
for %%V in (312 313 314 315) do (
    set "atPython=!LOCALAPPDATA!\Programs\Python\Python%%V\python.exe"
    call :offer
    set "atPython=!ProgramFiles!\Python%%V\python.exe"
    call :offer
)
echo Only choose a trusted installation outside the PR under review.
if !count!==0 echo No candidates found. Enter a trusted project or python.exe path.
set "pick="
set /p "pick=Number or absolute path (no quotes, Enter cancels): "
if not defined pick goto cancel
for /l %%I in (1,1,!count!) do if "!pick!"=="%%I" (
    set "atPython=!candidate%%I!"
    goto probe
)
set "atPython=!pick!"
call :absolute
if errorlevel 1 goto invalidPick
if /i "!pick:~-11!"=="\python.exe" goto probe
if "!pick:~-1!"=="\" set "pick=!pick:~0,-1!"
set /a count=0
set "atPython=!pick!\backend\.venv\Scripts\python.exe"
call :offer
set "atPython=!pick!\.venv\Scripts\python.exe"
call :offer
if !count!==0 (
    echo No trusted-project venv candidates found. 1>&2
    goto missing
)
set "pick="
set /p "pick=Choose one trusted number (Enter cancels): "
if not defined pick goto cancel
for /l %%I in (1,1,!count!) do if "!pick!"=="%%I" (
    set "atPython=!candidate%%I!"
    goto probe
)
goto missing

:offer
if not defined atPython exit /b
call :check >nul 2>&1
if errorlevel 1 exit /b
for /l %%I in (1,1,!count!) do if /i "!atPython!"=="!candidate%%I!" exit /b
set /a count+=1
set "candidate!count!=!atPython!"
echo [!count!] !atPython!
exit /b

:absolute
if "!atPython:~0,1!"=="" exit /b 1
if not "!atPython:~1,2!"==":\" exit /b 1
rem Keep the literal quote out of the IF comparison parsed by cmd.exe.
set "atWithoutQuotes=!atPython:"=!"
if not "!atWithoutQuotes!"=="!atPython!" exit /b 1
if not "!atPython:/=!"=="!atPython!" exit /b 1
if /i not "!atPython:\WindowsApps\=!"=="!atPython!" exit /b 1
exit /b 0

:check
call :absolute
if errorlevel 1 goto invalid
if /i not "!atPython:~-11!"=="\python.exe" goto invalid
if not exist "!atPython!" (
    echo Selected python.exe was not found. 1>&2
    exit /b 1
)
exit /b 0

:probe
call :check
if errorlevel 1 goto missing
"!atPython!" -I -S -B "!atTool!" -SetupPython
set "rc=!errorlevel!"
if "!rc!"=="0" goto verifySetting
if "!rc!"=="7" echo Launcher file: !atFile! 1>&2
for %%C in (2 3 5 7) do if "!rc!"=="%%C" exit /b %%C
echo Could not start the selected Python. 1>&2
goto missing

:verifySetting
rem Store Python can write to a different location from the one visible to cmd.
setlocal DisableDelayedExpansion
set "saved="
call :load
setlocal EnableDelayedExpansion
if /i "!saved!"=="!atPython!" (
    echo Launcher verified: !atFile!
    exit /b 0
)
echo Python saved the setting, but the launcher could not read the same value. 1>&2
echo Launcher file: !atFile! 1>&2
echo Check Store redirection and permissions before repeating setup. 1>&2
exit /b 7

:invalidPick
echo Invalid candidate number or path. Use a full path outside WindowsApps. 1>&2
goto missing

:invalid
echo Use an absolute python.exe path outside WindowsApps. 1>&2
exit /b 1

:cancel
echo Setup cancelled. Settings unchanged.
exit /b 2

:missing
echo Check SHOGI_AT_PYTHON or run .\scripts\acceptance.cmd -SetupPython for Python 3.12+. 1>&2
exit /b 3

:usage
echo Use -PR NUMBER with one optional mode, or -SetupPython or -ShowPython or -SetupFolders alone. 1>&2
exit /b 2
