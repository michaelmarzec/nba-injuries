/* global Chart */

const params = new URLSearchParams(location.search);
const state = {
  teamAbbr: (params.get("team") || "").toUpperCase(),
  seasonFile: params.get("season") || "2024-25.json",
  mode: params.get("mode") || "injury",
  metric: params.get("metric") || "wins",
  data: null,
  team: null,
  chart: null,
  playerChart: null,
  sort: {
    contrib: { key: "wins_lost", dir: -1 },
    absence: { key: "wins_lost", dir: -1 },
    all: { key: "date", dir: -1 },
  },
};

const metricLabels = {
  wins: "Cumulative wins lost",
  minutes: "Cumulative minutes lost",
  games: "Cumulative player-games lost",
  dollars: "Cumulative $ lost (salary / 82 × games)",
};

const PLAYER_COLORS = [
  "#1a202c",
  "#c53030",
  "#2b6cb0",
  "#2f855a",
  "#b7791f",
  "#6b46c1",
  "#c05621",
  "#718096",
];

function view() {
  const d = state.data;
  if (!d) return {};
  if (d.modes) return d.modes[state.mode] || d.modes.injury || {};
  return d;
}

function fmt(n, d = 1) {
  if (n == null || Number.isNaN(n)) return "—";
  return Number(n).toLocaleString(undefined, {
    minimumFractionDigits: d,
    maximumFractionDigits: d,
  });
}

function fmtMoney(n) {
  if (n == null || Number.isNaN(n)) return "—";
  const v = Number(n);
  if (Math.abs(v) >= 1_000_000) {
    return `$${(v / 1_000_000).toLocaleString(undefined, {
      minimumFractionDigits: 1,
      maximumFractionDigits: 1,
    })}M`;
  }
  if (Math.abs(v) >= 1_000) {
    return `$${(v / 1_000).toLocaleString(undefined, {
      maximumFractionDigits: 0,
    })}K`;
  }
  return `$${fmt(v, 0)}`;
}

async function init() {
  if (!state.teamAbbr) {
    location.href = "index.html";
    return;
  }

  let seasons = [];
  try {
    seasons = await (await fetch("data/seasons.json")).json();
  } catch {
    seasons = [
      { id: "2024-25", file: "2024-25.json" },
      { id: "2025-26", file: "2025-26.json" },
      { id: "2026-27", file: "2026-27.json" },
    ];
  }

  const sel = document.getElementById("seasonSelect");
  sel.innerHTML = seasons
    .map((s) => {
      const file = s.file || `${s.id}.json`;
      return `<option value="${file}">${s.label || s.id}</option>`;
    })
    .join("");
  if (![...sel.options].some((o) => o.value === state.seasonFile)) {
    state.seasonFile = sel.options[0]?.value || state.seasonFile;
  }
  sel.value = state.seasonFile;
  sel.addEventListener("change", () => {
    state.seasonFile = sel.value;
    syncUrl();
    load();
  });

  document.querySelectorAll("[data-mode]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.mode === state.mode);
    btn.addEventListener("click", () => {
      document.querySelectorAll("[data-mode]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.mode = btn.dataset.mode;
      syncUrl();
      render();
    });
  });

  document.querySelectorAll("[data-metric]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.metric === state.metric);
    btn.addEventListener("click", () => {
      document.querySelectorAll("[data-metric]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.metric = btn.dataset.metric;
      syncUrl();
      renderChart();
      renderPlayerChart();
    });
  });

  bindTableSort("#contribTable", "contrib", renderContribTable);
  bindTableSort("#absenceTable", "absence", renderAbsenceTable);
  bindTableSort("#allAbsencesTable", "all", renderAllAbsencesTable);

  await load();
}

function bindTableSort(selector, sortId, renderFn) {
  document.querySelectorAll(`${selector} th[data-sort]`).forEach((th) => {
    th.addEventListener("click", () => {
      const key = th.dataset.sort;
      const sort = state.sort[sortId];
      if (sort.key === key) sort.dir *= -1;
      else {
        sort.key = key;
        sort.dir = key === "player" || key === "date" || key === "reason" ? 1 : -1;
      }
      renderFn();
    });
  });
}

