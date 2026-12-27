/* global Chart */
/* v2: replacement-mode toggle (roster next-man-up) will read methodology.replacement
   from the season JSON once scripts/model.py implements REPLACEMENT_MODE="roster". */

const state = {
  seasons: [],
  data: null,
  standings: null,
  mode: "injury", // "injury" | "gp"
  metric: "wins",
  focus: null,
  sortKey: "wins_lost",
  sortDir: -1,
  standingsSortKey: "actualRank",
  standingsSortDir: 1,
  confFilter: "all",
  chart: null,
};

const TEAM_CONF = {
  ATL: "east",
  BOS: "east",
  BKN: "east",
  CHA: "east",
  CHI: "east",
  CLE: "east",
  DET: "east",
  IND: "east",
  MIA: "east",
  MIL: "east",
  NYK: "east",
  ORL: "east",
  PHI: "east",
  TOR: "east",
  WAS: "east",
  DAL: "west",
  DEN: "west",
  GSW: "west",
  HOU: "west",
  LAC: "west",
  LAL: "west",
  MEM: "west",
  MIN: "west",
  NOP: "west",
  OKC: "west",
  PHX: "west",
  POR: "west",
  SAC: "west",
  SAS: "west",
  UTA: "west",
};

const metricLabels = {
  wins: "Cumulative wins lost",
  minutes: "Cumulative minutes lost",
  games: "Cumulative player-games lost",
  dollars: "Cumulative $ lost (salary / 82 × games)",
};

async function init() {
  const sel = document.getElementById("seasonSelect");
  try {
    state.seasons = await fetchJson("data/seasons.json");
  } catch {
    state.seasons = [
      { id: "2024-25", file: "2024-25.json" },
      { id: "2025-26", file: "2025-26.json" },
      { id: "2026-27", file: "2026-27.json" },
    ];
  }

  sel.innerHTML = state.seasons
    .map((s) => `<option value="${s.file || s.id + ".json"}">${s.label || s.id}</option>`)
    .join("");

  const latest = [...state.seasons].sort((a, b) => String(a.id).localeCompare(String(b.id))).at(-1);
  if (latest) sel.value = latest.file || `${latest.id}.json`;

  sel.addEventListener("change", () => loadSeason(sel.value));

  document.querySelectorAll("[data-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("[data-mode]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.mode = btn.dataset.mode;
      state.focus = null;
      hideTip();
      renderAll();
    });
  });

  document.querySelectorAll("[data-metric]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("[data-metric]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.metric = btn.dataset.metric;
      renderChart();
    });
  });

  document.querySelectorAll("[data-conf]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("[data-conf]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.confFilter = btn.dataset.conf;
      renderStandings();
    });
  });

  const boot = new URLSearchParams(location.search);
  if (boot.get("season")) {
    const file = boot.get("season").endsWith(".json")
      ? boot.get("season")
      : `${boot.get("season")}.json`;
    if ([...sel.options].some((o) => o.value === file)) sel.value = file;
  }
  if (boot.get("mode")) state.mode = boot.get("mode");
  if (boot.get("metric")) state.metric = boot.get("metric");
  document.querySelectorAll("[data-mode]").forEach((b) => {
    b.classList.toggle("active", b.dataset.mode === state.mode);
  });
  document.querySelectorAll("[data-metric]").forEach((b) => {
    b.classList.toggle("active", b.dataset.metric === state.metric);
  });

  document.querySelectorAll("#teamTable th[data-sort]").forEach((th) => {
    th.addEventListener("click", () => {
      const key = th.dataset.sort;
      if (state.sortKey === key) state.sortDir *= -1;
      else {
        state.sortKey = key;
        state.sortDir = key === "name" || key === "top_contributor" ? 1 : -1;
      }
      renderTable();
    });
  });

  document.querySelectorAll("#standingsTable th[data-sort]").forEach((th) => {
    th.addEventListener("click", () => {
      const key = th.dataset.sort;
      if (state.standingsSortKey === key) state.standingsSortDir *= -1;
      else {
        state.standingsSortKey = key;
        state.standingsSortDir =
          key === "name" || key === "actualRank" || key === "adjRank" ? 1 : -1;
      }
      renderStandings();
    });
  });

  const teamSel = document.getElementById("teamSelect");
  if (teamSel) {
    teamSel.addEventListener("change", () => {
      const abbr = teamSel.value;
      if (!abbr) return;
      location.href = teamPageUrl(abbr);
    });
  }

  await loadSeason(sel.value);
}

