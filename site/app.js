/* Hospitality Market Hub: renders the daily data files. No build step, no dependencies. */
"use strict";

const D = {};
const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function load(name, text = false) {
  try {
    const r = await fetch(`data/${name}?v=${Date.now()}`);
    if (!r.ok) return null;
    return text ? await r.text() : await r.json();
  } catch { return null; }
}

/* ---------- formatting ---------- */
const nf = (v, d = 2) => (v == null || isNaN(v) ? "–" : Number(v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }));
const ni = (v) => (v == null ? "–" : Number(v).toLocaleString("en-US", { maximumFractionDigits: 0 }));
const fdate = (iso) => {
  if (!iso) return "";
  const d = new Date(iso.length === 10 ? iso + "T12:00:00" : iso);
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
};
const ago = (iso) => {
  if (!iso) return "";
  const h = (Date.now() - new Date(iso)) / 36e5;
  if (h < 1) return "under 1 hour ago";
  if (h < 24) return `${Math.round(h)} hours ago`;
  return `${Math.round(h / 24)} days ago`;
};
function delta(v, unit = "%", goodIsUp = true, digits = 1) {
  if (v == null || isNaN(v)) return `<span class="muted">–</span>`;
  const up = v > 0, flat = v === 0;
  const cls = flat ? "" : (up === goodIsUp ? "delta-up" : "delta-down");
  const arrow = flat ? "" : (up ? "▲ " : "▼ ");
  const sign = up ? "+" : "";
  return `<span class="${cls}">${arrow}${sign}${nf(v, unit === "bp" || unit === "k" || unit === "k jobs" ? 0 : digits)}${unit === "%" ? "%" : " " + unit}</span>`;
}
function flag(check) {
  if (!check || !check.status || check.status === "none") return `<span class="flag none" title="No free second source">single source</span>`;
  const map = {
    match: ["✓ checked", `Matches ${check.source}`],
    mismatch: ["⚠ differs", `${check.source} shows ${check.value ?? "a different value"}`],
    unchecked: ["not checked", `${check.source || "Check source"} unavailable today`],
    independent: ["2nd view", `${check.source}: ${check.value ?? ""}`],
  };
  const [label, title] = map[check.status] || ["", ""];
  return `<span class="flag ${check.status}" title="${esc(title)}">${label}</span>`;
}

