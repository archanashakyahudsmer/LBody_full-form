WINDOWS DOUBLE-CLICK LAUNCH

1. Extract the complete ZIP to a normal folder (not inside the ZIP).
2. Install Python 3.11 for Windows and enable the Python Launcher (py).
3. Double-click START_APP.bat.
4. The first run creates .venv and installs requirements; it needs internet access.
5. The browser opens at http://127.0.0.1:8000.
6. Keep the black terminal window open while using the app. Press Ctrl+C there to stop.

Optional EXE build:
- First run START_APP.bat once.
- Then double-click BUILD_EXE.bat.
- The PyInstaller output is placed in dist\LBodySpanTagger.
- This build script is provided; a Windows executable is not prebuilt in this ZIP.
