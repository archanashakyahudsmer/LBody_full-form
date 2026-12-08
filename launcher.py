from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
VENV_DIR = APP_DIR / ".venv"
PYTHON = VENV_DIR / "Scripts" / "python.exe"
URL = "http://127.0.0.1:8000"


def run(command: list[str], *, check: bool = True) -> subprocess.CompletedProcess:
    print("\n>", " ".join(str(x) for x in command), flush=True)
    return subprocess.run(command, cwd=APP_DIR, check=check)


def find_python311() -> str:
    py_launcher = shutil.which("py")
    if py_launcher:
        result = subprocess.run(
            [py_launcher, "-3.11", "-c", "import sys; print(sys.executable)"],
            capture_output=True, text=True
        )
        if result.returncode == 0:
            return result.stdout.strip()
    for candidate in ("python3.11", "python"):
        exe = shutil.which(candidate)
        if exe:
            result = subprocess.run(
                [exe, "-c", "import sys; print(sys.version_info[:2])"],
                capture_output=True, text=True
            )
            if result.returncode == 0 and "(3, 11)" in result.stdout:
                return exe
    raise RuntimeError(
        "Python 3.11 was not found.\n"
        "Install Python 3.11 from https://www.python.org/downloads/ "
        "and enable the Python Launcher, then double-click START_APP.bat again."
    )


def wait_for_server(process: subprocess.Popen, timeout: int = 45) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if process.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(URL + "/health", timeout=1) as response:
                if response.status == 200:
                    return True
        except Exception:
            time.sleep(0.5)
    return False


def main() -> int:
    print("=" * 62)
    print(" LBody Span ActualText PDF Tagger - Windows Launcher")
    print("=" * 62)

    if not (APP_DIR / "app.py").exists():
        raise RuntimeError("app.py was not found. Keep launcher.py beside app.py.")

    if not PYTHON.exists():
        print("\nCreating Python 3.11 virtual environment...")
        base_python = find_python311()
        run([base_python, "-m", "venv", str(VENV_DIR)])

    print("\nInstalling/checking project dependencies...")
    run([str(PYTHON), "-m", "pip", "install", "--upgrade", "pip"])
    run([str(PYTHON), "-m", "pip", "install", "-r", "requirements.txt"])

    print("\nStarting local web application...")
    process = subprocess.Popen(
        [str(PYTHON), "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=APP_DIR
    )

    if wait_for_server(process):
        print(f"\nApplication is ready: {URL}")
        print("Keep this window open while using the application.")
        webbrowser.open(URL)
        try:
            process.wait()
        except KeyboardInterrupt:
            print("\nStopping application...")
            process.terminate()
            process.wait(timeout=10)
        return 0

    if process.poll() is None:
        process.terminate()
    raise RuntimeError(
        "The server did not become ready. Read the error messages above. "
        "Check that port 8000 is not already in use."
    )


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"\nLAUNCH ERROR: {exc}")
        input("\nPress Enter to close this window...")
        raise SystemExit(1)
