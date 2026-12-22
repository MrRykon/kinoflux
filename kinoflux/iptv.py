"""Live TV & IPTV Engine powered by iptv-org/iptv + custom M3U playlists + safe HLS proxy."""

from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import socket
import time
import uuid
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote, urljoin, urlparse

import httpx

from kinoflux.models import Channel, PlaylistSource

IPTV_ORG_API = "https://iptv-org.github.io/api"
CONFIG_DIR = Path.home() / ".kinoflux"
CACHE_FILE = CONFIG_DIR / "cache" / "iptv_org.json"
SOURCES_FILE = CONFIG_DIR / "iptv_sources.json"
FAVORITES_FILE = CONFIG_DIR / "iptv_favorites.json"

_CACHE_TTL_SEC = 6 * 3600
_ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')

# Instant-ready curated public broadcast channels so Live TV opens immediately even offline
FEATURED_CHANNELS: list[Channel] = [
    Channel(
        id="featured-nasa-tv",
        name="NASA TV Public HD",
        stream_url="https://ntv1.akamaized.net/hls/live/2014075/NASA-NTV1-HLS/master.m3u8",
        logo="",
        country="US",
        categories=["science", "documentary"],
        languages=["eng"],
        quality="1080p",
        source_playlist="Kinoflux Featured",
    ),
    Channel(
        id="featured-france24-en",
        name="France 24 English",
        stream_url="https://static.france24.com/live/F24_EN_HI_HLS/live_web.m3u8",
        logo="",
        country="FR",
        categories=["news"],
        languages=["eng"],
        quality="720p",
        source_playlist="Kinoflux Featured",
    ),
    Channel(
        id="featured-dw-en",
        name="DW English HD",
        stream_url="https://dwamdstream102.akamaized.net/hls/live/2015525/dwstream102/index.m3u8",
        logo="",
        country="DE",
        categories=["news", "documentary"],
        languages=["eng"],
        quality="1080p",
        source_playlist="Kinoflux Featured",
    ),
    Channel(
        id="featured-nhk-world",
        name="NHK World Japan",
        stream_url="https://nhkwlive-ojp.akamaized.net/hls/live/2003459/nhkwlive-ojp-en/index.m3u8",
        logo="",
        country="JP",
        categories=["news", "culture"],
        languages=["eng"],
        quality="1080p",
        source_playlist="Kinoflux Featured",
    ),
    Channel(
        id="featured-al-jazeera-en",
        name="Al Jazeera English",
        stream_url="https://live-hls-web-aje.getaj.net/AJE/01.m3u8",
        logo="",
        country="QA",
        categories=["news"],
        languages=["eng"],
        quality="1080p",
        source_playlist="Kinoflux Featured",
    ),
    Channel(
        id="featured-mux-cinema",
        name="Mux Open Test Stream",
        stream_url="https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8",
        logo="",
        country="US",
        categories=["movies", "animation"],
        languages=["eng"],
        quality="1080p",
        source_playlist="Kinoflux Featured",
    ),
]


def _make_channel_id(name: str, url: str) -> str:
    digest = hashlib.sha1(f"{name}|{url}".encode("utf-8")).hexdigest()[:12]
    return f"ch-{digest}"


def parse_m3u(content: str, source_name: str = "Custom M3U") -> list[Channel]:
    """Parse M3U / M3U8 playlists extracting EXTINF attributes and EXTVLCOPT headers."""
    channels: list[Channel] = []
    meta: dict[str, Any] = {}
    headers: dict[str, str] = {}

    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        if line.startswith("#EXTINF:"):
            attrs = dict(_ATTR_RE.findall(line))
            comma_idx = line.rfind(",")
            display_name = line[comma_idx + 1 :].strip() if comma_idx != -1 else attrs.get("tvg-name", "Unnamed Channel")
            group = attrs.get("group-title", "").strip()
            categories = [c.strip().lower() for c in group.split(";") if c.strip()] if group else ["general"]
            lang = attrs.get("tvg-language", "").strip()
            languages = [l.strip().lower() for l in lang.split(";") if l.strip()] if lang else []
            meta = {
                "tvg_id": attrs.get("tvg-id", "").strip(),
                "name": display_name or attrs.get("tvg-name", "Unnamed Channel"),
                "logo": attrs.get("tvg-logo", "").strip() or None,
                "country": attrs.get("tvg-country", "").strip().upper() or None,
                "categories": categories,
                "languages": languages,
            }
            headers = {}
        elif line.startswith("#EXTVLCOPT:"):
            opt = line[len("#EXTVLCOPT:") :].strip()
            if opt.startswith("http-user-agent="):
                headers["User-Agent"] = opt.split("=", 1)[1].strip()
            elif opt.startswith("http-referrer=") or opt.startswith("http-referer="):
                headers["Referer"] = opt.split("=", 1)[1].strip()
        elif line.startswith("#"):
            continue
        elif line.startswith(("http://", "https://")):
            name = meta.get("name") or urlparse(line).path.rsplit("/", 1)[-1] or "Live Stream"
            ch_id = meta.get("tvg_id") or _make_channel_id(name, line)
            channels.append(
                Channel(
                    id=ch_id,
                    name=name,
                    stream_url=line,
                    logo=meta.get("logo"),
                    country=meta.get("country"),
                    categories=meta.get("categories") or ["general"],
                    languages=meta.get("languages") or [],
                    source_playlist=source_name,
                    headers=dict(headers),
                )
            )
            meta = {}
            headers = {}

    return channels


