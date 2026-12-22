"""Comprehensive unit & API tests for Kinoflux."""

from __future__ import annotations

import json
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
    monkeypatch.setattr(iptv, "CACHE_FILE", tmp_path / "iptv_org.json")
    monkeypatch.setattr(iptv, "SOURCES_FILE", tmp_path / "iptv_sources.json")
    monkeypatch.setattr(iptv, "FAVORITES_FILE", tmp_path / "iptv_favorites.json")
    monkeypatch.setattr(downloader, "HISTORY_FILE", tmp_path / "history.json")
    monkeypatch.setattr(providers, "ADDONS_FILE", tmp_path / "addons.json")
    server.download_manager.jobs.clear()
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

