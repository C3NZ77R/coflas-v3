const form = document.getElementById("filters");
const providerSelect = document.getElementById("provider");
const providerHelp = document.getElementById("provider-help");
const resultsSection = document.getElementById("results-section");
const results = document.getElementById("results");
const resultsTableWrap = document.getElementById("results-table-wrap");
const resultsTableBody = document.getElementById("results-table-body");
const statsGrid = document.getElementById("stats-grid");
const headline = document.getElementById("headline");
const resultMeta = document.getElementById("result-meta");
const emptyState = document.getElementById("empty");
const errorBox = document.getElementById("error-box");
const statusText = document.getElementById("status-text");
const statusMeta = document.getElementById("status-meta");
const refreshButton = document.getElementById("refresh");
const autoRefreshSelect = document.getElementById("autorefresh");
const template = document.getElementById("match-template");
const presetButtons = Array.from(document.querySelectorAll("[data-preset]"));
const viewButtons = Array.from(document.querySelectorAll("[data-view]"));

const FILTER_STORAGE_KEY = "coflas:web:filters";
const UI_STORAGE_KEY = "coflas:web:ui";

let autoRefreshTimer = null;
let activeController = null;
let requestToken = 0;
let isLoading = false;
let currentView = "cards";
let lastMatches = [];

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function providerLabel(provider) {
  return provider === "odds" ? "The Odds API" : "SofaScore";
}

function sortLabel(sortBy) {
  const labels = {
    quality: "calidad",
    ev_over: "EV over",
    prob_over: "prob. over",
    winner_prob: "prob. ganador",
    start_time: "hora de inicio",
  };
  return labels[sortBy] || "calidad";
}

function safeNumber(value, fallback = 0) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function formState() {
  const data = new FormData(form);
  const params = new URLSearchParams();
  params.set("provider", data.get("provider") || "sofa");
  params.set("q", data.get("q") || "");
  params.set("days", data.get("days") || "1");
  params.set("limit", data.get("limit") || "120");
  params.set("sort_by", data.get("sort_by") || "quality");
  params.set("top", document.getElementById("top").checked ? "1" : "0");
  params.set("live_only", document.getElementById("live_only").checked ? "1" : "0");
  params.set("future_only", document.getElementById("future_only").checked ? "1" : "0");
  params.set("include_doubles", document.getElementById("include_doubles").checked ? "1" : "0");
  params.set("no_history", document.getElementById("no_history").checked ? "1" : "0");
  return params;
}

function snapshotToForm(snapshot) {
  if (!snapshot) {
    return;
  }

  if (snapshot.provider) {
    providerSelect.value = snapshot.provider;
  }
  if (snapshot.q != null) {
    document.getElementById("q").value = snapshot.q;
  }
  if (snapshot.days != null) {
    document.getElementById("days").value = snapshot.days;
  }
  if (snapshot.limit != null) {
    document.getElementById("limit").value = snapshot.limit;
  }
  if (snapshot.sort_by) {
    document.getElementById("sort_by").value = snapshot.sort_by;
  }

  ["top", "live_only", "future_only", "include_doubles", "no_history"].forEach((field) => {
    if (snapshot[field] == null) {
      return;
    }
    document.getElementById(field).checked = String(snapshot[field]) === "1";
  });
}

function saveFilterState(params) {
  const snapshot = Object.fromEntries(params.entries());
  const url = new URL(window.location.href);
  url.search = params.toString();
  window.history.replaceState({}, "", url);

  try {
    window.localStorage.setItem(FILTER_STORAGE_KEY, JSON.stringify(snapshot));
  } catch (_error) {
    // Ignore storage failures in restrictive browsers.
  }
}

function saveUiState() {
  try {
    window.localStorage.setItem(UI_STORAGE_KEY, JSON.stringify({
      autorefresh: autoRefreshSelect.value,
      view: currentView,
    }));
  } catch (_error) {
    // Ignore storage failures in restrictive browsers.
  }
}