function sortRows(rows, sort) {
  const key = sort.key;
  const dir = sort.dir;
  return [...rows].sort((a, b) => {
    const av = a[key];
    const bv = b[key];
    if (typeof av === "string" || typeof bv === "string") {
      return dir * String(av || "").localeCompare(String(bv || ""));
    }
    return dir * ((av ?? 0) - (bv ?? 0));
  });
}

function markSortHeaders(selector, key, dir) {
  document.querySelectorAll(`${selector} th[data-sort]`).forEach((th) => {
    const on = th.dataset.sort === key;
    th.classList.toggle("sorted-asc", on && dir === 1);
    th.classList.toggle("sorted-desc", on && dir === -1);
    th.setAttribute("aria-sort", on ? (dir === 1 ? "ascending" : "descending") : "none");
  });
}

function syncUrl() {
  const q = new URLSearchParams({
    team: state.teamAbbr,
    season: state.seasonFile,
    mode: state.mode,
    metric: state.metric,
  });
  history.replaceState(null, "", `team.html?${q}`);
  const home = `index.html?season=${encodeURIComponent(state.seasonFile)}&mode=${state.mode}&metric=${state.metric}`;
  const backHome = document.getElementById("backHome");
  const backLink = document.getElementById("backLink");
  if (backHome) backHome.href = home;
  if (backLink) backLink.href = home;
}

function formatLastUpdated(iso) {
  const match = String(iso).match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (match) return `${Number(match[2])}/${Number(match[3])}/${match[1]}`;
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return `${date.getMonth() + 1}/${date.getDate()}/${date.getFullYear()}`;
}

async function load() {
  const res = await fetch(`data/${state.seasonFile}?v=18`);
  state.data = await res.json();
  document.getElementById("updatedAt").textContent = state.data.updated_at
    ? `Last Updated: ${formatLastUpdated(state.data.updated_at)}`
    : "Last Updated:";
  syncUrl();
  render();
}

function contribSorted(team) {
  return [...(team.contributors || [])].sort(
    (a, b) => (b.wins_lost || 0) - (a.wins_lost || 0)
  );
}

function render() {
  const v = view();
  const gpBtn = document.querySelector('[data-mode="gp"]');
  if (gpBtn) gpBtn.disabled = !(state.data?.modes?.gp);

  state.team = (v.teams || []).find((t) => t.abbr === state.teamAbbr);
  if (!state.team) {
    document.getElementById("teamTitle").textContent = state.teamAbbr;
    document.getElementById("teamLede").textContent = "No data for this team / mode.";
    return;
  }

  const t = state.team;
  const top = contribSorted(t)[0];
  document.title = `${t.name} Injuries | NBA Wins Lost`;
  document.getElementById("teamTitle").innerHTML =
    `<span class="swatch" style="background:${t.color};width:0.85rem;height:0.85rem"></span>${t.name}`;
  const lede = document.getElementById("teamLede");
  if (lede) {
    lede.innerHTML =
      `Measured by Minutes, Games, Wins, and Dollars using ` +
      `<a href="https://www.darko.app/" target="_blank" rel="noopener">DARKO DPM</a>.`;
  }

  document.getElementById("statRow").innerHTML = `
    <div class="stat"><div class="stat-val ${t.wins_lost < 0 ? "neg" : "pos"}">${fmt(t.wins_lost, 2)}</div><div class="stat-label">Wins lost</div></div>
    <div class="stat"><div class="stat-val">${fmt(t.minutes_lost, 0)}</div><div class="stat-label">Minutes lost</div></div>
    <div class="stat"><div class="stat-val">${t.games_lost}</div><div class="stat-label">Player-games</div></div>
    <div class="stat"><div class="stat-val">${fmtMoney(t.dollars_lost)}</div><div class="stat-label">$ lost</div></div>
    <div class="stat"><div class="stat-val">${top?.player || t.top_contributor || "—"}</div><div class="stat-label">Top contributor (wins)</div></div>
  `;

  document.getElementById("chartHint").textContent =
    state.mode === "gp"
      ? "GP mode chart spreads season gaps evenly across game dates."
      : "Team total over the season. The stacked chart below splits this by player.";

  document.getElementById("absenceHeading").textContent =
    state.mode === "gp" ? "Biggest season gaps" : "Biggest single absences";

  document.getElementById("methodBlurb").textContent =
    (v.methodology && (v.methodology.absence_rule || v.methodology.formula)) || "";

  renderContribTable();
  renderAbsenceTable();
  renderAllAbsencesTable();
  renderChart();
  renderPlayerChart();
}

