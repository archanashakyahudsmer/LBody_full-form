@echo off
setlocal
cd /d "%~dp0"
title Build Standalone LBody Span Tagger EXE

echo ============================================================
echo  Building standalone Windows EXE
echo ============================================================
echo.

where py >nul 2>nul
if errorlevel 1 (
    echo Python Launcher was not found. Install Python 3.11 first.
    pause
    exit /b 1
)

py -3.11 -c "import sys; print(sys.version)" >nul 2>nul
if errorlevel 1 (
    echo Python 3.11 was not found. Install Python 3.11 first.
    pause
    exit /b 1
)

if not exist ".build_venv\Scripts\python.exe" (
    echo Creating build environment...
    py -3.11 -m venv .build_venv
    if errorlevel 1 goto failed
)

echo Installing application and build dependencies...
".build_venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto failed
".build_venv\Scripts\python.exe" -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto failed

echo.
echo Removing previous build output...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist LBodySpanTagger.spec del /q LBodySpanTagger.spec

echo.
echo Building one-file EXE. This can take several minutes...
".build_venv\Scripts\python.exe" -m PyInstaller ^
  --noconfirm --clean --onefile --console ^
  --name LBodySpanTagger ^
  --add-data "static;static" ^
  --collect-all fastapi ^
  --collect-all starlette ^
  --collect-all uvicorn ^
  --collect-all pikepdf ^
  --collect-all pdfplumber ^
  --collect-all pdfminer ^
  --collect-all multipart ^
  exe_entry.py

if errorlevel 1 goto failed

echo.
echo ============================================================
echo BUILD SUCCESSFUL
echo EXE: dist\LBodySpanTagger.exe
echo ============================================================
echo.
echo Copy LBodySpanTagger.exe to the target Windows 10/11 64-bit PC.
echo No Python installation is required on the target PC.
echo The first launch may take longer while the EXE extracts itself.
pause
exit /b 0

:failed
echo.
echo BUILD FAILED. Read the error messages above.
pause
exit /b 1
