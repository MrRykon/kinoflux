"""FastAPI server serving the Kinoflux REST/SSE API, safe HLS proxy, and Studio web UI."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from kinoflux import APP_NAME, __version__
from kinoflux.catalog import discover_catalog, search_catalog
from kinoflux.downloader import (
    DownloadManager,
    clear_history,
    convert_history_entry,
    default_library_dir,
    delete_history_entry,
    get_history_entry,
    get_library_stats,
    inspect_url,
    query_history,
    rename_history_entry,
)
from kinoflux.iptv import (
    add_custom_playlist,
    delete_custom_playlist,
    export_channels_m3u,
    get_all_channels,
    get_iptv_meta,
    is_safe_public_url,
    list_playlists,
    query_channels,
    refresh_iptv_org,
    rewrite_m3u8_urls,
    toggle_favorite,
)
from kinoflux.models import (
    AddonCreateRequest,
    BatchInspectRequest,
    BatchInspectResponse,
    DownloadRequest,
    DownloadStats,
    HealthResponse,
    HistoryEntry,
    InspectRequest,
    InspectResponse,
    JobStatus,
    LibraryConvertRequest,
    LibraryRenameRequest,
    LibraryStats,
    MediaItem,
    PlaybackProgress,
    PlaybackProgressRequest,
    PlayerLaunchRequest,
    PlaylistCreateRequest,
    PlaylistSource,
    StremioAddon,
    UserSettings,
)
from kinoflux.providers import (
    add_stremio_addon,
    detect_engines,
    launch_external_player,
    load_addons,
    remove_stremio_addon,
    resolve_ffmpeg_path,
)

ROOT_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
WEB_DIR = ROOT_DIR / "web"
ICONS_DIR = ROOT_DIR / "packaging" / "icons"
SETTINGS_FILE = Path.home() / ".kinoflux" / "settings.json"
WATCHLIST_FILE = Path.home() / ".kinoflux" / "watchlist.json"
PROGRESS_FILE = Path.home() / ".kinoflux" / "progress.json"

app = FastAPI(
    title="Kinoflux",
    description="Open-source desktop & web studio for discovering, streaming, and downloading movies, TV shows, anime, and live IPTV.",
    version=__version__,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["*"],
)


def _load_settings() -> UserSettings:
    if SETTINGS_FILE.exists():
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            return UserSettings.model_validate(data)
        except (OSError, ValueError):
            pass
    return UserSettings(download_dir=str(default_library_dir()))


def _save_settings(settings: UserSettings) -> None:
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(
        json.dumps(settings.model_dump(mode="json"), indent=2),
        encoding="utf-8",
    )


def _load_watchlist() -> list[MediaItem]:
    if WATCHLIST_FILE.exists():
        try:
            raw = json.loads(WATCHLIST_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                return [MediaItem.model_validate(item) for item in raw]
        except (OSError, ValueError):
            pass
    return []


def _save_watchlist(items: list[MediaItem]) -> None:
    WATCHLIST_FILE.parent.mkdir(parents=True, exist_ok=True)
    WATCHLIST_FILE.write_text(
        json.dumps([item.model_dump(mode="json") for item in items], indent=2),
        encoding="utf-8",
    )


def _load_progress() -> dict[str, PlaybackProgress]:
    if PROGRESS_FILE.exists():
        try:
            raw = json.loads(PROGRESS_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                result: dict[str, PlaybackProgress] = {}
                for k, v in raw.items():
                    try:
                        result[str(k)] = PlaybackProgress.model_validate(v)
                    except ValueError:
                        pass
                return result
        except (OSError, ValueError):
            pass
    return {}


def _save_progress(progress_map: dict[str, PlaybackProgress]) -> None:
    PROGRESS_FILE.parent.mkdir(parents=True, exist_ok=True)
    PROGRESS_FILE.write_text(
        json.dumps({k: v.model_dump(mode="json") for k, v in progress_map.items()}, indent=2),
        encoding="utf-8",
    )


_current_settings: UserSettings = _load_settings()
download_manager = DownloadManager(
    base_dir=Path(_current_settings.download_dir).expanduser()
    if _current_settings.download_dir
    else default_library_dir()
)


# --- Health & Settings ---

@app.get("/api/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    ffmpeg_path, ffmpeg_source = resolve_ffmpeg_path()
    iptv_count = len(get_all_channels(nsfw_filter=_current_settings.nsfw_filter))
    engines = detect_engines(iptv_count=iptv_count)
    ready_count = sum(1 for e in engines if e.available)
    return HealthResponse(
        status="ok",
        app_name=APP_NAME,
        version=__version__,
        ffmpeg_available=ffmpeg_path is not None,
        ffmpeg_source=ffmpeg_source,
        ffmpeg_path=ffmpeg_path,
        yt_dlp_available=any(e.id == "yt-dlp" and e.available for e in engines),
        iptv_channel_count=iptv_count,
        desktop_mode=os.environ.get("KINOFLUX_DESKTOP_MODE") == "1",
        download_dir=str(download_manager.base_dir),
        engines_ready=ready_count,
        engines_total=len(engines),
    )


@app.get("/api/settings", response_model=UserSettings)
async def get_settings() -> UserSettings:
    return _current_settings


@app.post("/api/settings", response_model=UserSettings)
async def update_settings(payload: UserSettings) -> UserSettings:
    global _current_settings
    if not payload.download_dir:
        payload.download_dir = str(default_library_dir())
    _current_settings = payload
    _save_settings(_current_settings)
    download_manager.set_base_dir(Path(_current_settings.download_dir))
    return _current_settings


# --- Catalog Discovery (Movies / TV / Anime) ---

@app.get("/api/catalog/discover", response_model=list[MediaItem])
async def catalog_discover(
    kind: str = Query("all", pattern="^(all|movie|tv|anime)$"),
    page: int = Query(1, ge=1, le=50),
) -> list[MediaItem]:
    return await discover_catalog(kind=kind, page=page, tmdb_api_key=_current_settings.tmdb_api_key)


@app.get("/api/catalog/search", response_model=list[MediaItem])
async def catalog_search(
    q: str = Query(..., min_length=1, max_length=120),
    kind: str = Query("all", pattern="^(all|movie|tv|anime)$"),
) -> list[MediaItem]:
    return await search_catalog(query=q, kind=kind, tmdb_api_key=_current_settings.tmdb_api_key)


# --- Watchlist / Bookmarks ---

@app.get("/api/watchlist", response_model=list[MediaItem])
async def get_watchlist() -> list[MediaItem]:
    return _load_watchlist()


@app.post("/api/watchlist", response_model=MediaItem)
async def upsert_watchlist_item(item: MediaItem) -> MediaItem:
    items = [existing for existing in _load_watchlist() if existing.id != item.id]
    items.insert(0, item)
    _save_watchlist(items)
    return item


@app.delete("/api/watchlist/{item_id}")
async def delete_watchlist_item(item_id: str) -> dict[str, Any]:
    items = _load_watchlist()
    filtered = [existing for existing in items if existing.id != item_id]
    if len(filtered) == len(items):
        raise HTTPException(status_code=404, detail="Watchlist item not found.")
    _save_watchlist(filtered)
    return {"ok": True}


# --- Playback Progress / Continue Watching ---

@app.get("/api/progress", response_model=dict[str, PlaybackProgress])
async def get_progress() -> dict[str, PlaybackProgress]:
    return _load_progress()


@app.post("/api/progress", response_model=PlaybackProgress)
async def save_progress_item(req: PlaybackProgressRequest) -> PlaybackProgress:
    progress_map = _load_progress()
    pct = round(min(100.0, req.position_sec / req.duration_sec * 100.0), 1) if req.duration_sec > 0 else 0.0
    record = PlaybackProgress(
        item_id=req.item_id,
        title=req.title,
        position_sec=req.position_sec,
        duration_sec=req.duration_sec,
        progress_pct=pct,
        kind=req.kind,
        poster=req.poster,
        updated_at=datetime.now(timezone.utc).isoformat(),
    )
    progress_map[req.item_id] = record
    _save_progress(progress_map)
    return record


@app.delete("/api/progress/{item_id}")
async def delete_progress_item(item_id: str) -> dict[str, Any]:
    progress_map = _load_progress()
    if item_id not in progress_map:
        raise HTTPException(status_code=404, detail="Progress entry not found.")
    del progress_map[item_id]
    _save_progress(progress_map)
    return {"ok": True}


# --- Live TV & IPTV ---

@app.get("/api/iptv/channels")
async def iptv_channels(
    q: str = Query(""),
    category: str = Query(""),
    country: str = Query(""),
    favorites_only: bool = Query(False),
    limit: int = Query(120, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    channels, total = query_channels(
        q=q,
        category=category,
        country=country,
        favorites_only=favorites_only,
        limit=limit,
        offset=offset,
        nsfw_filter=_current_settings.nsfw_filter,
    )
    return {
        "total": total,
        "offset": offset,
        "limit": limit,
        "channels": [c.model_dump(mode="json") for c in channels],
    }


@app.get("/api/iptv/meta")
async def iptv_meta() -> dict[str, Any]:
    return get_iptv_meta(nsfw_filter=_current_settings.nsfw_filter)


@app.post("/api/iptv/refresh")
async def iptv_refresh(force: bool = Query(True)) -> dict[str, Any]:
    count = await refresh_iptv_org(force=force)
    return {"ok": True, "iptv_org_channels": count}


@app.get("/api/iptv/playlists", response_model=list[PlaylistSource])
async def iptv_list_playlists() -> list[PlaylistSource]:
    return list_playlists()


@app.post("/api/iptv/playlists", response_model=PlaylistSource)
async def iptv_add_playlist(req: PlaylistCreateRequest) -> PlaylistSource:
    try:
        return await add_custom_playlist(name=req.name, url=req.url, raw_m3u=req.raw_m3u)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Failed to fetch playlist: {exc}") from exc


@app.delete("/api/iptv/playlists/{playlist_id}")
async def iptv_delete_playlist(playlist_id: str) -> dict[str, Any]:
    if not delete_custom_playlist(playlist_id):
        raise HTTPException(status_code=404, detail="Custom playlist not found.")
    return {"ok": True}


@app.post("/api/iptv/favorites/{channel_id}")
async def iptv_toggle_favorite(channel_id: str) -> dict[str, Any]:
    is_fav = toggle_favorite(channel_id)
    return {"channel_id": channel_id, "is_favorite": is_fav}


@app.get("/api/iptv/export.m3u")
async def iptv_export_m3u(
    favorites_only: bool = Query(False),
    category: str = Query(""),
    country: str = Query(""),
    q: str = Query(""),
) -> Response:
    """Export filtered IPTV channels (favorites first) as a downloadable #EXTM3U playlist."""
    channels, _ = query_channels(
        q=q,
        category=category,
        country=country,
        favorites_only=favorites_only,
        limit=10000,
        offset=0,
        nsfw_filter=_current_settings.nsfw_filter,
    )
    m3u_content = export_channels_m3u(channels)
    return Response(
        content=m3u_content,
        media_type="audio/x-mpegurl",
        headers={"Content-Disposition": 'attachment; filename="kinoflux-channels.m3u"'},
    )


