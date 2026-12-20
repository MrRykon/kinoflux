"""Unified discovery & metadata catalog (AniList, TVMaze, TMDB optional, and Open Cinema)."""

from __future__ import annotations

import html
import re
import time
from typing import Any, Optional

import httpx

from kinoflux.models import MediaItem, MediaKind

ANILIST_URL = "https://graphql.anilist.co"
TVMAZE_URL = "https://api.tvmaze.com"
TMDB_URL = "https://api.themoviedb.org/3"
ARCHIVE_SEARCH_URL = "https://archive.org/advancedsearch.php"

_CACHE_TTL_SEC = 15 * 60
_cache: dict[str, tuple[float, list[MediaItem]]] = {}
_HTML_TAG_RE = re.compile(r"<[^>]+>")

# Curated open-licensed cinema films with real playable & downloadable MP4 streams
OPEN_CINEMA_HIGHLIGHTS: list[MediaItem] = [
    MediaItem(
        id="open-sintel",
        title="Sintel",
        kind="movie",
        year="2010",
        rating=8.2,
        poster="/static/assets/posters/sintel.jpg",
        banner="/static/assets/posters/sintel.jpg",
        overview=(
            "A lonely young woman, Sintel, helps and befriends a dragon whom she calls Scales. "
            "When he is kidnapped by an adult dragon, Sintel decides to embark on a dangerous quest "
            "to find her lost friend."
        ),
        genres=["Fantasy", "Adventure", "Animation"],
        source="Blender Open",
        external_url="https://durian.blender.org/",
        stream_url="https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/Sintel.mp4",
        duration="14m",
        status="Open License",
    ),
    MediaItem(
        id="open-tears-of-steel",
        title="Tears of Steel",
        kind="movie",
        year="2012",
        rating=7.6,
        poster="/static/assets/posters/tears-of-steel.jpg",
        banner="/static/assets/posters/tears-of-steel.jpg",
        overview=(
            "Set in a futuristic Amsterdam, a group of warriors and scientists gather at the Oude Kerk "
            "to stage a crucial event from the past in a desperate attempt to rescue the world from destructive robots."
        ),
        genres=["Sci-Fi", "Action", "Short"],
        source="Blender Open",
        external_url="https://mango.blender.org/",
        stream_url="https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/TearsOfSteel.mp4",
        duration="12m",
        status="Open License",
    ),
    MediaItem(
        id="open-big-buck-bunny",
        title="Big Buck Bunny",
        kind="movie",
        year="2008",
        rating=7.4,
        poster="/static/assets/posters/big-buck-bunny.jpg",
        banner="/static/assets/posters/big-buck-bunny.jpg",
        overview=(
            "A giant rabbit with a heart bigger than himself wakes to find three bullying rodents "
            "harassing the forest creatures—and crafts a playful, unforgettable retaliation."
        ),
        genres=["Comedy", "Animation", "Family"],
        source="Blender Open",
        external_url="https://peach.blender.org/",
        stream_url="https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/BigBuckBunny.mp4",
        duration="10m",
        status="Open License",
    ),
    MediaItem(
        id="open-elephants-dream",
        title="Elephants Dream",
        kind="movie",
        year="2006",
        rating=6.9,
        poster="/static/assets/posters/elephants-dream.jpg",
        banner="/static/assets/posters/elephants-dream.jpg",
        overview=(
            "The world's first open movie: Proog and Emo navigate a surreal, shifting mechanical labyrinth "
            "where perception and obsession collide."
        ),
        genres=["Sci-Fi", "Surreal", "Animation"],
        source="Blender Open",
        external_url="https://orange.blender.org/",
        stream_url="https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ElephantsDream.mp4",
        duration="11m",
        status="Open License",
    ),
    MediaItem(
        id="open-night-living-dead",
        title="Night of the Living Dead",
        kind="movie",
        year="1968",
        rating=7.9,
        poster="https://archive.org/services/img/night_of_the_living_dead",
        banner="https://archive.org/services/img/night_of_the_living_dead",
        overview=(
            "George A. Romero's landmark classic following strangers trapped in a rural farmhouse "
            "as a mysterious phenomenon sweeps across the countryside."
        ),
        genres=["Horror", "Classic", "Thriller"],
        source="Internet Archive",
        external_url="https://archive.org/details/night_of_the_living_dead",
        stream_url="https://archive.org/download/night_of_the_living_dead/night_of_the_living_dead_512kb.mp4",
        duration="96m",
        status="Public Domain",
    ),
    MediaItem(
        id="open-his-girl-friday",
        title="His Girl Friday",
        kind="movie",
        year="1940",
        rating=7.8,
        poster="https://archive.org/services/img/his_girl_friday",
        banner="https://archive.org/services/img/his_girl_friday",
        overview=(
            "A razor-sharp screwball comedy in which a newspaper editor pulls every trick in the book "
            "to keep his star reporter—and ex-wife—from leaving the newsroom."
        ),
        genres=["Comedy", "Romance", "Classic"],
        source="Internet Archive",
        external_url="https://archive.org/details/his_girl_friday",
        stream_url="https://archive.org/download/his_girl_friday/his_girl_friday_512kb.mp4",
        duration="92m",
        status="Public Domain",
    ),
]