/* ---------- sparkline with hover ---------- */
const tip = () => $("#tip");
function spark(history, { unit = "", h = 44, cls = "spark", digits = 2 } = {}) {
  if (!history || history.length < 2) return "";
  const id = "s" + Math.random().toString(36).slice(2, 9);
  const vals = history.map((p) => p[1]);
  const lo = Math.min(...vals), hi = Math.max(...vals);
  const W = 300, H = h, pad = 3;
  const x = (i) => pad + (i / (history.length - 1)) * (W - 2 * pad);
  const y = (v) => (hi === lo ? H / 2 : H - pad - ((v - lo) / (hi - lo)) * (H - 2 * pad));
  const d = history.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p[1]).toFixed(1)}`).join("");
  const area = `${d}L${x(history.length - 1).toFixed(1)},${H}L${x(0).toFixed(1)},${H}Z`;
  queueMicrotask(() => {
    const svg = document.getElementById(id);
    if (!svg) return;
    const dot = svg.querySelector("circle"), line = svg.querySelector("line.cross");
    svg.addEventListener("mousemove", (e) => {
      const r = svg.getBoundingClientRect();
      const i = Math.max(0, Math.min(history.length - 1, Math.round(((e.clientX - r.left) / r.width) * (history.length - 1))));
      const [dd, vv] = history[i];
      dot.setAttribute("cx", x(i)); dot.setAttribute("cy", y(vv)); dot.style.display = "";
      line.setAttribute("x1", x(i)); line.setAttribute("x2", x(i)); line.style.display = "";
      const t = tip();
      t.innerHTML = `<b>${nf(vv, digits)}${unit}</b><br><span class="muted">${fdate(dd)}</span>`;
      t.hidden = false; t.style.left = e.clientX + 12 + "px"; t.style.top = e.clientY - 36 + "px";
    });
    svg.addEventListener("mouseleave", () => { dot.style.display = "none"; line.style.display = "none"; tip().hidden = true; });
  });
  return `<svg id="${id}" class="${cls}" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Trend, ${esc(fdate(history[0][0]))} to ${esc(fdate(history[history.length - 1][0]))}">
    <path d="${area}" fill="var(--series-1-soft)"/>
    <path d="${d}" fill="none" stroke="var(--series-1)" stroke-width="2" vector-effect="non-scaling-stroke" stroke-linejoin="round"/>
    <line class="cross" y1="0" y2="${H}" stroke="var(--text-secondary)" stroke-width="1" vector-effect="non-scaling-stroke" style="display:none"/>
    <circle r="4" fill="var(--series-1)" stroke="var(--surface-1)" stroke-width="2" vector-effect="non-scaling-stroke" style="display:none"/>
    <rect width="${W}" height="${H}" fill="transparent"/></svg>`;
}

function newsList(items, n = 10) {
  if (!items || !items.length) return `<p class="empty">No stories in the last few days.</p>`;
  return `<ul class="news-list">${items.slice(0, n).map((it) => `<li class="thumb-row">
    ${it.image ? `<img src="${esc(it.image)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">` : ""}
    <div><a href="${esc(it.link)}" target="_blank" rel="noopener">${esc(it.title)}</a>
    <div class="meta">${esc(it.source || "")}${it.published ? " · " + ago(it.published) : ""}
    ${(it.topics || []).map((t) => `<span class="chip">${esc(t)}</span>`).join("")}</div></div></li>`).join("")}</ul>`;
}

const VERB_LABEL = { "vs prior quarter": "from last quarter", "1-week change": "this week", "1-month change": "this month", "vs prior month": "from last month", "year over year": "year over year", "vs prior week": "from last week" };
function recap(name, value, unit, change, digits = 2) {
  const v = unit.startsWith("$") ? `$${nf(value, digits)}${unit.slice(1)}` : `${nf(value, digits)}${unit === "%" || unit.startsWith("%") ? "%" : unit ? " " + unit : ""}`;
  if (!change || change.value == null) return `${name} is ${v}.`;
  if (change.label === "3-month average") return `${name}: ${v} last month; 3-month average ${nf(change.value, 0)}k.`;
  const amt = Math.abs(change.value), u = change.unit === "%" ? "%" : " " + change.unit;
  const when = VERB_LABEL[change.label] || change.label;
  if (amt === 0) return `${name} was unchanged ${when} at ${v}.`;
  return `${name} ${change.value > 0 ? "rose" : "fell"} ${nf(amt, change.unit === "bp" || change.unit === "k" ? 0 : (change.unit === "%" ? 1 : 2))}${u} ${when} to ${v}.`;
}
function chartBox(inner, label = "") {
  return inner ? `<details class="chartbox"><summary><span>${esc(label)}</span></summary>${inner}</details>` : "";
}

const indicator = (id) => (D.economy?.indicators || []).find((i) => i.id === id);

/* ---------- Today ---------- */
function renderToday() {
  const el = $("#tab-today");
  const tiles = [];
  const add = (label, value, sub, src) => tiles.push(`<div class="card tile"><div class="label">${label}</div><div class="value">${value}</div><div class="sub">${sub}</div>${src ? `<div class="sub">${src}</div>` : ""}</div>`);
  for (const [id, digits, unit, goodUp] of [["DGS10", 2, "%", false], ["SOFR", 2, "%", false], ["SP500", 0, "", true], ["DEXMXUS", 2, "", true]]) {
    const i = indicator(id);
    if (!i || !i.latest) continue;
    add(esc(i.name), nf(i.latest.value, digits) + unit, `${i.change ? delta(i.change.value, i.change.unit, goodUp) + " " + esc(i.change.label) : ""}`, `${fdate(i.latest.date)} ${flag(i.check)}`);
  }
  const w = D.hotels?.weekly;
  if (w) add("U.S. hotel RevPAR, latest week", "$" + nf(w.revpar), `${delta(w.revpar_yoy)} y/y · Occ ${nf(w.occupancy, 1)}% · ADR $${nf(w.adr)}`, `Week ending ${fdate(w.week_ending)} ${flag(w.check)}`);
  const t = D.hotels?.tsa;
  if (t) add("Air travelers, 7-day average", ni(t.avg7), `${t.avg7_vs_last_year_pct != null ? delta(t.avg7_vs_last_year_pct) + " vs last year" : delta(t.avg7_vs_prior_week_pct) + " vs prior week"}`, `TSA · ${fdate(t.latest.date)}`);

  const cards = D.markets?.core || [];
  const scored = cards.filter((c) => c.experiences?.score != null).sort((a, b) => b.experiences.score - a.experiences.score);
  const upcoming = cards.flatMap((c) => (c.live_events?.top_30d || []).slice(0, 2).map((e) => ({ ...e, market: c.name })))
    .sort((a, b) => (a.date || "").localeCompare(b.date || "")).slice(0, 10);
  const mism = (D.economy?.indicators || []).filter((i) => i.check?.status === "mismatch");
  const failed = (D.status?.sections || []).flatMap((s) => s.items.filter((i) => !i.ok));
  const TRADE = ["Hotel Dive", "Hospitality Net", "Hotel Management", "Lodging Magazine", "Skift"];
  const isHotel = (i) => /hotel|resort|hospitality|lodging|revpar/i.test(i.title);
  const coreNews = (D.news?.items || []).filter((i) => isHotel(i) && ((i.markets || []).length || (i.brands || []).length || TRADE.includes(i.source))).slice(0, 6);
  const hur = D.markets?.hurricanes;

  el.innerHTML = `${briefHtml()}
  <h2>Key numbers</h2>
  <div class="grid g-tiles">${tiles.join("") || `<p class="empty">No data yet.</p>`}</div>
  ${mism.length ? `<div class="note">⚠ Sources disagree today: ${mism.map((i) => esc(i.name)).join(", ")}. Check before relying on these figures.</div>` : ""}
  ${hur && hur.active && hur.active.length ? `<div class="note">⚠ Active Atlantic storms: ${hur.active.map(esc).join("; ")} (National Hurricane Center).</div>` : ""}
  <div class="grid g-2" style="margin-top:16px">
    <div class="card"><h3>More hotel headlines</h3>${newsList(coreNews, 5)}</div>
    <div class="card"><h3>Experiences score, core markets</h3>
      ${scored.length ? `<table><tr><th>Market</th><th class="num">Score</th><th style="width:40%"></th></tr>${scored.map((c) => `<tr><td>${esc(c.name)}</td><td class="num">${c.experiences.score}</td><td><div class="bar"><span style="width:${c.experiences.score}%"></span></div></td></tr>`).join("")}</table>
      <p class="muted small">0 to 100, relative to the other core markets. Based on ${scored[0].experiences.coverage_pct}% of the planned inputs; see the Experiences tab.</p>` : `<p class="empty">Not calculated yet.</p>`}
    </div>
  </div>
  <div class="card" style="margin-top:12px"><h3>Biggest events in core markets, next 30 days</h3>
    ${upcoming.length ? `<table><tr><th>Date</th><th>Event</th><th>Market</th><th>Venue</th></tr>${upcoming.map((e) => `<tr><td>${fdate(e.date)}</td><td><a href="${esc(e.url)}" target="_blank" rel="noopener">${esc(e.title)}</a></td><td>${esc(e.market)}</td><td>${esc(e.venue || "")}</td></tr>`).join("")}</table>` : `<p class="empty">Event data appears once the SeatGeek key is set.</p>`}
  </div>
  ${failed.length ? `<p class="muted small" style="margin-top:12px">${failed.length} of ${(D.status?.sections || []).reduce((n, s) => n + s.items.length, 0)} source pulls failed today. See "Data sources status" at the bottom.</p>` : ""}`;
}

/* ---------- Daily brief ---------- */
const CAT_VAR = { "Hospitality real estate": "--cat-hospitality", "Commercial real estate": "--cat-cre", "U.S. news": "--cat-us", "Global news": "--cat-global" };
function briefHtml() {
  const b = D.brief;
  if (!b || !(b.bullets || []).length) return "";
  const groups = [];
  for (const x of b.bullets) {
    let g = groups.find((g) => g.cat === x.category);
    if (!g) groups.push((g = { cat: x.category, items: [] }));
    g.items.push(x);
  }
  const ai = b.generator === "claude";
  return `<section class="brief">
    <div class="brief-head"><h2>Daily brief</h2>
      <span class="muted small">${ai ? `Written by Claude · ${new Date(b.generated).toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short" })}` : "Ranked headlines · AI brief pending"}</span></div>
    ${groups.map((g) => `<div class="brief-group" style="--cat:var(${CAT_VAR[g.cat] || "--accent"})">
      <div class="brief-label">${esc(g.cat)}</div>
      ${g.items.map((x) => `<div class="brief-item">
        ${x.image ? `<img src="${esc(x.image)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">` : ""}
        <div><div class="hl">${esc(x.headline)}</div>
        ${x.why ? `<div class="why">${esc(x.why)}</div>` : ""}
        <div class="src"><a href="${esc(x.link)}" target="_blank" rel="noopener">${esc(x.source || "Source")}</a></div></div>
      </div>`).join("")}
    </div>`).join("")}
  </section>`;
}

/* ---------- U.S. and world ---------- */
function newsSections(secs, order) {
  return order.filter((k) => secs[k]).map((k) => {
    const items = secs[k].items || [];
    const lead = items.find((i) => i.image) || items[0];
    const rest = items.filter((i) => i !== lead);
    return `<h2>${esc(secs[k].label)}</h2>
      <div class="grid g-2">
        <div class="card lead-story">${lead ? `${lead.image ? `<img src="${esc(lead.image)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">` : ""}
          <a class="hl" href="${esc(lead.link)}" target="_blank" rel="noopener">${esc(lead.title)}</a>
          <div class="meta muted small">${esc(lead.source || "")} · ${ago(lead.published)}</div>
          ${lead.summary ? `<p class="small">${esc(lead.summary)}</p>` : ""}` : `<p class="empty">No stories.</p>`}</div>
        <div class="card">${newsList(rest, 7)}</div>
      </div>`;
  }).join("");
}
function renderWorld() {
  $("#tab-world").innerHTML = newsSections(D.worldnews?.sections || {}, ["us_top", "us_economy", "world", "markets", "mexico"])
    || `<p class="empty">News not loaded yet.</p>`;
}

/* ---------- Tab bulletins ---------- */
function bulletinHtml(tab) {
  const b = D.brief?.bulletins?.[tab];
  if (tab === "today" || !b || !b.length) return "";
  const ai = D.brief.generator === "claude";
  return `<div class="bulletin"><div class="bulletin-head"><b>Bulletin</b>
      <span class="muted small">${ai ? "Written by Claude" : "Auto summary"} · ${fdate(D.brief.date)}</span></div>
    <ul>${b.slice(0, 3).map((x) => `<li>${x.link ? `<a href="${esc(x.link)}" target="_blank" rel="noopener">${esc(x.text)}</a>${x.source ? ` <span class="muted small">· ${esc(x.source)}</span>` : ""}` : esc(x.text)}</li>`).join("")}</ul></div>`;
}

/* ---------- Economy ---------- */
const GOOD_UP = { DGS2: false, DGS5: false, DGS10: false, DGS30: false, SOFR: false, DFF: false, DPRIME: false, MORTGAGE30US: false,
  BAMLH0A0HYM2: false, CPIAUCSL: false, CPILFESL: false, CUSR0000SEHB: true, UNRATE: false, DRCRELEXFACBS: false, SUBLPDRCSN: false };
function indicatorCard(i) {
  if (i.error || !i.latest) return `<div class="card"><h3>${esc(i.name)}</h3><p class="empty">Not available today.</p></div>`;
  const digits = (i.unit === "index" && i.latest.value > 1000) || /^(k|\$ [mb]n)/.test(i.unit || "") ? 0 : 2;
  const unitTxt = i.unit === "$" ? "" : i.unit;
  return `<div class="card tile">
      <div class="label">${esc(i.name)} · <span title="${esc(i.why)}">${esc(i.freq)}</span></div>
      <div class="value">${i.unit === "$" ? "$" : ""}${nf(i.latest.value, digits)}<span class="small muted"> ${esc(unitTxt)}</span></div>
      <div class="sub">${i.change ? `${delta(i.change.value, i.change.unit, GOOD_UP[i.id] ?? true, i.change.unit === "pp" ? 2 : 1)} ${esc(i.change.label)}` : ""}</div>
      <div class="recap">${esc(recap(i.name, i.latest.value, unitTxt, i.change, digits))}</div>
      <div class="sub">${esc(i.why)}</div>
      ${chartBox(spark(i.history, { unit: i.unit === "%" ? "%" : " " + unitTxt, h: 110, cls: "chart" }), `${fdate(i.history?.[0]?.[0])} to ${fdate(i.latest.date)}`)}
      <div class="sub">${fdate(i.latest.date)} · <a href="${esc(i.source_url)}" target="_blank" rel="noopener">${esc(i.source)}</a> ${flag(i.check)}
      ${i.check?.status === "independent" ? `<br>${esc(i.check.source)}: ${nf(i.check.value)}%` : ""}</div>
    </div>`;
}
const RATE_ORDER = ["DGS2", "DGS5", "DGS10", "DGS30", "T10Y2Y", "SOFR", "DFF", "DPRIME", "MORTGAGE30US"];
function renderEconomy() {
  const inds = D.economy?.indicators || [];
  const fed = inds.find((i) => i.id === "FEDTARGET");
  const rates = RATE_ORDER.map((id) => inds.find((i) => i.id === id)).filter(Boolean);
  const other = inds.filter((i) => i.group !== "rates");
  const fedCard = fed?.range ? `<div class="card tile fed">
      <div class="label">Fed funds target range · set by the Fed</div>
      <div class="value">${nf(fed.range[0])}–${nf(fed.range[1])}<span class="small muted"> %</span></div>
      ${fed.next_meeting ? `<div class="recap">Next Fed meeting: <b>${esc(fed.next_meeting.label)}</b></div>` : ""}
      ${fed.last_move ? `<div class="sub">Last change: ${fdate(fed.last_move)}</div>` : ""}
      <div class="sub">${esc(fed.why)} · <a href="${esc(fed.source_url)}" target="_blank" rel="noopener">FRED</a>${fed.next_meeting ? ` · <a href="https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm" target="_blank" rel="noopener">Fed calendar</a>` : ""}</div>
    </div>` : "";
  $("#tab-economy").innerHTML = `<h2>Interest rates</h2>
    <div class="grid g-cards">${fedCard}${rates.map(indicatorCard).join("")}</div>
    <h2>Economy</h2><div class="grid g-cards">${other.map(indicatorCard).join("")}</div>`;
}

/* ---------- Commercial real estate ---------- */
function renderCre() {
  const c = D.cre || {};
  $("#tab-cre").innerHTML = `<h2>Industry indicators</h2>
    <div class="grid g-cards">${(c.indicators || []).map(indicatorCard).join("") || `<p class="empty">Not loaded yet.</p>`}</div>
    ${newsSections(c.sections || {}, ["top", "deals", "lending", "sectors"])}`;
}

/* ---------- Experiences ---------- */
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
function renderExperiences() {
  const m = D.markets || {};
  const core = m.core || [];
  const parts = ["signature", "live_events", "luxury", "new_experiences", "search"];
  const w = m.weights || {};
  const ranked = [...core].sort((a, b) => (b.experiences?.score ?? -1) - (a.experiences?.score ?? -1));
  const cell = (p) => p?.score == null ? `<td class="num muted">–</td>` : `<td class="num">${p.score}</td>`;
  const now = new Date().getMonth();
  const next3 = [now, (now + 1) % 12, (now + 2) % 12];
  const cal = core.flatMap((c) => (c.signature_events || []).map((e) => ({ market: c.name.split(",")[0], ...e })));
  const soon = cal.filter((e) => e.months.some((mo) => next3.includes(mo - 1)));
  const allLive = [...core, ...(m.watch || [])].filter((c) => c.live_events).sort((a, b) => b.live_events.total_90d - a.live_events.total_90d);
  $("#tab-experiences").innerHTML = `<h2>Experiences score</h2>
    <div class="card"><table>
      <tr><th>#</th><th style="min-width:150px">Market</th><th class="num">Score</th><th style="width:14%"></th>${parts.map((p) => `<th class="num">${PART_NAMES[p]} <span class="muted">(${w[p] ?? ""}%)</span></th>`).join("")}</tr>
      ${ranked.map((c, i) => { const ex = c.experiences || {}; const byPart = Object.fromEntries((ex.parts || []).map((p) => [p.part, p]));
        return `<tr><td>${i + 1}</td><td>${esc(c.name)}</td><td class="num"><b>${ex.score ?? "–"}</b></td><td><div class="bar"><span style="width:${ex.score || 0}%"></span></div></td>${parts.map((p) => cell(byPart[p])).join("")}</tr>`; }).join("")}
    </table>
    <p class="muted small">Each part is scaled 0 to 100 against the other core markets, then weighted. Parts shown as – are not available yet, so the rest are re-weighted (coverage ${ranked[0]?.experiences?.coverage_pct ?? "–"}%). Signature events: major recurring draws in season. Live event volume: SeatGeek events in the next 90 days per resident. New experiences: openings named in recent local news.</p></div>
    <h2>Signature events, next 3 months</h2>
    <div class="card">${soon.length ? `<table><tr><th>Market</th><th>Event</th><th>Months</th></tr>${soon.map((e) => `<tr><td>${esc(e.market)}</td><td>${esc(e.name)}</td><td>${e.months.map((mo) => MONTHS[mo - 1]).join(", ")}</td></tr>`).join("")}</table>` : `<p class="empty">None in the next 3 months.</p>`}</div>
    <h2>Signature events calendar</h2>
    <div class="card"><table class="small"><tr><th>Market</th><th>Event</th>${MONTHS.map((mo) => `<th class="num">${mo}</th>`).join("")}</tr>
      ${cal.map((e) => `<tr><td>${esc(e.market)}</td><td>${esc(e.name)}</td>${MONTHS.map((_, k) => `<td class="num">${e.months.includes(k + 1) ? `<span class="dot" title="${MONTHS[k]}"></span>` : ""}</td>`).join("")}</tr>`).join("")}</table></div>
    <h2>Live events, next 90 days</h2>
    <div class="card"><table><tr><th>Market</th><th class="num">Events</th><th class="num">Concerts</th><th class="num">Sports</th><th class="num">Theater</th><th>Top event, next 30 days</th></tr>
      ${allLive.map((c) => { const le = c.live_events, t = (le.top_30d || [])[0];
        return `<tr><td>${esc(c.name)}${m.watch?.includes(c) ? ` <span class="muted small">watch list</span>` : ""}</td><td class="num"><b>${ni(le.total_90d)}</b></td><td class="num">${ni(le.split_90d?.concert)}</td><td class="num">${ni(le.split_90d?.sports)}</td><td class="num">${ni(le.split_90d?.theater)}</td><td class="small">${t ? `${fdate(t.date)}: <a href="${esc(t.url)}" target="_blank" rel="noopener">${esc(t.title)}</a>` : ""}</td></tr>`; }).join("")}
    </table><p class="muted small">SeatGeek</p></div>`;
}

/* ---------- Hotels and travel ---------- */
function renderHotels() {
  const h = D.hotels || {};
  const w = h.weekly, t = h.tsa, p = (h.pipeline || [])[0];
  $("#tab-hotels").innerHTML = `
  <h2>U.S. hotel performance, latest week</h2>
  ${w ? `<div class="grid g-tiles">
     <div class="card tile"><div class="label">Occupancy</div><div class="value">${nf(w.occupancy, 1)}%</div><div class="sub">${delta(w.occupancy_yoy)} y/y</div></div>
     <div class="card tile"><div class="label">ADR</div><div class="value">$${nf(w.adr)}</div><div class="sub">${delta(w.adr_yoy)} y/y</div></div>
     <div class="card tile"><div class="label">RevPAR</div><div class="value">$${nf(w.revpar)}</div><div class="sub">${delta(w.revpar_yoy)} y/y</div></div>
   </div>
   <p class="muted small">Week ending ${fdate(w.week_ending)} · <a href="${esc(w.url)}" target="_blank" rel="noopener">${esc(w.source)}</a> ${flag(w.check)}</p>
   ${(w.market_notes || []).length ? `<div class="card"><h3>Market notes from the release</h3><ul>${w.market_notes.map((s) => `<li>${esc(s)}</li>`).join("")}</ul></div>` : ""}`
   : `<p class="empty">The latest CoStar weekly release could not be read today.</p>`}
  <h2>Air travel</h2>
  ${t ? `<div class="card"><div class="grid g-tiles">
      <div class="tile"><div class="label">Travelers screened, ${fdate(t.latest.date)}</div><div class="value">${ni(t.latest.value)}</div></div>
      <div class="tile"><div class="label">7-day average</div><div class="value">${ni(t.avg7)}</div><div class="sub">${delta(t.avg7_vs_prior_week_pct)} vs prior week${t.avg7_vs_last_year_pct != null ? " · " + delta(t.avg7_vs_last_year_pct) + " vs last year" : ""}</div></div>
    </div>
    <p class="recap">${esc(`Air travel averaged ${ni(t.avg7)} travelers a day over the past week, ${t.avg7_vs_prior_week_pct >= 0 ? "up" : "down"} ${nf(Math.abs(t.avg7_vs_prior_week_pct), 1)}% from the week before.`)}</p>
    ${chartBox(spark(t.history, { h: 120, cls: "chart", digits: 0 }), "Daily travelers, last 4 months")}
    <p class="muted small"><a href="${esc(t.source_url)}" target="_blank" rel="noopener">${esc(t.source)}</a> · single source daily</p></div>`
    : `<p class="empty">TSA data not available today.</p>`}
  <h2>Construction pipeline</h2>
  ${p ? `<div class="card"><table>
     <tr><th>Segment</th><th class="num">Projects</th><th class="num">Rooms</th><th>Note</th></tr>
     <tr><td>Total U.S. pipeline</td><td class="num">${ni(p.total.projects)}</td><td class="num">${ni(p.total.rooms)}</td><td></td></tr>
     <tr><td>Under construction</td><td class="num">${ni(p.under_construction.projects)}</td><td class="num">${ni(p.under_construction.rooms)}</td><td></td></tr>
     <tr><td>Luxury</td><td class="num">${ni(p.luxury.projects)}</td><td class="num">${ni(p.luxury.rooms)}</td><td class="muted">${esc(p.luxury.note)}</td></tr>
     <tr><td>Upper upscale</td><td class="num">${ni(p.upper_upscale.projects)}</td><td class="num">${ni(p.upper_upscale.rooms)}</td><td class="muted">${esc(p.upper_upscale.note)}</td></tr>
   </table><p class="muted small">${esc(p.source)}, ${esc(p.period)} · <a href="${esc(p.url)}" target="_blank" rel="noopener">release</a> · updated by hand each quarter</p></div>` : ""}
  <h2>Brand results (quarterly)</h2>
  ${(h.brand_quarterly || []).length ? `<div class="card"><table><tr><th>Brand</th><th>Quarter</th><th class="num">RevPAR change</th><th class="num">Pipeline rooms</th></tr>${h.brand_quarterly.map((b) => `<tr><td>${esc(b.brand)}</td><td>${esc(b.quarter)}</td><td class="num">${delta(b.revpar_change_pct)}</td><td class="num">${ni(b.pipeline_rooms)}</td></tr>`).join("")}</table></div>` : `<p class="empty">Entered each quarter from brand earnings releases (none entered yet).</p>`}`;
}

/* ---------- Markets ---------- */
const PART_NAMES = { signature: "Signature events", live_events: "Live event volume", luxury: "Luxury recognition", new_experiences: "New experiences", search: "Search interest" };
function marketCard(c) {
  const ex = c.experiences || {}, le = c.live_events, j = c.jobs;
  const jobsHtml = !j ? `<p class="empty small">No free monthly jobs series${c.country === "MX" ? " (Mexico)" : ""}.</p>`
    : j.county_leisure ? `<p class="small">Leisure and hospitality jobs, ${esc(j.label)}: <b>${ni(j.county_leisure.employment)}</b> ${delta(j.county_leisure.yoy_pct)} y/y · ${esc(j.county_leisure.period)}</p>`
    : `<table class="small"><tr><th>Jobs (${esc(c.bls_label || "")})</th><th class="num">Thousands</th><th class="num">Y/Y</th></tr>
       ${j.total ? `<tr><td>Total nonfarm</td><td class="num">${nf(j.total.value_k, 1)}</td><td class="num">${delta(j.total.yoy_pct)}</td></tr>` : ""}
       ${j.leisure ? `<tr><td>Leisure and hospitality</td><td class="num">${nf(j.leisure.value_k, 1)}</td><td class="num">${delta(j.leisure.yoy_pct)}</td></tr>` : ""}
       </table><p class="muted small">BLS, ${fdate((j.total || j.leisure || {}).period)}</p>`;
  const perf = (c.performance || []).map((p) => `<p class="small">${esc(p.period)}: ${p.occupancy_pct != null ? `occupancy <b>${nf(p.occupancy_pct, 1)}%</b>` : ""}${p.adr != null ? ` · ADR $${nf(p.adr)}` : ""}${p.visitors != null ? ` · ${ni(p.visitors)} visitors` : ""} · <a href="${esc(p.url)}" target="_blank" rel="noopener">${esc(p.source)}</a></p>`).join("");
  const ph = (D.images?.markets || {})[c.id];
  const hero = ph ? `<div class="hero" style="background-image:url('${esc(ph.url)}')"><span class="credit"><a href="${esc(ph.page)}" target="_blank" rel="noopener">${esc(ph.credit || "Wikimedia Commons")}</a>, ${esc(ph.license)}, ${esc(ph.taken.slice(0, 7))}</span></div>`
    : `<div class="hero panel"></div>`;
  return `<div class="card" id="m-${esc(c.id)}">${hero}
    <div style="display:flex;justify-content:space-between;gap:12px;align-items:start">
      <div><h3>${esc(c.name)}</h3><div class="muted small">${esc(c.hesperus)}</div><div class="muted small">Airports: ${esc(c.airports.join(", "))}</div></div>
      <div style="text-align:right"><div class="score">${ex.score ?? "–"}</div><div class="muted small">Experiences score</div></div>
    </div>
    <p class="small" style="margin:6px 0 0"><a href="#experiences" data-goto="experiences">See the score breakdown on the Experiences tab</a></p>
    ${(ex.upcoming_signature || []).length ? `<p class="small"><b>Signature events, next 3 months:</b> ${ex.upcoming_signature.map(esc).join("; ")}</p>` : ""}
    <h3 style="margin-top:12px">Live events, next 90 days</h3>
    ${le ? `<p class="small"><b>${ni(le.total_90d)}</b> events (${ni(le.split_90d.concert)} concerts, ${ni(le.split_90d.sports)} sports, ${ni(le.split_90d.theater)} theater)${le.vs_4w_pct != null ? ` · ${delta(le.vs_4w_pct)} vs 4 weeks ago` : ""}</p>
      ${(le.top_30d || []).length ? `<ul class="small" style="padding-left:18px;margin:4px 0">${le.top_30d.slice(0, 5).map((e) => `<li>${fdate(e.date)}: <a href="${esc(e.url)}" target="_blank" rel="noopener">${esc(e.title)}</a></li>`).join("")}</ul>` : ""}
      <p class="muted small">SeatGeek</p>` : `<p class="empty small">Not available.</p>`}
    <h3 style="margin-top:12px">Hotel performance</h3>${perf || `<p class="empty small">${["new_york", "miami", "washington_dc"].includes(c.id) ? "See the CoStar weekly top-25 notes in U.S. hotel performance above." : "No monthly figure entered yet."}</p>`}
    <h3 style="margin-top:12px">Local jobs</h3>${jobsHtml}
    <h3 style="margin-top:12px">News</h3>${newsList(c.news, 4)}
    ${(c.deals || []).length ? `<h3 style="margin-top:12px">Deal news</h3>${newsList(c.deals, 3)}` : ""}
  </div>`;
}
function renderMarkets() {
  const m = D.markets || {};
  const core = m.core || [];
  $("#tab-markets").innerHTML = `
    <h2>Core markets</h2>
    <div class="toolbar">${core.map((c) => `<button data-jump="m-${esc(c.id)}">${esc(c.name.split(",")[0])}</button>`).join("")}</div>
    <div class="grid g-cards">${core.map(marketCard).join("") || `<p class="empty">No market data yet.</p>`}</div>
    <h2 id="watch-list">Watch list</h2>
    <div class="grid g-cards">${(m.watch || []).map((w) => `<div class="card"><h3>${esc(w.name)}</h3>
      ${w.live_events ? `<p class="small">${ni(w.live_events.total_90d)} live events in the next 90 days</p>` : ""}${newsList(w.news, 3)}${(w.deals || []).length ? `<h3>Deal news</h3>${newsList(w.deals, 2)}` : ""}</div>`).join("")}</div>`;
  $("#tab-markets").querySelectorAll("[data-jump]").forEach((b) => b.addEventListener("click", () => document.getElementById(b.dataset.jump)?.scrollIntoView({ behavior: "smooth", block: "start" })));
}

/* ---------- Emerging ---------- */
function renderEmerging(showAll = false) {
  const e = D.emerging;
  const el = $("#tab-emerging");
  if (!e) { el.innerHTML = `<h2>Emerging markets</h2><p class="empty">The ranking has not been built yet.</p>`; return; }
  const rows = showAll ? e.metros : e.metros.slice(0, 15);
  const movers = e.metros.filter((m) => m.rank_change).sort((a, b) => b.rank_change - a.rank_change).slice(0, 5);
  el.innerHTML = `<h2>Emerging markets: 100 largest U.S. metros ranked on growth</h2>
    <p class="muted small">Ranked ${fdate(e.as_of)}; refreshed on the 1st of each month. Weights: ${Object.entries(e.weights).map(([k, v]) => `${k.replace(/_/g, " ")} ${v}%`).join(", ")}. Each signal is a percentile among the 100 metros.</p>
    ${movers.length ? `<p class="small"><b>Biggest climbers since last month:</b> ${movers.map((m) => `${esc(m.name.split(",")[0])} (+${m.rank_change})`).join(", ")}</p>` : ""}
    <div class="card"><table>
      <tr><th class="num">Rank</th><th>Metro</th><th class="num">Score</th><th class="num">Job growth</th><th class="num">Leisure jobs</th><th class="num">Population</th><th class="num">Migration /1k</th><th class="num">Events /100k</th></tr>
      ${rows.map((m) => `<tr><td class="num">${m.rank}</td><td>${esc(m.name)}${m.resort_flag ? ` <span class="chip">resort market</span>` : ""}</td><td class="num"><b>${m.score ?? "–"}</b></td>
        <td class="num">${delta(m.job_growth)}</td><td class="num">${delta(m.leisure_job_growth)}</td><td class="num">${delta(m.pop_growth, "%", true, 2)}</td><td class="num">${nf(m.migration, 1)}</td><td class="num">${nf(m.events_per_100k, 1)}</td></tr>`).join("")}
    </table>
    <div class="toolbar" style="margin-top:10px"><button id="em-toggle">${showAll ? "Show top 15" : "Show all 100"}</button></div>
    <p class="muted small">Sources: Census population estimates, BLS metro employment (year over year), SeatGeek events in the next 90 days within 25 miles of the metro center.</p></div>`;
  $("#em-toggle").addEventListener("click", () => renderEmerging(!showAll));
}

/* ---------- News and brands ---------- */
function parseCSV(text) {
  const lines = (text || "").trim().split(/\r?\n/);
  if (lines.length < 2) return [];
  const split = (l) => { const out = []; let cur = "", q = false; for (const ch of l) { if (ch === '"') q = !q; else if (ch === "," && !q) { out.push(cur); cur = ""; } else cur += ch; } out.push(cur); return out; };
  const head = split(lines[0]);
  return lines.slice(1).map((l) => Object.fromEntries(split(l).map((v, i) => [head[i], v])));
}
let newsFilter = "All";
function renderNews() {
  const n = D.news || {}, b = D.brands || {};
  const topics = ["All", "Sales and deals", "Financing", "Openings and development", "Performance", "Labor", "Experiences"];
  const items = (n.items || []).filter((i) => newsFilter === "All" || (i.topics || []).includes(newsFilter));
  const listings = parseCSV(D.listings);
  $("#tab-news").innerHTML = `
  <h2>Hotel news</h2>
  <div class="toolbar">${topics.map((t) => `<button data-topic="${esc(t)}" aria-pressed="${t === newsFilter}">${esc(t)}</button>`).join("")}</div>
  <div class="card">${newsList(items, 30)}</div>
  <h2>Major brands</h2>
  <div class="card"><table>
    <tr><th>Brand</th><th class="num">Price</th><th class="num">1 day</th><th class="num">Year to date</th><th>Latest filings</th><th>Check</th></tr>
    ${(b.major || []).map((r) => `<tr><td><b>${esc(r.name)}</b> <span class="muted">${esc(r.ticker)}</span></td>
      <td class="num">${r.close != null ? nf(r.close) : "–"}</td><td class="num">${delta(r.chg_1d_pct, "%", true, 2)}</td><td class="num">${delta(r.chg_ytd_pct)}</td>
      <td class="small">${(r.filings || []).slice(0, 2).map((f) => `<a href="${esc(f.url)}" target="_blank" rel="noopener">${esc(f.form)} ${fdate(f.date)}</a>`).join("<br>")}</td>
      <td>${flag(r.check)}</td></tr>`).join("")}
  </table>
  ${chartBox(`<div class="grid g-2">${(b.major || []).map((r) => `<div><div class="small"><b>${esc(r.name)}</b> ${r.chg_ytd_pct != null ? `· ${r.chg_ytd_pct >= 0 ? "up" : "down"} ${nf(Math.abs(r.chg_ytd_pct), 1)}% this year` : ""}</div>${spark(r.history, { h: 70, cls: "chart" })}</div>`).join("")}</div>`, "Share prices, last 6 months")}
  <p class="muted small">Prices: ${esc((b.major || [])[0]?.primary_source || "Yahoo Finance")} (single source; no free second source). Filings: SEC EDGAR.</p></div>
  <div class="grid g-2" style="margin-top:12px">
    ${(b.major || []).map((r) => `<div class="card"><h3>${esc(r.name)}</h3>${newsList((n.by_brand || {})[r.id], 4)}</div>`).join("")}
  </div>
  <h2>Luxury watch list</h2>
  <div class="grid g-2">${(b.luxury_watch || []).map((r) => `<div class="card"><h3>${esc(r.name)}</h3>${newsList((n.by_brand || {})[r.id], 4)}</div>`).join("")}</div>
  <h2>Hotels for sale</h2>
  <div class="card"><h3>Listings log</h3>
    ${listings.length ? `<table><tr><th>Added</th><th>Market</th><th>Property</th><th>Brand</th><th>Segment</th><th class="num">Keys</th><th class="num">Asking</th><th class="num">Per key</th><th>Broker</th></tr>
      ${listings.map((l) => `<tr><td>${esc(l.date_added)}</td><td>${esc(l.market)}</td><td>${l.link ? `<a href="${esc(l.link)}" target="_blank" rel="noopener">${esc(l.property)}</a>` : esc(l.property)}</td><td>${esc(l.brand)}</td><td>${esc(l.segment)}</td><td class="num">${esc(l.keys)}</td><td class="num">${l.asking_price_usd ? "$" + ni(l.asking_price_usd) : "–"}</td><td class="num">${l.asking_price_usd && l.keys ? "$" + ni(l.asking_price_usd / l.keys) : "–"}</td><td>${esc(l.broker)}</td></tr>`).join("")}</table>`
      : `<p class="empty">No listings logged yet. Add rows to config/manual/listings.csv in the repository.</p>`}
  </div>
  <h3 style="margin-top:12px">Deal news by market</h3>
  <div class="grid g-2">${(D.markets?.core || []).map((c) => `<div class="card"><h3>${esc(c.name)}</h3>${newsList((n.deals || {})[c.id], 3)}</div>`).join("")}</div>`;
  $("#tab-news").querySelectorAll("[data-topic]").forEach((btn) => btn.addEventListener("click", () => { newsFilter = btn.dataset.topic; renderNews(); }));
}

function renderStatus() {
  const s = D.status;
  $("#updated").textContent = s ? `Updated ${new Date(s.updated).toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short" })}` : "No data yet";
  if (!s) return;
  $("#status-body").innerHTML = s.sections.map((sec) => `<p><b>${esc(sec.section)}</b>: ${sec.items.map((i) => `<span class="chip" title="${esc(i.detail)}" style="${i.ok ? "" : "color:var(--critical)"}">${i.ok ? "✓" : "✗"} ${esc(i.source)}</span>`).join("")}</p>`).join("");
}