function restoreState() {
  let storedFilters = null;
  let storedUi = null;

  try {
    storedFilters = JSON.parse(window.localStorage.getItem(FILTER_STORAGE_KEY) || "null");
    storedUi = JSON.parse(window.localStorage.getItem(UI_STORAGE_KEY) || "null");
  } catch (_error) {
    storedFilters = null;
    storedUi = null;
  }

  const urlParams = new URLSearchParams(window.location.search);
  const hasUrlFilters = Array.from(urlParams.keys()).length > 0;

  if (hasUrlFilters) {
    snapshotToForm(Object.fromEntries(urlParams.entries()));
  } else {
    snapshotToForm(storedFilters);
  }

  if (storedUi?.autorefresh) {
    autoRefreshSelect.value = storedUi.autorefresh;
  }
  if (storedUi?.view) {
    setView(storedUi.view, false);
  }
}

function setBusy(isBusyNow, text, meta = "") {
  statusText.textContent = text;
  statusMeta.textContent = meta;
  results.setAttribute("aria-busy", isBusyNow ? "true" : "false");
  resultsTableWrap.setAttribute("aria-busy", isBusyNow ? "true" : "false");
  refreshButton.disabled = isBusyNow;
  presetButtons.forEach((button) => {
    button.disabled = isBusyNow;
  });
  viewButtons.forEach((button) => {
    button.disabled = isBusyNow;
  });

  Array.from(form.elements).forEach((element) => {
    if (element.id === "autorefresh") {
      return;
    }
    element.disabled = isBusyNow;
  });
}

function renderLoadingState() {
  results.innerHTML = "";
  resultsTableBody.innerHTML = "";

  if (currentView === "table") {
    resultsTableBody.innerHTML = Array.from({ length: 8 }, () => `
      <tr class="table-skeleton-row" aria-hidden="true">
        <td><div class="skeleton-line medium"></div></td>
        <td><div class="skeleton-line short"></div></td>
        <td><div class="skeleton-line long"></div></td>
        <td><div class="skeleton-line medium"></div></td>
        <td><div class="skeleton-line short"></div></td>
        <td><div class="skeleton-line medium"></div></td>
        <td><div class="skeleton-line medium"></div></td>
        <td><div class="skeleton-line short"></div></td>
        <td><div class="skeleton-line short"></div></td>
        <td><div class="skeleton-line long"></div></td>
      </tr>
    `).join("");
    return;
  }

  const skeletonCount = currentView === "compact" ? 4 : 6;
  results.innerHTML = Array.from({ length: skeletonCount }, () => `
    <article class="skeleton-card" aria-hidden="true">
      <div class="skeleton-line short"></div>
      <div class="skeleton-line long"></div>
      <div class="skeleton-line medium"></div>
      <div class="skeleton-line long"></div>
      <div class="skeleton-line medium"></div>
    </article>
  `).join("");
}

function levelClass(level) {
  const normalized = String(level || "NEUTRO").toLowerCase();
  if (normalized === "top") return "level-top";
  if (normalized === "buena") return "level-buena";
  if (normalized === "posible") return "level-posible";
  if (normalized === "riesgo") return "level-riesgo";
  return "level-neutro";
}

function statusVariant(statusType) {
  if (statusType === "inprogress") {
    return { label: "LIVE", className: "status-live" };
  }
  if (statusType === "finished") {
    return { label: "FINAL", className: "status-finished" };
  }
  return { label: "PRE", className: "status-upcoming" };
}

function winnerPick(match) {
  const probA = safeNumber(match.prob_a);
  const probB = safeNumber(match.prob_b);
  if (probA >= probB) {
    return { name: match.jugador_a, prob: probA };
  }
  return { name: match.jugador_b, prob: probB };
}

