@echo off
rem Starts n8n in its own window (if it is not running), then the Luna app.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo The app is not installed yet. Follow step 1 of the README first.
  pause
  exit /b 1
)
curl -s -o nul http://127.0.0.1:5678/healthz
if errorlevel 1 (
  set N8N_LISTEN_ADDRESS=127.0.0.1
  start "n8n" cmd /k npx --yes n8n@latest
  echo Starting n8n. This can take a few minutes...
)
:wait
curl -s -o nul http://127.0.0.1:5678/healthz
if errorlevel 1 (
  timeout /t 3 /nobreak >nul
  goto wait
)
".venv\Scripts\python.exe" -m streamlit run app.py
