"""Comprehensive unit & API tests for Kinoflux."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from kinoflux import catalog, downloader, iptv, providers, server
from kinoflux.models import DownloadRequest, HistoryEntry


@pytest.fixture()
def isolated_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Redirect all persisted state files to a temporary directory per test."""
    monkeypatch.setattr(server, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(server, "WATCHLIST_FILE", tmp_path / "watchlist.json")
    monkeypatch.setattr(server, "PROGRESS_FILE", tmp_path / "progress.json")
    monkeypatch.setattr(iptv, "CACHE_FILE", tmp_path / "iptv_org.json")
    monkeypatch.setattr(iptv, "SOURCES_FILE", tmp_path / "iptv_sources.json")
    monkeypatch.setattr(iptv, "FAVORITES_FILE", tmp_path / "iptv_favorites.json")
    monkeypatch.setattr(downloader, "HISTORY_FILE", tmp_path / "history.json")
    monkeypatch.setattr(providers, "ADDONS_FILE", tmp_path / "addons.json")
    server.download_manager.jobs.clear()
    server.download_manager._requests.clear()
    server.download_manager.set_base_dir(tmp_path / "media")
    catalog.clear_catalog_cache()
    return tmp_path


@pytest.fixture()
def client(isolated_config: Path) -> TestClient:
    return TestClient(server.app)


# --- Health & Settings ---

def test_health_endpoint(client: TestClient) -> None:
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "ok"
    assert data["app_name"] == "Kinoflux"
    assert data["engines_total"] >= 10
    assert data["iptv_channel_count"] >= len(iptv.FEATURED_CHANNELS)


def test_settings_roundtrip(client: TestClient, isolated_config: Path) -> None:
    res = client.get("/api/settings")
    assert res.status_code == 200
    current = res.json()
    current["default_container"] = "mp4"
    current["default_quality"] = "2160p"
    current["theme"] = "dark"
    current["setup_completed"] = True
    current["download_dir"] = str(isolated_config / "custom_media")

    save_res = client.post("/api/settings", json=current)
    assert save_res.status_code == 200
    saved = save_res.json()
    assert saved["default_container"] == "mp4"
    assert saved["default_quality"] == "2160p"
    assert saved["theme"] == "dark"
    assert saved["setup_completed"] is True


# --- M3U Parser, IPTV & SSRF Proxy ---

SAMPLE_M3U = """#EXTM3U
#EXTINF:-1 tvg-id="test.news" tvg-logo="https://example.com/logo.png" tvg-country="US" tvg-language="eng" group-title="News;Documentary",Test News HD
#EXTVLCOPT:http-user-agent=CustomUA/1.0
#EXTVLCOPT:http-referrer=https://ref.example.com/
https://streams.example.com/live/news.m3u8
#EXTINF:-1 group-title="Movies",Classic Cinema
https://streams.example.com/movies/classic.m3u8
"""


def test_parse_m3u_extracts_metadata_and_headers() -> None:
    channels = iptv.parse_m3u(SAMPLE_M3U, source_name="UnitTest")
    assert len(channels) == 2
    first = channels[0]
    assert first.id == "test.news"
    assert first.name == "Test News HD"
    assert first.country == "US"
    assert first.categories == ["news", "documentary"]
    assert first.languages == ["eng"]
    assert first.headers["User-Agent"] == "CustomUA/1.0"
    assert first.headers["Referer"] == "https://ref.example.com/"
    assert first.source_playlist == "UnitTest"
    assert channels[1].categories == ["movies"]


def test_rewrite_m3u8_urls() -> None:
    playlist = (
        "#EXTM3U\n"
        "#EXT-X-KEY:METHOD=AES-128,URI=\"key.bin\"\n"
        "#EXTINF:6.0,\n"
        "seg001.ts\n"
        "https://cdn.example.com/seg002.ts\n"
    )
    out = iptv.rewrite_m3u8_urls(playlist, "https://cdn.example.com/hls/master.m3u8")
    assert "/api/iptv/proxy?url=https%3A%2F%2Fcdn.example.com%2Fhls%2Fkey.bin" in out
    assert "/api/iptv/proxy?url=https%3A%2F%2Fcdn.example.com%2Fhls%2Fseg001.ts" in out
    assert "/api/iptv/proxy?url=https%3A%2F%2Fcdn.example.com%2Fseg002.ts" in out


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://127.0.0.1:8080/live.m3u8",
        "http://localhost/stream.m3u8",
        "http://10.0.0.1/secret",
        "http://192.168.1.5/admin",
        "http://169.254.169.254/latest/meta-data/",
        "file:///etc/passwd",
        "ftp://example.com/file",
    ],
)
def test_ssrf_proxy_blocks_private_and_non_http_urls(client: TestClient, bad_url: str) -> None:
    assert iptv.is_safe_public_url(bad_url) is False
    res = client.get("/api/iptv/proxy", params={"url": bad_url})
    assert res.status_code == 403


