"""Universal video, HLS/DASH stream, and Live IPTV DVR download engine."""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

import httpx

from kinoflux.models import (
    ConvertContainer,
    DownloadRequest,
    DownloadStats,
    HistoryEntry,
    InspectResponse,
    JobStatus,
    LibraryStats,
    StreamFormatInfo,
)
from kinoflux.providers import resolve_ffmpeg_path

CONFIG_DIR = Path.home() / ".kinoflux"
HISTORY_FILE = CONFIG_DIR / "history.json"
_INVALID_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_MULTISPACE_RE = re.compile(r"\s+")
_STREAM_INF_RE = re.compile(r"([A-Z0-9-]+)=([^,\n]+)")


def default_library_dir() -> Path:
    env_dir = os.environ.get("KINOFLUX_DOWNLOAD_DIR")
    if env_dir:
        return Path(env_dir).expanduser()
    videos = Path.home() / "Videos" / "Kinoflux"
    return videos


def sanitize_filename(name: str, max_len: int = 120) -> str:
    cleaned = _INVALID_CHARS_RE.sub("", name).strip()
    cleaned = _MULTISPACE_RE.sub(" ", cleaned)
    cleaned = cleaned.strip(". ")
    return (cleaned or "kinoflux-media")[:max_len]


def classify_source(url: str) -> str:
    """Classify a media URL into hls, dash, direct, or ytdlp."""
    parsed = urlparse(url.strip())
    path_lower = parsed.path.lower()
    if path_lower.endswith(".m3u8") or "format=m3u8" in parsed.query.lower():
        return "hls"
    if path_lower.endswith(".mpd"):
        return "dash"
    if path_lower.endswith((".mp4", ".mkv", ".webm", ".mov", ".m4v", ".ts", ".avi")):
        return "direct"
    return "ytdlp"


def parse_m3u8_variants(manifest_text: str) -> list[StreamFormatInfo]:
    """Extract HLS variant stream qualities and bandwidths from a master .m3u8 playlist."""
    formats: list[StreamFormatInfo] = []
    lines = manifest_text.splitlines()
    for idx, raw_line in enumerate(lines):
        line = raw_line.strip()
        if not line.startswith("#EXT-X-STREAM-INF:"):
            continue
        attrs: dict[str, str] = {}
        for k, v in _STREAM_INF_RE.findall(line[len("#EXT-X-STREAM-INF:") :]):
            attrs[k] = v.strip('"')
        res = attrs.get("RESOLUTION")
        bw = attrs.get("BANDWIDTH")
        codecs = attrs.get("CODECS", "")
        bw_int = int(bw) if bw and bw.isdigit() else None
        note_parts = []
        if res:
            note_parts.append(res)
        if bw_int:
            note_parts.append(f"{bw_int / 1_000_000:.1f} Mbps")
        formats.append(
            StreamFormatInfo(
                format_id=f"hls-{idx}",
                resolution=res,
                ext="mp4",
                vcodec=codecs.split(",")[0] if codecs else None,
                bandwidth=bw_int,
                note=" · ".join(note_parts) or "HLS variant",
            )
        )
    formats.sort(key=lambda f: f.bandwidth or 0, reverse=True)
    return formats


def _format_duration(seconds: Optional[float | int]) -> Optional[str]:
    if not seconds or seconds <= 0:
        return None
    sec = int(seconds)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h {m:02d}m {s:02d}s"
    return f"{m}m {s:02d}s"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