def is_safe_public_url(url: str) -> bool:
    """Validate that a URL targets a public HTTP(S) host to prevent SSRF via the HLS proxy."""
    try:
        parsed = urlparse(url)
    except Exception:  # noqa: BLE001
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = parsed.hostname
    if not host:
        return False
    host_lower = host.lower()
    if host_lower in ("localhost", "localhost.localdomain") or host_lower.endswith(".local"):
        return False
    try:
        ip = ipaddress.ip_address(host_lower)
        return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified)
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except OSError:
        return False
    if not infos:
        return False
    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
                return False
        except ValueError:
            return False
    return True


def rewrite_m3u8_urls(playlist_text: str, base_url: str, proxy_prefix: str = "/api/iptv/proxy?url=") -> str:
    """Rewrite relative and absolute segment/variant URIs inside an HLS playlist through the local proxy."""
    rewritten: list[str] = []
    uri_attr_re = re.compile(r'URI="([^"]+)"')

    for line in playlist_text.splitlines():
        stripped = line.strip()
        if not stripped:
            rewritten.append(line)
            continue
        if stripped.startswith("#"):
            if 'URI="' in stripped:
                def _repl(match: re.Match[str]) -> str:
                    abs_u = urljoin(base_url, match.group(1))
                    return f'URI="{proxy_prefix}{quote(abs_u, safe="")}"'
                rewritten.append(uri_attr_re.sub(_repl, line))
            else:
                rewritten.append(line)
        else:
            abs_u = urljoin(base_url, stripped)
            rewritten.append(f"{proxy_prefix}{quote(abs_u, safe='')}")
    return "\n".join(rewritten)