function renderContribTable() {
  const t = state.team;
  if (!t) return;
  const contribs = sortRows(t.contributors || [], state.sort.contrib);
  document.querySelector("#contribTable tbody").innerHTML = contribs
    .map((c) => {
      const gp =
        state.mode === "gp" && c.gp != null
          ? ` <span class="muted">(${c.gp}/${c.team_games})</span>`
          : "";
      return `<tr>
        <td>${c.player}${gp}</td>
        <td class="num">${c.games_out}</td>
        <td class="num">${fmt(c.minutes, 0)}</td>
        <td class="num">${fmt(c.dpm_avg, 2)}</td>
        <td class="num ${c.wins_lost < 0 ? "neg" : "pos"}">${fmt(c.wins_lost, 2)}</td>
        <td class="num">${fmtMoney(c.dollars_lost)}</td>
      </tr>`;
    })
    .join("");
  markSortHeaders("#contribTable", state.sort.contrib.key, state.sort.contrib.dir);
}

function renderAbsenceTable() {
  const t = state.team;
  if (!t) return;
  const rows = sortRows(t.biggest_absences || [], state.sort.absence);
  document.querySelector("#absenceTable tbody").innerHTML = rows
    .map(
      (a) => `<tr>
        <td>${a.date}</td>
        <td>${a.player}</td>
        <td class="num">${fmt(a.dpm, 2)}</td>
        <td class="num">${fmt(a.minutes, 0)}</td>
        <td class="num ${a.wins_lost < 0 ? "neg" : "pos"}">${fmt(a.wins_lost, 2)}</td>
        <td class="num">${fmtMoney(a.dollars_lost)}</td>
      </tr>`
    )
    .join("");
  markSortHeaders("#absenceTable", state.sort.absence.key, state.sort.absence.dir);
}

function renderAllAbsencesTable() {
  const t = state.team;
  if (!t) return;
  const all = sortRows(t.absences || t.biggest_absences || [], state.sort.all);
  document.querySelector("#allAbsencesTable tbody").innerHTML = all
    .map(
      (a) => `<tr>
        <td>${a.date}</td>
        <td>${a.player}</td>
        <td class="num">${fmt(a.dpm, 2)}</td>
        <td class="num">${fmt(a.minutes, 0)}</td>
        <td class="num ${a.wins_lost < 0 ? "neg" : "pos"}">${fmt(a.wins_lost, 2)}</td>
        <td class="num">${fmtMoney(a.dollars_lost)}</td>
        <td class="reason-cell">${a.reason || "—"}</td>
      </tr>`
    )
    .join("");
  markSortHeaders("#allAbsencesTable", state.sort.all.key, state.sort.all.dir);
}

function metricValue(row) {
  if (state.metric === "minutes") return row.minutes || 0;
  if (state.metric === "games") return 1;
  if (state.metric === "dollars") return row.dollars_lost || 0;
  return row.wins_lost || 0;
}

