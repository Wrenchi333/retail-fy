@echo off
rem One-click start for Retail-FY on Windows (no Docker): database, API and web app.
title Retail-FY
cd /d "%~dp0"

echo ============================================
echo   Retail-FY - sales, profit and GST
echo ============================================
echo.

if not exist ".env" (echo [!] .env is missing. Copy .env.example to .env and fill it in. & pause & exit /b 1)
if not exist "api\.venv\Scripts\python.exe" (echo [!] API is not installed. See README.md section 2. & pause & exit /b 1)
if not exist "web\node_modules" (echo [!] Web app is not installed. Run: cd web, then npm.cmd install & pause & exit /b 1)

rem --- 1. Database (Postgres on 127.0.0.1:5433, data in .pgdata) ---
echo Starting the database...
api\.venv\Scripts\python.exe api\scripts\local_db.py start || (echo [!] Database did not start - see .pgdata.log & pause & exit /b 1)

rem --- 2. API on 127.0.0.1:8001, settings from .env (comment lines skipped) ---
for /f "usebackq eol=# tokens=1,* delims==" %%a in (".env") do set "%%a=%%b"
set "DATABASE_URL=postgresql+pg8000://retailfy:retailfy@127.0.0.1:5433/retailfy"
netstat -ano | findstr /r /c:"127.0.0.1:8001 .*LISTENING" >nul
if errorlevel 1 (
  start "Retail-FY API" /min cmd /k "cd /d ""%~dp0api"" && .venv\Scripts\python.exe -m alembic upgrade head && .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001"
) else (
  echo API is already running.
)

rem --- 3. Web app on port 3001 ---
set "API_INTERNAL_URL=http://localhost:8001"
netstat -ano | findstr /r /c:":3001 .*LISTENING" >nul
if errorlevel 1 (
  start "Retail-FY web" /min cmd /k "cd /d ""%~dp0web"" && npm.cmd run dev -- -p 3001"
) else (
  echo Web app is already running.
)

echo Waiting for the app to be ready...
for /l %%i in (1,1,60) do (
  curl.exe -s -o nul http://localhost:3001/login && goto ready
  rem ~2 s pause; ping works even without a keyboard-attached console, unlike timeout
  ping -n 3 127.0.0.1 >nul
)
echo [!] The app did not answer within 2 minutes - check the "Retail-FY API" and "Retail-FY web" windows.
pause
exit /b 1

:ready
start "" http://localhost:3001
echo.
echo Retail-FY is running:  http://localhost:3001
echo.
echo To stop it: close the "Retail-FY API" and "Retail-FY web" windows.
echo The database keeps running in the background; to stop it too, run:
echo   api\.venv\Scripts\python.exe api\scripts\local_db.py stop
echo.
pause