def test_custom_playlist_and_favorites(client: TestClient) -> None:
    create_res = client.post(
        "/api/iptv/playlists",
        json={"name": "My Test Pack", "raw_m3u": SAMPLE_M3U},
    )
    assert create_res.status_code == 200
    pl = create_res.json()
    assert pl["channel_count"] == 2

    # Query channels & filter by category
    ch_res = client.get("/api/iptv/channels", params={"q": "Test News"})
    assert ch_res.status_code == 200
    assert ch_res.json()["total"] == 1

    # Toggle favorite
    fav_res = client.post("/api/iptv/favorites/test.news")
    assert fav_res.status_code == 200
    assert fav_res.json()["is_favorite"] is True

    fav_list = client.get("/api/iptv/channels", params={"favorites_only": "true"})
    assert fav_list.json()["total"] == 1

    # Delete custom playlist
    del_res = client.delete(f"/api/iptv/playlists/{pl['id']}")
    assert del_res.status_code == 200


# --- Catalog Normalization ---

def test_catalog_normalizers() -> None:
    ani = catalog.normalize_anilist_media({
        "id": 21,
        "title": {"english": "One Piece", "romaji": "ONE PIECE"},
        "averageScore": 87,
        "seasonYear": 1999,
        "coverImage": {"extraLarge": "https://img.anilist.co/op.jpg"},
        "description": "<b>Pirates</b> seeking treasure.",
        "genres": ["Action", "Adventure"],
        "episodes": 1100,
        "status": "RELEASING",
        "siteUrl": "https://anilist.co/anime/21",
        "trailer": {"site": "youtube", "id": "abc123"},
    })
    assert ani.kind == "anime"
    assert ani.rating == 8.7
    assert ani.overview == "Pirates seeking treasure."
    assert ani.trailer_url == "https://www.youtube.com/watch?v=abc123"

    tv = catalog.normalize_tvmaze_show({
        "id": 82,
        "name": "Severance",
        "premiered": "2022-02-18",
        "rating": {"average": 8.9},
        "image": {"original": "https://img.tvmaze.com/sev.jpg"},
        "summary": "<p>Mark leads a team.</p>",
        "genres": ["Drama", "Sci-Fi"],
        "status": "Running",
    })
    assert tv.kind == "tv"
    assert tv.year == "2022"
    assert tv.rating == 8.9
    assert tv.overview == "Mark leads a team."


@respx.mock
async def test_fetch_anilist_mocked(isolated_config: Path) -> None:
    respx.post(catalog.ANILIST_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "data": {
                    "Page": {
                        "media": [
                            {
                                "id": 154587,
                                "title": {"english": "Frieren"},
                                "averageScore": 91,
                                "seasonYear": 2023,
                                "genres": ["Fantasy"],
                            }
                        ]
                    }
                }
            },
        )
    )
    items = await catalog.fetch_anilist(page=1, per_page=5)
    assert len(items) == 1
    assert items[0].title == "Frieren"


# --- Downloader ---

