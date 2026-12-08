@echo off
setlocal
cd /d "%~dp0"
title Build LBody Span Tagger EXE

if not exist ".venv\Scripts\python.exe" (
    echo First run START_APP.bat to create the Python 3.11 environment.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" -m pip install pyinstaller
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onedir --name LBodySpanTagger ^
  --add-data "static;static" ^
  --hidden-import app --hidden-import processor ^
  --collect-all uvicorn --collect-all fastapi --collect-all pikepdf --collect-all pdfplumber ^
  launcher.py

echo.
echo Build finished. Check the dist\LBodySpanTagger folder.
pause