async def inspect_url(url: str) -> InspectResponse:
    """Probe metadata, available qualities, and subtitles for a URL."""
    clean_url = url.strip()
    source_type = classify_source(clean_url)
    has_nm3u8 = shutil.which("N_m3u8DL-RE") is not None

    if source_type == "hls":
        title = urlparse(clean_url).path.rsplit("/", 1)[-1].replace(".m3u8", "") or "HLS Stream"
        formats: list[StreamFormatInfo] = []
        is_live = True
        try:
            async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
                resp = await client.get(clean_url, headers={"User-Agent": "Kinoflux/0.1"})
                if resp.status_code == 200 and "#EXTM3U" in resp.text:
                    formats = parse_m3u8_variants(resp.text)
                    is_live = "#EXT-X-ENDLIST" not in resp.text
        except Exception as exc:  # noqa: BLE001
            return InspectResponse(
                url=clean_url,
                source_type="hls",
                title=title,
                kind="live",
                is_live=True,
                suggested_engine="N_m3u8DL-RE" if has_nm3u8 else "ffmpeg",
                error=str(exc),
            )
        return InspectResponse(
            url=clean_url,
            source_type="hls",
            title=title.replace("_", " ").replace("-", " ").strip().title() or "HLS Stream",
            kind="live" if is_live else "direct",
            is_live=is_live,
            formats=formats,
            suggested_engine="N_m3u8DL-RE" if has_nm3u8 else ("ffmpeg" if is_live else "yt-dlp"),
        )

    if source_type == "direct":
        filename = urlparse(clean_url).path.rsplit("/", 1)[-1] or "Direct Video"
        stem = filename.rsplit(".", 1)[0]
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "mp4"
        size_bytes: Optional[int] = None
        try:
            async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
                head = await client.head(clean_url)
                cl = head.headers.get("content-length")
                if cl and cl.isdigit():
                    size_bytes = int(cl)
        except Exception:  # noqa: BLE001
            pass
        return InspectResponse(
            url=clean_url,
            source_type="direct",
            title=stem.replace("_", " ").replace(".", " ").strip() or "Direct Video",
            kind="movie",
            formats=[
                StreamFormatInfo(
                    format_id="direct",
                    ext=ext,
                    filesize=size_bytes,
                    note="Direct HTTP stream",
                )
            ],
            suggested_engine="ffmpeg",
        )

    if source_type == "dash":
        title = urlparse(clean_url).path.rsplit("/", 1)[-1].replace(".mpd", "") or "DASH Stream"
        return InspectResponse(
            url=clean_url,
            source_type="dash",
            title=title.replace("_", " ").strip().title(),
            kind="direct",
            suggested_engine="N_m3u8DL-RE" if has_nm3u8 else "yt-dlp",
        )

    # Probe with yt-dlp in worker thread
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _probe_with_ytdlp, clean_url)


def _probe_with_ytdlp(url: str) -> InspectResponse:
    try:
        import yt_dlp

        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "extract_flat": False,
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if not info:
                raise ValueError("No metadata returned for URL.")
            formats: list[StreamFormatInfo] = []
            seen_res: set[str] = set()
            for fmt in reversed(info.get("formats") or []):
                height = fmt.get("height")
                res = f"{height}p" if height else None
                key = f"{res}-{fmt.get('ext')}"
                if res and key not in seen_res and fmt.get("vcodec") not in (None, "none"):
                    seen_res.add(key)
                    formats.append(
                        StreamFormatInfo(
                            format_id=str(fmt.get("format_id")),
                            resolution=res,
                            ext=fmt.get("ext"),
                            vcodec=fmt.get("vcodec"),
                            acodec=fmt.get("acodec"),
                            filesize=fmt.get("filesize") or fmt.get("filesize_approx"),
                            note=str(fmt.get("format_note") or res),
                        )
                    )
                if len(formats) >= 8:
                    break
            subs = sorted(list((info.get("subtitles") or {}).keys()))[:12]
            return InspectResponse(
                url=url,
                source_type="ytdlp",
                title=str(info.get("title") or "Untitled Video"),
                kind="movie" if (info.get("duration") or 0) > 2400 else "direct",
                duration=_format_duration(info.get("duration")),
                thumbnail=info.get("thumbnail"),
                uploader=info.get("uploader"),
                is_live=bool(info.get("is_live", False)),
                formats=formats,
                subtitles=subs,
                suggested_engine="yt-dlp",
            )
    except Exception as exc:  # noqa: BLE001
        return InspectResponse(
            url=url,
            source_type="ytdlp",
            title=urlparse(url).netloc or "Stream",
            suggested_engine="yt-dlp",
            error=str(exc),
        )


# --- History Persistence ---