function view() {
  const d = state.data;
  if (!d) return { dates: [], teams: [], ticker: {}, methodology: {} };
  if (d.modes) {
    const slice = d.modes[state.mode] || d.modes.injury || d.modes.gp;
    if (slice) return slice;
  }
  return d;
}

function renderAll() {
  updateModeChrome();
  renderFlashFacts();
  renderTable();
  renderStandings();
  fillTeamSelect();
  renderChart();
}

function updateModeChrome() {
  const v = view();
  const meth = v.methodology || {};
  const hint = document.getElementById("chartHint");
  const blurb = document.getElementById("methodBlurb");

  const gpBtn = document.querySelector('[data-mode="gp"]');
  if (gpBtn) {
    const hasGp = !!(state.data?.modes?.gp);
    gpBtn.disabled = !hasGp;
    if (!hasGp && state.mode === "gp") {
      state.mode = "injury";
      document.querySelectorAll("[data-mode]").forEach((b) => {
        b.classList.toggle("active", b.dataset.mode === "injury");
      });
    }
  }

  if (state.mode === "gp") {
    hint.textContent =
      meth.chart_note ||
      "All missed games: season totals are team games − GP. Click a legend name to isolate a team.";
    blurb.innerHTML =
      "<strong>All missed games:</strong> for each rotation player (MPG ≥ 10), " +
      "<code>misses = team games − GP</code>. Wins use " +
      "<code>DPM × (MPG/48) × (2.7/82) × misses</code>. " +
      "The chart spreads that season gap evenly across game dates — totals are exact, timing is approximate.";
  } else {
    hint.textContent =
      "Injury reports: Out + Injury/Illness on nights the team played. Hover a row for the player mix; click to open the team page. Click a legend name to isolate a team.";
    blurb.innerHTML =
      "A missed game counts when the official report lists <strong>Out</strong> + <strong>Injury/Illness</strong> " +
      "and the team played that night. Expected wins versus an average player: " +
      "<code>DPM × (projected MPG / 48) × (2.7 / 82)</code>. " +
      "Dollars: <code>(DARKO salary / 82) × games missed</code>.";
  }
}

