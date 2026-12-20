/* Kinoflux — Studio Application Logic (Vanilla JS, Zero Build Step) */

(() => {
  "use strict";

  const state = {
    view: "discover",
    discoverKind: "all",
    discoverQuery: "",
    settings: null,
    health: null,
    channels: [],
    activeChannel: null,
    activeDvrJobId: null,
    favoritesOnly: false,
    hls: null,
    jobs: [],
    sseSources: new Map(),
    library: [],
    providers: [],
    addons: [],
    lastInspected: null,
    wizardStep: 1,
    desktopMode: false,
  };

  // --- Helpers ---
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function formatBytes(bytes) {
    if (!bytes || bytes <= 0) return "—";
    const units = ["B", "KB", "MB", "GB", "TB"];
    let i = 0;
    let val = bytes;
    while (val >= 1024 && i < units.length - 1) {
      val /= 1024;
      i++;
    }
    return `${val.toFixed(i >= 2 ? 1 : 0)} ${units[i]}`;
  }

  function toast(msg, kind = "info") {
    const container = $("#toast-container");
    if (!container) return;
    const el = document.createElement("div");
    el.className = `toast ${kind === "error" ? "is-error" : kind === "success" ? "is-success" : ""}`;
    el.textContent = msg;
    container.appendChild(el);
    setTimeout(() => el.remove(), 3600);
  }

  async function api(path, options = {}) {
    const opts = {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    };
    const res = await fetch(path, opts);
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const err = await res.json();
        detail = err.detail || detail;
      } catch (_) {}
      throw new Error(detail);
    }
    return res.json();
  }

  function applyTheme(choice) {
    const meta = document.querySelector('meta[name="color-scheme"]');
    if (!meta) return;
    try {
      if (choice === "light" || choice === "dark") {
        localStorage.setItem("color-scheme", choice);
        meta.content = choice;
      } else {
        localStorage.removeItem("color-scheme");
        meta.content = "light dark";
      }
    } catch (_) {
      meta.content = choice === "light" || choice === "dark" ? choice : "light dark";
    }
  }

  function isLikelyUrl(val) {
    return /^https?:\/\//i.test(val.trim());
  }

  // --- Dialog Compatibility Fallbacks (Modern Web Guidance) ---
  function setupDialogFallbacks() {
    if (!("closedBy" in HTMLDialogElement.prototype)) {
      const outside = (e, dialog) => {
        const r = dialog.getBoundingClientRect();
        return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
      };
      for (const dialog of $$('dialog[closedby="any"]')) {
        let pressedOutside = false;
        dialog.addEventListener("pointerdown", (e) => {
          pressedOutside = outside(e, dialog);
        });
        dialog.addEventListener("pointerup", (e) => {
          if (pressedOutside && outside(e, dialog)) dialog.close();
        });
      }
    }

    if (!("commandForElement" in HTMLButtonElement.prototype)) {
      document.addEventListener("click", (e) => {
        const btn = e.target.closest("button[command][commandfor]");
        if (!btn) return;
        const target = document.getElementById(btn.getAttribute("commandfor"));
        if (!target || target.tagName !== "DIALOG") return;
        const cmd = btn.getAttribute("command");
        if (cmd === "show-modal" && !target.open) target.showModal();
        if (cmd === "close" && target.open) target.close();
      });
    }
  }

  function stopModalVideo() {
    const v = $("#modal-video");
    if (v) {
      v.pause();
      v.removeAttribute("src");
      v.load();
    }
  }

  // --- View Switching ---
  function switchView(viewName) {
    state.view = viewName;
    $$(".side-nav-item").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.view === viewName);
    });
    $$(".view").forEach((sec) => {
      sec.hidden = sec.id !== `view-${viewName}`;
    });
    if (viewName === "livetv" && state.channels.length === 0) {
      loadIptvMetaAndChannels();
      loadPlaylists();
    }
    if (viewName === "library") loadLibrary();
    if (viewName === "downloader") loadDownloads();
    if (viewName === "engines") loadProviders();
  }

  // --- Splash Startup Sequence ---
  function setSplashStep(step, status) {
    const li = $(`#splash-checklist li[data-step="${step}"]`);
    if (li) li.dataset.state = status;
  }

  function setSplashProgress(pct) {
    const fill = $("#splash-progress-fill");
    if (fill) fill.style.width = `${pct}%`;
  }

  async function runStartup() {
    setSplashStep("engine", "active");
    setSplashProgress(25);

    try {
      state.health = await api("/api/health");
      state.desktopMode = Boolean(state.health.desktop_mode || window.pywebview);
      setSplashStep("engine", "done");
      setSplashStep("ffmpeg", "active");
      setSplashProgress(52);

      const statusEl = $("#engine-status");
      const statusText = $("#engine-status-text");
      if (state.health.ffmpeg_available && state.health.yt_dlp_available) {
        statusEl.classList.add("is-ready");
        statusText.textContent = `Ready · ${state.health.engines_ready}/${state.health.engines_total} engines`;
      } else {
        statusText.textContent = `Partial (${state.health.engines_ready}/${state.health.engines_total})`;
      }

      setSplashStep("ffmpeg", "done");
      setSplashStep("iptv", "active");
      setSplashProgress(76);

      state.settings = await api("/api/settings");
      applyTheme(state.settings.theme || "system");
      hydrateSettingsForm();

      setSplashStep("iptv", "done");
      setSplashStep("bridges", "active");
      setSplashProgress(92);

      await Promise.allSettled([loadDiscover(), loadLibrary(), loadDownloads()]);

      setSplashStep("bridges", "done");
      setSplashProgress(100);
    } catch (err) {
      toast(`Startup check issue: ${err.message}`, "error");
      $("#engine-status-text").textContent = "Backend offline";
    }

    setTimeout(() => {
      $("#splash-screen")?.classList.add("is-hidden");
      if (state.settings && !state.settings.setup_completed) {
        openWizard();
      }
    }, 320);
  }

  // --- Discover Workspace ---
  async function loadDiscover() {
    const grid = $("#discover-grid");
    const banner = $("#discover-status");
    grid.innerHTML = `<div class="empty-state" style="grid-column:1/-1">Loading catalog…</div>`;
    try {
      const items = state.discoverQuery
        ? await api(`/api/catalog/search?q=${encodeURIComponent(state.discoverQuery)}&kind=${state.discoverKind}`)
        : await api(`/api/catalog/discover?kind=${state.discoverKind}`);

      if (state.discoverQuery) {
        banner.hidden = false;
        banner.textContent = `Showing ${items.length} result${items.length === 1 ? "" : "s"} for “${state.discoverQuery}”`;
      } else {
        banner.hidden = true;
      }

      if (!items.length) {
        grid.innerHTML = `<div class="empty-state" style="grid-column:1/-1">No titles matched. Try another keyword or paste a direct video URL above.</div>`;
        return;
      }

      grid.innerHTML = items
        .map((item) => {
          const ratingHtml = item.rating
            ? `<span class="poster-badge poster-rating">★ ${item.rating.toFixed(1)}</span>`
            : `<span></span>`;
          const imgHtml = item.poster
            ? `<div class="poster-fallback">${esc(item.title)}</div><img src="${esc(item.poster)}" alt="${esc(item.title)}" loading="lazy" referrerpolicy="no-referrer" style="position:absolute;inset:0" onerror="this.remove()">`
            : `<div class="poster-fallback">${esc(item.title)}</div>`;
          return `
            <button type="button" class="poster-card" data-media-idx="${esc(item.id)}">
              <div class="poster-media">
                ${imgHtml}
                <div class="poster-top-tags">
                  <span class="poster-badge">${esc(item.kind)}</span>
                  ${ratingHtml}
                </div>
              </div>
              <div class="poster-body">
                <h3 class="poster-title">${esc(item.title)}</h3>
                <div class="poster-meta">
                  <span>${esc(item.year || item.duration || "—")}</span>
                  <span>${esc(item.source)}</span>
                </div>
              </div>
            </button>
          `;
        })
        .join("");

      const map = new Map(items.map((it) => [it.id, it]));
      $$(".poster-card", grid).forEach((card) => {
        card.addEventListener("click", () => {
          const item = map.get(card.dataset.mediaIdx);
          if (item) openMediaDialog(item);
        });
      });
    } catch (err) {
      grid.innerHTML = `<div class="empty-state" style="grid-column:1/-1">Could not load catalog: ${esc(err.message)}</div>`;
    }
  }

  function openMediaDialog(item) {
    const dialog = $("#media-dialog");
    $("#media-dialog-title").textContent = item.title;
    $("#md-kind").textContent = item.kind.toUpperCase();
    $("#md-source").textContent = item.source;
    const ratingEl = $("#md-rating");
    if (item.rating) {
      ratingEl.textContent = `★ ${item.rating.toFixed(1)}`;
      ratingEl.hidden = false;
    } else {
      ratingEl.hidden = true;
    }
    const poster = $("#md-poster");
    if (item.poster) {
      poster.src = item.poster;
      poster.style.display = "block";
    } else {
      poster.style.display = "none";
    }
    const metaParts = [item.year, item.duration, item.episodes ? `${item.episodes} episodes` : null, item.status].filter(Boolean);
    $("#md-meta").textContent = metaParts.join(" · ");
    $("#md-overview").textContent = item.overview || "No synopsis available for this title.";
    $("#md-genres").innerHTML = (item.genres || []).map((g) => `<span class="mono-chip">${esc(g)}</span>`).join("");

    const watchBtn = $("#md-watch-btn");
    const dlBtn = $("#md-download-btn");
    const trailerBtn = $("#md-trailer-btn");
    const extLink = $("#md-external-link");

    watchBtn.hidden = !item.stream_url;
    dlBtn.hidden = !item.stream_url;
    trailerBtn.hidden = !item.trailer_url;
    extLink.hidden = !item.external_url;
    if (item.external_url) extLink.href = item.external_url;

    watchBtn.onclick = () => {
      dialog.close();
      playInModal(item.title, item.stream_url);
    };
    dlBtn.onclick = () => {
      dialog.close();
      sendToDownloader(item.stream_url, item.title, item.kind, item.year, item.poster);
    };
    trailerBtn.onclick = () => {
      dialog.close();
      sendToDownloader(item.trailer_url, `${item.title} Trailer`, item.kind, item.year, item.poster);
    };

    dialog.showModal();
  }

  function playInModal(title, url) {
    const dialog = $("#player-dialog");
    const video = $("#modal-video");
    $("#player-dialog-title").textContent = title;
    video.src = url;
    dialog.showModal();
    video.play().catch(() => {});
  }

  function sendToDownloader(url, title = "", kind = "direct", year = "", poster = "") {
    switchView("downloader");
    $("#mode-single-btn").click();
    $("#dl-url-input").value = url;
    if (title) {
      $("#inspector-card").hidden = false;
      $("#insp-title").value = title;
      $("#insp-kind").value = kind;
      $("#insp-year").value = year || "";
      state.lastInspected = { url, title, kind, year, poster };
      if (poster) {
        $("#insp-thumb").src = poster;
        $("#insp-thumb").hidden = false;
      } else {
        $("#insp-thumb").hidden = true;
      }
    }
    inspectCurrentUrl();
  }

  // --- Live TV & IPTV Studio ---
  async function loadIptvMetaAndChannels() {
    try {
      const meta = await api("/api/iptv/meta");
      const countrySel = $("#iptv-country");
      const current = countrySel.value;
      countrySel.innerHTML = `<option value="">All Countries</option>` +
        (meta.countries || []).map((c) => `<option value="${esc(c.code)}">${esc(c.code)} (${c.count})</option>`).join("");
      countrySel.value = current;
    } catch (_) {}
    await loadChannels();
  }

  async function loadChannels() {
    const list = $("#channel-list");
    const q = $("#iptv-search").value.trim();
    const cat = $("#iptv-category").value;
    const cty = $("#iptv-country").value;
    const params = new URLSearchParams({
      q,
      category: cat,
      country: cty,
      favorites_only: state.favoritesOnly ? "true" : "false",
      limit: "150",
    });

    try {
      const data = await api(`/api/iptv/channels?${params.toString()}`);
      state.channels = data.channels || [];
      $("#channel-total-chip").textContent = `${data.total.toLocaleString()}`;
      if (!state.channels.length) {
        list.innerHTML = `<div class="empty-state">No channels match your filters. Try clicking Sync or importing an M3U playlist.</div>`;
        return;
      }
      list.innerHTML = state.channels
        .map((ch) => {
          const isPlaying = state.activeChannel && state.activeChannel.id === ch.id;
          const initials = (ch.name || "TV").slice(0, 2).toUpperCase();
          const logoHtml = ch.logo
            ? `<span aria-hidden="true">${esc(initials)}</span><img src="${esc(ch.logo)}" alt="" loading="lazy" referrerpolicy="no-referrer" style="position:absolute;inset:0" onerror="this.remove()">`
            : esc(initials);
          return `
            <button type="button" class="channel-row ${isPlaying ? "is-playing" : ""}" data-ch-id="${esc(ch.id)}">
              <div class="channel-logo">${logoHtml}</div>
              <div class="channel-info">
                <div class="channel-name">${esc(ch.name)}</div>
                <div class="channel-tags">${esc([ch.country, ...(ch.categories || [])].filter(Boolean).join(" · "))}</div>
              </div>
              ${ch.is_favorite ? `<span class="fav-star" aria-label="Favorite">★</span>` : ""}
            </button>
          `;
        })
        .join("");

      const map = new Map(state.channels.map((c) => [c.id, c]));
      $$(".channel-row", list).forEach((row) => {
        row.addEventListener("click", () => {
          const ch = map.get(row.dataset.chId);
          if (ch) tuneChannel(ch);
        });
      });
    } catch (err) {
      list.innerHTML = `<div class="empty-state">Error loading channels: ${esc(err.message)}</div>`;
    }
  }

  function tuneChannel(ch) {
    state.activeChannel = ch;
    const video = $("#live-video");
    const placeholder = $("#stage-placeholder");
    placeholder.hidden = true;
    $("#active-channel-name").textContent = ch.name;
    $("#active-channel-quality").textContent = ch.quality || "HLS";
    $("#live-detail-title").textContent = ch.name;
    $("#live-detail-sub").textContent = [ch.source_playlist, ch.country, (ch.categories || []).join(", ")].filter(Boolean).join(" · ");

    const favBtn = $("#live-fav-btn");
    favBtn.disabled = false;
    favBtn.textContent = ch.is_favorite ? "★ Favorited" : "☆ Favorite";
    $("#live-dvr-btn").disabled = false;
    $("#live-mpv-btn").disabled = false;
    $("#live-vlc-btn").disabled = false;
    $("#live-pip-btn").disabled = false;

    if (state.hls) {
      state.hls.destroy();
      state.hls = null;
    }

    const proxiedUrl = `/api/iptv/proxy?url=${encodeURIComponent(ch.stream_url)}`;
    if (window.Hls && window.Hls.isSupported()) {
      const hls = new window.Hls({ enableWorker: true, lowLatencyMode: true });
      state.hls = hls;
      hls.loadSource(proxiedUrl);
      hls.attachMedia(video);
      hls.on(window.Hls.Events.MANIFEST_PARSED, () => {
        video.play().catch(() => {});
      });
      hls.on(window.Hls.Events.ERROR, (_, data) => {
        if (data.fatal && data.url && data.url.startsWith("/api/iptv/proxy")) {
          // Graceful direct fallback if proxy cannot fetch remote stream
          hls.loadSource(ch.stream_url);
        }
      });
    } else if (video.canPlayType("application/vnd.apple.mpegurl")) {
      video.src = proxiedUrl;
      video.play().catch(() => {});
    } else {
      video.src = ch.stream_url;
      video.play().catch(() => {});
    }

    $$(".channel-row").forEach((r) => {
      r.classList.toggle("is-playing", r.dataset.chId === ch.id);
    });
  }

  async function loadPlaylists() {
    try {
      const sources = await api("/api/iptv/playlists");
      const wrap = $("#playlist-chips");
      wrap.innerHTML = sources
        .map((s) => `
          <span class="playlist-chip">
            ${esc(s.name)} <span style="opacity:0.65">(${s.channel_count})</span>
            ${s.builtin ? "" : `<button type="button" data-del-pl="${esc(s.id)}" aria-label="Remove ${esc(s.name)}">×</button>`}
          </span>
        `)
        .join("");
      $$("button[data-del-pl]", wrap).forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await api(`/api/iptv/playlists/${encodeURIComponent(btn.dataset.delPl)}`, { method: "DELETE" });
            toast("Playlist removed", "success");
            loadPlaylists();
            loadChannels();
          } catch (err) {
            toast(err.message, "error");
          }
        });
      });
    } catch (_) {}
  }

  async function toggleDvrRecording() {
    if (!state.activeChannel) return;
    const btn = $("#live-dvr-btn");
    if (state.activeDvrJobId) {
      try {
        await api(`/api/downloads/${state.activeDvrJobId}/stop`, { method: "POST" });
        toast("Stopping DVR and finalizing file in Library…", "success");
      } catch (err) {
        toast(err.message, "error");
      }
      state.activeDvrJobId = null;
      btn.classList.remove("is-recording");
      btn.textContent = "● Record DVR";
      return;
    }

    try {
      const job = await api("/api/downloads", {
        method: "POST",
        body: JSON.stringify({
          url: state.activeChannel.stream_url,
          title: state.activeChannel.name,
          kind: "live",
          container: "mkv",
          quality: "best",
          is_live_dvr: true,
          headers: state.activeChannel.headers || {},
        }),
      });
      state.activeDvrJobId = job.job_id;
      btn.classList.add("is-recording");
      btn.textContent = "■ Stop & Save DVR";
      subscribeJob(job.job_id);
      toast(`DVR recording started for ${state.activeChannel.name}`, "success");
      loadDownloads();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  // --- Universal Downloader ---
  async function inspectCurrentUrl() {
    const url = $("#dl-url-input").value.trim();
    if (!url) {
      toast("Paste a stream or video URL first.", "error");
      return;
    }
    const btn = $("#inspect-btn");
    btn.disabled = true;
    btn.textContent = "Inspecting…";
    try {
      const info = await api("/api/inspect", {
        method: "POST",
        body: JSON.stringify({ url }),
      });
      state.lastInspected = info;
      $("#inspector-card").hidden = false;
      $("#insp-source-type").textContent = info.source_type.toUpperCase();
      $("#insp-engine").textContent = info.suggested_engine;
      $("#insp-title").value = info.title || "Untitled Media";
      $("#insp-kind").value = info.kind || "direct";
      const dur = $("#insp-duration");
      if (info.duration) {
        dur.textContent = info.duration;
        dur.hidden = false;
      } else {
        dur.hidden = true;
      }
      const thumb = $("#insp-thumb");
      if (info.thumbnail) {
        thumb.src = info.thumbnail;
        thumb.hidden = false;
      } else {
        thumb.hidden = true;
      }
      $("#insp-formats").innerHTML = (info.formats || [])
        .slice(0, 6)
        .map((f) => `<span class="mono-chip">${esc(f.note || f.resolution || f.ext || "stream")}</span>`)
        .join("");
      if (info.error) toast(`Probe note: ${info.error}`, "info");
    } catch (err) {
      toast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "Inspect Stream";
    }
  }

  async function queueSingleDownload(useInspector = false) {
    const url = ($("#dl-url-input").value || "").trim();
    if (!url) {
      toast("Enter a valid video or stream URL.", "error");
      return;
    }
    const payload = {
      url,
      title: useInspector ? $("#insp-title").value.trim() || "Untitled Media" : (state.lastInspected?.title || "Kinoflux Download"),
      kind: useInspector ? $("#insp-kind").value : (state.lastInspected?.kind || "direct"),
      year: useInspector ? $("#insp-year").value.trim() || null : null,
      quality: useInspector ? $("#insp-quality").value : (state.settings?.default_quality || "1080p"),
      container: useInspector ? $("#insp-container").value : (state.settings?.default_container || "mkv"),
      season: useInspector && $("#insp-season").value ? Number($("#insp-season").value) : null,
      episode: useInspector && $("#insp-episode").value ? Number($("#insp-episode").value) : null,
      embed_subtitles: $("#insp-embed-subs").checked,
      subtitle_lang: state.settings?.subtitle_lang || "en",
      poster: state.lastInspected?.thumbnail || state.lastInspected?.poster || null,
      is_live_dvr: useInspector && $("#insp-kind").value === "live",
    };

    try {
      const job = await api("/api/downloads", { method: "POST", body: JSON.stringify(payload) });
      subscribeJob(job.job_id);
      toast(`Queued “${job.title}” via ${job.engine_used}`, "success");
      loadDownloads();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function queueBatchDownloads() {
    const lines = ($("#dl-batch-input").value || "")
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter((l) => /^https?:\/\//i.test(l));
    if (!lines.length) {
      toast("Paste at least one http(s) URL per line.", "error");
      return;
    }
    let count = 0;
    for (const url of lines) {
      try {
        const job = await api("/api/downloads", {
          method: "POST",
          body: JSON.stringify({
            url,
            title: url.split("/").pop()?.split("?")[0] || "Batch Media",
            kind: "direct",
            quality: state.settings?.default_quality || "1080p",
            container: state.settings?.default_container || "mkv",
          }),
        });
        subscribeJob(job.job_id);
        count++;
      } catch (_) {}
    }
    toast(`Queued ${count} stream${count === 1 ? "" : "s"}`, "success");
    $("#dl-batch-input").value = "";
    loadDownloads();
  }

  async function loadDownloads() {
    try {
      state.jobs = await api("/api/downloads");
      renderQueue();
    } catch (_) {}
  }

  function subscribeJob(jobId) {
    if (state.sseSources.has(jobId)) return;
    const es = new EventSource(`/api/downloads/${encodeURIComponent(jobId)}/events`);
    state.sseSources.set(jobId, es);
    es.onmessage = (evt) => {
      try {
        const updated = JSON.parse(evt.data);
        const idx = state.jobs.findIndex((j) => j.job_id === updated.job_id);
        if (idx >= 0) state.jobs[idx] = updated;
        else state.jobs.unshift(updated);
        renderQueue();
        if (["completed", "cancelled", "failed"].includes(updated.status)) {
          es.close();
          state.sseSources.delete(jobId);
          if (updated.status === "completed") {
            toast(`Saved “${updated.title}” to Library`, "success");
            loadLibrary();
          }
          if (state.activeDvrJobId === updated.job_id) {
            state.activeDvrJobId = null;
            const dvrBtn = $("#live-dvr-btn");
            if (dvrBtn) {
              dvrBtn.classList.remove("is-recording");
              dvrBtn.textContent = "● Record DVR";
            }
          }
        }
      } catch (_) {}
    };
    es.onerror = () => {
      es.close();
      state.sseSources.delete(jobId);
    };
  }

  function renderQueue() {
    const wrap = $("#queue-list");
    const activeCount = state.jobs.filter((j) => ["queued", "downloading", "recording", "processing"].includes(j.status)).length;
    $("#queue-summary").textContent = `${state.jobs.length} job${state.jobs.length === 1 ? "" : "s"}`;
    const badge = $("#queue-count");
    badge.textContent = String(activeCount);
    badge.hidden = activeCount === 0;

    if (!state.jobs.length) {
      wrap.innerHTML = `<div class="empty-state">Queue is empty. Paste a movie, anime, YouTube, or HLS URL above to start downloading.</div>`;
      return;
    }

    wrap.innerHTML = state.jobs
      .map((j) => {
        const isActive = ["queued", "downloading", "recording", "processing"].includes(j.status);
        const fillCls = j.status === "recording" ? "is-recording" : j.status === "completed" ? "is-done" : j.status === "failed" ? "is-failed" : "";
        return `
          <div class="job-card">
            <div class="job-top">
              <div>
                <div class="job-title">${esc(j.title)}</div>
                <div class="job-chips">
                  <span class="mono-chip">${esc(j.engine_used)}</span>
                  <span class="mono-chip">${esc(j.quality)} ${esc(j.container).toUpperCase()}</span>
                  <span class="mono-chip">${esc(j.status)}</span>
                </div>
              </div>
              <div class="head-actions">
                ${j.is_live_dvr && isActive ? `<button type="button" class="btn btn-signal btn-sm" data-stop-dvr="${esc(j.job_id)}">Stop &amp; Save</button>` : ""}
                ${isActive ? `<button type="button" class="btn btn-ghost btn-sm" data-cancel-job="${esc(j.job_id)}">Cancel</button>` : ""}
              </div>
            </div>
            <div class="progress-track"><div class="progress-fill ${fillCls}" style="width:${j.status === "recording" ? 100 : Math.max(2, j.progress)}%"></div></div>
            <div class="job-bottom">
              <span>${esc(j.error || j.stage)}</span>
              <span>${esc([j.speed, j.eta, j.file_size_bytes ? formatBytes(j.file_size_bytes) : ""].filter(Boolean).join(" · "))}</span>
            </div>
          </div>
        `;
      })
      .join("");

    $$("button[data-cancel-job]", wrap).forEach((btn) => {
      btn.addEventListener("click", async () => {
        await api(`/api/downloads/${btn.dataset.cancelJob}/cancel`, { method: "POST" });
        loadDownloads();
      });
    });
    $$("button[data-stop-dvr]", wrap).forEach((btn) => {
      btn.addEventListener("click", async () => {
        await api(`/api/downloads/${btn.dataset.stopDvr}/stop`, { method: "POST" });
      });
    });
  }

  // --- Library ---
  async function loadLibrary() {
    try {
      state.library = await api("/api/library");
      const badge = $("#library-count");
      badge.textContent = String(state.library.length);
      badge.hidden = state.library.length === 0;
      const grid = $("#library-grid");
      if (!state.library.length) {
        grid.innerHTML = `<div class="empty-state" style="grid-column:1/-1">Your local Library is empty. Downloaded movies, anime, TV episodes, and Live TV DVR recordings will appear here.</div>`;
        return;
      }
      grid.innerHTML = state.library
        .map((e) => `
          <div class="lib-card">
            <div class="lib-card-title">${esc(e.title)}</div>
            <div class="lib-card-meta">
              <span class="mono-chip">${esc(e.kind)}</span>
              <span class="mono-chip">${esc(e.container).toUpperCase()}</span>
              <span class="mono-chip">${esc(formatBytes(e.file_size_bytes))}</span>
              <span class="mono-chip">${esc(e.engine_used)}</span>
            </div>
            <div class="lib-actions">
              ${e.file_exists ? `<button type="button" class="btn btn-primary btn-sm" data-play-lib="${esc(e.entry_id)}" data-title="${esc(e.title)}">Watch</button>` : `<span class="field-hint">File moved</span>`}
              ${e.file_exists && window.pywebview?.api?.reveal_file ? `<button type="button" class="btn btn-ghost btn-sm" data-reveal-path="${esc(e.output_path)}">Reveal</button>` : ""}
              <button type="button" class="btn btn-ghost btn-sm btn-danger-ghost" data-del-lib="${esc(e.entry_id)}">Remove</button>
            </div>
          </div>
        `)
        .join("");

      $$("button[data-play-lib]", grid).forEach((btn) => {
        btn.addEventListener("click", () => {
          playInModal(btn.dataset.title, `/api/library/${encodeURIComponent(btn.dataset.playLib)}/media`);
        });
      });
      $$("button[data-reveal-path]", grid).forEach((btn) => {
        btn.addEventListener("click", () => window.pywebview.api.reveal_file(btn.dataset.revealPath));
      });
      $$("button[data-del-lib]", grid).forEach((btn) => {
        btn.addEventListener("click", async () => {
          await api(`/api/library/${encodeURIComponent(btn.dataset.delLib)}`, { method: "DELETE" });
          loadLibrary();
        });
      });
    } catch (_) {}
  }

  // --- Engines & Stremio Addons ---
  async function loadProviders() {
    try {
      const data = await api("/api/providers");
      state.providers = data.engines || [];
      state.addons = data.addons || [];
      renderEngineGroup("#engines-core-grid", state.providers.filter((e) => e.category === "core"));
      renderEngineGroup("#engines-bridge-grid", state.providers.filter((e) => e.category === "bridge"));
      renderEngineGroup("#engines-player-grid", state.providers.filter((e) => e.category === "player"));
      renderAddons();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function renderEngineGroup(sel, engines) {
    const wrap = $(sel);
    wrap.innerHTML = engines
      .map((e) => `
        <div class="engine-card">
          <div class="engine-head">
            <span class="engine-name">${esc(e.name)}</span>
            <span class="engine-state ${e.available ? "is-ok" : "is-opt"}">
              ● ${e.available ? esc(e.version || "Ready") : "Optional"}
            </span>
          </div>
          <p class="engine-role">${esc(e.role)}</p>
          <div class="engine-foot">
            <span>${esc(e.available ? (e.source || "Detected") : (e.install_hint || "Not installed"))}</span>
            ${e.repo_url ? `<a href="${esc(e.repo_url)}" target="_blank" rel="noopener noreferrer">Repo ↗</a>` : ""}
          </div>
        </div>
      `)
      .join("");
  }

  function renderAddons() {
    const wrap = $("#addons-list");
    if (!state.addons.length) {
      wrap.innerHTML = `<div class="empty-state">No Stremio addons configured yet. Click “+ Add Manifest” to connect a compatible addon manifest.</div>`;
      return;
    }
    wrap.innerHTML = state.addons
      .map((a) => `
        <div class="addon-row">
          <div>
            <strong>${esc(a.name)}</strong>
            ${a.version ? `<span class="mono-chip">v${esc(a.version)}</span>` : ""}
            <div class="field-hint">${esc(a.description || a.manifest_url)}</div>
          </div>
          <button type="button" class="btn btn-ghost btn-sm btn-danger-ghost" data-del-addon="${esc(a.id)}">Remove</button>
        </div>
      `)
      .join("");
    $$("button[data-del-addon]", wrap).forEach((btn) => {
      btn.addEventListener("click", async () => {
        await api(`/api/addons/${encodeURIComponent(btn.dataset.delAddon)}`, { method: "DELETE" });
        toast("Addon removed", "success");
        loadProviders();
      });
    });
  }

  // --- Settings & Wizard ---
  function hydrateSettingsForm() {
    const s = state.settings;
    if (!s) return;
    $("#set-download-dir").value = s.download_dir || "";
    $("#set-container").value = s.default_container || "mkv";
    $("#set-quality").value = s.default_quality || "1080p";
    $("#set-sub-lang").value = s.subtitle_lang || "en";
    $("#set-player").value = s.preferred_player || "builtin";
    $("#set-tmdb-key").value = s.tmdb_api_key || "";
    $("#set-embed-subs").checked = Boolean(s.embed_subtitles);
    $("#set-nsfw-filter").checked = Boolean(s.nsfw_filter);
    const radio = $(`input[name="theme"][value="${s.theme || "system"}"]`);
    if (radio) radio.checked = true;
  }

  async function saveSettings(partial = {}) {
    const next = {
      ...(state.settings || {}),
      download_dir: $("#set-download-dir").value.trim(),
      default_container: $("#set-container").value,
      default_quality: $("#set-quality").value,
      subtitle_lang: $("#set-sub-lang").value.trim() || "en",
      preferred_player: $("#set-player").value,
      tmdb_api_key: $("#set-tmdb-key").value.trim(),
      embed_subtitles: $("#set-embed-subs").checked,
      nsfw_filter: $("#set-nsfw-filter").checked,
      theme: ($('input[name="theme"]:checked')?.value) || "system",
      ...partial,
    };
    state.settings = await api("/api/settings", { method: "POST", body: JSON.stringify(next) });
    applyTheme(state.settings.theme);
    hydrateSettingsForm();
  }

  async function openWizard() {
    state.wizardStep = 1;
    updateWizardStep();
    if (state.settings) {
      $("#wiz-dir").value = state.settings.download_dir || "";
      $("#wiz-container").value = state.settings.default_container || "mkv";
      $("#wiz-quality").value = state.settings.default_quality || "1080p";
      const wr = $(`input[name="wiz-theme"][value="${state.settings.theme || "system"}"]`);
      if (wr) wr.checked = true;
    }
    try {
      const data = await api("/api/providers");
      $("#wizard-checks").innerHTML = (data.engines || [])
        .slice(0, 8)
        .map((e) => `
          <div class="wiz-check-row">
            <span>${esc(e.name)}</span>
            <span class="engine-state ${e.available ? "is-ok" : "is-opt"}">● ${e.available ? "Ready" : "Optional"}</span>
          </div>
        `)
        .join("");
    } catch (_) {}
    $("#wizard-dialog").showModal();
  }

  function updateWizardStep() {
    $$(".wizard-panel").forEach((p) => {
      p.hidden = Number(p.dataset.wizStep) !== state.wizardStep;
    });
    $$(".wiz-dot").forEach((d) => {
      const n = Number(d.dataset.wizDot);
      d.classList.toggle("is-active", n === state.wizardStep);
      d.classList.toggle("is-done", n < state.wizardStep);
    });
    $("#wiz-back-btn").hidden = state.wizardStep === 1;
    $("#wiz-next-btn").textContent = state.wizardStep === 3 ? "Launch Studio" : "Next";
  }

  async function chooseFolderInto(inputEl) {
    if (window.pywebview?.api?.choose_download_folder) {
      const chosen = await window.pywebview.api.choose_download_folder();
      if (chosen) inputEl.value = chosen;
    } else {
      toast("Type a custom directory path or launch Kinoflux Desktop for the native OS folder picker.", "info");
    }
  }

  // --- Wire Events ---
  function bindEvents() {
    setupDialogFallbacks();

    // Navigation
    $$(".side-nav-item").forEach((btn) => {
      btn.addEventListener("click", () => switchView(btn.dataset.view));
    });
    $("#brand-link").addEventListener("click", (e) => {
      e.preventDefault();
      state.discoverQuery = "";
      $("#global-search-input").value = "";
      switchView("discover");
      loadDiscover();
    });

    // Global command bar (Search or direct URL)
    $("#global-search-form").addEventListener("submit", (e) => {
      e.preventDefault();
      const val = $("#global-search-input").value.trim();
      if (isLikelyUrl(val)) {
        sendToDownloader(val);
        return;
      }
      state.discoverQuery = val;
      switchView("discover");
      loadDiscover();
    });

    // Discover underline tabs
    $$("#discover-tabs .tab-btn").forEach((tab) => {
      tab.addEventListener("click", () => {
        $$("#discover-tabs .tab-btn").forEach((t) => t.setAttribute("aria-selected", String(t === tab)));
        state.discoverKind = tab.dataset.kind;
        loadDiscover();
      });
    });

    // Live TV controls
    let searchTimer = null;
    $("#iptv-search").addEventListener("input", () => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(loadChannels, 200);
    });
    $("#iptv-category").addEventListener("change", loadChannels);
    $("#iptv-country").addEventListener("change", loadChannels);
    $("#iptv-favs-toggle").addEventListener("click", (e) => {
      state.favoritesOnly = !state.favoritesOnly;
      e.currentTarget.setAttribute("aria-pressed", String(state.favoritesOnly));
      e.currentTarget.classList.toggle("btn-signal", state.favoritesOnly);
      loadChannels();
    });
    $("#iptv-refresh-btn").addEventListener("click", async (e) => {
      const btn = e.currentTarget;
      btn.disabled = true;
      btn.textContent = "Syncing…";
      try {
        const res = await api("/api/iptv/refresh?force=true", { method: "POST" });
        toast(`Synced ${res.iptv_org_channels.toLocaleString()} iptv-org channels`, "success");
        await loadIptvMetaAndChannels();
      } catch (err) {
        toast(`Sync failed: ${err.message}`, "error");
      } finally {
        btn.disabled = false;
        btn.textContent = "Sync";
      }
    });
    $("#live-fav-btn").addEventListener("click", async () => {
      if (!state.activeChannel) return;
      try {
        const res = await api(`/api/iptv/favorites/${encodeURIComponent(state.activeChannel.id)}`, { method: "POST" });
        state.activeChannel.is_favorite = res.is_favorite;
        $("#live-fav-btn").textContent = res.is_favorite ? "★ Favorited" : "☆ Favorite";
        loadChannels();
      } catch (err) {
        toast(err.message, "error");
      }
    });
    $("#live-dvr-btn").addEventListener("click", toggleDvrRecording);
    $("#live-mpv-btn").addEventListener("click", async () => {
      if (!state.activeChannel) return;
      try {
        await api("/api/player/launch", {
          method: "POST",
          body: JSON.stringify({
            player: "mpv",
            stream_url: state.activeChannel.stream_url,
            title: state.activeChannel.name,
            headers: state.activeChannel.headers || {},
          }),
        });
        toast("Launched in mpv", "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });
    $("#live-vlc-btn").addEventListener("click", async () => {
      if (!state.activeChannel) return;
      try {
        await api("/api/player/launch", {
          method: "POST",
          body: JSON.stringify({
            player: "vlc",
            stream_url: state.activeChannel.stream_url,
            title: state.activeChannel.name,
            headers: state.activeChannel.headers || {},
          }),
        });
        toast("Launched in VLC", "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });
    $("#live-pip-btn").addEventListener("click", async () => {
      const v = $("#live-video");
      if (document.pictureInPictureElement) await document.exitPictureInPicture();
      else if (v.requestPictureInPicture) await v.requestPictureInPicture().catch(() => {});
    });

    // M3U modal
    $("#m3u-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api("/api/iptv/playlists", {
          method: "POST",
          body: JSON.stringify({
            name: $("#m3u-name").value.trim(),
            url: $("#m3u-url").value.trim() || null,
            raw_m3u: $("#m3u-raw").value.trim() || null,
          }),
        });
        $("#m3u-dialog").close();
        $("#m3u-form").reset();
        toast(`Imported ${res.channel_count} channels from “${res.name}”`, "success");
        loadPlaylists();
        loadIptvMetaAndChannels();
      } catch (err) {
        toast(err.message, "error");
      }
    });

    // Downloader controls
    $("#mode-single-btn").addEventListener("click", () => {
      $("#mode-single-btn").classList.add("is-active");
      $("#mode-batch-btn").classList.remove("is-active");
      $("#single-drop-wrap").hidden = false;
      $("#batch-drop-wrap").hidden = true;
    });
    $("#mode-batch-btn").addEventListener("click", () => {
      $("#mode-batch-btn").classList.add("is-active");
      $("#mode-single-btn").classList.remove("is-active");
      $("#single-drop-wrap").hidden = true;
      $("#batch-drop-wrap").hidden = false;
    });
    $("#inspect-btn").addEventListener("click", inspectCurrentUrl);
    $("#quick-download-btn").addEventListener("click", () => queueSingleDownload(false));
    $("#start-inspected-download-btn").addEventListener("click", () => queueSingleDownload(true));
    $("#batch-queue-btn").addEventListener("click", queueBatchDownloads);

    // Library actions
    $("#open-library-folder-btn").addEventListener("click", () => {
      const dir = state.settings?.download_dir || "";
      if (window.pywebview?.api?.open_folder) {
        window.pywebview.api.open_folder(dir);
      } else {
        toast(`Downloads folder: ${dir}`, "info");
      }
    });
    $("#clear-library-btn").addEventListener("click", async () => {
      await api("/api/library", { method: "DELETE" });
      toast("Library history cleared", "success");
      loadLibrary();
    });
    $("#player-dialog").addEventListener("close", stopModalVideo);

    // Engines & Addons
    $("#refresh-engines-btn").addEventListener("click", loadProviders);
    $("#addon-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const addon = await api("/api/addons", {
          method: "POST",
          body: JSON.stringify({ manifest_url: $("#addon-url").value.trim() }),
        });
        $("#addon-dialog").close();
        $("#addon-form").reset();
        toast(`Added addon “${addon.name}”`, "success");
        loadProviders();
      } catch (err) {
        toast(err.message, "error");
      }
    });

    // Settings
    $("#browse-folder-btn").addEventListener("click", () => chooseFolderInto($("#set-download-dir")));
    $$('input[name="theme"]').forEach((r) => {
      r.addEventListener("change", () => applyTheme(r.value));
    });
    $$('input[name="wiz-theme"]').forEach((r) => {
      r.addEventListener("change", () => applyTheme(r.value));
    });
    $("#settings-dialog").addEventListener("close", () => {
      if (state.settings) applyTheme(state.settings.theme || "system");
    });
    $("#settings-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await saveSettings();
        $("#settings-dialog").close();
        toast("Settings saved", "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    // Wizard
    $("#open-wizard-btn").addEventListener("click", openWizard);
    $("#wiz-browse-btn").addEventListener("click", () => chooseFolderInto($("#wiz-dir")));
    $("#wiz-back-btn").addEventListener("click", () => {
      state.wizardStep = Math.max(1, state.wizardStep - 1);
      updateWizardStep();
    });
    $("#wiz-skip-btn").addEventListener("click", async () => {
      $("#wizard-dialog").close();
      await saveSettings({ setup_completed: true }).catch(() => {});
    });
    $("#wiz-next-btn").addEventListener("click", async () => {
      if (state.wizardStep < 3) {
        state.wizardStep++;
        updateWizardStep();
        return;
      }
      const theme = ($('input[name="wiz-theme"]:checked')?.value) || "system";
      await saveSettings({
        download_dir: $("#wiz-dir").value.trim() || state.settings?.download_dir || "",
        default_container: $("#wiz-container").value,
        default_quality: $("#wiz-quality").value,
        theme,
        setup_completed: true,
      }).catch(() => {});
      $("#wizard-dialog").close();
      toast("Kinoflux Studio is ready!", "success");
    });

    // Keyboard shortcuts
    document.addEventListener("keydown", (e) => {
      const mod = e.metaKey || e.ctrlKey;
      if (mod && e.key.toLowerCase() === "k") {
        e.preventDefault();
        $("#global-search-input").focus();
      }
      if (mod && e.key === ",") {
        e.preventDefault();
        const dlg = $("#settings-dialog");
        if (!dlg.open) dlg.showModal();
      }
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    bindEvents();
    runStartup();
  });
})();