function formatRemaining(value) {
  if (value == null) {
    return "—";
  }
  const numeric = safeNumber(value, NaN);
  return Number.isFinite(numeric) && numeric >= 0 ? numeric : "—";
}

function trackedSourceLabel(stats) {
  if (stats.events_found != null) {
    return `${stats.events_found} eventos base`;
  }
  if (stats.sports_found != null) {
    return `${stats.sports_found} deportes base`;
  }
  return `${stats.source_total ?? "—"} filas base`;
}

function matchMetaText(match, variant) {
  return [
    `${match.fecha || "—"} · ${match.hora || "—"}`,
    match.status || variant.label,
    match.live_note || "",
    match.source === "odds" && match.casas ? `${match.casas} casas` : "",
    match.is_doubles ? "Dobles" : "",
  ].filter(Boolean).join(" · ");
}

function matchContext(match) {
  if (match.source === "odds") {
    return {
      historyLabel: "Cuotas",
      historyValue: `${match.cuota_a ?? "—"} / ${match.cuota_b ?? "—"}`,
      fsLabel: "Set 1 prob",
      fsValue: `${match.prob_a_s1 ?? "—"}% / ${match.prob_b_s1 ?? "—"}%`,
    };
  }

  return {
    historyLabel: "Historial",
    historyValue: `${match.history_a || "—"} / ${match.history_b || "—"}`,
    fsLabel: "Primer set avg",
    fsValue: `${safeNumber(match.avg_fs_a).toFixed(1)} / ${safeNumber(match.avg_fs_b).toFixed(1)}`,
  };
}

function renderStats(stats, provider) {
  const cards = [
    ["Mostrando", `${stats.total_displayed}/${stats.total_filtered}`],
    ["Fuente base", stats.source_total],
    ["Torneos", `${stats.tournaments_displayed}/${stats.tournaments}`],
    ["TOP / BUENA", `${stats.top}/${stats.buena}`],
    ["Live / Futuros", `${stats.live}/${stats.future}`],
    ["Requests", `${stats.requests_used}/${formatRemaining(stats.requests_remaining)}`],
  ];

  statsGrid.innerHTML = cards.map(([label, value]) => `
    <div class="stat-card">
      <span>${escapeHtml(label)}</span>
      <strong>${escapeHtml(value)}</strong>
    </div>
  `).join("");

  statusText.textContent = `${providerLabel(provider)} listo`;
  statusMeta.textContent =
    `${stats.tournaments} torneos filtrados · ${stats.requests_used} usadas · ` +
    `${formatRemaining(stats.requests_remaining)} restantes`;
}

function renderCards(matches) {
  results.innerHTML = "";
  resultsTableBody.innerHTML = "";

  if (!matches.length) {
    return;
  }

  const fragment = document.createDocumentFragment();

  for (const match of matches) {
    const node = template.content.cloneNode(true);
    const root = node.querySelector(".match-card");
    const winner = winnerPick(match);
    const variant = statusVariant(match.status_type);
    const context = matchContext(match);

    root.querySelector(".card-tournament").textContent = match.torneo || "Sin torneo";
    root.querySelector(".card-players").textContent = `${match.jugador_a} vs ${match.jugador_b}`;

    const statusBadge = root.querySelector(".status-badge");
    statusBadge.textContent = variant.label;
    statusBadge.classList.add(variant.className);

    root.querySelector(".surface-badge").textContent = String(match.superficie || "hard").toUpperCase();

    const levelBadge = root.querySelector(".level-badge");
    levelBadge.textContent = match.nivel || "NEUTRO";
    levelBadge.classList.add(levelClass(match.nivel));

    root.querySelector(".card-meta").textContent = matchMetaText(match, variant);
    root.querySelector(".winner-name").textContent = winner.name || "Sin pick";
    root.querySelector(".winner-prob").textContent = `Probabilidad ${safeNumber(winner.prob).toFixed(1)}%`;

    const ouPick = root.querySelector(".ou-pick");
    const overOrUnder = String(match.pred_ou || "—").toUpperCase();
    ouPick.textContent = overOrUnder;
    ouPick.classList.add(overOrUnder === "OVER" ? "ou-over" : "ou-under");
    root.querySelector(".ou-prob").textContent = `Probabilidad ${safeNumber(match.prob_over).toFixed(1)}%`;

    root.querySelector(".detail-paridad").textContent = `${safeNumber(match.paridad).toFixed(1)}%`;

    const evNode = root.querySelector(".detail-ev");
    const ev = safeNumber(match.ev_over);
    evNode.textContent = `${ev >= 0 ? "+" : ""}${ev.toFixed(1)}%`;
    evNode.classList.add(ev >= 0 ? "detail-ev-positive" : "detail-ev-negative");

    root.querySelector(".detail-history-label").textContent = context.historyLabel;
    root.querySelector(".detail-fs-label").textContent = context.fsLabel;
    root.querySelector(".detail-history").textContent = context.historyValue;
    root.querySelector(".detail-fs").textContent = context.fsValue;

    fragment.appendChild(node);
  }

  results.appendChild(fragment);
}

