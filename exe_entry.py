from __future__ import annotations

import socket
import threading
import time
import webbrowser

import uvicorn
from app import app

HOST = "127.0.0.1"
PORT = 8000
URL = f"http://{HOST}:{PORT}"


def open_browser_when_ready() -> None:
    deadline = time.time() + 60
    while time.time() < deadline:
        try:
            with socket.create_connection((HOST, PORT), timeout=1):
                # Give Uvicorn a moment to finish mounting the app.
                time.sleep(0.7)
                webbrowser.open(URL)
                return
        except OSError:
            time.sleep(0.4)
    print("The application did not become ready. Check the error above.")


def main() -> None:
    print("=" * 60)
    print(" LBody Span ActualText PDF Tagger")
    print("=" * 60)
    print(f"Opening: {URL}")
    print("Keep this window open while using the application.")
    print("Press Ctrl+C in this window to stop the application.")
    threading.Thread(target=open_browser_when_ready, daemon=True).start()
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\\nApplication stopped.")
    except Exception as exc:
        print(f"\\nLAUNCH ERROR: {type(exc).__name__}: {exc}")
        input("\\nPress Enter to close this window...")
