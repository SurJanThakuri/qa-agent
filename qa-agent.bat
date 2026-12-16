@echo off
setlocal
cd /d "%~dp0"

where uv >nul 2>nul
if errorlevel 1 (
  echo.
  echo   QA Agent needs uv: https://docs.astral.sh/uv/
  echo   Install it, then run this file again.
  echo.
  pause
  exit /b 1
)

if not exist "frontend\dist\index.html" (
  echo Building the dashboard once. This can take a minute...
  pushd frontend
  call npm install || (popd & pause & exit /b 1)
  call npm run build || (popd & pause & exit /b 1)
  popd
)

set "MODE=%*"
if "%MODE%"=="" set "MODE=--window"

echo.
echo   Starting QA Agent in a desktop window...
echo   Close the window to stop it. Use "qa-agent.bat --browser" for a browser tab instead.
echo.

uv sync --extra desktop --project backend
if errorlevel 1 (
  echo.
  echo   Could not prepare the desktop runtime. See the error above.
  pause
  exit /b 1
)

start "" /min cmd /c "uv run --extra desktop --project backend qa desktop %MODE%"
exit /b 0