@app.get("/api/iptv/proxy")
async def iptv_proxy(url: str = Query(..., min_length=8)) -> Response:
    """SSRF-safe CORS proxy for HLS playlists (.m3u8) and media segments."""
    if not is_safe_public_url(url):
        raise HTTPException(status_code=403, detail="Blocked URL: only public HTTP/HTTPS streams are permitted.")

    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
            resp = await client.get(url, headers={"User-Agent": "Mozilla/5.0 Kinoflux/0.1"})
            resp.raise_for_status()
            content_type = resp.headers.get("content-type", "application/octet-stream")
            final_url = str(resp.url)
            if not is_safe_public_url(final_url):
                raise HTTPException(status_code=403, detail="Blocked redirect target.")

            is_m3u8 = (
                "mpegurl" in content_type.lower()
                or final_url.split("?")[0].lower().endswith(".m3u8")
                or resp.content[:7] == b"#EXTM3U"
            )
            if is_m3u8:
                rewritten = rewrite_m3u8_urls(resp.text, final_url)
                return Response(
                    content=rewritten,
                    media_type="application/vnd.apple.mpegurl",
                    headers={"Cache-Control": "no-store"},
                )
            return Response(
                content=resp.content,
                media_type=content_type,
                headers={"Cache-Control": "max-age=10"},
            )
    except HTTPException:
        raise
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Stream proxy error: {exc}") from exc


