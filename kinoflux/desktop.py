"""Standalone native desktop window launcher for Kinoflux (pywebview + FastAPI)."""

from __future__ import annotations

import ctypes
import json
import logging
import multiprocessing
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any, Optional

import uvicorn

from kinoflux import __version__
from kinoflux.providers import launch_external_player as _launch_player

logger = logging.getLogger(__name__)


def _ensure_std_streams() -> None:
    """Provide devnull streams with valid fileno() in console=False frozen GUI builds."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115


def _log_dir() -> Path:
    try:
        from platformdirs import user_log_dir

        return Path(user_log_dir("Kinoflux", "MrRykon"))
    except Exception:  # noqa: BLE001
        return Path.home() / ".kinoflux" / "logs"


def _webview_cache_dir() -> Path:
    try:
        from platformdirs import user_cache_dir

        return Path(user_cache_dir("Kinoflux", "MrRykon")) / "webview"
    except Exception:  # noqa: BLE001
        return Path.home() / ".kinoflux" / "cache" / "webview"


def _configure_desktop_logging() -> Path:
    """Attach a persistent log file so frozen GUI startup issues are diagnosable."""
    log_dir = _log_dir()
    log_file = log_dir / "desktop.log"
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        root_logger = logging.getLogger()
        already_attached = any(
            isinstance(h, logging.FileHandler)
            and Path(getattr(h, "baseFilename", "")) == log_file
            for h in root_logger.handlers
        )
        if not already_attached:
            handler = logging.FileHandler(log_file, encoding="utf-8")
            handler.setFormatter(
                logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
            )
            root_logger.addHandler(handler)
            if root_logger.level == logging.NOTSET or root_logger.level > logging.INFO:
                root_logger.setLevel(logging.INFO)
    except OSError:
        pass
    return log_file


def _set_windows_app_id() -> None:
    """Set explicit AppUserModelID so the Windows taskbar displays Kinoflux's icon."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(  # type: ignore[attr-defined]
            "MrRykon.Kinoflux.Studio"
        )
    except Exception as exc:  # noqa: BLE001
        logger.debug("Could not set Windows AppUserModelID: %s", exc)


def _bundle_root() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


def _resolve_icon_path() -> Path:
    icon_dir = _bundle_root() / "packaging" / "icons"
    return icon_dir / ("kinoflux.ico" if sys.platform == "win32" else "kinoflux.png")


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_server(
    port: int,
    error_box: Optional[list[BaseException]] = None,
    timeout_sec: float = 25.0,
) -> bool:
    deadline = time.monotonic() + timeout_sec
    health_url = f"http://127.0.0.1:{port}/api/health"
    while time.monotonic() < deadline:
        if error_box:
            return False
        try:
            with urllib.request.urlopen(health_url, timeout=1.0) as resp:
                if resp.status == 200:
                    return True
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.1)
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

            folder_mode = (
                webview.FileDialog.FOLDER
                if hasattr(webview, "FileDialog")
                else webview.FOLDER_DIALOG
            )
            selection = self._window.create_file_dialog(folder_mode)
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


def _start_backend(port: int) -> tuple[threading.Thread, list[BaseException]]:
    os.environ["KINOFLUX_DESKTOP_MODE"] = "1"
    error_box: list[BaseException] = []

    def _run() -> None:
        try:
            import kinoflux.server

            config = uvicorn.Config(
                kinoflux.server.app,
                host="127.0.0.1",
                port=port,
                log_level="warning",
                access_log=False,
            )
            server = uvicorn.Server(config)
            server.run()
        except BaseException as exc:  # noqa: BLE001
            logger.exception("Kinoflux backend crashed during startup")
            error_box.append(exc)

    thread = threading.Thread(target=_run, daemon=True, name="kinoflux-api")
    thread.start()
    return thread, error_box


def _run_smoke_test() -> int:
    """Verify frozen desktop bundle assets, FFmpeg, certifi, yt-dlp, and FastAPI app."""
    report: dict[str, Any] = {
        "version": __version__,
        "platform": sys.platform,
        "frozen": bool(getattr(sys, "frozen", False)),
    }
    try:
        import certifi
        import yt_dlp

        import kinoflux.server
        from kinoflux.iptv import get_all_channels
        from kinoflux.providers import resolve_ffmpeg_path

        root = _bundle_root()
        index_html = root / "web" / "index.html"
        if not index_html.is_file():
            raise RuntimeError(f"Bundled UI missing: {index_html}")

        icon_path = _resolve_icon_path()
        if not icon_path.is_file():
            raise RuntimeError(f"Bundled icon missing: {icon_path}")

        ffmpeg_path, ffmpeg_source = resolve_ffmpeg_path()
        if not ffmpeg_path or not Path(ffmpeg_path).is_file():
            raise RuntimeError(f"FFmpeg binary missing (source={ffmpeg_source})")
        report["ffmpeg_source"] = ffmpeg_source

        ca_bundle = Path(certifi.where())
        if not ca_bundle.is_file():
            raise RuntimeError(f"certifi CA bundle missing: {ca_bundle}")

        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True}):
            pass

        channels = get_all_channels()
        if not channels:
            raise RuntimeError("Featured IPTV channels failed to load")
        report["featured_channels"] = len(channels)
        report["routes"] = len(kinoflux.server.app.routes)
        report["ok"] = True
        print(json.dumps(report), flush=True)
        return 0
    except Exception as exc:  # noqa: BLE001
        logger.exception("Desktop smoke test failed")
        report["ok"] = False
        report["error"] = str(exc)
        print(json.dumps(report), flush=True)
        return 1


def _run_browser_fallback(url: str) -> None:
    webbrowser.open(url)
    try:
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        return


def main() -> None:
    """Launch Kinoflux as a native desktop window (with browser fallback)."""
    _ensure_std_streams()
    log_file = _configure_desktop_logging()
    if "--smoke-test" in sys.argv:
        sys.exit(_run_smoke_test())

    _set_windows_app_id()
    port = _find_free_port()
    url = f"http://127.0.0.1:{port}/"
    _, error_box = _start_backend(port)
    ready = _wait_for_server(port, error_box=error_box, timeout_sec=25.0)
    if not ready:
        err_msg = f"Backend failed to start (see {log_file})"
        if error_box:
            err_msg = f"{err_msg}: {error_box[0]}"
        logger.error(err_msg)
        if sys.platform == "win32":
            try:
                ctypes.windll.user32.MessageBoxW(0, err_msg, "Kinoflux Startup Error", 0x10)  # type: ignore[attr-defined]
            except Exception:  # noqa: BLE001
                pass
        sys.exit(1)

    icon_path = _resolve_icon_path()
    try:
        import webview
    except ImportError:
        logger.warning("pywebview unavailable; falling back to default browser.")
        _run_browser_fallback(url)
        return

    try:
        bridge = DesktopBridge()
        webview_cache = _webview_cache_dir()
        webview_cache.mkdir(parents=True, exist_ok=True)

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

        start_kwargs: dict[str, Any] = {
            "private_mode": False,
            "storage_path": str(webview_cache),
        }
        if icon_path.exists():
            start_kwargs["icon"] = str(icon_path)
        webview.start(**start_kwargs)
    except Exception:  # noqa: BLE001
        logger.exception("Native WebView failed; opening Kinoflux in default browser.")
        _run_browser_fallback(url)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