async function loadSeason(file) {
  const clean = file.replace(/^data\//, "");
  state.data = await fetchJson(`data/${clean}?v=19`);
  const seasonId = clean.replace(/\.json$/, "");
  try {
    state.standings = await fetchJson(`data/${seasonId}_standings.json?v=19`);
  } catch {
    state.standings = null;
  }
  state.focus = null;
  if (!new URLSearchParams(location.search).get("mode")) {
    state.mode = state.data.mode_default || "injury";
  }
  document.querySelectorAll("[data-mode]").forEach((b) => {
    b.classList.toggle("active", b.dataset.mode === state.mode);
  });
  document.getElementById("updatedAt").textContent = state.data.updated_at
    ? `Last Updated: ${formatLastUpdated(state.data.updated_at)}`
    : "Last Updated:";
  renderAll();
}

async function fetchJson(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url}: ${res.status}`);
  return res.json();
}

function formatLastUpdated(iso) {
  const match = String(iso).match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (match) return `${Number(match[2])}/${Number(match[3])}/${match[1]}`;
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return `${date.getMonth() + 1}/${date.getDate()}/${date.getFullYear()}`;
}

function topByWins(team) {
  const sorted = [...(team.contributors || [])].sort(
    (a, b) => (b.wins_lost || 0) - (a.wins_lost || 0)
  );
  return sorted[0] || null;
}

function teamsView() {
  const v = view();
  let teams = (v.teams || []).map((t) => {
    const top = topByWins(t);
    return { ...t, top_contributor: top?.player || t.top_contributor };
  });
  const key = state.sortKey;
  teams.sort((a, b) => {
    const av = a[key];
    const bv = b[key];
    if (typeof av === "string") return state.sortDir * String(av).localeCompare(String(bv));
    return state.sortDir * ((av ?? 0) - (bv ?? 0));
  });
  return teams;
}

function isCompletedSeason() {
  const season = (state.data?.season || "").toString();
  const endYear = Number(season.slice(0, 4)) + 1;
  if (!endYear) return false;
  // Regular seasons wrap in April of the second year.
  const seasonEnd = new Date(`${endYear}-04-20`);
  return new Date() > seasonEnd;
}

function seasonSpanLabel() {
  const season = (state.data?.season || "").toString();
  if (isCompletedSeason()) return `In ${season}`;
  const dates = view().dates || [];
  if (!dates.length) return "This season";
  return `Through ${dates[dates.length - 1]}`;
}

function renderFlashFacts() {
  const section = document.getElementById("flashFacts");
  const grid = document.getElementById("flashFactsGrid");
  const summary = document.getElementById("flashSummary");
  if (!section || !grid) return;

  const teams = [...(view().teams || [])];
  if (!teams.length) {
    section.classList.add("hidden");
    return;
  }
  section.classList.remove("hidden");

  const byWins = [...teams].sort((a, b) => b.wins_lost - a.wins_lost);
  const byMin = [...teams].sort((a, b) => b.minutes_lost - a.minutes_lost);
  const byDol = [...teams].sort((a, b) => (b.dollars_lost || 0) - (a.dollars_lost || 0));
  const worst = byWins[0];
  const top = topByWins(worst);
  const span = seasonSpanLabel();
  const done = isCompletedSeason();
  const lostVerb = done ? "lost" : "have lost";
  const salaryVerb = done ? "led" : "lead";

  let para = `${span}, the <strong>${worst.name}</strong> ${lostVerb} <strong>${fmt(worst.wins_lost, 1)} wins</strong> to injury`;
  if (top) {
    para += ` — ${top.player} ${done ? "accounted" : "accounts"} for ${fmt(top.wins_lost, 1)} of that`;
  }
  para += `.`;
  if (byDol[0] && byDol[0].abbr !== worst.abbr) {
    para += ` The ${byDol[0].name} ${salaryVerb} in salary lost (${fmtMoney(byDol[0].dollars_lost)}).`;
  }

  let shift = "";
  const movers = [...standingsRows("east"), ...standingsRows("west")];
  if (movers.length) {
    const best = [...movers].sort(
      (a, b) => a.adjRank - a.actualRank - (b.adjRank - b.actualRank)
    )[0];
    if (best && best.adjRank < best.actualRank) {
      const jump = best.actualRank - best.adjRank;
      const confName = best.conf === "west" ? "West" : "East";
      shift =
        `Biggest standings shift: recasting without injury losses, ` +
        `the ${best.name} would jump from ${ordinal(best.actualRank)} to ${ordinal(best.adjRank)} ` +
        `in the ${confName} (${jump} spot${jump === 1 ? "" : "s"}).`;
    }
  }

  if (summary) {
    summary.innerHTML = `<p>${para}</p>` + (shift ? `<p>${shift}</p>` : "");
  }

  const facts = [
    {
      value: `${worst.abbr} · ${fmt(worst.wins_lost, 1)}`,
      label: "Most wins lost",
      note: top ? top.player : "",
    },
    {
      value: `${byMin[0].abbr} · ${fmt(byMin[0].minutes_lost, 0)}`,
      label: "Most minutes lost",
    },
    {
      value: `${byDol[0].abbr} · ${fmtMoney(byDol[0].dollars_lost)}`,
      label: "Most salary dollars lost",
    },
  ];
  const week = view().ticker?.costliest_absence_week;
  if (week) {
    facts.push({
      value: `${fmt(week.wins_lost, 2)} W`,
      label: "Costliest recent absence",
      note: `${week.player} · ${week.team}`,
    });
  }

  grid.innerHTML = facts
    .map(
      (f) => `<div class="flash-fact">
        <div class="flash-fact-value">${f.value}</div>
        <div class="flash-fact-label">${f.label}</div>
        ${f.note ? `<div class="flash-fact-note">${f.note}</div>` : ""}
      </div>`
    )
    .join("");
}

function ordinal(n) {
  const v = n % 100;
  if (v >= 11 && v <= 13) return `${n}th`;
  if (n % 10 === 1) return `${n}st`;
  if (n % 10 === 2) return `${n}nd`;
  if (n % 10 === 3) return `${n}rd`;
  return `${n}th`;
}

function standingsNet(team) {
  if (team && team.wins_lost_net != null) return team.wins_lost_net;
  return team?.wins_lost || 0;
}

function applyIfHealthyWins(rows) {
  const target = rows.reduce((sum, r) => sum + (r.wins || 0), 0);
  const items = rows.map((r) => {
    const raw = (r.wins || 0) + (r.wins_lost || 0);
    const clamped = Math.min(r.gp, Math.max(0, raw));
    const base = Math.min(r.gp, Math.max(0, Math.floor(clamped)));
    r.adjWinsRaw = raw;
    return { r, base, frac: clamped - Math.floor(clamped), hi: r.gp };
  });
  items.forEach((item) => {
    item.r.adjWins = item.base;
  });
  let remaining = target - items.reduce((sum, item) => sum + item.base, 0);
  const order = [...items].sort((a, b) => b.frac - a.frac || b.r.wins - a.r.wins);
  let i = 0;
  while (remaining > 0 && i < order.length * 2) {
    const item = order[i % order.length];
    if (item.r.adjWins < item.hi) {
      item.r.adjWins += 1;
      remaining -= 1;
    }
    i += 1;
  }
  i = 0;
  const reverse = [...order].reverse();
  while (remaining < 0 && i < reverse.length * 2) {
    const item = reverse[i % reverse.length];
    if (item.r.adjWins > 0) {
      item.r.adjWins -= 1;
      remaining += 1;
    }
    i += 1;
  }
  rows.forEach((r) => {
    r.adjLosses = r.gp - r.adjWins;
  });
  return rows;
}

function standingsRows(conf = state.confFilter) {
  const st = state.standings;
  if (!st?.teams?.length) return [];
  const byAbbr = Object.fromEntries((view().teams || []).map((t) => [t.abbr, t]));
  const league = st.teams.map((r) => {
    const team = byAbbr[r.abbr] || {};
    const lost = standingsNet(team);
    const gp = r.gp || r.wins + r.losses || 82;
    return {
      abbr: r.abbr,
      name: team.name || r.abbr,
      color: team.color || "#888",
      conf: TEAM_CONF[r.abbr] || "",
      wins: r.wins,
      losses: r.losses,
      gp,
      wins_lost: lost,
    };
  });
  applyIfHealthyWins(league);
  let rows = league;
  if (conf === "east" || conf === "west") {
    rows = league.filter((r) => r.conf === conf);
  }
  const actual = [...rows].sort((a, b) => b.wins - a.wins || a.losses - b.losses);
  actual.forEach((r, i) => {
    r.actualRank = i + 1;
  });
  const adj = [...rows].sort(
    (a, b) => b.adjWins - a.adjWins || b.wins - a.wins || a.losses - b.losses
  );
  adj.forEach((r, i) => {
    r.adjRank = i + 1;
  });
  return rows;
}

function sortedStandingsRows() {
  const rows = standingsRows().map((r) => ({
    ...r,
    move: r.actualRank - r.adjRank,
  }));
  const key = state.standingsSortKey;
  const dir = state.standingsSortDir;
  rows.sort((a, b) => {
    if (key === "name") return dir * String(a.name).localeCompare(String(b.name));
    if (key === "wins") {
      const byWins = (a.wins ?? 0) - (b.wins ?? 0);
      if (byWins) return dir * byWins;
      return dir * ((b.losses ?? 0) - (a.losses ?? 0));
    }
    if (key === "adjWins") {
      const byWins = (a.adjWins ?? 0) - (b.adjWins ?? 0);
      if (byWins) return dir * byWins;
      return dir * ((b.adjLosses ?? 0) - (a.adjLosses ?? 0));
    }
    return dir * ((a[key] ?? 0) - (b[key] ?? 0));
  });
  return rows;
}

function renderStandings() {
  const tbody = document.querySelector("#standingsTable tbody");
  const panel = document.getElementById("standingsPanel");
  const method = document.getElementById("standingsMethod");
  if (!tbody) return;
  const rows = sortedStandingsRows();
  if (!rows.length) {
    if (panel) panel.classList.add("hidden");
    return;
  }
  if (panel) panel.classList.remove("hidden");
  if (method) {
    const asOf = state.standings?.as_of;
    const prefix = isCompletedSeason()
      ? "Revised Standings use full-season records. "
      : asOf
        ? `Revised Standings use records as of ${asOf}. `
        : "Revised Standings use the current records. ";
    method.textContent =
      prefix +
      "Team Table wins lost stay the raw cost versus an average replacement. Revised standings transfer those wins between the two teams in each game, so a win one team lost is a win the opponent gained. If-healthy wins equal actual wins plus that net. Whole-win rounding keeps the league total equal to the actual season win total. Losses are games played minus those wins, so every team still plays the same number of games. League view ranks teams 1–30; East and West rank teams 1–15. Click a column header to sort. This is a first-order what-if, not a full schedule replay.";
  }
  markSortHeaders("#standingsTable", state.standingsSortKey, state.standingsSortDir);
  tbody.innerHTML = rows
    .map((r) => {
      const delta = r.actualRank - r.adjRank;
      const moveClass = delta > 0 ? "move-up" : delta < 0 ? "move-down" : "move-flat";
      const move = delta > 0 ? `↑ ${delta}` : delta < 0 ? `↓ ${Math.abs(delta)}` : "—";
      return `<tr data-abbr="${r.abbr}">
        <td class="num rank-num">${r.actualRank}</td>
        <td><span class="swatch" style="background:${r.color}"></span><a class="team-link" href="${teamPageUrl(r.abbr)}">${r.name}</a></td>
        <td class="num">${r.wins}–${r.losses}</td>
        <td class="num">${fmt(r.wins_lost, 2)}</td>
        <td class="num">${r.adjWins}–${r.adjLosses}</td>
        <td class="num">${r.adjRank}</td>
        <td class="num ${moveClass}">${move}</td>
      </tr>`;
    })
    .join("");

  tbody.querySelectorAll("tr").forEach((tr) => {
    tr.addEventListener("click", () => {
      location.href = teamPageUrl(tr.dataset.abbr);
    });
  });
}

function fillTeamSelect() {
  const el = document.getElementById("teamSelect");
  if (!el) return;
  const teams = [...(view().teams || [])].sort((a, b) =>
    String(a.name).localeCompare(String(b.name))
  );
  el.innerHTML =
    `<option value="">Choose a team…</option>` +
    teams.map((t) => `<option value="${t.abbr}">${t.name}</option>`).join("");
}

function seasonFile() {
  return document.getElementById("seasonSelect").value || "2024-25.json";
}

function teamPageUrl(abbr) {
  const q = new URLSearchParams({
    team: abbr,
    season: seasonFile(),
    mode: state.mode,
    metric: state.metric,
  });
  return `team.html?${q}`;
}

function renderTable() {
  const tbody = document.querySelector("#teamTable tbody");
  const teams = teamsView();
  tbody.innerHTML = teams
    .map((t) => {
      const focused = state.focus === t.abbr ? "focused" : "";
      const wClass = t.wins_lost < 0 ? "neg" : "pos";
      return `<tr class="${focused}" data-abbr="${t.abbr}" title="Click to open ${t.name}">
        <td><span class="swatch" style="background:${t.color}"></span><a class="team-link" href="${teamPageUrl(t.abbr)}">${t.name}</a></td>
        <td class="num ${wClass}">${fmt(t.wins_lost, 2)}</td>
        <td class="num">${fmt(t.minutes_lost, 0)}</td>
        <td class="num">${t.games_lost}</td>
        <td class="num">${fmtMoney(t.dollars_lost)}</td>
        <td>${t.top_contributor || "—"}</td>
        <td class="row-go">›</td>
      </tr>`;
    })
    .join("");

  const tip = document.getElementById("teamTip");
  tbody.querySelectorAll("tr").forEach((tr) => {
    const abbr = tr.dataset.abbr;
    tr.addEventListener("click", () => {
      location.href = teamPageUrl(abbr);
    });
    tr.addEventListener("mouseenter", (e) => {
      state.focus = abbr;
      highlightChart();
      showTip(abbr, e);
    });
    tr.addEventListener("mousemove", (e) => positionTip(e));
    tr.addEventListener("mouseleave", () => {
      if (!state._legendFocus) state.focus = null;
      highlightChart();
      hideTip();
    });
  });
  tip.onmouseenter = () => {};
  tip.onmouseleave = () => hideTip();
  markSortHeaders("#teamTable", state.sortKey, state.sortDir);
}

function markSortHeaders(selector, key, dir) {
  document.querySelectorAll(`${selector} th[data-sort]`).forEach((th) => {
    const on = th.dataset.sort === key;
    th.classList.toggle("sorted-asc", on && dir === 1);
    th.classList.toggle("sorted-desc", on && dir === -1);
    th.setAttribute("aria-sort", on ? (dir === 1 ? "ascending" : "descending") : "none");
  });
}

function contributorTipHtml(team) {
  const rows = [...(team.contributors || [])]
    .sort((a, b) => (b.wins_lost || 0) - (a.wins_lost || 0))
    .slice(0, 8);
  if (!rows.length) return `<div class="tip-title">${team.name}</div><p class="muted">No contributors</p>`;
  const body = rows
    .map((c) => {
      const wClass = c.wins_lost < 0 ? "neg" : "pos";
      return `<tr>
        <td>${c.player}</td>
        <td class="num">${c.games_out}</td>
        <td class="num">${fmt(c.minutes, 0)}</td>
        <td class="num">${fmt(c.dpm_avg, 2)}</td>
        <td class="num ${wClass}">${fmt(c.wins_lost, 2)}</td>
        <td class="num">${fmtMoney(c.dollars_lost)}</td>
      </tr>`;
    })
    .join("");
  return `
    <div class="tip-title">${team.name}</div>
    <table class="tip-table">
      <thead><tr><th>Player</th><th>G</th><th>Min</th><th>DPM</th><th>Wins</th><th>$</th></tr></thead>
      <tbody>${body}</tbody>
    </table>
    <p class="tip-foot">Click the row to open the team page</p>`;
}

function showTip(abbr, evt) {
  const team = view().teams.find((t) => t.abbr === abbr);
  if (!team) return;
  const tip = document.getElementById("teamTip");
  tip.innerHTML = contributorTipHtml(team);
  tip.classList.remove("hidden");
  positionTip(evt);
}

function positionTip(evt) {
  const tip = document.getElementById("teamTip");
  if (tip.classList.contains("hidden")) return;
  const pad = 14;
  const tw = tip.offsetWidth || 320;
  const th = tip.offsetHeight || 200;
  let x = evt.clientX + pad;
  let y = evt.clientY + pad;
  if (x + tw > window.innerWidth - 8) x = evt.clientX - tw - pad;
  if (y + th > window.innerHeight - 8) y = evt.clientY - th - pad;
  tip.style.left = `${Math.max(8, x)}px`;
  tip.style.top = `${Math.max(8, y)}px`;
}

function hideTip() {
  document.getElementById("teamTip").classList.add("hidden");
}

function chartTeams() {
  return view().teams || [];
}

function highlightChart() {
  if (!state.chart) return;
  const teams = chartTeams();
  state.chart.data.datasets.forEach((ds, i) => {
    const t = teams[i];
    if (!t) return;
    const on = !state.focus || state.focus === t.abbr;
    ds.borderColor = on ? t.color : hexAlpha(t.color, 0.12);
    ds.borderWidth = state.focus === t.abbr ? 3 : 1.5;
  });
  state.chart.update("none");
}

function renderChart() {
  const v = view();
  if (!v.teams) return;
  const ctx = document.getElementById("cumChart");
  const teams = v.teams;
  const datasets = teams.map((t) => {
    const on = !state.focus || state.focus === t.abbr;
    return {
      label: t.abbr,
      data: t.series[state.metric] || [],
      borderColor: on ? t.color : hexAlpha(t.color, 0.12),
      backgroundColor: "transparent",
      borderWidth: state.focus === t.abbr ? 3 : 1.5,
      pointRadius: 0,
      tension: 0.12,
    };
  });

  if (state.chart) state.chart.destroy();
  const opts = chartOptions(true);
  opts.plugins.legend.onClick = (_e, legendItem) => {
    const abbr = legendItem.text;
    if (state.focus === abbr) {
      state.focus = null;
      state._legendFocus = false;
    } else {
      state.focus = abbr;
      state._legendFocus = true;
    }
    renderChart();
    renderTable();
  };
  state.chart = new Chart(ctx, {
    type: "line",
    data: { labels: v.dates, datasets },
    options: {
      ...opts,
      onClick(_evt, elements) {
        if (!elements.length) return;
        const ds = elements[0].datasetIndex;
        const abbr = teams[ds]?.abbr;
        if (abbr) location.href = teamPageUrl(abbr);
      },
      plugins: {
        ...opts.plugins,
        title: {
          display: true,
          text: metricLabels[state.metric],
          color: "#4a5568",
          font: { size: 13, weight: "600" },
          align: "start",
          padding: { bottom: 8 },
        },
      },
    },
  });
}

function chartOptions(showLegend) {
  const tick = "#718096";
  const grid = "rgba(226, 232, 240, 0.95)";
  return {
    responsive: true,
    maintainAspectRatio: true,
    interaction: { mode: "nearest", intersect: false, axis: "x" },
    plugins: {
      legend: {
        display: showLegend,
        position: "bottom",
        labels: {
          color: "#2d3748",
          boxWidth: 10,
          font: { size: 10 },
          padding: 8,
        },
      },
      tooltip: {
        callbacks: {
          label(ctx) {
            const v = ctx.parsed.y;
            if (state.metric === "dollars") {
              return `${ctx.dataset.label}: ${fmtMoney(v)}`;
            }
            return `${ctx.dataset.label}: ${fmt(v, state.metric === "wins" ? 2 : 0)}`;
          },
        },
      },
    },
    scales: {
      x: {
        ticks: {
          color: tick,
          maxTicksLimit: 10,
          maxRotation: 0,
          font: { size: 10 },
        },
        grid: { color: grid },
      },
      y: {
        ticks: {
          color: tick,
          font: { size: 10 },
          callback: state.metric === "dollars" ? (v) => fmtMoney(v) : undefined,
        },
        grid: { color: grid },
        title: {
          display: true,
          text: metricLabels[state.metric],
          color: "#4a5568",
          font: { size: 11, weight: "600" },
        },
      },
    },
  };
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
  const grid = document.getElementById("flashFactsGrid");
  const section = document.getElementById("flashFacts");
  if (section) section.classList.remove("hidden");
  if (grid) {
    grid.innerHTML = `<div class="flash-fact">
      <div class="flash-fact-value">—</div>
      <div class="flash-fact-label">Failed to load data — run <code>python scripts/backfill_season.py 2024-25 --skip-fetch</code></div>
    </div>`;
  }
});
