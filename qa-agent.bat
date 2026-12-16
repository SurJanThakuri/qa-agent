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

echo.
echo   Starting QA Agent (local desktop mode)...
echo   The dashboard opens in your browser. Close this window to stop.
echo.
uv run --project backend qa desktop
pause