# --- Providers, Stremio Addons & External Players ---

@app.get("/api/providers")
async def list_providers() -> dict[str, Any]:
    iptv_count = len(get_all_channels(nsfw_filter=_current_settings.nsfw_filter))
    engines = detect_engines(iptv_count=iptv_count)
    return {
        "engines": [e.model_dump(mode="json") for e in engines],
        "addons": [a.model_dump(mode="json") for a in load_addons()],
    }


@app.get("/api/addons", response_model=list[StremioAddon])
async def get_addons() -> list[StremioAddon]:
    return load_addons()


@app.post("/api/addons", response_model=StremioAddon)
async def create_addon(req: AddonCreateRequest) -> StremioAddon:
    try:
        return await add_stremio_addon(req.manifest_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Could not load addon manifest: {exc}") from exc


@app.delete("/api/addons/{addon_id}")
async def delete_addon(addon_id: str) -> dict[str, Any]:
    if not remove_stremio_addon(addon_id):
        raise HTTPException(status_code=404, detail="Addon not found.")
    return {"ok": True}


@app.post("/api/player/launch")
async def api_launch_player(req: PlayerLaunchRequest) -> dict[str, Any]:
    ok, msg = launch_external_player(req.player, req.stream_url, req.title, req.headers)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"ok": True, "message": msg}


# --- Inspection & Downloads ---

@app.post("/api/inspect", response_model=InspectResponse)
async def api_inspect(req: InspectRequest) -> InspectResponse:
    return await inspect_url(req.url)