def load_history() -> list[HistoryEntry]:
    if not HISTORY_FILE.exists():
        return []
    try:
        raw = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        entries: list[HistoryEntry] = []
        for item in raw if isinstance(raw, list) else []:
            entry = HistoryEntry.model_validate(item)
            entry.file_exists = Path(entry.output_path).exists()
            entries.append(entry)
        return entries
    except (OSError, ValueError):
        return []


def _save_history(entries: list[HistoryEntry]) -> None:
    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    HISTORY_FILE.write_text(
        json.dumps([e.model_dump(mode="json") for e in entries], indent=2),
        encoding="utf-8",
    )


def append_history(entry: HistoryEntry) -> None:
    entries = load_history()
    entries.insert(0, entry)
    _save_history(entries[:250])


def delete_history_entry(entry_id: str) -> bool:
    entries = load_history()
    filtered = [e for e in entries if e.entry_id != entry_id]
    if len(filtered) == len(entries):
        return False
    _save_history(filtered)
    return True


def clear_history() -> None:
    _save_history([])


def get_history_entry(entry_id: str) -> Optional[HistoryEntry]:
    for entry in load_history():
        if entry.entry_id == entry_id:
            return entry
    return None


def query_history(q: str = "", kind: str = "") -> list[HistoryEntry]:
    """Return history entries filtered by optional search query and media kind."""
    entries = load_history()
    ql = q.strip().lower()
    kf = kind.strip().lower()
    if not ql and (not kf or kf == "all"):
        return entries

    result: list[HistoryEntry] = []
    for entry in entries:
        if kf and kf != "all" and entry.kind.lower() != kf:
            continue
        if ql:
            haystack = " ".join(
                [
                    entry.title,
                    entry.container,
                    entry.year or "",
                    Path(entry.output_path).name,
                ]
            ).lower()
            if ql not in haystack:
                continue
        result.append(entry)
    return result


def get_library_stats() -> LibraryStats:
    """Compute aggregate library statistics across persisted history entries."""
    entries = load_history()
    total_bytes = 0
    existing_files = 0
    by_kind: dict[str, int] = {}
    for entry in entries:
        by_kind[entry.kind] = by_kind.get(entry.kind, 0) + 1
        if entry.file_exists:
            existing_files += 1
            try:
                disk_size = Path(entry.output_path).stat().st_size
                total_bytes += disk_size if disk_size > 0 else entry.file_size_bytes
            except OSError:
                total_bytes += entry.file_size_bytes
        else:
            total_bytes += entry.file_size_bytes
    return LibraryStats(
        total_items=len(entries),
        total_bytes=total_bytes,
        existing_files=existing_files,
        by_kind=by_kind,
    )


def rename_history_entry(entry_id: str, new_title: str) -> HistoryEntry:
    """Rename a library entry's title and safely rename its file on disk inside the same parent directory."""
    clean_title = new_title.strip()
    if not clean_title:
        raise ValueError("Title cannot be empty.")

    entries = load_history()
    target_idx: Optional[int] = None
    for idx, entry in enumerate(entries):
        if entry.entry_id == entry_id:
            target_idx = idx
            break
    if target_idx is None:
        raise KeyError(f"Library entry '{entry_id}' not found.")

    entry = entries[target_idx]
    old_path = Path(entry.output_path)
    if old_path.exists():
        safe_stem = sanitize_filename(clean_title)
        new_path = old_path.parent / f"{safe_stem}{old_path.suffix}"
        # Guard against directory escape even if sanitize_filename is modified later
        if new_path.resolve().parent != old_path.resolve().parent:
            raise ValueError("Renamed file must remain inside the same directory.")
        if new_path != old_path:
            if new_path.exists():
                raise FileExistsError(f"A file named '{new_path.name}' already exists.")
            old_path.rename(new_path)
        entry.output_path = str(new_path)
        entry.file_exists = new_path.exists()
        try:
            entry.file_size_bytes = new_path.stat().st_size
        except OSError:
            pass
    else:
        entry.file_exists = False

    entry.title = clean_title
    entries[target_idx] = entry
    _save_history(entries)
    return entry