function renderTable(matches) {
  results.innerHTML = "";
  resultsTableBody.innerHTML = "";

  if (!matches.length) {
    return;
  }

  resultsTableBody.innerHTML = matches.map((match) => {
    const winner = winnerPick(match);
    const variant = statusVariant(match.status_type);
    const context = matchContext(match);
    const ev = safeNumber(match.ev_over);
    const overOrUnder = String(match.pred_ou || "—").toUpperCase();
    const evClass = ev >= 0 ? "table-ev-positive" : "table-ev-negative";
    const ouClass = overOrUnder === "OVER" ? "ou-over" : "ou-under";

    return `
      <tr>
        <td>
          <div class="table-pill-stack">
            <span class="status-badge ${variant.className}">${escapeHtml(variant.label)}</span>
            <span class="surface-badge">${escapeHtml(String(match.superficie || "hard").toUpperCase())}</span>
          </div>
        </td>
        <td>
          <div class="table-main">${escapeHtml(match.fecha || "—")}</div>
          <span class="table-sub">${escapeHtml(match.hora || "—")}</span>
        </td>
        <td>
          <div class="table-main">${escapeHtml(`${match.jugador_a} vs ${match.jugador_b}`)}</div>
          <span class="table-sub">${escapeHtml(providerLabel(match.source))}</span>
        </td>
        <td>
          <div class="table-main">${escapeHtml(match.torneo || "Sin torneo")}</div>
          <span class="table-sub">${escapeHtml(match.status || variant.label)}</span>
        </td>
        <td>
          <span class="level-badge ${levelClass(match.nivel)}">${escapeHtml(match.nivel || "NEUTRO")}</span>
        </td>
        <td>
          <div class="table-main">${escapeHtml(winner.name || "Sin pick")}</div>
          <span class="table-sub">${escapeHtml(`${safeNumber(winner.prob).toFixed(1)}%`)}</span>
        </td>
        <td>
          <div class="table-main ${ouClass}">${escapeHtml(overOrUnder)}</div>
          <span class="table-sub">${escapeHtml(`${safeNumber(match.prob_over).toFixed(1)}%`)}</span>
        </td>
        <td>
          <div class="table-main ${evClass}">${escapeHtml(`${ev >= 0 ? "+" : ""}${ev.toFixed(1)}%`)}</div>
          <span class="table-sub">${escapeHtml(matchMetaText(match, variant))}</span>
        </td>
        <td>
          <div class="table-main">${escapeHtml(`${safeNumber(match.paridad).toFixed(1)}%`)}</div>
        </td>
        <td>
          <div class="table-main">${escapeHtml(`${context.historyLabel}: ${context.historyValue}`)}</div>
          <span class="table-sub">${escapeHtml(`${context.fsLabel}: ${context.fsValue}`)}</span>
        </td>
      </tr>
    `;
  }).join("");
}

