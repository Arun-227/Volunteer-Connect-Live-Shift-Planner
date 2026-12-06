/* Live Polling Telemetry & Two-Browser Freshness Engine */

(function () {
  const cfg = window.VC_LIVE_CONFIG || {};
  const pollUrl = cfg.pollUrl || "/api/live-snapshot/";
  const pollIntervalMs = Number(cfg.pollIntervalMs || 3000);
  const staleThresholdMs = Number(cfg.staleThresholdMs || 10000);

  let lastSuccessTs = Date.now();
  let simulatedOffline = false;
  let timerId = null;

  const syncPill = document.getElementById("vc-sync-pill");
  const syncLabel = document.getElementById("vc-sync-status-text");
  const lastUpdatedEl = document.getElementById("vc-last-updated");
  const staleBanner = document.getElementById("vc-stale-banner");
  const staleReasonEl = document.getElementById("vc-stale-reason");
  const simOfflineBtn = document.getElementById("vc-toggle-offline-btn");
  const retrySyncBtn = document.getElementById("vc-retry-sync-btn");

  function setOnlineState(serverTime) {
    lastSuccessTs = Date.now();
    if (syncPill) syncPill.classList.remove("stale");
    if (syncLabel) syncLabel.textContent = "LIVE SYNC";
    if (lastUpdatedEl && serverTime) lastUpdatedEl.textContent = serverTime;
    if (staleBanner) staleBanner.classList.remove("visible");
  }

  function setStaleState(reason) {
    if (syncPill) syncPill.classList.add("stale");
    if (syncLabel) syncLabel.textContent = "STALE / OFFLINE";
    if (staleBanner) staleBanner.classList.add("visible");
    if (staleReasonEl) staleReasonEl.textContent = reason;
  }

  function updateMetric(key, value) {
    const els = document.querySelectorAll(`[data-live-metric="${key}"]`);
    els.forEach((el) => {
      const nextText = String(value);
      if (el.textContent.trim() !== nextText) {
        el.textContent = nextText;
        const card = el.closest(".vc-kpi-card");
        if (card) {
          card.classList.add("flash");
          setTimeout(() => card.classList.remove("flash"), 650);
        }
      }
    });
  }

  function applySnapshot(data) {
    if (!data || !data.totals) return;
    updateMetric("registered", data.totals.registered);
    updateMetric("approved", data.totals.approved);
    updateMetric("checked_in", data.totals.checked_in);
    updateMetric("open_seats", data.totals.open_seats);
    updateMetric("pending", data.totals.pending);

    // Update zone bars if present
    if (Array.isArray(data.zones)) {
      data.zones.forEach((z) => {
        const countEl = document.querySelector(`[data-zone-count="${z.id}"]`);
        const openEl = document.querySelector(`[data-zone-open="${z.id}"]`);
        const barEl = document.querySelector(`[data-zone-bar="${z.id}"]`);
        if (countEl) countEl.textContent = `${z.registered}/${z.capacity}`;
        if (openEl) openEl.textContent = `${z.open_seats} open`;
        if (barEl) barEl.style.width = `${z.pct}%`;
      });
    }

    // Update shift cards if present
    if (Array.isArray(data.shifts)) {
      data.shifts.forEach((sh) => {
        const seatEl = document.querySelector(`[data-shift-seats="${sh.id}"]`);
        const openEl = document.querySelector(`[data-shift-open="${sh.id}"]`);
        const statusEl = document.querySelector(`[data-shift-status="${sh.id}"]`);
        if (seatEl) seatEl.textContent = `${sh.active_count}/${sh.capacity}`;
        if (openEl) {
          openEl.textContent = sh.over_by > 0
            ? `OVER BY ${sh.over_by}`
            : `${sh.open_seats} seats open`;
        }
        if (statusEl) {
          statusEl.textContent = sh.status.replace("_", " ");
          statusEl.className = "vc-badge " + (
            sh.status === "OPEN" ? "vc-badge-mint" :
            sh.status === "OVER_CAPACITY" ? "vc-badge-coral" :
            sh.status === "FULL" ? "vc-badge-amber" : "vc-badge-slate"
          );
        }
      });
    }

    // Update live audit table/list if present on dashboard
    const auditFeed = document.getElementById("vc-live-audit-feed");
    if (auditFeed && Array.isArray(data.recent_audit)) {
      auditFeed.innerHTML = data.recent_audit
        .map((item) => {
          const badgeClass = item.result === "ACCEPTED" ? "vc-badge-mint" : "vc-badge-coral";
          return `
            <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px;padding:9px 0;border-bottom:1px solid rgba(148,163,184,0.09);">
              <div>
                <div style="font-weight:600;font-size:12.5px;">${escapeHtml(item.action)} · <span class="vc-mono">${escapeHtml(item.target_id)}</span></div>
                <div style="font-size:11.5px;color:#94a3b8;">${escapeHtml(item.actor_name)} (${escapeHtml(item.actor_role)}) — ${escapeHtml(item.reason)}</div>
              </div>
              <div style="text-align:right;flex-shrink:0;">
                <span class="vc-badge ${badgeClass}">${escapeHtml(item.result)}</span>
                <div class="vc-mono" style="font-size:11px;color:#64748b;margin-top:3px;">${escapeHtml(item.time)}</div>
              </div>
            </div>
          `;
        })
        .join("");
    }
  }

  function escapeHtml(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  async function pollOnce() {
    if (simulatedOffline || !navigator.onLine) {
      setStaleState(
        simulatedOffline
          ? "Simulated disconnect active — live counter paused. Click Reconnect to resume real-time updates."
          : "Browser offline — displayed counts may be stale."
      );
      return;
    }

    const params = new URLSearchParams(window.location.search);
    const eventParam = params.get("event");
    const url = eventParam ? `${pollUrl}?event=${encodeURIComponent(eventParam)}` : pollUrl;

    try {
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 4000);
      const res = await fetch(url, {
        headers: { Accept: "application/json" },
        signal: controller.signal,
        cache: "no-store",
      });
      clearTimeout(timeout);

      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      const data = await res.json();
      applySnapshot(data);
      setOnlineState(data.server_time);
    } catch (err) {
      const elapsed = Date.now() - lastSuccessTs;
      if (elapsed >= staleThresholdMs || err) {
        setStaleState(`Connection lost or delayed (${err.message || "network timeout"}). Retrying automatically...`);
      }
    }
  }

  if (simOfflineBtn) {
    simOfflineBtn.addEventListener("click", function () {
      simulatedOffline = !simulatedOffline;
      simOfflineBtn.textContent = simulatedOffline ? "Reconnect Live Sync" : "Simulate Offline";
      if (simulatedOffline) {
        setStaleState("Simulated disconnect active — live counter paused. Click Reconnect Live Sync to resume.");
      } else {
        pollOnce();
      }
    });
  }

  if (retrySyncBtn) {
    retrySyncBtn.addEventListener("click", function () {
      simulatedOffline = false;
      if (simOfflineBtn) simOfflineBtn.textContent = "Simulate Offline";
      pollOnce();
    });
  }

  window.addEventListener("offline", () => setStaleState("Browser network disconnected. Waiting to reconnect..."));
  window.addEventListener("online", () => pollOnce());

  // Mobile sidebar drawer
  const sidebar = document.getElementById("vc-sidebar");
  const mobileBtn = document.getElementById("vc-mobile-toggle");
  if (sidebar && mobileBtn) {
    mobileBtn.addEventListener("click", () => sidebar.classList.toggle("open"));
  }

  // Generate fresh idempotency UUIDs for mutation forms so double-submits are safe
  document.querySelectorAll("form[data-idempotent='true']").forEach((form) => {
    const tokenInput = form.querySelector("input[name='idempotency_key']");
    if (tokenInput && !tokenInput.value) {
      tokenInput.value = (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : String(Date.now()) + Math.random();
    }
  });

  if (cfg.enabled) {
    pollOnce();
    timerId = setInterval(pollOnce, pollIntervalMs);
  }
})();