def load_favorites() -> set[str]:
    if FAVORITES_FILE.exists():
        try:
            data = json.loads(FAVORITES_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return set(str(x) for x in data)
        except (OSError, ValueError):
            pass
    return set()


def save_favorites(favs: set[str]) -> None:
    FAVORITES_FILE.parent.mkdir(parents=True, exist_ok=True)
    FAVORITES_FILE.write_text(json.dumps(sorted(favs), indent=2), encoding="utf-8")


def toggle_favorite(channel_id: str) -> bool:
    favs = load_favorites()
    if channel_id in favs:
        favs.remove(channel_id)
        is_fav = False
    else:
        favs.add(channel_id)
        is_fav = True
    save_favorites(favs)
    return is_fav


def _load_custom_sources_raw() -> list[dict[str, Any]]:
    if SOURCES_FILE.exists():
        try:
            data = json.loads(SOURCES_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
        except (OSError, ValueError):
            pass
    return []


def _save_custom_sources_raw(sources: list[dict[str, Any]]) -> None:
    SOURCES_FILE.parent.mkdir(parents=True, exist_ok=True)
    SOURCES_FILE.write_text(json.dumps(sources, indent=2), encoding="utf-8")


def list_playlists() -> list[PlaylistSource]:
    iptv_org_channels = _load_cached_iptv_org()
    sources = [
        PlaylistSource(
            id="builtin-featured",
            name="Kinoflux Featured (Instant HD)",
            url=None,
            channel_count=len(FEATURED_CHANNELS),
            builtin=True,
            enabled=True,
        ),
        PlaylistSource(
            id="builtin-iptv-org",
            name="iptv-org Global Directory",
            url="https://iptv-org.github.io/iptv/index.m3u",
            channel_count=len(iptv_org_channels),
            builtin=True,
            enabled=True,
        ),
    ]
    for item in _load_custom_sources_raw():
        sources.append(
            PlaylistSource(
                id=item["id"],
                name=item["name"],
                url=item.get("url"),
                channel_count=len(item.get("channels") or []),
                builtin=False,
                enabled=bool(item.get("enabled", True)),
            )
        )
    return sources


async def add_custom_playlist(name: str, url: Optional[str] = None, raw_m3u: Optional[str] = None) -> PlaylistSource:
    content = ""
    if raw_m3u and raw_m3u.strip():
        content = raw_m3u
    elif url and url.strip():
        if not is_safe_public_url(url.strip()):
            raise ValueError("Playlist URL must be a valid public HTTP/HTTPS address.")
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            resp = await client.get(url.strip(), headers={"User-Agent": "Kinoflux/0.1"})
            resp.raise_for_status()
            content = resp.text
    else:
        raise ValueError("Provide either a playlist URL or raw M3U content.")

    channels = parse_m3u(content, source_name=name.strip())
    if not channels:
        raise ValueError("No valid HTTP/HTTPS streams were found in the M3U playlist.")

    pid = f"pl-{uuid.uuid4().hex[:10]}"
    entry = {
        "id": pid,
        "name": name.strip(),
        "url": url.strip() if url else None,
        "enabled": True,
        "channels": [c.model_dump(mode="json") for c in channels[:1500]],
    }
    raw_list = _load_custom_sources_raw()
    raw_list.append(entry)
    _save_custom_sources_raw(raw_list)
    return PlaylistSource(
        id=pid,
        name=entry["name"],
        url=entry["url"],
        channel_count=len(entry["channels"]),
        builtin=False,
        enabled=True,
    )


def delete_custom_playlist(playlist_id: str) -> bool:
    raw_list = _load_custom_sources_raw()
    filtered = [s for s in raw_list if s.get("id") != playlist_id]
    if len(filtered) == len(raw_list):
        return False
    _save_custom_sources_raw(filtered)
    return True


def _load_cached_iptv_org() -> list[Channel]:
    if not CACHE_FILE.exists():
        return []
    try:
        payload = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        rows = payload.get("channels") or []
        return [Channel.model_validate(r) for r in rows]
    except (OSError, ValueError):
        return []


def _cache_is_fresh() -> bool:
    if not CACHE_FILE.exists():
        return False
    try:
        payload = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        ts = float(payload.get("fetched_at") or 0)
        return (time.time() - ts) < _CACHE_TTL_SEC
    except (OSError, ValueError):
        return False


async def refresh_iptv_org(force: bool = False) -> int:
    """Fetch and merge iptv-org API JSON tables into a local cache."""
    if not force and _cache_is_fresh():
        return len(_load_cached_iptv_org())

    async with httpx.AsyncClient(timeout=25.0) as client:
        ch_resp, st_resp, lg_resp = await _gather_iptv_api(client)

    channels_meta: dict[str, dict[str, Any]] = {}
    for ch in ch_resp:
        cid = ch.get("id")
        if cid and not ch.get("closed"):
            channels_meta[cid] = ch

    logos_map: dict[str, str] = {}
    for lg in lg_resp:
        cid = lg.get("channel")
        lurl = lg.get("url")
        if cid and lurl and cid not in logos_map:
            logos_map[cid] = str(lurl)

    merged: list[Channel] = []
    seen_ids: set[str] = set()
    for st in st_resp:
        url = str(st.get("url") or "")
        if not url.startswith(("https://", "http://")):
            continue
        cid = st.get("channel") or ""
        if not cid or cid in seen_ids:
            continue
        meta = channels_meta.get(cid)
        if not meta:
            continue
        seen_ids.add(cid)
        headers: dict[str, str] = {}
        if st.get("referrer"):
            headers["Referer"] = str(st["referrer"])
        if st.get("user_agent"):
            headers["User-Agent"] = str(st["user_agent"])
        merged.append(
            Channel(
                id=str(cid),
                name=str(meta.get("name") or cid),
                stream_url=url,
                logo=logos_map.get(cid),
                country=str(meta.get("country") or "").upper() or None,
                categories=[str(c).lower() for c in (meta.get("categories") or ["general"])],
                languages=[],
                quality=str(st.get("quality") or "") or None,
                is_nsfw=bool(meta.get("is_nsfw", False)),
                source_playlist="iptv-org",
                headers=headers,
            )
        )
        # Keep local cache brisk & snappy while covering thousands of active channels
        if len(merged) >= 2500:
            break

    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    CACHE_FILE.write_text(
        json.dumps(
            {
                "fetched_at": time.time(),
                "channels": [c.model_dump(mode="json") for c in merged],
            }
        ),
        encoding="utf-8",
    )
    return len(merged)


async def _gather_iptv_api(client: httpx.AsyncClient) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    import asyncio

    async def _get_json(name: str) -> list[dict[str, Any]]:
        try:
            r = await client.get(f"{IPTV_ORG_API}/{name}.json")
            r.raise_for_status()
            data = r.json()
            return data if isinstance(data, list) else []
        except Exception:  # noqa: BLE001
            return []

    return await asyncio.gather(
        _get_json("channels"),
        _get_json("streams"),
        _get_json("logos"),
    )


def get_all_channels(nsfw_filter: bool = True) -> list[Channel]:
    favs = load_favorites()
    combined: list[Channel] = []
    seen_urls: set[str] = set()

    def _push(ch: Channel) -> None:
        if nsfw_filter and ch.is_nsfw:
            return
        if ch.stream_url in seen_urls:
            return
        seen_urls.add(ch.stream_url)
        ch_copy = ch.model_copy(update={"is_favorite": ch.id in favs})
        combined.append(ch_copy)

    for ch in FEATURED_CHANNELS:
        _push(ch)
    for src in _load_custom_sources_raw():
        if not src.get("enabled", True):
            continue
        for raw_ch in src.get("channels") or []:
            try:
                _push(Channel.model_validate(raw_ch))
            except ValueError:
                pass
    for ch in _load_cached_iptv_org():
        _push(ch)

    return combined


def query_channels(
    q: str = "",
    category: str = "",
    country: str = "",
    favorites_only: bool = False,
    limit: int = 100,
    offset: int = 0,
    nsfw_filter: bool = True,
) -> tuple[list[Channel], int]:
    all_ch = get_all_channels(nsfw_filter=nsfw_filter)
    ql = q.strip().lower()
    cat = category.strip().lower()
    cty = country.strip().upper()

    filtered: list[Channel] = []
    for ch in all_ch:
        if favorites_only and not ch.is_favorite:
            continue
        if ql and ql not in ch.name.lower() and ql not in (ch.country or "").lower() and not any(ql in c for c in ch.categories):
            continue
        if cat and cat != "all" and cat not in [c.lower() for c in ch.categories]:
            continue
        if cty and cty != "ALL" and (ch.country or "").upper() != cty:
            continue
        filtered.append(ch)

    # Stable sort puts favorites first while preserving relative order in each group
    filtered.sort(key=lambda ch: 0 if ch.is_favorite else 1)

    total = len(filtered)
    return filtered[offset : offset + limit], total


def _m3u_attr_escape(value: str) -> str:
    return value.replace("\r", " ").replace("\n", " ").replace('"', "'").strip()


def export_channels_m3u(channels: list[Channel]) -> str:
    """Serialize channels into a valid #EXTM3U playlist with #EXTINF attributes and #EXTVLCOPT headers."""
    lines = ["#EXTM3U"]
    for ch in channels:
        safe_name = ch.name.replace("\r", " ").replace("\n", " ").strip() or ch.id
        attrs = [f'tvg-id="{_m3u_attr_escape(ch.id)}"', f'tvg-name="{_m3u_attr_escape(safe_name)}"']
        if ch.logo:
            attrs.append(f'tvg-logo="{_m3u_attr_escape(ch.logo)}"')
        if ch.country:
            attrs.append(f'tvg-country="{_m3u_attr_escape(ch.country.upper())}"')
        if ch.languages:
            attrs.append(f'tvg-language="{_m3u_attr_escape(";".join(ch.languages))}"')
        if ch.categories:
            attrs.append(f'group-title="{_m3u_attr_escape(";".join(ch.categories))}"')
        lines.append(f'#EXTINF:-1 {" ".join(attrs)},{safe_name}')
        ua = ch.headers.get("User-Agent")
        if ua:
            clean_ua = ua.replace("\r", "").replace("\n", "").strip()
            if clean_ua:
                lines.append(f"#EXTVLCOPT:http-user-agent={clean_ua}")
        ref = ch.headers.get("Referer")
        if ref:
            clean_ref = ref.replace("\r", "").replace("\n", "").strip()
            if clean_ref:
                lines.append(f"#EXTVLCOPT:http-referrer={clean_ref}")
        lines.append(ch.stream_url.strip())
    return "\n".join(lines) + "\n"


def get_iptv_meta(nsfw_filter: bool = True) -> dict[str, Any]:
    all_ch = get_all_channels(nsfw_filter=nsfw_filter)
    cat_counts: dict[str, int] = {}
    cty_counts: dict[str, int] = {}
    for ch in all_ch:
        for cat in ch.categories:
            cat_counts[cat] = cat_counts.get(cat, 0) + 1
        if ch.country:
            cty_counts[ch.country] = cty_counts.get(ch.country, 0) + 1

    categories = [{"name": k, "count": v} for k, v in sorted(cat_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:24]]
    countries = [{"code": k, "count": v} for k, v in sorted(cty_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:40]]
    return {
        "total_channels": len(all_ch),
        "categories": categories,
        "countries": countries,
        "cache_fresh": _cache_is_fresh(),
    }
