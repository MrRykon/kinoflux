"""CLI entrypoint for launching the Kinoflux web studio or desktop window."""

from __future__ import annotations

import argparse
import threading
import time
import webbrowser

import uvicorn

from kinoflux import __version__


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="kinoflux",
        description="Kinoflux — Cinema, Anime & Live IPTV Download Studio",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Port to listen on (default: 8765)")
    parser.add_argument("--open", action="store_true", help="Open Kinoflux in your default browser")
    parser.add_argument("--desktop", action="store_true", help="Launch inside a native pywebview desktop window")
    parser.add_argument("--reload", action="store_true", help="Enable auto-reload for development")
    parser.add_argument("--version", action="version", version=f"Kinoflux {__version__}")
    args = parser.parse_args()

    if args.desktop:
        from kinoflux.desktop import main as desktop_main

        desktop_main()
        return

    url = f"http://{args.host}:{args.port}/"
    if args.open:
        def _open_later() -> None:
            time.sleep(0.9)
            webbrowser.open(url)

        threading.Thread(target=_open_later, daemon=True).start()

    print(f"Kinoflux v{__version__} running at {url}")
    uvicorn.run(
        "kinoflux.server:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_level="info",
    )


if __name__ == "__main__":
    main()