def _unique_convert_output_path(src_path: Path, target_container: ConvertContainer) -> Path:
    ext = f".{target_container}"
    candidate = src_path.with_suffix(ext)
    if candidate.resolve() == src_path.resolve():
        candidate = src_path.parent / f"{src_path.stem} ({target_container}){ext}"
    counter = 2
    while candidate.exists():
        candidate = src_path.parent / f"{src_path.stem} ({counter}){ext}"
        counter += 1
    return candidate


def _run_ffmpeg_cmd(cmd: list[str]) -> tuple[int, str]:
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
    return proc.returncode, (proc.stderr or "").strip()


def convert_history_entry(entry_id: str, target_container: ConvertContainer) -> HistoryEntry:
    """Convert or remux a library file using FFmpeg and append the new entry to history."""
    entry = get_history_entry(entry_id)
    if not entry:
        raise KeyError(f"Library entry '{entry_id}' not found.")

    src_path = Path(entry.output_path)
    if not src_path.exists():
        raise FileNotFoundError(f"Source file not found on disk: {src_path.name}")

    ffmpeg_path, _ = resolve_ffmpeg_path()
    if not ffmpeg_path:
        raise RuntimeError("FFmpeg is not available for media conversion.")

    out_path = _unique_convert_output_path(src_path, target_container)
    base_cmd = [ffmpeg_path, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src_path)]

    try:
        if target_container == "mp3":
            code, err = _run_ffmpeg_cmd([*base_cmd, "-vn", "-c:a", "libmp3lame", "-q:a", "2", str(out_path)])
            if code != 0:
                raise RuntimeError(f"FFmpeg MP3 extraction failed: {err or f'exit code {code}'}")
        elif target_container == "flac":
            code, err = _run_ffmpeg_cmd([*base_cmd, "-vn", "-c:a", "flac", str(out_path)])
            if code != 0:
                raise RuntimeError(f"FFmpeg FLAC extraction failed: {err or f'exit code {code}'}")
        elif target_container == "mp4":
            code, _ = _run_ffmpeg_cmd([*base_cmd, "-c", "copy", "-movflags", "+faststart", str(out_path)])
            if code != 0 or not out_path.exists() or out_path.stat().st_size == 0:
                out_path.unlink(missing_ok=True)
                code, err = _run_ffmpeg_cmd(
                    [*base_cmd, "-c:v", "libx264", "-preset", "fast", "-crf", "23", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out_path)]
                )
                if code != 0:
                    raise RuntimeError(f"FFmpeg MP4 conversion failed: {err or f'exit code {code}'}")
        elif target_container == "mkv":
            code, _ = _run_ffmpeg_cmd([*base_cmd, "-c", "copy", str(out_path)])
            if code != 0 or not out_path.exists() or out_path.stat().st_size == 0:
                out_path.unlink(missing_ok=True)
                code, err = _run_ffmpeg_cmd(
                    [*base_cmd, "-c:v", "libx264", "-preset", "fast", "-crf", "23", "-c:a", "aac", "-b:a", "192k", str(out_path)]
                )
                if code != 0:
                    raise RuntimeError(f"FFmpeg MKV conversion failed: {err or f'exit code {code}'}")
        elif target_container == "webm":
            code, _ = _run_ffmpeg_cmd([*base_cmd, "-c", "copy", str(out_path)])
            if code != 0 or not out_path.exists() or out_path.stat().st_size == 0:
                out_path.unlink(missing_ok=True)
                code, err = _run_ffmpeg_cmd(
                    [*base_cmd, "-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "4", "-crf", "32", "-b:v", "0", "-c:a", "libopus", str(out_path)]
                )
                if code != 0:
                    raise RuntimeError(f"FFmpeg WebM conversion failed: {err or f'exit code {code}'}")

        if not out_path.exists() or out_path.stat().st_size <= 0:
            raise RuntimeError("Converted output file was empty or not created.")
    except Exception:
        out_path.unlink(missing_ok=True)
        raise

    new_entry = HistoryEntry(
        entry_id=uuid.uuid4().hex[:12],
        title=entry.title,
        kind=entry.kind,
        container=target_container,
        quality="audio" if target_container in ("mp3", "flac") else entry.quality,
        engine_used="FFmpeg Convert",
        source_url=entry.source_url,
        poster=entry.poster,
        year=entry.year,
        season=entry.season,
        episode=entry.episode,
        output_path=str(out_path),
        file_size_bytes=out_path.stat().st_size,
        file_exists=True,
        completed_at=_now_iso(),
    )
    append_history(new_entry)
    return new_entry


# --- Download Manager with SSE & Graceful DVR Stop ---

class DownloadManager:
    def __init__(self, base_dir: Optional[Path] = None) -> None:
        self.base_dir = (base_dir or default_library_dir()).expanduser()
        self.jobs: dict[str, JobStatus] = {}
        self._requests: dict[str, DownloadRequest] = {}
        self._processes: dict[str, subprocess.Popen[bytes]] = {}
        self._cancel_flags: set[str] = set()
        self._stop_dvr_flags: set[str] = set()
        self._subscribers: dict[str, list[asyncio.Queue[str]]] = {}

    def set_base_dir(self, path: Path) -> None:
        self.base_dir = path.expanduser()

    def _emit(self, job: JobStatus) -> None:
        payload = json.dumps(job.model_dump(mode="json"))
        for q in list(self._subscribers.get(job.job_id, [])):
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                pass

    def subscribe(self, job_id: str) -> asyncio.Queue[str]:
        q: asyncio.Queue[str] = asyncio.Queue(maxsize=64)
        self._subscribers.setdefault(job_id, []).append(q)
        return q

    def unsubscribe(self, job_id: str, q: asyncio.Queue[str]) -> None:
        subs = self._subscribers.get(job_id)
        if subs and q in subs:
            subs.remove(q)

    def list_jobs(self) -> list[JobStatus]:
        return sorted(self.jobs.values(), key=lambda j: j.created_at, reverse=True)

    def build_output_path(self, req: DownloadRequest) -> Path:
        target_dir = Path(req.save_dir).expanduser() if req.save_dir else self.base_dir
        subdir_map = {
            "movie": "Movies",
            "tv": "TV Shows",
            "anime": "Anime",
            "live": "Live DVR",
            "direct": "Downloads",
        }
        folder = target_dir / subdir_map.get(req.kind, "Downloads")
        folder.mkdir(parents=True, exist_ok=True)

        stem = sanitize_filename(req.title)
        if req.season is not None and req.episode is not None:
            stem = f"{stem} S{req.season:02d}E{req.episode:02d}"
        elif req.year and req.year not in stem:
            stem = f"{stem} ({req.year})"
        if req.is_live_dvr:
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            stem = f"{stem}_{stamp}"
        ext = "mp3" if req.quality == "audio" and req.container not in ("mp3", "flac") else req.container
        return folder / f"{stem}.{ext}"

    def _choose_engine(self, req: DownloadRequest) -> str:
        if req.is_live_dvr:
            return "FFmpeg DVR"
        if req.engine_preference == "ffmpeg":
            return "FFmpeg"
        if req.engine_preference == "yt-dlp":
            return "yt-dlp"
        if req.engine_preference == "N_m3u8DL-RE" and shutil.which("N_m3u8DL-RE"):
            return "N_m3u8DL-RE"
        stype = classify_source(req.url)
        if stype in ("hls", "dash") and shutil.which("N_m3u8DL-RE"):
            return "N_m3u8DL-RE"
        if stype == "direct":
            return "FFmpeg"
        return "yt-dlp"

    def enqueue(self, req: DownloadRequest, start_task: bool = True) -> JobStatus:
        job_id = uuid.uuid4().hex[:12]
        engine = self._choose_engine(req)
        job = JobStatus(
            job_id=job_id,
            status="queued",
            progress=0.0,
            stage="Queued",
            title=req.title,
            url=req.url,
            kind=req.kind,
            container=req.container,
            quality=req.quality,
            engine_used=engine,
            is_live_dvr=req.is_live_dvr,
            poster=req.poster,
            created_at=_now_iso(),
        )
        self.jobs[job_id] = job
        self._requests[job_id] = req.model_copy(deep=True)
        self._emit(job)
        if start_task:
            asyncio.create_task(self._run_job(job, req))
        return job

    def get_stats(self) -> DownloadStats:
        """Return aggregate download queue counts."""
        active = 0
        completed = 0
        failed = 0
        cancelled = 0
        for job in self.jobs.values():
            if job.status in ("queued", "downloading", "recording", "processing"):
                active += 1
            elif job.status == "completed":
                completed += 1
            elif job.status == "failed":
                failed += 1
            elif job.status == "cancelled":
                cancelled += 1
        return DownloadStats(
            total=len(self.jobs),
            active=active,
            completed=completed,
            failed=failed,
            cancelled=cancelled,
        )

    def retry(self, job_id: str, start_task: bool = True) -> Optional[JobStatus]:
        """Re-enqueue a previously submitted download job using its stored DownloadRequest."""
        if job_id not in self.jobs:
            return None
        req = self._requests.get(job_id)
        if req is None:
            return None
        return self.enqueue(req.model_copy(deep=True), start_task=start_task)

    def retry_failed(self, start_task: bool = True) -> list[JobStatus]:
        """Re-enqueue all jobs currently in the failed state."""
        failed_ids = [jid for jid, job in self.jobs.items() if job.status == "failed" and jid in self._requests]
        retried: list[JobStatus] = []
        for jid in failed_ids:
            new_job = self.retry(jid, start_task=start_task)
            if new_job is not None:
                retried.append(new_job)
        return retried

    def clear_completed(self) -> int:
        """Remove completed jobs from memory and return the number removed."""
        completed_ids = [jid for jid, job in self.jobs.items() if job.status == "completed"]
        for jid in completed_ids:
            self.jobs.pop(jid, None)
            self._requests.pop(jid, None)
            self._cancel_flags.discard(jid)
            self._stop_dvr_flags.discard(jid)
            self._subscribers.pop(jid, None)
        return len(completed_ids)

    def cancel(self, job_id: str) -> bool:
        job = self.jobs.get(job_id)
        if not job:
            return False
        self._cancel_flags.add(job_id)
        proc = self._processes.get(job_id)
        if proc and proc.poll() is None:
            proc.terminate()
        if job.status in ("queued", "downloading", "recording", "processing"):
            job.status = "cancelled"
            job.stage = "Cancelled"
            job.completed_at = _now_iso()
            self._emit(job)
        return True

    def stop_dvr(self, job_id: str) -> bool:
        """Gracefully stop a live FFmpeg DVR recording so the container finalizes cleanly."""
        job = self.jobs.get(job_id)
        if not job or not job.is_live_dvr:
            return False
        self._stop_dvr_flags.add(job_id)
        proc = self._processes.get(job_id)
        if proc and proc.poll() is None:
            try:
                if proc.stdin:
                    proc.stdin.write(b"q\n")
                    proc.stdin.flush()
                else:
                    proc.terminate()
            except OSError:
                proc.terminate()
        job.stage = "Finalizing DVR file…"
        self._emit(job)
        return True

    async def _run_job(self, job: JobStatus, req: DownloadRequest) -> None:
        loop = asyncio.get_running_loop()
        out_path = self.build_output_path(req)
        job.output_path = str(out_path)
        job.status = "recording" if req.is_live_dvr else "downloading"
        job.stage = "Recording live stream…" if req.is_live_dvr else f"Starting {job.engine_used}…"
        self._emit(job)

        try:
            if job.engine_used == "FFmpeg DVR":
                await loop.run_in_executor(None, self._exec_ffmpeg_dvr, job, req, out_path)
            elif job.engine_used == "FFmpeg":
                await loop.run_in_executor(None, self._exec_direct_or_ffmpeg, job, req, out_path)
            elif job.engine_used == "N_m3u8DL-RE":
                await loop.run_in_executor(None, self._exec_nm3u8dl, job, req, out_path)
            else:
                await loop.run_in_executor(None, self._exec_ytdlp, job, req, out_path)

            if job.job_id in self._cancel_flags:
                job.status = "cancelled"
                job.stage = "Cancelled"
                job.completed_at = _now_iso()
                self._emit(job)
                return

            if not out_path.exists():
                # Check if yt-dlp appended an alternate extension
                candidates = list(out_path.parent.glob(f"{out_path.stem}.*"))
                if candidates:
                    out_path = max(candidates, key=lambda p: p.stat().st_size)
                    job.output_path = str(out_path)

            size = out_path.stat().st_size if out_path.exists() else 0
            if size <= 0:
                raise RuntimeError("Output file was empty or not created.")

            job.status = "completed"
            job.progress = 100.0
            job.stage = "Saved to Library"
            job.eta = ""
            job.file_size_bytes = size
            job.completed_at = _now_iso()
            self._emit(job)

            append_history(
                HistoryEntry(
                    entry_id=job.job_id,
                    title=req.title,
                    kind=req.kind,
                    container=out_path.suffix.lstrip(".") or req.container,
                    quality=req.quality,
                    engine_used=job.engine_used,
                    source_url=req.url,
                    poster=req.poster,
                    year=req.year,
                    season=req.season,
                    episode=req.episode,
                    output_path=str(out_path),
                    file_size_bytes=size,
                    file_exists=True,
                    completed_at=job.completed_at,
                )
            )
        except Exception as exc:  # noqa: BLE001
            if job.job_id in self._cancel_flags:
                job.status = "cancelled"
                job.stage = "Cancelled"
            else:
                job.status = "failed"
                job.stage = "Failed"
                job.error = str(exc)
            job.completed_at = _now_iso()
            self._emit(job)
        finally:
            self._processes.pop(job.job_id, None)

    def _exec_ffmpeg_dvr(self, job: JobStatus, req: DownloadRequest, out_path: Path) -> None:
        ffmpeg_path, _ = resolve_ffmpeg_path()
        if not ffmpeg_path:
            raise RuntimeError("FFmpeg is required for live DVR recording.")
        cmd = [ffmpeg_path, "-y", "-hide_banner", "-loglevel", "warning"]
        if req.headers.get("User-Agent"):
            cmd += ["-user_agent", req.headers["User-Agent"]]
        if req.headers.get("Referer"):
            cmd += ["-headers", f"Referer: {req.headers['Referer']}\r\n"]
        cmd += ["-i", req.url]
        if req.dvr_duration_sec and req.dvr_duration_sec > 0:
            cmd += ["-t", str(req.dvr_duration_sec)]
        cmd += ["-c", "copy", "-metadata", f"title={req.title}", str(out_path)]

        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self._processes[job.job_id] = proc
        job.stage = "Recording live broadcast (click Stop & Save anytime)"
        self._emit(job)

        import time

        started = time.monotonic()
        while proc.poll() is None:
            if job.job_id in self._cancel_flags:
                proc.terminate()
                break
            elapsed = int(time.monotonic() - started)
            m, s = divmod(elapsed, 60)
            size_mb = (out_path.stat().st_size / (1024 * 1024)) if out_path.exists() else 0.0
            job.speed = f"{size_mb:.1f} MB captured"
            job.eta = f"Elapsed {m:02d}:{s:02d}"
            if req.dvr_duration_sec:
                job.progress = min(99.0, round(elapsed / req.dvr_duration_sec * 100.0, 1))
            self._emit(job)
            time.sleep(1.0)

        proc.communicate(timeout=10)
        if job.job_id not in self._stop_dvr_flags and job.job_id not in self._cancel_flags and proc.returncode not in (0, 255):
            raise RuntimeError(f"FFmpeg DVR exited with code {proc.returncode}")

    def _exec_direct_or_ffmpeg(self, job: JobStatus, req: DownloadRequest, out_path: Path) -> None:
        # Fast direct HTTP streaming download with live progress reporting
        req_headers = {"User-Agent": "Kinoflux/0.1"}
        req_headers.update(req.headers)
        with httpx.stream("GET", req.url, headers=req_headers, follow_redirects=True, timeout=30.0) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("content-length") or 0)
            downloaded = 0
            import time

            start = time.monotonic()
            with open(out_path, "wb") as f:
                for chunk in resp.iter_bytes(chunk_size=128 * 1024):
                    if job.job_id in self._cancel_flags:
                        break
                    f.write(chunk)
                    downloaded += len(chunk)
                    elapsed = max(0.05, time.monotonic() - start)
                    speed_bps = downloaded / elapsed
                    job.speed = f"{speed_bps / (1024 * 1024):.1f} MB/s"
                    if total > 0:
                        job.progress = min(99.0, round(downloaded / total * 100.0, 1))
                        rem = max(0.0, (total - downloaded) / max(speed_bps, 1.0))
                        m, s = divmod(int(rem), 60)
                        job.eta = f"{m:02d}:{s:02d}"
                        job.stage = "Downloading stream…"
                    else:
                        job.stage = f"Downloaded {downloaded / (1024 * 1024):.1f} MB"
                    self._emit(job)

    def _exec_nm3u8dl(self, job: JobStatus, req: DownloadRequest, out_path: Path) -> None:
        exe = shutil.which("N_m3u8DL-RE")
        if not exe:
            self._exec_ytdlp(job, req, out_path)
            return
        cmd = [
            exe,
            req.url,
            "--save-dir",
            str(out_path.parent),
            "--save-name",
            out_path.stem,
            "--auto-select",
            "--no-ansi-color",
        ]
        if req.container in ("mkv", "mp4"):
            cmd += ["-M", f"format={req.container}"]
        for k, v in req.headers.items():
            cmd += ["-H", f"{k}: {v}"]

        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self._processes[job.job_id] = proc
        job.stage = "Downloading with N_m3u8DL-RE…"
        self._emit(job)
        proc.communicate()
        if proc.returncode != 0 and job.job_id not in self._cancel_flags:
            raise RuntimeError(f"N_m3u8DL-RE exited with code {proc.returncode}")

    def _exec_ytdlp(self, job: JobStatus, req: DownloadRequest, out_path: Path) -> None:
        import yt_dlp

        ffmpeg_path, _ = resolve_ffmpeg_path()
        fmt_map = {
            "best": "bestvideo+bestaudio/best",
            "2160p": "bestvideo[height<=2160]+bestaudio/best[height<=2160]/best",
            "1080p": "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best",
            "720p": "bestvideo[height<=720]+bestaudio/best[height<=720]/best",
            "480p": "bestvideo[height<=480]+bestaudio/best[height<=480]/best",
            "audio": "bestaudio/best",
        }

        def _hook(d: dict[str, Any]) -> None:
            if job.job_id in self._cancel_flags:
                raise RuntimeError("Download cancelled by user.")
            status = d.get("status")
            if status == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                dl = d.get("downloaded_bytes") or 0
                if total > 0:
                    job.progress = min(98.0, round(dl / total * 100.0, 1))
                spd = d.get("speed")
                if spd:
                    job.speed = f"{spd / (1024 * 1024):.1f} MB/s"
                eta = d.get("eta")
                if eta is not None:
                    m, s = divmod(int(eta), 60)
                    job.eta = f"{m:02d}:{s:02d}"
                job.stage = "Downloading via yt-dlp…"
                self._emit(job)
            elif status == "finished":
                job.progress = 99.0
                job.stage = "Remuxing container…"
                self._emit(job)

        opts: dict[str, Any] = {
            "format": fmt_map.get(req.quality, "bestvideo+bestaudio/best"),
            "outtmpl": str(out_path.with_suffix(".%(ext)s")),
            "quiet": True,
            "no_warnings": True,
            "progress_hooks": [_hook],
        }
        if ffmpeg_path:
            opts["ffmpeg_location"] = ffmpeg_path
        if req.quality != "audio" and req.container in ("mkv", "mp4", "webm"):
            opts["merge_output_format"] = req.container
        if req.embed_subtitles and req.subtitle_lang:
            opts["writesubtitles"] = True
            opts["subtitleslangs"] = [req.subtitle_lang]
            opts["embedsubtitles"] = True
        if req.headers:
            opts["http_headers"] = dict(req.headers)

        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([req.url])
