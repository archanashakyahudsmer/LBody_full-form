@echo off
setlocal
cd /d "%~dp0"
title LBody Span ActualText PDF Tagger
where py >nul 2>nul
if errorlevel 1 (
    echo Python Launcher was not found.
    echo Please install Python 3.11 and enable "Add Python to PATH".
    pause
    exit /b 1
)
py -3.11 launcher.py
if errorlevel 1 (
    echo.
    echo The application stopped with an error.
    pause
)
