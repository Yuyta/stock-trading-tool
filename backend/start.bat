@echo off
cd /d "%~dp0"
echo === TradeAlgo Pro Backend ===
echo.

where uv >nul 2>nul
if errorlevel 1 (
    echo ERROR: uv is not installed. Install it from https://docs.astral.sh/uv/
    pause
    exit /b 1
)

echo [1/2] Syncing backend dependencies...
uv sync --extra test
if errorlevel 1 (
    echo ERROR: Dependency sync failed.
    pause
    exit /b 1
)

echo [2/2] Starting API server...
uv run uvicorn main:app --reload --port 8000
pause
