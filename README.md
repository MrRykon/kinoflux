<div align="center">

<img src="docs/assets/kinoflux-icon.png" alt="Kinoflux" width="128" height="128">

# Kinoflux

**Cinema, Anime & Live TV — one obsidian studio for discovery, streaming, DVR recording, and downloads.**

*Sibling project to [NeedleDrop](https://github.com/MrRykon/needledrop) — built for moving pictures, broadcast airwaves, and zero-clutter archiving.*

[![Version: 0.2.0](https://img.shields.io/badge/version-0.2.0-5cc8e6?style=flat-square&labelColor=15181e)](https://github.com/MrRykon/kinoflux/releases/latest)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-eef2f6?style=flat-square&labelColor=15181e)](https://www.python.org/)
[![Engines: FFmpeg + yt-dlp](https://img.shields.io/badge/engines-FFmpeg%20%7C%20yt--dlp%20%7C%20iptv--org-e5a46b?style=flat-square&labelColor=15181e)](#ecosystem--inspiration-matrix)
[![Design System: Stitch DESIGN.md](https://img.shields.io/badge/UI%2FUX-Stitch%20DESIGN.md-5cc8e6?style=flat-square&labelColor=15181e)](docs/DESIGN.md)
[![License: MIT](https://img.shields.io/badge/license-MIT-5ec49f?style=flat-square&labelColor=15181e)](LICENSE)

[Download App](#download-desktop-app) · [What's New in v0.2.0](#whats-new-in-v020) · [App Showcase](#app-showcase) · [Features](#features) · [Architecture](#how-it-works) · [Run from Source](#build-or-run-from-source)

</div>

---

## Download Desktop App

No Python install. No terminal wrestling. No hunting down `FFmpeg`. **Every installer bundles its own runtime, `yt-dlp`, `FFmpeg`, and native window shell** so Kinoflux launches like a dedicated broadcast appliance.

| Platform | Installer | Bundled Prerequisites |
| :--- | :--- | :--- |
| **Windows (x64 Installer)** | [Kinoflux-Setup-Windows-x64.exe](https://github.com/MrRykon/kinoflux/releases/latest/download/Kinoflux-Setup-Windows-x64.exe) | Python runtime, `yt-dlp`, `FFmpeg`, `certifi`, `FastAPI`, `pywebview`, Desktop shortcut |
| **Windows (x64 Portable ZIP)** | [Kinoflux-Portable-Windows-x64.zip](https://github.com/MrRykon/kinoflux/releases/latest/download/Kinoflux-Portable-Windows-x64.zip) | No installer needed — unzip anywhere & run `Kinoflux.exe` (fewer SmartScreen prompts) |
| **macOS** | [Kinoflux-macOS.dmg](https://github.com/MrRykon/kinoflux/releases/latest/download/Kinoflux-macOS.dmg) | Python runtime, `yt-dlp`, `FFmpeg`, `certifi`, `FastAPI`, ad-hoc signed `.app` bundle |
| **Linux (x64)** | [Kinoflux-Linux-x64.tar.gz](https://github.com/MrRykon/kinoflux/releases/latest/download/Kinoflux-Linux-x64.tar.gz) | Python runtime, `yt-dlp`, `FFmpeg`, `certifi`, `FastAPI`, `.desktop` entry & `install.sh` |
| **SHA-256 Checksums** | [SHA256SUMS.txt](https://github.com/MrRykon/kinoflux/releases/latest/download/SHA256SUMS.txt) | Official build checksums + GitHub Build Provenance Attestation |

> [Browse all releases & release notes](https://github.com/MrRykon/kinoflux/releases/latest) · Push a version tag (`git tag v0.2.0 && git push origin v0.2.0`) or manually trigger the **Release Desktop App** GitHub Action to build, smoke-test, attest, and publish installers automatically — Windows & Linux ship immediately while macOS attaches as soon as its runner finishes.
>
> **Note:** Unsigned builds may prompt **More info → Run anyway** on Windows SmartScreen or **Open Anyway** in macOS Privacy & Security. On Linux, extract the tarball and run `./Kinoflux/install.sh` for zero-sudo desktop menu integration.

---

## What's New in v0.2.0

A studio-grade polish pass built around faster daily archiving, seamless playback continuity, and zero-friction broadcast management:

- **Watchlist Workspace** — Dedicated sidebar **Watchlist** with live count badge. Bookmark movies, TV series, and anime straight from **Discover** cards or the media detail dialog, with instant Open & Remove actions persisted locally.
- **Continue Watching & Resume Playback** — The in-app HTML5 cinema player automatically saves playback progress (`POST /api/progress`) and resumes right where you left off. Library cards surface compact progress bars and timestamp chips.
- **Built-In FFmpeg Format Converter** — Remux or transcode any library item non-destructively into **`MKV`**, **`MP4`**, **`WEBM`**, **`MP3`**, or **`FLAC`** using the bundled `FFmpeg` binary (stream-copy fast path with safe transcode fallback — your original file is never overwritten).
- **Library Search, Safe Rename & Storage Stats** — Instant search (`?q=`), category filter chips (`All`, `Movies`, `TV`, `Anime`, `Live DVR`), a live storage strip (`items · GB stored`), and collision-checked file renaming locked safely inside the same directory.
- **Downloader Queue Retry & Telemetry** — Compact **`Active · Completed · Failed`** queue strip, one-click **Retry** on cancelled/failed jobs, plus **Retry Failed** and **Clear Completed** toolbar actions.
- **Live TV Favorites-First Guide & M3U Export** — Favorite channels stay pinned at the top of the Channel Guide with a subtle star indicator. Click **Export M3U** to download a standards-compliant `#EXTM3U` playlist (complete with `#EXTINF` metadata and `#EXTVLCOPT` headers) for your filtered view or favorites.
- **Keyboard Shortcuts Modal** — Press `?` anywhere (or use the footer trigger) to view all studio shortcuts: `⌘K` Search / URL, `⌘,` Settings, `?` Shortcuts, and `Esc` Close Dialog.

---

## App Showcase

### Discover — Movies, TV Shows & Anime
*Zero-key discovery across Blender Open Cinema, Internet Archive public-domain films, TVMaze series, and AniList anime — with optional TMDB API key support for theatrical releases.*

<div align="center">
  <img src="docs/assets/kinoflux-discover.png" alt="Kinoflux Discover Workspace" width="100%">
</div>

### Live TV & IPTV Broadcast Deck
*16:9 `hls.js` cinema stage routed through an SSRF-safe local CORS proxy, tungsten-amber `ON AIR` indicator, one-click FFmpeg **Live DVR recording**, `mpv`/`VLC` launcher, custom M3U playlist imports, and `iptv-org` channel guide.*

<div align="center">
  <img src="docs/assets/kinoflux-livetv.png" alt="Kinoflux Live TV IPTV Studio" width="100%">
</div>

### Universal Stream Downloader & Inspector
*Single URL or batch paste mode accepting `.m3u8`, `.mpd`, `.mp4`, YouTube, and Archive.org links — live variant probing (`1920x1080` down to `320x184` with bitrates), inline metadata editor, and real-time Server-Sent Events (SSE) progress queue.*

<div align="center">
  <img src="docs/assets/kinoflux-downloader.png" alt="Kinoflux Universal Downloader and Stream Inspector" width="100%">
</div>

### Engines, CLI Bridges & Stremio Addons
*Live system diagnostics across bundled core engines, optional ecosystem CLI bridges, external media players, and validated Stremio addon manifests.*

<div align="center">
  <img src="docs/assets/kinoflux-engines.png" alt="Kinoflux Engines and Ecosystem Bridges" width="100%">
</div>

---

## Features

- **Unified Cinema, TV & Anime Discovery** — Browse zero-key trending anime (**AniList GraphQL**), TV series (**TVMaze**), and open-license films (**Blender Open Movies** with bundled bespoke poster art + **Internet Archive**), or add a **TMDB API key** in Settings to unlock full theatrical metadata.
- **Watchlist & Continue Watching** — Save movies, TV series, and anime to your persistent **Watchlist** and pick up any library video exactly where you left off with automatic playback position tracking and card progress bars.
- **Live TV & IPTV Broadcast Studio** — Powered by the **[iptv-org/iptv](https://github.com/iptv-org/iptv)** global directory plus custom M3U/M3U8 playlist URLs or raw paste imports, complete with category/country filtering, favorites-first sorting, one-click **M3U playlist export**, and an **SSRF-protected local HLS CORS proxy**.
- **One-Click Live DVR Recording** — Capture any live IPTV broadcast straight into your Library as `.mkv` with graceful `FFmpeg` container finalization when you click **Stop & Save DVR**.
- **Universal Single & Batch Downloader** — Drop `.m3u8` (HLS), `.mpd` (DASH), `.mp4`/`.mkv`, YouTube, or Archive.org links; inspect available resolutions, bitrates, and subtitles before queueing with real-time **SSE progress streaming**, live queue stats, per-job **Retry**, **Retry Failed**, and **Clear Completed**.
- **Library, Converter & In-App Cinema Player** — Search and filter completed movies, TV episodes, anime, and DVR captures; inspect storage totals; safely **rename** files on disk; convert non-destructively to `MKV`/`MP4`/`WEBM`/`MP3`/`FLAC` via bundled `FFmpeg`; play back via HTTP Range requests or reveal folders natively in desktop mode.
- **Pluggable Ecosystem & External Player Forwarding** — Auto-detects `N_m3u8DL-RE`, `ani-cli`, `freeflix-cli`, `moviebox-tui`, `mpv`, `VLC`, and `IINA` (with `User-Agent`/`Referer` header forwarding) alongside **Stremio Addon** manifest management.
- **Adaptive Light & Dark Studio Design** — Engineered with a Stitch-compatible [`DESIGN.md`](docs/DESIGN.md) token specification, OS-synced `color-scheme: light dark`, live theme preview (`System` / `Dark` / `Light`), native `<dialog>` modals, keyboard shortcuts (`?`, `⌘K`, `⌘,`, `Esc`), and zero build step.
- **Branded Launch Splash & 3-Step Setup Wizard** — Animated orbital broadcast-wave startup check and guided first-run onboarding configuring your library folder, container, resolution, and theme.

---

## How It Works

```mermaid
flowchart LR
    A["Discover<br/>(AniList · TVMaze · TMDB · Open Cinema)"] --> D["Kinoflux Studio UI"]
    B["Live TV & IPTV<br/>(iptv-org + Custom M3U)"] --> C["SSRF-Safe Local HLS Proxy"]
    C --> D
    E["Direct / Batch URLs<br/>(.m3u8 · .mpd · .mp4 · yt-dlp)"] --> D
    D --> F{"Engine Waterfall"}
    F -->|Live DVR| G["FFmpeg DVR<br/>(Graceful Stop & Save)"]
    F -->|HLS / DASH| H["N_m3u8DL-RE / yt-dlp"]
    F -->|Direct / Web| I["FFmpeg / yt-dlp + Subs"]
    F -->|External Play| J["mpv / VLC / IINA<br/>(Header Forwarding)"]
    G --> K["Local Media Library<br/>(Movies · TV · Anime · Live DVR)"]
    H --> K
    I --> K
```

---

## Supported Formats & Streaming Protocols

| Protocol / Container | Role | Engine | Notes |
| :--- | :--- | :--- | :--- |
| **`.m3u8` (HLS)** | Live TV & VOD streaming / download | `hls.js` + Proxy / `N_m3u8DL-RE` / `yt-dlp` / `FFmpeg` | Master variant parsing, bitrate chips, DVR capture |
| **`.mpd` (DASH)** | Adaptive VOD streaming / download | `N_m3u8DL-RE` / `yt-dlp` | Automatic highest-quality track selection |
| **`MKV`** *(default)* | Movies, TV, Anime, Live DVR | `FFmpeg` / `yt-dlp` | Lossless container remux + embedded subtitles |
| **`MP4`** | Universal compatibility | `FFmpeg` / Direct HTTP | Phones, tablets, consoles, smart TVs |
| **`WEBM`** | Modern web video | `yt-dlp` / `FFmpeg` | Compact VP9 / AV1 archival |
| **`MP3` / `FLAC`** | Audio-only extraction | `yt-dlp` + `FFmpeg` | Soundtracks, concerts, podcasts |

---

## Ecosystem & Inspiration Matrix

Kinoflux weaves together ideas, protocols, and optional CLI bridges from six standout open-source projects:

| Project | Role in Kinoflux | Integration |
| :--- | :--- | :--- |
| **[truelockmc/streambert](https://github.com/truelockmc/streambert)** | Zero-tracker cinema/anime discovery UX | **AniList** anime metadata + optional **TMDB** movie/TV architecture & `.m3u8` download flow |
| **[AstraeLabs/VibraVid](https://github.com/AstraeLabs/VibraVid)** | High-speed adaptive stream downloading | Auto-detects **`N_m3u8DL-RE`** for multithreaded HLS/DASH downloads in the engine waterfall |
| **[freedy237/freeflix-cli](https://github.com/freedy237/freeflix-cli)** | Multi-source cinema & anime CLI | Surfaced in **Engines & Ecosystem Bridges** with install hint & live detection |
| **[pystardust/ani-cli](https://github.com/pystardust/ani-cli)** | Anime terminal browsing & playback | Surfaced as an optional local CLI bridge inside Kinoflux Engines |
| **[mesamirh/MovieBox-Tui](https://github.com/mesamirh/MovieBox-Tui)** | Stremio addons, IPTV & local players | **Stremio Addon** manifest manager + **`mpv`/`VLC`/`IINA`** launcher with HTTP header forwarding |
| **[iptv-org/iptv](https://github.com/iptv-org/iptv)** | Global public Live TV directory | Built-in live API sync (`channels`, `streams`, `logos`), M3U parser, country/category filters & favorites |

---

## Design System & Google Stitch

Kinoflux's entire visual language — matte obsidian housings (`#0d0f12`), brushed titanium copy (`#eef2f6`), optical cyan controls (`#5cc8e6`), and tungsten-amber broadcast signals (`#e5a46b`) — is documented in the open **[Google Stitch `DESIGN.md` format](docs/DESIGN.md)**, ready to import directly into Stitch for generating mobile or 10-foot TV companion layouts.

> **Adaptive Light Mode included:** Kinoflux respects your OS preference out of the box and offers live-preview `System` / `Dark` / `Light` switching inside **Settings** (`Ctrl/Cmd + ,`).

---

## Build or Run from Source

### Local Web Studio (Python + `uv`)

```bash
git clone https://github.com/MrRykon/kinoflux.git
cd kinoflux

uv venv
source .venv/bin/activate     # Windows: .venv\Scripts\activate
uv pip install -e ".[desktop]"

# Launch as a native desktop window (with automatic browser fallback)
kinoflux-app

# Or launch the local web studio in your browser
python -m kinoflux --open
```

### Self-Hosted Docker Compose

```bash
docker compose up -d --build
# Open http://localhost:8765
```

### Build Platform Installers Locally

- **Windows**: `pyinstaller --noconfirm --clean packaging/kinoflux.spec` then compile `packaging/windows/kinoflux.iss` with Inno Setup 6.
- **macOS**: `./packaging/macos/build_dmg.sh`
- **Linux**: `./packaging/linux/build_appimage.sh`

### Run Test Suite

```bash
pytest tests/test_kinoflux.py -v
```

---

## Project Layout

```text
kinoflux/
├── kinoflux/
│   ├── __init__.py              # App metadata & version (0.2.0)
│   ├── __main__.py              # CLI entrypoint (--host, --port, --open, --desktop)
│   ├── catalog.py               # AniList, TVMaze, optional TMDB & Open Cinema discovery
│   ├── desktop.py               # Native pywebview launcher + OS file/player bridge
│   ├── downloader.py            # URL classifier, M3U8 probe, SSE queue, retry, converter & DVR
│   ├── iptv.py                  # iptv-org sync, M3U parser/exporter, favorites-first & SSRF proxy
│   ├── models.py                # Pydantic v2 schemas (watchlist, progress, stats, rename/convert)
│   ├── providers.py             # Engine detection, Stremio addons & mpv/VLC/IINA launcher
│   └── server.py                # FastAPI REST/SSE API & static studio host
├── web/
│   ├── index.html               # Splash screen, 6 workspaces & native <dialog> modals
│   ├── styles.css               # Adaptive light/dark design system (light-dark() tokens)
│   ├── app.js                   # Zero-build frontend controller (hls.js, SSE, resume, shortcuts)
│   └── assets/                  # Bundled icon & bespoke 2:3 open-cinema poster artwork
├── docs/
│   ├── DESIGN.md                # Stitch-compatible design system specification
│   └── assets/                  # Icon & live-verified studio screenshots
├── packaging/
│   ├── generate_brand_assets.py # Generates PNG, multi-size ICO & Inno Setup BMP bitmaps
│   ├── icons/                   # kinoflux.png, kinoflux.ico & source artwork
│   ├── windows/                 # Inno Setup 6 script, version_info.txt & branded bitmaps
│   ├── macos/build_dmg.sh       # macOS .dmg packager
│   ├── linux/build_appimage.sh  # Linux AppImage / portable bundle packager
│   └── kinoflux.spec            # PyInstaller spec bundling FFmpeg, yt-dlp & UI
├── .github/workflows/
│   ├── release-app.yml          # CI matrix publishing Windows/Linux immediately + macOS attach
│   └── tests.yml                # Automated pytest CI workflow
├── Dockerfile & docker-compose.yml
└── tests/test_kinoflux.py       # 25 unit & API tests (100% passing, real FFmpeg convert test)
```

---

## Disclaimer & License

Kinoflux is a media discovery, playback, and archiving interface built for **open-licensed media, publicly broadcast IPTV streams, personal recordings, and user-provided sources**. Kinoflux does not host, redistribute, or bundle copyrighted streams. Always respect local copyright laws and broadcaster terms of service.

Licensed under the **MIT License** — see [LICENSE](LICENSE).