def test_classify_source_and_m3u8_variants() -> None:
    assert downloader.classify_source("https://cdn.site/live/master.m3u8") == "hls"
    assert downloader.classify_source("https://cdn.site/video/manifest.mpd") == "dash"
    assert downloader.classify_source("https://cdn.site/movies/sintel.mp4") == "direct"
    assert downloader.classify_source("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "ytdlp"

    master = (
        "#EXTM3U\n"
        "#EXT-X-STREAM-INF:BANDWIDTH=1500000,RESOLUTION=1280x720,CODECS=\"avc1.4d401f\"\n"
        "720p.m3u8\n"
        "#EXT-X-STREAM-INF:BANDWIDTH=5500000,RESOLUTION=1920x1080,CODECS=\"avc1.640028\"\n"
        "1080p.m3u8\n"
    )
    variants = downloader.parse_m3u8_variants(master)
    assert len(variants) == 2
    assert variants[0].resolution == "1920x1080"
    assert variants[1].resolution == "1280x720"


def test_download_manager_enqueue_cancel_and_history(isolated_config: Path) -> None:
    mgr = server.download_manager
    req = DownloadRequest(
        url="https://cdn.example.com/movie.mp4",
        title="Test Movie",
        kind="movie",
        year="2026",
        container="mkv",
        quality="1080p",
    )
    out = mgr.build_output_path(req)
    assert out.parent.name == "Movies"
    assert out.name == "Test Movie (2026).mkv"

    job = mgr.enqueue(req, start_task=False)
    assert job.status == "queued"
    assert mgr.cancel(job.job_id) is True
    assert mgr.jobs[job.job_id].status == "cancelled"

    downloader.append_history(
        HistoryEntry(
            entry_id="e1",
            title="Saved Film",
            output_path=str(out),
            file_size_bytes=12345,
            completed_at="2026-12-20T00:00:00Z",
        )
    )
    assert len(downloader.load_history()) == 1
    assert downloader.delete_history_entry("e1") is True
    assert len(downloader.load_history()) == 0


# --- Providers & Stremio Addons ---

def test_providers_endpoint_lists_all_ecosystem_repos(client: TestClient) -> None:
    res = client.get("/api/providers")
    assert res.status_code == 200
    engines = res.json()["engines"]
    ids = {e["id"] for e in engines}
    for expected in ("ffmpeg", "yt-dlp", "iptv-org", "anilist", "tvmaze", "n-m3u8dl-re", "ani-cli", "freeflix-cli", "moviebox-tui", "mpv", "vlc"):
        assert expected in ids


@respx.mock
def test_stremio_addon_crud(client: TestClient) -> None:
    respx.get("https://addon.example.com/manifest.json").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "org.example.cinema",
                "name": "Example Cinema Addon",
                "version": "1.2.0",
                "description": "Test addon",
                "types": ["movie", "series"],
            },
        )
    )
    add_res = client.post("/api/addons", json={"manifest_url": "stremio://addon.example.com/manifest.json"})
    assert add_res.status_code == 200
    assert add_res.json()["name"] == "Example Cinema Addon"

    list_res = client.get("/api/addons")
    assert len(list_res.json()) == 1

    del_res = client.delete("/api/addons/org.example.cinema")
    assert del_res.status_code == 200
    assert client.get("/api/addons").json() == []


def test_desktop_smoke_test() -> None:
    from kinoflux import desktop

    assert desktop._run_smoke_test() == 0


# --- v0.2.0 Watchlist ---

