# Kinoflux — Design System (`DESIGN.md`)

> Stitch-compatible design specification for **Kinoflux** — a desktop & web studio for discovering, streaming, and downloading movies, TV shows, anime, and live IPTV.  
> Derived directly from the brushed-metal film-reel & broadcast-tower app emblem (`docs/assets/kinoflux-icon.png`).

---

## 1. Visual Direction & Mood

Kinoflux evokes a **precision cinema grading suite meets broadcast control deck**: matte obsidian housings, finely milled hairline dividers, brushed-titanium typography, optical cyan instrumentation, and warm tungsten-amber signal indicators.

### Core Rules
- **Adaptive color scheme**: Supports `light dark` automatically via CSS `color-scheme` and `light-dark()` with a 3-state override (`System`, `Dark`, `Light`) inside Settings and the Setup Wizard.
- **Tactile depth through surface stepping**, not heavy drop shadows or colored outer glows.
- **Zero visual noise**: No grid-line backgrounds, no purple/violet accents on dark canvases, no pulsing biscuit pills above headlines, and no gradient-filled headline text.

---

## 2. Color Tokens

### Dark Studio (default on dark OS)
| Token | Hex | Role |
| :--- | :--- | :--- |
| `--bg-canvas` | `#0d0f12` | Primary application viewport background |
| `--bg-surface` | `#15181e` | Sidebar rail, top header bar, docked inspector |
| `--bg-elevated` | `#1c2028` | Cards, inputs, dialogs, popover panels |
| `--bg-hover` | `#232934` | Interactive hover surface |
| `--border` | `#262c36` | Subtle structural hairlines |
| `--border-strong` | `#363f4d` | Focused inputs, active card edges |
| `--text-primary` | `#eef2f6` | Brushed titanium headings & body copy |
| `--text-secondary` | `#94a0b2` | Metadata, subtitles, secondary actions |
| `--text-muted` | `#6c788a` | Hints, timestamps, inactive labels |
| `--accent` | `#5cc8e6` | Optical cyan — active nav, primary CTA, progress fills, tab underlines |
| `--accent-hover` | `#74d4ee` | Hover state for primary actions |
| `--accent-text` | `#091318` | High-contrast label on solid cyan buttons |
| `--accent-soft` | `rgba(92, 200, 230, 0.12)` | Active sidebar pill / soft chip tint |
| `--signal` | `#e5a46b` | Warm tungsten amber — `ON AIR` live badge, ratings, DVR recording indicator |
| `--signal-soft` | `rgba(229, 164, 107, 0.14)` | Soft tint for live / DVR badges |
| `--danger` | `#e56b6f` | Cancel / destructive confirmations / errors |
| `--success` | `#5ec49f` | Engine ready, completed downloads |

### Light Studio (default on light OS)
| Token | Hex | Role |
| :--- | :--- | :--- |
| `--bg-canvas` | `#f4f6f9` | Primary application viewport background |
| `--bg-surface` | `#ffffff` | Sidebar rail, top header bar, docked inspector |
| `--bg-elevated` | `#ebeef3` | Cards, inputs, recessed panels |
| `--bg-hover` | `#e1e6ee` | Interactive hover surface |
| `--border` | `#d6dde6` | Subtle structural hairlines |
| `--border-strong` | `#b8c3d2` | Focused inputs, active card edges |
| `--text-primary` | `#12161d` | High-contrast primary copy |
| `--text-secondary` | `#525e70` | Metadata, descriptions |
| `--text-muted` | `#6b7788` | Hints, timestamps |
| `--accent` | `#0b7491` | Deep optical cyan — accessible on white surfaces |
| `--accent-hover` | `#09617a` | Hover state for primary actions |
| `--accent-text` | `#ffffff` | Crisp white label on solid cyan buttons |
| `--accent-soft` | `rgba(11, 116, 145, 0.10)` | Active sidebar pill / soft chip tint |
| `--signal` | `#b85d19` | Warm copper — accessible amber on light surfaces |
| `--signal-soft` | `rgba(184, 93, 25, 0.12)` | Soft tint for live / DVR badges |
| `--danger` | `#b83238` | Cancel / destructive confirmations / errors |
| `--success` | `#1e7e5c` | Engine ready, completed downloads |

---

## 3. Typography