function renderCurrentResults(matches) {
  lastMatches = Array.isArray(matches) ? matches : [];

  if (currentView === "table") {
    renderTable(lastMatches);
    return;
  }

  renderCards(lastMatches);
}

function setView(view, persist = true) {
  currentView = ["cards", "compact", "table"].includes(view) ? view : "cards";
  resultsSection.classList.toggle("compact-view", currentView === "compact");
  results.classList.toggle("hidden", currentView === "table");
  resultsTableWrap.classList.toggle("hidden", currentView !== "table");
  viewButtons.forEach((button) => {
    button.classList.toggle("is-active", button.dataset.view === currentView);
  });

  if (persist) {
    saveUiState();
  }
}

async function loadMatches({ reason = "manual" } = {}) {
  if (isLoading && reason === "auto") {
    return;
  }

  if (activeController) {
    activeController.abort();
  }

  const params = formState();
  const provider = params.get("provider");
  const providerName = providerLabel(provider);
  const currentRequest = ++requestToken;
  const controller = new AbortController();

  activeController = controller;
  isLoading = true;

  saveFilterState(params);
  saveUiState();
  errorBox.classList.add("hidden");
  emptyState.classList.add("hidden");
  headline.textContent = "Analizando partidos";
  resultMeta.textContent = `Orden ${sortLabel(params.get("sort_by"))} · preparando consulta`;
  renderLoadingState();
  setBusy(true, `Analizando ${providerName}...`, "Consultando fuente y recalculando prioridad");

  try {
    const response = await fetch(`/api/matches?${params.toString()}`, {
      signal: controller.signal,
      headers: { Accept: "application/json" },
    });
    const payload = await response.json();

    if (currentRequest !== requestToken) {
      return;
    }

    if (!response.ok || !payload.ok) {
      const error = new Error(payload.error || "No se pudo obtener la data");
      error.code = payload.error_code || "analysis_error";
      throw error;
    }

    renderStats(payload.stats, payload.provider);
    renderCurrentResults(payload.matches);

    headline.textContent = payload.stats.total_filtered
      ? `Mostrando ${payload.stats.total_displayed} de ${payload.stats.total_filtered} partidos filtrados`
      : "Sin partidos con estos filtros";
    resultMeta.textContent =
      `${payload.stats.updated_at} (${payload.stats.timezone}) · ${payload.stats.elapsed}s · ` +
      `${trackedSourceLabel(payload.stats)}`;

    if (!payload.matches.length) {
      emptyState.classList.remove("hidden");
    }
  } catch (error) {
    if (error.name === "AbortError") {
      return;
    }

    lastMatches = [];
    results.innerHTML = "";
    resultsTableBody.innerHTML = "";
    statsGrid.innerHTML = "";
    headline.textContent = "Error al cargar";
    resultMeta.textContent = "Revisa filtros, proveedor o configuración del backend.";
    statusText.textContent = "Consulta fallida";
    statusMeta.textContent = "No se actualizaron resultados";
    errorBox.textContent = error.message;
    errorBox.classList.remove("hidden");
  } finally {
    if (currentRequest !== requestToken) {
      return;
    }

    isLoading = false;
    activeController = null;
    setBusy(false, statusText.textContent, statusMeta.textContent);
    applyProviderRules();
  }
}