def test_watchlist_crud(client: TestClient) -> None:
    assert client.get("/api/watchlist").json() == []

    first = {
        "id": "wl-movie-1",
        "title": "Big Buck Bunny",
        "kind": "movie",
        "year": "2008",
        "rating": 7.2,
        "overview": "A giant rabbit deals with three rodents.",
        "genres": ["Animation", "Comedy"],
        "source": "Open Cinema",
    }
    second = {
        "id": "wl-anime-2",
        "title": "Frieren",
        "kind": "anime",
        "year": "2023",
        "rating": 9.1,
        "genres": ["Fantasy"],
        "source": "AniList",
    }

    r1 = client.post("/api/watchlist", json=first)
    assert r1.status_code == 200
    assert r1.json()["id"] == "wl-movie-1"

    r2 = client.post("/api/watchlist", json=second)
    assert r2.status_code == 200

    items = client.get("/api/watchlist").json()
    assert [i["id"] for i in items] == ["wl-anime-2", "wl-movie-1"]

    # Upsert existing item updates fields and moves it to the front without duplicating
    updated = {**first, "title": "Big Buck Bunny (4K)"}
    r3 = client.post("/api/watchlist", json=updated)
    assert r3.status_code == 200
    assert r3.json()["title"] == "Big Buck Bunny (4K)"

    items = client.get("/api/watchlist").json()
    assert len(items) == 2
    assert items[0]["id"] == "wl-movie-1"
    assert items[0]["title"] == "Big Buck Bunny (4K)"

    # Delete existing item
    del_res = client.delete("/api/watchlist/wl-movie-1")
    assert del_res.status_code == 200
    assert del_res.json() == {"ok": True}
    assert [i["id"] for i in client.get("/api/watchlist").json()] == ["wl-anime-2"]

    # Deleting missing item returns 404
    assert client.delete("/api/watchlist/does-not-exist").status_code == 404


# --- v0.2.0 Playback Progress / Continue Watching ---

def test_playback_progress_crud(client: TestClient) -> None:
    assert client.get("/api/progress").json() == {}

    save_res = client.post(
        "/api/progress",
        json={
            "item_id": "entry-abc",
            "title": "Sintel",
            "position_sec": 30.0,
            "duration_sec": 120.0,
            "kind": "movie",
            "poster": "https://example.com/sintel.jpg",
        },
    )
    assert save_res.status_code == 200
    rec = save_res.json()
    assert rec["item_id"] == "entry-abc"
    assert rec["progress_pct"] == 25.0
    assert rec["poster"] == "https://example.com/sintel.jpg"
    assert rec["updated_at"]

    # Clamp percentage to 100.0 when position exceeds duration
    over_res = client.post(
        "/api/progress",
        json={
            "item_id": "entry-abc",
            "title": "Sintel",
            "position_sec": 240.0,
            "duration_sec": 120.0,
            "kind": "movie",
        },
    )
    assert over_res.status_code == 200
    assert over_res.json()["progress_pct"] == 100.0

    # Zero duration yields 0.0%
    zero_res = client.post(
        "/api/progress",
        json={
            "item_id": "entry-live",
            "title": "Live Stream",
            "position_sec": 15.0,
            "duration_sec": 0.0,
            "kind": "live",
        },
    )
    assert zero_res.status_code == 200
    assert zero_res.json()["progress_pct"] == 0.0

    all_prog = client.get("/api/progress").json()
    assert set(all_prog.keys()) == {"entry-abc", "entry-live"}

    del_res = client.delete("/api/progress/entry-abc")
    assert del_res.status_code == 200
    assert del_res.json() == {"ok": True}
    assert list(client.get("/api/progress").json().keys()) == ["entry-live"]

    assert client.delete("/api/progress/unknown-id").status_code == 404


# --- v0.2.0 Download Queue Retry, Clear Completed & Stats ---