@app.post("/api/inspect/batch", response_model=BatchInspectResponse)
async def api_inspect_batch(req: BatchInspectRequest) -> BatchInspectResponse:
    cleaned = [u.strip() for u in req.urls if u.strip()]
    results = await asyncio.gather(*(inspect_url(u) for u in cleaned))
    return BatchInspectResponse(items=list(results))


@app.post("/api/downloads", response_model=JobStatus)
async def start_download(req: DownloadRequest) -> JobStatus:
    if not req.save_dir and _current_settings.download_dir:
        req.save_dir = _current_settings.download_dir
    return download_manager.enqueue(req, start_task=True)


@app.get("/api/downloads", response_model=list[JobStatus])
async def list_downloads() -> list[JobStatus]:
    return download_manager.list_jobs()


@app.get("/api/downloads/stats", response_model=DownloadStats)
async def download_stats() -> DownloadStats:
    return download_manager.get_stats()


@app.post("/api/downloads/retry-failed", response_model=list[JobStatus])
async def retry_failed_downloads() -> list[JobStatus]:
    return download_manager.retry_failed(start_task=True)


@app.post("/api/downloads/clear-completed")
async def clear_completed_downloads() -> dict[str, int]:
    removed = download_manager.clear_completed()
    return {"removed": removed}


@app.post("/api/downloads/{job_id}/retry", response_model=JobStatus)
async def retry_download(job_id: str) -> JobStatus:
    job = download_manager.retry(job_id, start_task=True)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found or request unavailable for retry.")
    return job


@app.get("/api/downloads/{job_id}/events")
async def download_events(job_id: str) -> StreamingResponse:
    job = download_manager.jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Download job not found.")

    async def _event_stream() -> AsyncIterator[str]:
        q = download_manager.subscribe(job_id)
        try:
            yield f"data: {json.dumps(job.model_dump(mode='json'))}\n\n"
            while True:
                if job.status in ("completed", "cancelled", "failed"):
                    yield f"data: {json.dumps(job.model_dump(mode='json'))}\n\n"
                    break
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=15.0)
                    yield f"data: {msg}\n\n"
                    data = json.loads(msg)
                    if data.get("status") in ("completed", "cancelled", "failed"):
                        break
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            download_manager.unsubscribe(job_id, q)

    return StreamingResponse(
        _event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )


@app.post("/api/downloads/{job_id}/cancel")
async def cancel_download(job_id: str) -> dict[str, Any]:
    if not download_manager.cancel(job_id):
        raise HTTPException(status_code=404, detail="Job not found.")
    return {"ok": True}


@app.post("/api/downloads/{job_id}/stop")
async def stop_dvr_download(job_id: str) -> dict[str, Any]:
    if not download_manager.stop_dvr(job_id):
        raise HTTPException(status_code=404, detail="Active DVR job not found.")
    return {"ok": True}


# --- Library & History ---

@app.get("/api/library", response_model=list[HistoryEntry])
async def get_library(
    q: str = Query(""),
    kind: str = Query(""),
) -> list[HistoryEntry]:
    return query_history(q=q, kind=kind)


@app.get("/api/library/stats", response_model=LibraryStats)
async def library_stats() -> LibraryStats:
    return get_library_stats()


@app.post("/api/library/{entry_id}/rename", response_model=HistoryEntry)
async def rename_library_item(entry_id: str, req: LibraryRenameRequest) -> HistoryEntry:
    try:
        return rename_history_entry(entry_id, req.title)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileExistsError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/library/{entry_id}/convert", response_model=HistoryEntry)
async def convert_library_item(entry_id: str, req: LibraryConvertRequest) -> HistoryEntry:
    loop = asyncio.get_running_loop()
    try:
        return await loop.run_in_executor(None, convert_history_entry, entry_id, req.container)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        status_code = 503 if "not available" in str(exc).lower() else 500
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc


@app.delete("/api/library/{entry_id}")
async def delete_library_item(entry_id: str) -> dict[str, Any]:
    if not delete_history_entry(entry_id):
        raise HTTPException(status_code=404, detail="Library entry not found.")
    return {"ok": True}


@app.delete("/api/library")
async def clear_library() -> dict[str, Any]:
    clear_history()
    return {"ok": True}


@app.get("/api/library/{entry_id}/media")
async def stream_library_media(entry_id: str) -> FileResponse:
    entry = get_history_entry(entry_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Library item not found.")
    target = Path(entry.output_path)
    if not target.exists():
        raise HTTPException(status_code=404, detail="Media file no longer exists on disk.")
    return FileResponse(target, filename=target.name)


# --- Static Web Studio ---

if WEB_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")
if ICONS_DIR.exists():
    app.mount("/icons", StaticFiles(directory=str(ICONS_DIR)), name="icons")


@app.get("/")
async def index() -> FileResponse:
    index_file = WEB_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="Kinoflux web UI not found.")
    return FileResponse(index_file)
