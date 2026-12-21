@echo off
rem tts-prep Windows installer
set SKILL_DIR=%~dp0
set BIN_DIR=%USERPROFILE%\.local\bin
set SYMLINK=%BIN_DIR%\tts-prep.bat

if not exist "%BIN_DIR%" mkdir "%BIN_DIR%"

echo Creating launcher at %SYMLINK%
echo @echo off> "%SYMLINK%"
echo bash "%SKILL_DIR%tts-prep" %%*>> "%SYMLINK%"

echo.
echo ✓ Installation complete!
echo.
echo Usage:
echo   fetch-url "https://news.ycombinator.com/" ^| tts-prep --lang de --speak
echo   tts-prep --topic "Relativitätstheorie" --length lang --speak
echo.
echo Update:
echo   tts-prep --update
