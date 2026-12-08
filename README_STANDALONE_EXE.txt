STANDALONE WINDOWS EXE BUILD

This project ZIP contains the source and a Windows build script. It does not
contain a precompiled EXE because PyInstaller must build the Windows executable
on Windows.

BUILD (on a Windows 10/11 64-bit computer):
1. Install Python 3.11 (64-bit) from python.org.
2. Extract this ZIP to a normal folder.
3. Double-click BUILD_STANDALONE_EXE.bat.
4. Wait for the build to finish.
5. The standalone executable will be:
   dist\LBodySpanTagger.exe

RUN / DISTRIBUTE:
- Copy only dist\LBodySpanTagger.exe to another compatible Windows 10/11
  64-bit computer.
- Double-click LBodySpanTagger.exe.
- The target computer does NOT need Python, pip, VS Code, or this source ZIP.
- The EXE starts the local web server and opens the browser at
  http://127.0.0.1:8000.
- Keep the console window open while using the app. Press Ctrl+C to stop it.

NOTES:
- Internet is needed on the BUILD computer to install dependencies.
- Internet is not required on the TARGET computer for normal local use.
- Windows SmartScreen or antivirus may warn about an unsigned, self-built EXE.
  Only run/share an EXE built from source you trust.
- Build on Windows; do not build on Linux/macOS for a Windows EXE.
- The EXE is for Windows 10/11 64-bit. Test it on a clean Windows machine
  before distributing it widely.
