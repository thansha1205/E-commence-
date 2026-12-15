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
import traceback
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


def _load_analysis_dependencies() -> None:
    """Load modules used by Streamlit pages so PyInstaller includes them."""
    import src.analysis.customers  # noqa: F401
    import src.analysis.delivery  # noqa: F401
    import src.analysis.discounts  # noqa: F401
    import src.analysis.geo  # noqa: F401
    import src.analysis.payments  # noqa: F401
    import src.analysis.products  # noqa: F401
    import src.analysis.returns  # noqa: F401
    import src.analysis.trends  # noqa: F401
    import src.basket  # noqa: F401
    import src.clv  # noqa: F401
    import src.forecast  # noqa: F401
    import src.rfm  # noqa: F401
    import openpyxl  # noqa: F401
    from lifetimes import BetaGeoFitter, GammaGammaFitter  # noqa: F401
    from lifetimes.utils import summary_data_from_transaction_data  # noqa: F401


def _log_file() -> Path:
    """Return a writable per-user log path for windowed startup diagnostics."""
    base = Path(os.environ.get("LOCALAPPDATA", Path.home()))
    log_dir = base / "ECommerceSalesDashboard"
    log_dir.mkdir(parents=True, exist_ok=True)
    return log_dir / "launcher.log"


def _show_error(message: str) -> None:
    """Show a native Windows error dialog when the windowed app cannot start."""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, message, "E-Commerce Dashboard", 0x10)
    except Exception:
        pass


def main() -> None:
    """Run the local dashboard server."""
    root = _bundle_root()
    os.chdir(root)
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))

    log_path = None
    if getattr(sys, "frozen", False) and (sys.stdout is None or sys.stderr is None):
        log_path = _log_file()
        log_stream = log_path.open("a", encoding="utf-8", buffering=1)
        sys.stdout = log_stream
        sys.stderr = log_stream

    try:
        _load_analysis_dependencies()
        preferred_port = int(os.environ.get("ECOMMERCE_DASHBOARD_PORT", "8501"))
        port = _available_port(preferred_port)
        threading.Thread(target=_open_browser, args=(port,), daemon=True).start()

        # Keep Streamlit's setup prompt and usage reporting out of the app flow.
        os.environ["STREAMLIT_SERVER_HEADLESS"] = "true"
        os.environ["STREAMLIT_BROWSER_GATHER_USAGE_STATS"] = "false"

        from streamlit.web import cli as streamlit_cli

        sys.argv = [
            "streamlit", "run", str(root / "dashboard" / "app.py"),
            "--server.address=127.0.0.1",
            f"--server.port={port}",
            "--server.headless=true",
            "--browser.gatherUsageStats=false",
            "--global.developmentMode=false",
        ]
        streamlit_cli.main()
    except BaseException as exc:
        if isinstance(exc, SystemExit) and exc.code in (None, 0):
            return
        details = traceback.format_exc()
        if sys.stderr is not None:
            print(details, file=sys.stderr, flush=True)
        location = str(log_path) if log_path else "the console output"
        _show_error(f"The dashboard could not start. Details are in {location}.")
        raise


if __name__ == "__main__":
    main()