def _strip_html(text: Optional[str]) -> str:
    if not text:
        return ""
    cleaned = _HTML_TAG_RE.sub(" ", text)
    cleaned = html.unescape(cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _cache_get(key: str) -> Optional[list[MediaItem]]:
    entry = _cache.get(key)
    if entry and (time.monotonic() - entry[0]) < _CACHE_TTL_SEC:
        return entry[1]
    return None


def _cache_set(key: str, items: list[MediaItem]) -> None:
    if items:
        _cache[key] = (time.monotonic(), items)


def clear_catalog_cache() -> None:
    _cache.clear()


def normalize_anilist_media(node: dict[str, Any]) -> MediaItem:
    title_obj = node.get("title") or {}
    title = title_obj.get("english") or title_obj.get("romaji") or title_obj.get("native") or "Untitled Anime"
    cover = node.get("coverImage") or {}
    score = node.get("averageScore")
    trailer = node.get("trailer") or {}
    trailer_url = None
    if trailer.get("site") == "youtube" and trailer.get("id"):
        trailer_url = f"https://www.youtube.com/watch?v={trailer['id']}"
    year = node.get("seasonYear") or (node.get("startDate") or {}).get("year")
    return MediaItem(
        id=f"anilist-{node.get('id')}",
        title=str(title),
        kind="anime",
        year=str(year) if year else None,
        rating=round(float(score) / 10.0, 1) if score else None,
        poster=cover.get("extraLarge") or cover.get("large"),
        banner=node.get("bannerImage") or cover.get("extraLarge"),
        overview=_strip_html(node.get("description")),
        genres=list(node.get("genres") or [])[:4],
        episodes=node.get("episodes"),
        status=str(node.get("status") or "").replace("_", " ").title() or None,
        source="AniList",
        external_url=node.get("siteUrl"),
        trailer_url=trailer_url,
    )


def normalize_tvmaze_show(show: dict[str, Any]) -> MediaItem:
    img = show.get("image") or {}
    rating_obj = show.get("rating") or {}
    premiered = show.get("premiered") or ""
    year = premiered[:4] if len(premiered) >= 4 else None
    avg = rating_obj.get("average")
    return MediaItem(
        id=f"tvmaze-{show.get('id')}",
        title=str(show.get("name") or "Untitled Series"),
        kind="tv",
        year=year,
        rating=round(float(avg), 1) if avg is not None else None,
        poster=img.get("original") or img.get("medium"),
        banner=img.get("original") or img.get("medium"),
        overview=_strip_html(show.get("summary")),
        genres=list(show.get("genres") or [])[:4],
        status=show.get("status"),
        source="TVMaze",
        external_url=show.get("url") or show.get("officialSite"),
    )


def normalize_tmdb_item(item: dict[str, Any], media_kind: MediaKind) -> MediaItem:
    title = item.get("title") or item.get("name") or "Untitled"
    date_str = item.get("release_date") or item.get("first_air_date") or ""
    year = date_str[:4] if len(date_str) >= 4 else None
    poster_path = item.get("poster_path")
    backdrop_path = item.get("backdrop_path")
    vote = item.get("vote_average")
    return MediaItem(
        id=f"tmdb-{media_kind}-{item.get('id')}",
        title=str(title),
        kind=media_kind,
        year=year,
        rating=round(float(vote), 1) if vote else None,
        poster=f"https://image.tmdb.org/t/p/w500{poster_path}" if poster_path else None,
        banner=f"https://image.tmdb.org/t/p/w1280{backdrop_path}" if backdrop_path else None,
        overview=str(item.get("overview") or "").strip(),
        genres=[],
        source="TMDB",
        external_url=f"https://www.themoviedb.org/{'movie' if media_kind == 'movie' else 'tv'}/{item.get('id')}",
    )


def normalize_archive_doc(doc: dict[str, Any]) -> MediaItem:
    identifier = str(doc.get("identifier") or "")
    title = str(doc.get("title") or identifier or "Archive Film")
    desc = doc.get("description")
    if isinstance(desc, list):
        desc = " ".join(str(x) for x in desc)
    year_raw = doc.get("year")
    return MediaItem(
        id=f"archive-{identifier}",
        title=title,
        kind="movie",
        year=str(year_raw)[:4] if year_raw else None,
        rating=None,
        poster=f"https://archive.org/services/img/{identifier}" if identifier else None,
        banner=f"https://archive.org/services/img/{identifier}" if identifier else None,
        overview=_strip_html(str(desc or "")),
        genres=["Open Cinema"],
        source="Internet Archive",
        external_url=f"https://archive.org/details/{identifier}" if identifier else None,
        status="Public Domain",
    )


async def fetch_anilist(query: Optional[str] = None, page: int = 1, per_page: int = 12) -> list[MediaItem]:
    cache_key = f"anilist:{query or 'trending'}:{page}:{per_page}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    if query:
        gql = """
        query ($search: String, $page: Int, $perPage: Int) {
          Page(page: $page, perPage: $perPage) {
            media(search: $search, type: ANIME, sort: POPULARITY_DESC, isAdult: false) {
              id title { english romaji native } averageScore seasonYear startDate { year }
              coverImage { large extraLarge } bannerImage description(asHtml: false)
              genres episodes status siteUrl trailer { id site }
            }
          }
        }
        """
        variables: dict[str, Any] = {"search": query, "page": page, "perPage": per_page}
    else:
        gql = """
        query ($page: Int, $perPage: Int) {
          Page(page: $page, perPage: $perPage) {
            media(type: ANIME, sort: TRENDING_DESC, isAdult: false) {
              id title { english romaji native } averageScore seasonYear startDate { year }
              coverImage { large extraLarge } bannerImage description(asHtml: false)
              genres episodes status siteUrl trailer { id site }
            }
          }
        }
        """
        variables = {"page": page, "perPage": per_page}

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.post(ANILIST_URL, json={"query": gql, "variables": variables})
            resp.raise_for_status()
            payload = resp.json()
            media_list = ((payload.get("data") or {}).get("Page") or {}).get("media") or []
            items = [normalize_anilist_media(m) for m in media_list]
            _cache_set(cache_key, items)
            return items
    except Exception:  # noqa: BLE001
        return []


async def fetch_tvmaze(query: Optional[str] = None, page: int = 1, limit: int = 12) -> list[MediaItem]:
    cache_key = f"tvmaze:{query or 'trending'}:{page}:{limit}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            if query:
                resp = await client.get(f"{TVMAZE_URL}/search/shows", params={"q": query})
                resp.raise_for_status()
                raw = resp.json()
                items = [normalize_tvmaze_show(entry["show"]) for entry in raw if isinstance(entry, dict) and entry.get("show")]
            else:
                resp = await client.get(f"{TVMAZE_URL}/shows", params={"page": max(0, page - 1)})
                resp.raise_for_status()
                raw = resp.json()
                ranked = sorted(
                    (s for s in raw if isinstance(s, dict) and s.get("image")),
                    key=lambda s: float((s.get("rating") or {}).get("average") or 0),
                    reverse=True,
                )
                items = [normalize_tvmaze_show(s) for s in ranked[:limit]]
            _cache_set(cache_key, items[:limit])
            return items[:limit]
    except Exception:  # noqa: BLE001
        return []


async def fetch_tmdb(
    api_key: str,
    kind: MediaKind = "movie",
    query: Optional[str] = None,
    page: int = 1,
    limit: int = 12,
) -> list[MediaItem]:
    if not api_key:
        return []
    cache_key = f"tmdb:{kind}:{query or 'trending'}:{page}:{limit}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    tmdb_type = "movie" if kind == "movie" else "tv"
    url = f"{TMDB_URL}/search/{tmdb_type}" if query else f"{TMDB_URL}/trending/{tmdb_type}/week"
    params: dict[str, Any] = {"api_key": api_key, "page": page}
    if query:
        params["query"] = query

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            results = resp.json().get("results") or []
            items = [normalize_tmdb_item(r, kind) for r in results[:limit]]
            _cache_set(cache_key, items)
            return items
    except Exception:  # noqa: BLE001
        return []


async def fetch_archive_movies(query: Optional[str] = None, page: int = 1, limit: int = 10) -> list[MediaItem]:
    cache_key = f"archive:{query or 'featured'}:{page}:{limit}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    if query:
        q = f"mediatype:movies AND title:({query})"
    else:
        q = "mediatype:movies AND collection:(feature_films OR classic_tv)"

    params = {
        "q": q,
        "fl[]": ["identifier", "title", "description", "year", "downloads"],
        "sort[]": "downloads desc",
        "rows": limit,
        "page": page,
        "output": "json",
    }
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.get(ARCHIVE_SEARCH_URL, params=params)
            resp.raise_for_status()
            docs = ((resp.json().get("response") or {}).get("docs")) or []
            items = [normalize_archive_doc(d) for d in docs if d.get("identifier")]
            _cache_set(cache_key, items)
            return items
    except Exception:  # noqa: BLE001
        return []


async def discover_catalog(
    kind: str = "all",
    page: int = 1,
    tmdb_api_key: str = "",
) -> list[MediaItem]:
    kind_norm = kind.lower().strip()
    if kind_norm == "anime":
        return await fetch_anilist(page=page, per_page=16)

    if kind_norm == "tv":
        if tmdb_api_key:
            items = await fetch_tmdb(tmdb_api_key, kind="tv", page=page, limit=16)
            if items:
                return items
        return await fetch_tvmaze(page=page, limit=16)

    if kind_norm == "movie":
        if tmdb_api_key:
            tmdb_items = await fetch_tmdb(tmdb_api_key, kind="movie", page=page, limit=12)
            if tmdb_items:
                combined = OPEN_CINEMA_HIGHLIGHTS[:4] + tmdb_items
            else:
                combined = list(OPEN_CINEMA_HIGHLIGHTS) + await fetch_archive_movies(page=page, limit=10)
        else:
            archive = await fetch_archive_movies(page=page, limit=12)
            combined = list(OPEN_CINEMA_HIGHLIGHTS) + archive
        seen_titles: set[str] = set()
        deduped: list[MediaItem] = []
        for item in combined:
            key = item.title.strip().lower()
            if key not in seen_titles:
                seen_titles.add(key)
                deduped.append(item)
        return deduped

    # "all": balanced cinematic mix across Open Cinema Movies, TV Shows, and Anime
    movies = (
        await fetch_tmdb(tmdb_api_key, kind="movie", page=page, limit=4)
        if tmdb_api_key
        else []
    )
    if not movies:
        movies = list(OPEN_CINEMA_HIGHLIGHTS[:4])
    tv = await fetch_tvmaze(page=page, limit=4)
    anime = await fetch_anilist(page=page, per_page=4)
    # Interleave so the Discover grid feels lively and varied
    merged: list[MediaItem] = []
    max_len = max(len(movies), len(tv), len(anime))
    for i in range(max_len):
        if i < len(movies):
            merged.append(movies[i])
        if i < len(anime):
            merged.append(anime[i])
        if i < len(tv):
            merged.append(tv[i])
    return merged


async def search_catalog(
    query: str,
    kind: str = "all",
    tmdb_api_key: str = "",
) -> list[MediaItem]:
    q = query.strip()
    if not q:
        return await discover_catalog(kind=kind, tmdb_api_key=tmdb_api_key)

    kind_norm = kind.lower().strip()
    results: list[MediaItem] = []

    if kind_norm in ("all", "movie"):
        # Check open highlights first
        ql = q.lower()
        for item in OPEN_CINEMA_HIGHLIGHTS:
            if ql in item.title.lower() or ql in item.overview.lower():
                results.append(item)
        if tmdb_api_key:
            results.extend(await fetch_tmdb(tmdb_api_key, kind="movie", query=q, limit=10))
        results.extend(await fetch_archive_movies(query=q, limit=8))

    if kind_norm in ("all", "anime"):
        results.extend(await fetch_anilist(query=q, per_page=10))

    if kind_norm in ("all", "tv"):
        if tmdb_api_key:
            results.extend(await fetch_tmdb(tmdb_api_key, kind="tv", query=q, limit=8))
        results.extend(await fetch_tvmaze(query=q, limit=10))

    # Deduplicate by id
    seen: set[str] = set()
    deduped: list[MediaItem] = []
    for item in results:
        if item.id not in seen:
            seen.add(item.id)
            deduped.append(item)
    return deduped
