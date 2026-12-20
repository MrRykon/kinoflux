"""Pluggable provider registry, CLI ecosystem bridges, Stremio addons, and external player launcher."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

import httpx

from kinoflux.models import EngineInfo, StremioAddon

CONFIG_DIR = Path.home() / ".kinoflux"
ADDONS_FILE = CONFIG_DIR / "addons.json"


def resolve_ffmpeg_path() -> tuple[Optional[str], str]:
    """Locate bundled imageio-ffmpeg binary first, then fall back to system PATH."""
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            return str(exe), "bundled"
    except Exception:  # noqa: BLE001
        pass

    sys_ffmpeg = shutil.which("ffmpeg")
    if sys_ffmpeg:
        return sys_ffmpeg, "system"
    return None, "missing"


def _module_version(module_name: str) -> Optional[str]:
    try:
        mod = __import__(module_name)
        ver = getattr(mod, "__version__", None)
        if ver is None:
            sub = __import__(f"{module_name}.version", fromlist=["__version__"])
            ver = getattr(sub, "__version__", None)
        return str(ver) if ver else "installed"
    except Exception:  # noqa: BLE001
        return None


def _binary_version(cmd: str) -> tuple[bool, Optional[str]]:
    path = shutil.which(cmd)
    if not path:
        return False, None
    return True, path


def detect_engines(iptv_count: int = 0) -> list[EngineInfo]:
    ffmpeg_path, ffmpeg_source = resolve_ffmpeg_path()
    ytdlp_ver = _module_version("yt_dlp")
    nm3u8_ok, nm3u8_path = _binary_version("N_m3u8DL-RE")
    anicli_ok, anicli_path = _binary_version("ani-cli")
    freeflix_ok, freeflix_path = _binary_version("freeflix")
    moviebox_ok, moviebox_path = _binary_version("moviebox-tui")
    mpv_ok, mpv_path = _binary_version("mpv")
    vlc_ok, vlc_path = _binary_version("vlc")
    iina_ok, iina_path = _binary_version("iina")

    return [
        # Core built-ins
        EngineInfo(
            id="ffmpeg",
            name="FFmpeg",
            role="Remuxing, Live DVR recording, subtitle embedding & transcoding",
            category="core",
            available=ffmpeg_path is not None,
            version=ffmpeg_source if ffmpeg_path else None,
            source=ffmpeg_path,
            repo_url="https://ffmpeg.org/",
            install_hint="Bundled via imageio-ffmpeg or install system ffmpeg.",
        ),
        EngineInfo(
            id="yt-dlp",
            name="yt-dlp",
            role="Multi-site video, playlist, HLS/DASH & subtitle extraction",
            category="core",
            available=ytdlp_ver is not None,
            version=ytdlp_ver,
            source="Python package",
            repo_url="https://github.com/yt-dlp/yt-dlp",
            install_hint="pip install -U yt-dlp",
        ),
        EngineInfo(
            id="iptv-org",
            name="iptv-org Directory",
            role=f"Public global Live TV catalog ({iptv_count:,} channels indexed)",
            category="core",
            available=True,
            version="live API",
            source="iptv-org.github.io/api",
            repo_url="https://github.com/iptv-org/iptv",
        ),
        EngineInfo(
            id="anilist",
            name="AniList GraphQL",
            role="Zero-key Anime discovery, covers, scores & trailers (streambert pattern)",
            category="core",
            available=True,
            version="v2 GraphQL",
            source="graphql.anilist.co",
            repo_url="https://github.com/truelockmc/streambert",
        ),
        EngineInfo(
            id="tvmaze",
            name="TVMaze & Open Cinema",
            role="Zero-key TV shows & public-domain movies (optional TMDB key in Settings)",
            category="core",
            available=True,
            version="REST API",
            source="api.tvmaze.com + archive.org",
            repo_url="https://www.tvmaze.com/api",
        ),
        # Ecosystem CLI Bridges
        EngineInfo(
            id="n-m3u8dl-re",
            name="N_m3u8DL-RE (VibraVid)",
            role="High-speed multithreaded HLS/DASH/ISM downloader bridge",
            category="bridge",
            available=nm3u8_ok,
            source=nm3u8_path,
            repo_url="https://github.com/AstraeLabs/VibraVid",
            install_hint="Place N_m3u8DL-RE binary on PATH for turbo HLS/DASH downloads.",
        ),
        EngineInfo(
            id="ani-cli",
            name="ani-cli",
            role="Terminal anime browsing & playback bridge",
            category="bridge",
            available=anicli_ok,
            source=anicli_path,
            repo_url="https://github.com/pystardust/ani-cli",
            install_hint="Install via Homebrew/Scoop/package manager (ani-cli).",
        ),
        EngineInfo(
            id="freeflix-cli",
            name="freeflix-cli",
            role="Multi-source movies, series & anime CLI ecosystem reference",
            category="bridge",
            available=freeflix_ok,
            source=freeflix_path,
            repo_url="https://github.com/freedy237/freeflix-cli",
            install_hint="pip install freeflix-cli",
        ),
        EngineInfo(
            id="moviebox-tui",
            name="MovieBox-Tui",
            role="Stremio addon & external player forwarding inspiration (Rust TUI)",
            category="bridge",
            available=moviebox_ok,
            source=moviebox_path,
            repo_url="https://github.com/mesamirh/MovieBox-Tui",
            install_hint="brew install mesamirh/moviebox-tui/moviebox-tui",
        ),
        # External local media players
        EngineInfo(
            id="mpv",
            name="mpv",
            role="Low-latency hardware-accelerated external player with header forwarding",
            category="player",
            available=mpv_ok,
            source=mpv_path,
            repo_url="https://mpv.io/",
            install_hint="Install mpv to launch live streams & downloads natively.",
        ),
        EngineInfo(
            id="vlc",
            name="VLC Media Player",
            role="Universal external media & IPTV network stream player",
            category="player",
            available=vlc_ok,
            source=vlc_path,
            repo_url="https://www.videolan.org/vlc/",
            install_hint="Install VLC for one-click external playback.",
        ),
        EngineInfo(
            id="iina",
            name="IINA (macOS)",
            role="Modern macOS native mpv-based cinema player",
            category="player",
            available=iina_ok,
            source=iina_path,
            repo_url="https://iina.io/",
            install_hint="brew install --cask iina (macOS).",
        ),
    ]


# --- Stremio Addon Manager ---

def load_addons() -> list[StremioAddon]:
    if ADDONS_FILE.exists():
        try:
            data = json.loads(ADDONS_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [StremioAddon.model_validate(a) for a in data]
        except (OSError, ValueError):
            pass
    return []


def _save_addons(addons: list[StremioAddon]) -> None:
    ADDONS_FILE.parent.mkdir(parents=True, exist_ok=True)
    ADDONS_FILE.write_text(
        json.dumps([a.model_dump(mode="json") for a in addons], indent=2),
        encoding="utf-8",
    )


async def add_stremio_addon(manifest_url: str) -> StremioAddon:
    raw = manifest_url.strip()
    if raw.startswith("stremio://"):
        raw = "https://" + raw[len("stremio://") :]
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Addon manifest URL must start with http://, https://, or stremio://")
    if not raw.endswith("manifest.json"):
        raw = raw.rstrip("/") + "/manifest.json"

    async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
        resp = await client.get(raw)
        resp.raise_for_status()
        manifest = resp.json()

    if not isinstance(manifest, dict) or not manifest.get("name"):
        raise ValueError("Invalid Stremio addon manifest: missing 'name' field.")

    addon = StremioAddon(
        id=str(manifest.get("id") or f"addon-{uuid.uuid4().hex[:8]}"),
        name=str(manifest.get("name")),
        manifest_url=raw,
        description=str(manifest.get("description") or ""),
        types=[str(t) for t in (manifest.get("types") or [])],
        version=str(manifest.get("version") or "") or None,
        enabled=True,
    )
    addons = [a for a in load_addons() if a.manifest_url != raw]
    addons.append(addon)
    _save_addons(addons)
    return addon


def remove_stremio_addon(addon_id: str) -> bool:
    addons = load_addons()
    filtered = [a for a in addons if a.id != addon_id]
    if len(filtered) == len(addons):
        return False
    _save_addons(filtered)
    return True


def launch_external_player(
    player: str,
    stream_url: str,
    title: str = "Kinoflux Stream",
    headers: Optional[dict[str, str]] = None,
) -> tuple[bool, str]:
    """Launch mpv, VLC, or IINA with optional HTTP header forwarding."""
    headers = headers or {}
    parsed = urlparse(stream_url)
    if parsed.scheme not in ("http", "https") and not Path(stream_url).exists():
        return False, "Invalid stream URL or file path."

    exe = shutil.which(player)
    if not exe:
        return False, f"{player} is not installed or not on PATH."

    if player == "mpv":
        cmd = [exe, f"--force-media-title={title}"]
        if headers.get("User-Agent"):
            cmd.append(f"--user-agent={headers['User-Agent']}")
        if headers.get("Referer"):
            cmd.append(f"--referrer={headers['Referer']}")
        cmd.append(stream_url)
    elif player == "vlc":
        cmd = [exe, f"--meta-title={title}"]
        if headers.get("User-Agent"):
            cmd.append(f":http-user-agent={headers['User-Agent']}")
        if headers.get("Referer"):
            cmd.append(f":http-referrer={headers['Referer']}")
        cmd.append(stream_url)
    elif player == "iina":
        cmd = [exe, "--no-stdin", stream_url]
    else:
        return False, f"Unsupported player: {player}"

    try:
        kwargs: dict[str, Any] = {
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if sys.platform != "win32":
            kwargs["start_new_session"] = True
        subprocess.Popen(cmd, **kwargs)
        return True, f"Launched {player} for {title}."
    except OSError as exc:
        return False, f"Failed to launch {player}: {exc}"