function applyProviderRules() {
  const provider = providerSelect.value;
  const isOdds = provider === "odds";
  const daysInput = document.getElementById("days");
  const liveOnly = document.getElementById("live_only");
  const futureOnly = document.getElementById("future_only");
  const includeDoubles = document.getElementById("include_doubles");
  const noHistory = document.getElementById("no_history");

  providerHelp.textContent = isOdds
    ? "The Odds API trabaja con cuotas pre-match. Live, dobles, historial y días quedan bloqueados."
    : "SofaScore habilita live, dobles e historial. Úsalo para rastreo continuo.";

  if (isOdds) {
    daysInput.disabled = true;
    liveOnly.disabled = true;
    futureOnly.disabled = true;
    includeDoubles.disabled = true;
    noHistory.disabled = true;
    liveOnly.checked = false;
    futureOnly.checked = false;
    includeDoubles.checked = false;
    noHistory.checked = false;
  } else {
    daysInput.disabled = false;
    liveOnly.disabled = false;
    futureOnly.disabled = false;
    includeDoubles.disabled = false;
    noHistory.disabled = false;
  }
}

function syncExclusiveToggles(changedId) {
  if (changedId === "live_only" && document.getElementById("live_only").checked) {
    document.getElementById("future_only").checked = false;
  }
  if (changedId === "future_only" && document.getElementById("future_only").checked) {
    document.getElementById("live_only").checked = false;
  }
}

function setupAutoRefresh() {
  if (autoRefreshTimer) {
    clearInterval(autoRefreshTimer);
    autoRefreshTimer = null;
  }

  const seconds = safeNumber(autoRefreshSelect.value);
  saveUiState();

  if (!seconds) {
    return;
  }

  autoRefreshTimer = window.setInterval(() => {
    loadMatches({ reason: "auto" }).catch(() => {});
  }, seconds * 1000);
}

function applyPreset(preset) {
  const defaults = {
    provider: "sofa",
    q: "",
    days: "1",
    limit: "120",
    sort_by: "quality",
    top: true,
    live_only: false,
    future_only: false,
    include_doubles: false,
    no_history: false,
  };

  const presets = {
    top_live: { top: true, live_only: true, future_only: false, limit: "80", sort_by: "quality" },
    upcoming: { top: true, live_only: false, future_only: true, days: "2", limit: "120", sort_by: "start_time" },
    high_ev: { top: false, live_only: false, future_only: false, days: "1", sort_by: "ev_over" },
    odds_scan: { provider: "odds", top: true, sort_by: "ev_over", limit: "120" },
    reset: defaults,
  };

  const selected = presets[preset];
  if (!selected) {
    return;
  }

  const nextState = { ...defaults, ...selected };
  providerSelect.value = nextState.provider;
  document.getElementById("q").value = nextState.q;
  document.getElementById("days").value = nextState.days;
  document.getElementById("limit").value = nextState.limit;
  document.getElementById("sort_by").value = nextState.sort_by;
  document.getElementById("top").checked = nextState.top;
  document.getElementById("live_only").checked = nextState.live_only;
  document.getElementById("future_only").checked = nextState.future_only;
  document.getElementById("include_doubles").checked = nextState.include_doubles;
  document.getElementById("no_history").checked = nextState.no_history;

  applyProviderRules();
  loadMatches({ reason: "manual" }).catch(() => {});
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  await loadMatches({ reason: "manual" });
});

refreshButton.addEventListener("click", async () => {
  await loadMatches({ reason: "manual" });
});

providerSelect.addEventListener("change", () => {
  applyProviderRules();
});

["live_only", "future_only"].forEach((id) => {
  document.getElementById(id).addEventListener("change", () => syncExclusiveToggles(id));
});

presetButtons.forEach((button) => {
  button.addEventListener("click", () => {
    applyPreset(button.dataset.preset);
  });
});

viewButtons.forEach((button) => {
  button.addEventListener("click", () => {
    setView(button.dataset.view);
    if (lastMatches.length && !results.querySelector(".skeleton-card")) {
      renderCurrentResults(lastMatches);
    }
  });
});

autoRefreshSelect.addEventListener("change", setupAutoRefresh);

restoreState();
applyProviderRules();
setupAutoRefresh();
loadMatches({ reason: "initial" }).catch(() => {});