/* ---------- tabs ---------- */
function showTab(name) {
  document.querySelectorAll(".tabs button").forEach((b) => b.setAttribute("aria-selected", b.dataset.tab === name));
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.id === "tab-" + name));
  document.body.dataset.tab = name;
  $("#bulletin").innerHTML = bulletinHtml(name);
  history.replaceState(null, "", "#" + name);
}

(async function main() {
  document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
  document.addEventListener("click", (e) => {
    const a = e.target.closest("[data-goto]");
    if (a) { e.preventDefault(); showTab(a.dataset.goto); window.scrollTo({ top: 0 }); }
  });
  const [economy, hotels, markets, emerging, news, brands, status, listings, brief, worldnews, images, cre] = await Promise.all([
    load("economy.json"), load("hotels.json"), load("markets.json"), load("emerging.json"),
    load("news.json"), load("brands.json"), load("status.json"), load("listings.csv", true),
    load("brief.json"), load("worldnews.json"), load("images.json"), load("cre.json"),
  ]);
  Object.assign(D, { economy, hotels, markets, emerging, news, brands, status, listings, brief, worldnews, images, cre });
  for (const fn of [renderStatus, renderToday, renderWorld, renderEconomy, renderCre, renderHotels, renderMarkets, renderEmerging, renderNews, renderExperiences]) {
    try { fn(); } catch (err) { console.error(fn.name, err); }
  }
  document.querySelectorAll("[data-jumpto]").forEach((b) => b.addEventListener("click", () =>
    document.getElementById(b.dataset.jumpto)?.scrollIntoView({ behavior: "smooth", block: "start" })));
  const OLD = { hotels: "hosp", markets: "hosp", news: "hosp" };
  const h = OLD[location.hash.slice(1)] || location.hash.slice(1);
  showTab(h && document.getElementById("tab-" + h) ? h : "today");
})();
