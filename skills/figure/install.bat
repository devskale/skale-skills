@echo off
setlocal
set SKILL_DIR=%~dp0

set BIN_DIR=%USERPROFILE%\.local\bin
if not exist "%BIN_DIR%" mkdir "%BIN_DIR%"

echo Installing figure skill...
if exist "%BIN_DIR%\figure.bat" del "%BIN_DIR%\figure.bat"
echo @echo off > "%BIN_DIR%\figure.bat"
echo call "%SKILL_DIR%figure" %%* >> "%BIN_DIR%\figure.bat"

echo.
echo ✓ Installation complete!
echo.
echo Usage:
echo   figure my-figure.fig.mjs      build SVG + PNG
echo   figure --help                 all commands
echo.
echo Requires: bash and Node 18+.
endlocal