function playerDailySeries(team, dates) {
  const top = contribSorted(team)
    .slice(0, 6)
    .map((c) => c.player);
  const names = [...top, "Other"];
  const daily = Object.fromEntries(names.map((n) => [n, Object.fromEntries(dates.map((d) => [d, 0]))]));

  const events = team.absences || [];
  const dated = events.filter((e) => e.date && e.date !== "season");

  if (dated.length) {
    for (const e of dated) {
      if (!(e.date in (daily[names[0]] || {}))) continue;
      const bucket = top.includes(e.player) ? e.player : "Other";
      daily[bucket][e.date] += metricValue(e);
    }
  } else {
    // GP mode: spread each contributor evenly across team dates
    const n = dates.length || 1;
    for (const c of team.contributors || []) {
      const bucket = top.includes(c.player) ? c.player : "Other";
      let total = 0;
      if (state.metric === "minutes") total = c.minutes || 0;
      else if (state.metric === "games") total = c.games_out || 0;
      else if (state.metric === "dollars") total = c.dollars_lost || 0;
      else total = c.wins_lost || 0;
      const per = total / n;
      for (const d of dates) daily[bucket][d] += per;
    }
  }

  return names
    .filter((n) => n !== "Other" || Object.values(daily.Other || {}).some((x) => x))
    .map((name, i) => {
      let run = 0;
      const data = dates.map((d) => {
        run += daily[name][d] || 0;
        return run;
      });
      return {
        label: name,
        data,
        borderColor: PLAYER_COLORS[i % PLAYER_COLORS.length],
        backgroundColor: hexAlpha(PLAYER_COLORS[i % PLAYER_COLORS.length], 0.55),
        fill: true,
        borderWidth: 1.2,
        pointRadius: 0,
        pointHoverRadius: 3,
        pointHitRadius: 10,
        tension: 0.12,
        stack: "players",
      };
    });
}

function renderChart() {
  const t = state.team;
  const v = view();
  if (!t) return;
  const ctx = document.getElementById("teamChart");
  if (state.chart) state.chart.destroy();
  state.chart = new Chart(ctx, {
    type: "line",
    data: {
      labels: v.dates || [],
      datasets: [
        {
          label: metricLabels[state.metric],
          data: t.series[state.metric] || [],
          borderColor: t.color,
          backgroundColor: hexAlpha(t.color, 0.15),
          fill: true,
          borderWidth: 2.5,
          pointRadius: 0,
          pointHoverRadius: 4,
          pointHitRadius: 12,
          tension: 0.12,
        },
      ],
    },
    options: teamChartOptions(metricLabels[state.metric], false),
  });
}

function renderPlayerChart() {
  const t = state.team;
  const v = view();
  const panel = document.getElementById("playerChartPanel");
  if (!t || !panel) return;
  const dates = v.dates || [];
  const datasets = playerDailySeries(t, dates);
  const ctx = document.getElementById("playerChart");
  if (state.playerChart) state.playerChart.destroy();
  state.playerChart = new Chart(ctx, {
    type: "line",
    data: { labels: dates, datasets },
    options: teamChartOptions(`${metricLabels[state.metric]} by player`, true),
  });
}

function teamChartOptions(title, stacked) {
  return {
    responsive: true,
    interaction: { mode: "index", intersect: false },
    hover: { mode: "index", intersect: false },
    plugins: {
      legend: { display: stacked, position: "bottom", labels: { boxWidth: 10, font: { size: 11 } } },
      title: {
        display: true,
        text: title,
        color: "#4a5568",
        align: "start",
        font: { size: 13, weight: "600" },
      },
      tooltip: {
        enabled: true,
        callbacks: {
          title(items) {
            return items[0]?.label || "";
          },
          label(ctx) {
            const v = ctx.parsed.y;
            const prefix = stacked ? `${ctx.dataset.label}: ` : "";
            if (state.metric === "dollars") return prefix + fmtMoney(v);
            return prefix + fmt(v, state.metric === "wins" ? 2 : 0);
          },
        },
      },
    },
    scales: {
      x: {
        stacked,
        ticks: {
          color: "#718096",
          maxTicksLimit: 10,
          maxRotation: 0,
          font: { size: 10 },
        },
        grid: { color: "rgba(226, 232, 240, 0.95)" },
      },
      y: {
        stacked,
        ticks: {
          color: "#718096",
          font: { size: 10 },
          callback: state.metric === "dollars" ? (v) => fmtMoney(v) : undefined,
        },
        grid: { color: "rgba(226, 232, 240, 0.95)" },
      },
    },
  };
}

function hexAlpha(hex, a) {
  const h = hex.replace("#", "");
  const full = h.length === 3 ? h.split("").map((c) => c + c).join("") : h;
  const r = parseInt(full.slice(0, 2), 16);
  const g = parseInt(full.slice(2, 4), 16);
  const b = parseInt(full.slice(4, 6), 16);
  return `rgba(${r},${g},${b},${a})`;
}

init().catch((err) => {
  console.error(err);
  document.getElementById("teamLede").textContent = "Failed to load team data.";
});