def test_download_queue_stats_retry_and_clear(
    client: TestClient,
    isolated_config: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mgr = server.download_manager

    # Prevent retried jobs from hitting the network during HTTP tests
    async def _noop_run(job, req):  # type: ignore[no-untyped-def]
        return None

    monkeypatch.setattr(mgr, "_run_job", _noop_run)

    req_active = DownloadRequest(url="https://cdn.example.com/a.mp4", title="Active Film", kind="movie")
    req_done = DownloadRequest(url="https://cdn.example.com/b.mp4", title="Done Film", kind="movie")
    req_failed_1 = DownloadRequest(url="https://cdn.example.com/c.mp4", title="Failed Film 1", kind="anime")
    req_failed_2 = DownloadRequest(url="https://cdn.example.com/d.mp4", title="Failed Film 2", kind="tv")
    req_cancelled = DownloadRequest(url="https://cdn.example.com/e.mp4", title="Cancelled Film", kind="direct")

    j_active = mgr.enqueue(req_active, start_task=False)
    j_done = mgr.enqueue(req_done, start_task=False)
    j_failed_1 = mgr.enqueue(req_failed_1, start_task=False)
    j_failed_2 = mgr.enqueue(req_failed_2, start_task=False)
    j_cancelled = mgr.enqueue(req_cancelled, start_task=False)

    mgr.jobs[j_done.job_id].status = "completed"
    mgr.jobs[j_failed_1.job_id].status = "failed"
    mgr.jobs[j_failed_2.job_id].status = "failed"
    mgr.cancel(j_cancelled.job_id)

    stats = client.get("/api/downloads/stats")
    assert stats.status_code == 200
    assert stats.json() == {
        "total": 5,
        "active": 1,
        "completed": 1,
        "failed": 2,
        "cancelled": 1,
    }
    assert j_active.status == "queued"

    # Retry a single cancelled job via API
    retry_one = client.post(f"/api/downloads/{j_cancelled.job_id}/retry")
    assert retry_one.status_code == 200
    new_job = retry_one.json()
    assert new_job["job_id"] != j_cancelled.job_id
    assert new_job["title"] == "Cancelled Film"
    assert new_job["status"] == "queued"

    # Retrying unknown job returns 404
    assert client.post("/api/downloads/nonexistent/retry").status_code == 404

    # Retry all failed jobs via API
    retry_failed = client.post("/api/downloads/retry-failed")
    assert retry_failed.status_code == 200
    retried_titles = {j["title"] for j in retry_failed.json()}
    assert retried_titles == {"Failed Film 1", "Failed Film 2"}

    # Clear completed jobs via API
    clear_res = client.post("/api/downloads/clear-completed")
    assert clear_res.status_code == 200
    assert clear_res.json() == {"removed": 1}
    assert j_done.job_id not in mgr.jobs

    updated_stats = client.get("/api/downloads/stats").json()
    assert updated_stats["completed"] == 0
    assert updated_stats["active"] == 4
    assert updated_stats["failed"] == 2
    assert updated_stats["cancelled"] == 1
    assert updated_stats["total"] == 7


# --- v0.2.0 Library Search, Stats, Rename & FFmpeg Convert ---

def test_library_search_filter_stats_and_rename(client: TestClient, isolated_config: Path) -> None:
    media_dir = isolated_config / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    movie_file = media_dir / "Tears of Steel (2012).mkv"
    movie_file.write_bytes(b"0" * 2048)
    anime_file = media_dir / "Frieren S01E01.mp4"
    anime_file.write_bytes(b"1" * 1024)
    collision_file = media_dir / "Existing Name.mkv"
    collision_file.write_bytes(b"2" * 64)

    downloader.append_history(
        HistoryEntry(
            entry_id="lib-missing",
            title="Ghost Broadcast",
            kind="live",
            container="mkv",
            output_path=str(media_dir / "missing.mkv"),
            file_size_bytes=500,
            file_exists=False,
            completed_at="2026-12-20T01:00:00Z",
        )
    )
    downloader.append_history(
        HistoryEntry(
            entry_id="lib-anime",
            title="Frieren",
            kind="anime",
            container="mp4",
            year="2023",
            output_path=str(anime_file),
            file_size_bytes=1024,
            file_exists=True,
            completed_at="2026-12-20T02:00:00Z",
        )
    )
    downloader.append_history(
        HistoryEntry(
            entry_id="lib-movie",
            title="Tears of Steel",
            kind="movie",
            container="mkv",
            year="2012",
            output_path=str(movie_file),
            file_size_bytes=2048,
            file_exists=True,
            completed_at="2026-12-20T03:00:00Z",
        )
    )

    # Default returns all 3 entries
    assert len(client.get("/api/library").json()) == 3
    assert len(client.get("/api/library", params={"kind": "all"}).json()) == 3

    # Filter by kind
    movies = client.get("/api/library", params={"kind": "movie"}).json()
    assert [e["entry_id"] for e in movies] == ["lib-movie"]

    # Search by title, year, container, and filename
    assert [e["entry_id"] for e in client.get("/api/library", params={"q": "frieren"}).json()] == ["lib-anime"]
    assert [e["entry_id"] for e in client.get("/api/library", params={"q": "2012"}).json()] == ["lib-movie"]
    assert [e["entry_id"] for e in client.get("/api/library", params={"q": "mp4"}).json()] == ["lib-anime"]
    assert [e["entry_id"] for e in client.get("/api/library", params={"q": "s01e01"}).json()] == ["lib-anime"]
    assert client.get("/api/library", params={"q": "frieren", "kind": "movie"}).json() == []

    # Stats endpoint
    stats_res = client.get("/api/library/stats")
    assert stats_res.status_code == 200
    stats = stats_res.json()
    assert stats["total_items"] == 3
    assert stats["existing_files"] == 2
    assert stats["total_bytes"] == 2048 + 1024 + 500
    assert stats["by_kind"] == {"movie": 1, "anime": 1, "live": 1}

    # Rename error cases
    assert client.post("/api/library/unknown/rename", json={"title": "Valid"}).status_code == 404
    assert client.post("/api/library/lib-movie/rename", json={"title": "   "}).status_code == 400
    assert client.post("/api/library/lib-movie/rename", json={"title": "Existing Name"}).status_code == 409

    # Safe rename preserves parent directory & extension while sanitizing unsafe chars
    ren_res = client.post("/api/library/lib-movie/rename", json={"title": "Tears: Remastered? 4K"})
    assert ren_res.status_code == 200
    renamed = ren_res.json()
    new_path = Path(renamed["output_path"])
    assert renamed["title"] == "Tears: Remastered? 4K"
    assert new_path.parent == media_dir
    assert new_path.suffix == ".mkv"
    assert new_path.exists()
    assert not movie_file.exists()

    # Renaming an entry whose file is missing still updates title safely
    miss_res = client.post("/api/library/lib-missing/rename", json={"title": "Archived Broadcast"})
    assert miss_res.status_code == 200
    assert miss_res.json()["title"] == "Archived Broadcast"
    assert miss_res.json()["file_exists"] is False


def test_library_convert_with_real_ffmpeg(
    client: TestClient,
    isolated_config: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ffmpeg_path, _ = providers.resolve_ffmpeg_path()
    if not ffmpeg_path:
        pytest.skip("FFmpeg not available in this environment")

    media_dir = isolated_config / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    src_mkv = media_dir / "tiny_sample.mkv"

    # Generate a tiny 1-second synthetic audio+video clip via lavfi
    proc = subprocess.run(
        [
            ffmpeg_path,
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=1:size=160x120:rate=10",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(src_mkv),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"lavfi fixture creation failed: {proc.stderr}"
    assert src_mkv.exists() and src_mkv.stat().st_size > 0

    downloader.append_history(
        HistoryEntry(
            entry_id="conv-src",
            title="Tiny Sample",
            kind="direct",
            container="mkv",
            quality="480p",
            output_path=str(src_mkv),
            file_size_bytes=src_mkv.stat().st_size,
            file_exists=True,
            completed_at="2026-12-20T04:00:00Z",
        )
    )

    # Convert MKV -> MP4 (stream copy fast path)
    mp4_res = client.post("/api/library/conv-src/convert", json={"container": "mp4"})
    assert mp4_res.status_code == 200, mp4_res.text
    mp4_entry = mp4_res.json()
    assert mp4_entry["container"] == "mp4"
    assert mp4_entry["engine_used"] == "FFmpeg Convert"
    mp4_path = Path(mp4_entry["output_path"])
    assert mp4_path.exists() and mp4_path.suffix == ".mp4"
    assert mp4_path.stat().st_size > 0
    assert src_mkv.exists()  # original preserved

    # Convert MKV -> MP3 (audio extraction)
    mp3_res = client.post("/api/library/conv-src/convert", json={"container": "mp3"})
    assert mp3_res.status_code == 200, mp3_res.text
    mp3_entry = mp3_res.json()
    assert mp3_entry["container"] == "mp3"
    assert mp3_entry["quality"] == "audio"
    assert mp3_entry["engine_used"] == "FFmpeg Convert"
    mp3_path = Path(mp3_entry["output_path"])
    assert mp3_path.exists() and mp3_path.suffix == ".mp3"
    assert mp3_path.stat().st_size > 0

    # History now contains original + 2 converted entries
    assert len(client.get("/api/library").json()) == 3

    # Error cases: missing entry (404), missing FFmpeg (503)
    assert client.post("/api/library/unknown/convert", json={"container": "mp4"}).status_code == 404
    monkeypatch.setattr(downloader, "resolve_ffmpeg_path", lambda: (None, "missing"))
    assert client.post("/api/library/conv-src/convert", json={"container": "flac"}).status_code == 503


# --- v0.2.0 Live TV Favorites-First Sorting & M3U Export ---

EXPORT_SAMPLE_M3U = """#EXTM3U
#EXTINF:-1 tvg-id="ch.alpha" tvg-logo="https://example.com/a.png" tvg-country="US" tvg-language="eng" group-title="News",Alpha News
https://streams.example.com/alpha.m3u8
#EXTINF:-1 tvg-id="ch.beta" tvg-country="GB" group-title="Cinema",Beta Cinema
#EXTVLCOPT:http-user-agent=KinoTestUA/2.0
#EXTVLCOPT:http-referrer=https://beta.example.com/
https://streams.example.com/beta.m3u8
#EXTINF:-1 tvg-id="ch.gamma" tvg-country="US" group-title="News",Gamma Live
https://streams.example.com/gamma.m3u8
"""


def test_iptv_favorites_first_sorting_and_export_m3u(client: TestClient) -> None:
    pl_res = client.post(
        "/api/iptv/playlists",
        json={"name": "Export Pack", "raw_m3u": EXPORT_SAMPLE_M3U},
    )
    assert pl_res.status_code == 200

    # Baseline order for News channels
    news_before = client.get("/api/iptv/channels", params={"category": "news", "q": "Alpha"}).json()["channels"]
    assert len(news_before) == 1

    # Favorite Gamma (last) and Beta (middle)
    assert client.post("/api/iptv/favorites/ch.gamma").json()["is_favorite"] is True
    assert client.post("/api/iptv/favorites/ch.beta").json()["is_favorite"] is True

    # Verify favorites appear FIRST while preserving relative order within favorites (beta before gamma)
    ch_res = client.get("/api/iptv/channels", params={"limit": 100})
    assert ch_res.status_code == 200
    channels = ch_res.json()["channels"]
    assert [c["id"] for c in channels[:2]] == ["ch.beta", "ch.gamma"]
    assert all(c["is_favorite"] is True for c in channels[:2])
    assert all(c["is_favorite"] is False for c in channels[2:])

    # Export favorites-only M3U
    exp_fav = client.get("/api/iptv/export.m3u", params={"favorites_only": "true"})
    assert exp_fav.status_code == 200
    assert exp_fav.headers["content-type"].startswith("audio/x-mpegurl")
    assert 'attachment; filename="kinoflux-channels.m3u"' in exp_fav.headers.get("content-disposition", "")
    body = exp_fav.text
    assert body.startswith("#EXTM3U\n")
    assert 'tvg-id="ch.beta"' in body
    assert 'tvg-name="Beta Cinema"' in body
    assert 'tvg-country="GB"' in body
    assert 'group-title="cinema"' in body
    assert "#EXTVLCOPT:http-user-agent=KinoTestUA/2.0" in body
    assert "#EXTVLCOPT:http-referrer=https://beta.example.com/" in body
    assert "https://streams.example.com/beta.m3u8" in body
    assert 'tvg-id="ch.gamma"' in body
    assert "https://streams.example.com/gamma.m3u8" in body
    assert "https://streams.example.com/alpha.m3u8" not in body
    # Favorite order preserved in export (beta before gamma)
    assert body.index("ch.beta") < body.index("ch.gamma")

    # Export filtered by category & query
    exp_q = client.get("/api/iptv/export.m3u", params={"category": "news", "q": "Alpha"})
    assert exp_q.status_code == 200
    assert 'tvg-logo="https://example.com/a.png"' in exp_q.text
    assert 'tvg-language="eng"' in exp_q.text
    assert "https://streams.example.com/alpha.m3u8" in exp_q.text
    assert "https://streams.example.com/beta.m3u8" not in exp_q.text
