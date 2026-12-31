@echo off
setlocal enabledelayedexpansion

:: ── Resolve skill directory ──
set "SKILL_DIR=%~dp0"
:: Remove trailing backslash
if "%SKILL_DIR:~-1%"=="\" set "SKILL_DIR=%SKILL_DIR:~0,-1%"
cd /d "%SKILL_DIR%"

echo Installing skillbert skill...
echo   Skill dir: %SKILL_DIR%

:: ── 1. Ensure uv is available ──
where uv >nul 2>&1
if errorlevel 1 (
    echo   uv not found. Installing...
    powershell -ExecutionPolicy ByPass -NoProfile -Command "irm https://astral.sh/uv/install.ps1 | iex"
    :: Add to PATH for this session
    set "PATH=%USERPROFILE%\.local\bin;%USERPROFILE%\.cargo\bin;%PATH%"
    where uv >nul 2>&1
    if errorlevel 1 (
        echo X uv not found in PATH after install. Restart your terminal and retry.
        exit /b 1
    )
)

:: ── 2. Create global launcher ──
:: skillbert.py carries its dependencies as inline script metadata; uv keeps the
:: script environment in its own cache, so there is nothing to sync here.
set "BIN_DIR=%USERPROFILE%\.local\bin"
set "LAUNCHER=%BIN_DIR%\skillbert.bat"
if not exist "%BIN_DIR%" mkdir "%BIN_DIR%"

> "%LAUNCHER%" (
    echo @echo off
    echo uv run --no-project "%SKILL_DIR%\scripts\skillbert.py" %%*
)
echo   Created launcher: %LAUNCHER% -^> %SKILL_DIR%\scripts\skillbert.py

:: ── 2b. Create bash launcher (for git-bash users) ──
set "BASH_LAUNCHER=%BIN_DIR%\skillbert"
powershell -NoProfile -Command "$q=[char]34; $n=[char]10; $d=$env:SKILL_DIR.Replace('\','/'); [IO.File]::WriteAllText($env:BASH_LAUNCHER, '#'+[char]33+'/usr/bin/env bash'+$n+'exec bash '+$q+$d+'/skillbert'+$q+' '+$q+'$@'+$q+$n)"
if exist "%BASH_LAUNCHER%" (
    echo   Created bash launcher: %BASH_LAUNCHER%
) else (
    echo   ! Could not create bash launcher; skillbert will only be available in CMD.
)

:: ── 3. Verify installation ──
echo   Verifying...
call "%LAUNCHER%" --help >nul 2>&1
if not errorlevel 1 (
    echo   + skillbert works
) else (
    echo   ! skillbert installed but verification failed. Try running manually:
    echo     %LAUNCHER% --help
)

:: ── 4. Write update timestamp ──
powershell -NoProfile -Command "[int]([DateTimeOffset]::UtcNow.ToUnixTimeSeconds())" > "%SKILL_DIR%\.last-update"

echo.
echo + Installation complete!
echo.
echo Usage:
echo   skillbert list                       # all skills with state
echo   skillbert audit                      # one-page summary
echo   skillbert enable^|disable <name>
echo.
echo Update (git-bash; in CMD run git pull in the repo):
echo   skillbert --update
echo   skillbert --selfcheck
