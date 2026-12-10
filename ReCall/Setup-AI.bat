@echo off
setlocal
cd /d "%~dp0"
set "OLLAMA_EXE=ollama"
where ollama >nul 2>nul
if errorlevel 1 (
  if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" (
    set "OLLAMA_EXE=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
  ) else (
    echo Install Ollama for Windows from https://ollama.com/download/windows
    echo Then reopen this file. Python 3 is also required to run ReCall.
    pause
    exit /b 1
  )
)
echo One-time setup: download the local vision model, approximately 3.3 GB.
echo Internet is needed for this download. ReCall uses the installed model offline.
echo Make sure the Ollama desktop app is running before continuing.
pause
set "OLLAMA_HOST=127.0.0.1:11434"
"%OLLAMA_EXE%" pull qwen3-vl:4b-instruct
if errorlevel 1 (
  echo Download failed. Open Ollama, check your connection, and try again.
) else (
  echo Setup complete. Run Start-ReCall.bat and open Settings, then Analysis, then Check analysis service.
)
pause
