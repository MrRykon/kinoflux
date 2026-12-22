"""Pydantic v2 schemas for Kinoflux API requests, responses, and persisted state."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

MediaKind = Literal["movie", "tv", "anime", "live", "direct"]
ContainerFormat = Literal["mkv", "mp4", "webm", "ts", "mp3", "flac"]
QualityPreset = Literal["best", "2160p", "1080p", "720p", "480p", "audio"]
JobState = Literal["queued", "downloading", "recording", "processing", "completed", "cancelled", "failed"]
ThemeChoice = Literal["system", "dark", "light"]
PlayerChoice = Literal["builtin", "mpv", "vlc", "iina"]


class MediaItem(BaseModel):
    id: str
    title: str
    kind: MediaKind
    year: Optional[str] = None
    rating: Optional[float] = None
    poster: Optional[str] = None
    banner: Optional[str] = None
    overview: str = ""
    genres: list[str] = Field(default_factory=list)
    episodes: Optional[int] = None
    status: Optional[str] = None
    source: str = "Open Cinema"
    external_url: Optional[str] = None
    trailer_url: Optional[str] = None
    stream_url: Optional[str] = None
    duration: Optional[str] = None


class Channel(BaseModel):
    id: str
    name: str
    stream_url: str
    logo: Optional[str] = None
    country: Optional[str] = None
    categories: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    quality: Optional[str] = None
    is_nsfw: bool = False
    source_playlist: str = "iptv-org"
    headers: dict[str, str] = Field(default_factory=dict)
    is_favorite: bool = False


class PlaylistSource(BaseModel):
    id: str
    name: str
    url: Optional[str] = None
    channel_count: int = 0
    builtin: bool = False
    enabled: bool = True


class PlaylistCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    url: Optional[str] = None
    raw_m3u: Optional[str] = None


class StremioAddon(BaseModel):
    id: str
    name: str
    manifest_url: str
    description: str = ""
    types: list[str] = Field(default_factory=list)
    version: Optional[str] = None
    enabled: bool = True


class AddonCreateRequest(BaseModel):
    manifest_url: str = Field(..., min_length=8)


class StreamFormatInfo(BaseModel):
    format_id: str
    resolution: Optional[str] = None
    ext: Optional[str] = None
    vcodec: Optional[str] = None
    acodec: Optional[str] = None
    bandwidth: Optional[int] = None
    filesize: Optional[int] = None
    note: str = ""


class InspectRequest(BaseModel):
    url: str = Field(..., min_length=4)


class BatchInspectRequest(BaseModel):
    urls: list[str] = Field(..., min_length=1, max_length=50)


class InspectResponse(BaseModel):
    url: str
    source_type: str
    title: str
    kind: MediaKind = "direct"
    duration: Optional[str] = None
    thumbnail: Optional[str] = None
    uploader: Optional[str] = None
    is_live: bool = False
    formats: list[StreamFormatInfo] = Field(default_factory=list)
    subtitles: list[str] = Field(default_factory=list)
    suggested_engine: str = "yt-dlp"
    error: Optional[str] = None


class BatchInspectResponse(BaseModel):
    items: list[InspectResponse] = Field(default_factory=list)


class DownloadRequest(BaseModel):
    url: str = Field(..., min_length=4)
    title: str = Field(default="Untitled Media")
    kind: MediaKind = "direct"
    season: Optional[int] = None
    episode: Optional[int] = None
    year: Optional[str] = None
    poster: Optional[str] = None
    quality: QualityPreset = "1080p"
    container: ContainerFormat = "mkv"
    embed_subtitles: bool = True
    subtitle_lang: str = "en"
    audio_lang: str = "default"
    save_dir: Optional[str] = None
    engine_preference: str = "auto"
    is_live_dvr: bool = False
    dvr_duration_sec: Optional[int] = None
    headers: dict[str, str] = Field(default_factory=dict)


class JobStatus(BaseModel):
    job_id: str
    status: JobState
    progress: float = 0.0
    speed: str = ""
    eta: str = ""
    stage: str = "Queued"
    title: str
    url: str = ""
    kind: MediaKind = "direct"
    container: ContainerFormat = "mkv"
    quality: QualityPreset = "1080p"
    engine_used: str = "yt-dlp"
    is_live_dvr: bool = False
    poster: Optional[str] = None
    output_path: Optional[str] = None
    file_size_bytes: Optional[int] = None
    error: Optional[str] = None
    created_at: str
    completed_at: Optional[str] = None


class HistoryEntry(BaseModel):
    entry_id: str
    title: str
    kind: MediaKind = "direct"
    container: str = "mkv"
    quality: str = "1080p"
    engine_used: str = "yt-dlp"
    source_url: str = ""
    poster: Optional[str] = None
    year: Optional[str] = None
    season: Optional[int] = None
    episode: Optional[int] = None
    output_path: str
    file_size_bytes: int = 0
    file_exists: bool = True
    completed_at: str


class EngineInfo(BaseModel):
    id: str
    name: str
    role: str
    category: Literal["core", "bridge", "player"]
    available: bool
    version: Optional[str] = None
    source: Optional[str] = None
    repo_url: Optional[str] = None
    install_hint: Optional[str] = None


class HealthResponse(BaseModel):
    status: str = "ok"
    app_name: str = "Kinoflux"
    version: str
    ffmpeg_available: bool
    ffmpeg_source: str
    ffmpeg_path: Optional[str] = None
    yt_dlp_available: bool
    iptv_channel_count: int = 0
    desktop_mode: bool = False
    download_dir: str
    engines_ready: int = 0
    engines_total: int = 0


class PlayerLaunchRequest(BaseModel):
    player: Literal["mpv", "vlc", "iina"] = "mpv"
    stream_url: str = Field(..., min_length=4)
    title: str = "Kinoflux Stream"
    headers: dict[str, str] = Field(default_factory=dict)


class UserSettings(BaseModel):
    download_dir: str = ""
    default_container: ContainerFormat = "mkv"
    default_quality: QualityPreset = "1080p"
    subtitle_lang: str = "en"
    embed_subtitles: bool = True
    theme: ThemeChoice = "system"
    tmdb_api_key: str = ""
    preferred_player: PlayerChoice = "builtin"
    setup_completed: bool = False
    concurrent_downloads: int = Field(default=3, ge=1, le=8)
    nsfw_filter: bool = True


# --- v0.2.0 Models ---

ConvertContainer = Literal["mkv", "mp4", "webm", "mp3", "flac"]


class PlaybackProgressRequest(BaseModel):
    item_id: str = Field(..., min_length=1, max_length=200)
    title: str = Field(default="Untitled Media", max_length=300)
    position_sec: float = Field(default=0.0, ge=0.0)
    duration_sec: float = Field(default=0.0, ge=0.0)
    kind: MediaKind = "direct"
    poster: Optional[str] = None


class PlaybackProgress(BaseModel):
    item_id: str
    title: str
    position_sec: float = 0.0
    duration_sec: float = 0.0
    progress_pct: float = 0.0
    kind: MediaKind = "direct"
    poster: Optional[str] = None
    updated_at: str


class DownloadStats(BaseModel):
    total: int = 0
    active: int = 0
    completed: int = 0
    failed: int = 0
    cancelled: int = 0


class LibraryStats(BaseModel):
    total_items: int = 0
    total_bytes: int = 0
    existing_files: int = 0
    by_kind: dict[str, int] = Field(default_factory=dict)


class LibraryRenameRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)


class LibraryConvertRequest(BaseModel):
    container: ConvertContainer

