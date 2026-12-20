"""Standalone native desktop window launcher for Kinoflux (pywebview + FastAPI)."""

from __future__ import annotations

import logging
import os
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any, Optional

import uvicorn

from kinoflux import __version__
from kinoflux.providers import launch_external_player as _launch_player

logger = logging.getLogger(__name__)


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_server(port: int, timeout_sec: float = 12.0) -> bool:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.25)
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.08)
    return False


def _open_native_folder(target: Path) -> bool:
    if not target.exists():
        target.mkdir(parents=True, exist_ok=True)
    try:
        if sys.platform == "win32":
            os.startfile(str(target))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(target)])
        else:
            subprocess.Popen(["xdg-open", str(target)])
        return True
    except OSError as exc:
        logger.warning("Could not open folder %s: %s", target, exc)
        return False


class DesktopBridge:
    """JavaScript bridge exposed to the Kinoflux UI inside pywebview."""

    def __init__(self) -> None:
        self._window: Any = None

    def attach_window(self, window: Any) -> None:
        self._window = window

    def get_app_info(self) -> dict[str, Any]:
        return {
            "desktop": True,
            "app": "Kinoflux",
            "version": __version__,
            "platform": sys.platform,
        }

    def choose_download_folder(self) -> Optional[str]:
        if self._window is None:
            return None
        try:
            import webview

            selection = self._window.create_file_dialog(webview.FOLDER_DIALOG)
            if selection and len(selection) > 0:
                return str(selection[0])
        except Exception as exc:  # noqa: BLE001
            logger.warning("Folder dialog failed: %s", exc)
        return None

    def open_folder(self, path: str) -> bool:
        if not path:
            return False
        return _open_native_folder(Path(path).expanduser())

    def reveal_file(self, path: str) -> bool:
        target = Path(path).expanduser()
        if not target.exists():
            return self.open_folder(str(target.parent))
        try:
            if sys.platform == "win32":
                subprocess.Popen(["explorer", "/select,", str(target)])
                return True
            if sys.platform == "darwin":
                subprocess.Popen(["open", "-R", str(target)])
                return True
            return _open_native_folder(target.parent)
        except OSError:
            return _open_native_folder(target.parent)

    def launch_external_player(self, player: str, stream_url: str, title: str = "Kinoflux Stream") -> dict[str, Any]:
        ok, msg = _launch_player(player, stream_url, title)
        return {"ok": ok, "message": msg}


def _start_backend(port: int) -> threading.Thread:
    os.environ["KINOFLUX_DESKTOP_MODE"] = "1"

    def _run() -> None:
        uvicorn.run(
            "kinoflux.server:app",
            host="127.0.0.1",
            port=port,
            log_level="warning",
            access_log=False,
        )

    thread = threading.Thread(target=_run, daemon=True, name="kinoflux-api")
    thread.start()
    return thread


def main() -> None:
    """Launch Kinoflux as a native desktop window (with browser fallback)."""
    port = _find_free_port()
    url = f"http://127.0.0.1:{port}/"
    _start_backend(port)
    _wait_for_server(port)

    try:
        import webview
    except ImportError:
        print(
            "Kinoflux Desktop: pywebview is not installed; opening in your default browser.\n"
            "Install desktop dependencies with: pip install 'kinoflux[desktop]'"
        )
        webbrowser.open(url)
        try:
            while True:
                time.sleep(1.0)
        except KeyboardInterrupt:
            return

    bridge = DesktopBridge()
    icon_dir = Path(__file__).resolve().parent.parent / "packaging" / "icons"
    icon_path = icon_dir / ("kinoflux.ico" if sys.platform == "win32" else "kinoflux.png")

    window = webview.create_window(
        title="Kinoflux — Cinema, Anime & Live TV Studio",
        url=url,
        js_api=bridge,
        width=1320,
        height=860,
        min_size=(920, 640),
        background_color="#0d0f12",
    )
    bridge.attach_window(window)

    start_kwargs: dict[str, Any] = {"private_mode": False}
    if icon_path.exists():
        start_kwargs["icon"] = str(icon_path)
    webview.start(**start_kwargs)


if __name__ == "__main__":
    main()
