"""Start the bundled Streamlit dashboard and open it in the default browser."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser


def _bundle_root() -> Path:
    """Return the PyInstaller extraction directory or the project directory."""
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent


def _open_browser(port: int) -> None:
    """Open an Edge app window after Streamlit is listening, with browser fallback."""
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as connection:
            connection.settimeout(0.5)
            if connection.connect_ex(("127.0.0.1", port)) == 0:
                url = f"http://127.0.0.1:{port}"
                edge = shutil.which("msedge")
                if not edge:
                    for program_dir in (
                        os.environ.get("PROGRAMFILES(X86)"),
                        os.environ.get("PROGRAMFILES"),
                        os.environ.get("LOCALAPPDATA"),
                    ):
                        if program_dir:
                            candidate = Path(program_dir) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
                            if candidate.is_file():
                                edge = str(candidate)
                                break
                if edge:
                    try:
                        subprocess.Popen([edge, f"--app={url}", "--new-window"])
                        return
                    except OSError:
                        pass
                webbrowser.open(url)
                return
        time.sleep(0.25)


def _available_port(preferred: int) -> int:
    """Use the preferred port when free, otherwise let Windows choose one."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as connection:
        try:
            connection.bind(("127.0.0.1", preferred))
            return preferred
        except OSError:
            connection.bind(("127.0.0.1", 0))
            return int(connection.getsockname()[1])


def main() -> None:
    """Run the local dashboard server."""
    root = _bundle_root()
    os.chdir(root)
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))

    preferred_port = int(os.environ.get("ECOMMERCE_DASHBOARD_PORT", "8501"))
    port = _available_port(preferred_port)
    threading.Thread(target=_open_browser, args=(port,), daemon=True).start()

    from streamlit.web import cli as streamlit_cli

    sys.argv = [
        "streamlit", "run", str(root / "dashboard" / "app.py"),
        "--server.address=127.0.0.1",
        f"--server.port={port}",
        "--server.headless=true",
        "--browser.gatherUsageStats=false",
    ]
    streamlit_cli.main()


if __name__ == "__main__":
    main()
