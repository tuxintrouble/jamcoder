@echo off
rem Installs JamCoder from this folder (Windows, double-click). See INSTALL.txt.
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 scripts\install.py %*
) else (
    where python >nul 2>nul
    if errorlevel 1 (
        echo Python was not found. Install Renardo first: https://renardo.org
    ) else (
        python scripts\install.py %*
    )
)
echo.
pause