| Role | Family | Weight / Size | Usage |
| :--- | :--- | :--- | :--- |
| **Display / Headings** | `Space Grotesk` | 600–700, `-0.025em` tracking | View titles, brand wordmark, modal headers |
| **UI / Body** | `Plus Jakarta Sans` | 400–600, `13.5px–15px` | Navigation, buttons, synopses, forms |
| **Technical / Mono** | `JetBrains Mono` | 400–500, `11.5px–12.5px` | Bitrates, resolutions (`2160p`), containers (`MKV`), stream URLs, speed/ETA |

---

## 4. Spacing, Radii & Elevation

- **Spacing scale**: `4 / 8 / 12 / 16 / 20 / 24 / 32px`.
- **Corner radii**:
  - Cards & dialogs: `12px`
  - Poster thumbnails & video stages: `10px`
  - Inputs & buttons: `8px`
  - Pills & status chips: `999px`
- **Motion**: Crisp `140–220ms cubic-bezier(0.22, 1, 0.36, 1)`. Respect `prefers-reduced-motion: reduce`.

---

## 5. Layout Anatomy

1. **Sidebar Rail (`228px` desktop, collapsible bottom/top rail on narrow screens)**:
   - Kinoflux brushed-metal emblem + wordmark
   - 5 studio workspaces: **Discover**, **Live TV**, **Downloader**, **Library**, **Engines**
   - Footer status indicator (Engine ready dot) + Settings trigger (`Ctrl/Cmd + ,`)
2. **Top Command & Drop Bar (`60px`)**:
   - View title context + universal search / stream URL quick-jump bar
   - Single click handoff from pasted `.m3u8` / `.mpd` / video URL straight to Stream Inspector
3. **Discover Workspace**:
   - Accessible underline tablist (`All`, `Movies`, `TV Shows`, `Anime`) with `aria-selected="true"` border underline
   - Responsive `2:3` poster grid with year, tungsten-amber rating, and source badge (`Open Cinema`, `TVMaze`, `AniList`, `TMDB`)
   - Native `<dialog>` Media Detail & Stream Inspector (synopsis, genres, trailer, Download/Play handoff, external player options)
4. **Live TV & IPTV Broadcast Studio**:
   - Two-pane layout: 16:9 HLS cinema player stage (`~66%`) with translucent top/bottom HUD (`ON AIR` badge, resolution, **Record DVR**, PiP, Open in `mpv`/`VLC`, Favorite) + searchable Channel Guide (`~34%`) with Category/Country filters, Favorites toggle, Refresh `iptv-org`, and `+ Add M3U` dialog
5. **Universal Downloader & Queue**:
   - Single / Batch URL drop composer with live **Inspect Stream** metadata preview, inline Title / Season / Episode / Year editor, Quality & Container selectors, Subtitle language toggle
   - Active Download Queue with real-time SSE progress bars, speed, ETA, graceful DVR Stop & Save button, Cancel button
6. **Library & History**:
   - Grid of completed downloads and DVR recordings with container/size chips, in-app HTML5 cinema player modal, Reveal in Folder (desktop mode), and Delete/Clear actions
7. **Engines & Stremio Addons**:
   - Status grid for core built-in engines (`FFmpeg`, `yt-dlp`, `iptv-org`, `AniList`, `TVMaze / TMDB`) and optional ecosystem CLI bridges (`N_m3u8DL-RE`, `VibraVid`, `ani-cli`, `freeflix-cli`, `moviebox-tui`, `mpv`, `VLC`) + Stremio Addon manifest manager

---

## 6. Component & Accessibility Standards

- **Native `<dialog>`** for all modals (Settings, Setup Wizard, Media Inspector, In-App Player, Add M3U, Confirm Clear) — zero custom `role="dialog"`/`aria-modal`, `overscroll-behavior: contain` scroll locking, `closedby="any"` light dismiss with pointer fallback, and `command="show-modal"`/`commandfor` with JS fallback.
- **Accessible tablists**: `aria-selected="true"` drives both visual underline (`border-block-end: 2px solid var(--accent)`) and assistive state — never color alone.
- **Contrast**: All body and interactive text meets ≥4.5:1 contrast in both Dark and Light studio themes.
- **Keyboard shortcuts**: `Ctrl/Cmd + ,` opens Settings, `Ctrl/Cmd + K` focuses search/URL bar, `Esc` closes any open modal.

---

## 7. Stitch Screen Import Note

This file follows the open `DESIGN.md` format exported and imported by **Google Stitch**. You can upload `docs/DESIGN.md` directly into any Stitch project to generate additional screens, mobile layouts, or TV/10-foot variants matching Kinoflux's exact design system.
