// Sightline board: one small module, no build step. State lives in the URL hash.
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const pct = (a, b) => (b ? Math.round((100 * a) / b) : 0);
const cap = s => (s ? s.charAt(0).toUpperCase() + s.slice(1) : "");
const OPP = "#F0A04B", SELF = "#4DA8E8";
const US = ["Cloud9", "Cloud9 GC"];

const state = Object.assign(
  { view: "prep", team: "", map: "", side: "defender", window: "setup", cats: "placeable", round_type: "", last: "", ability: "", agent: "", player: "", comp: "", patch: "", weapon: "", sel: 0 },
  Object.fromEntries(new URLSearchParams(location.hash.slice(1)))
);
state.sel = +state.sel || 0;
const cache = new Map();
let TEAMS = [];

// A demo made by `sightline export` has no server: this tag points at its folder of ready-made answers.
const DEMO = (document.querySelector('meta[name="sightline-data"]') || {}).content || "";

async function fetchJSON(url, tries = 3) {
  for (let i = 1; ; i++) {
    const r = await fetch(url).catch(() => null);         // null: no connection
    if (r && r.ok) return r.json();
    if (i < tries && (!r || r.status >= 500)) { await new Promise(done => setTimeout(done, 600 * i)); continue; }
    throw (r && (await r.json().catch(() => ({}))).detail) || "the data did not arrive. Reload the page to try again.";
  }
}
function load(url) {
  if (!cache.has(url)) cache.set(url, fetchJSON(url).catch(e => { cache.delete(url); throw e; }));   // a failure is not remembered
  return cache.get(url);
}
async function api(path, params = {}) {
  if (DEMO) return demoApi(path.split("/").slice(2), params);
  const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== "" && v != null)).toString();
  return load(path + "?" + q);
}
async function demoApi([what, id], p) {
  if (what === "teams") return load(`${DEMO}/teams.json`);
  if (what === "outline") return load(`${DEMO}/maps/${id}.json`);
  if (what === "round") return load(`${DEMO}/rounds/${p.game}-${p.round}.json`);
  if (what === "pool") return load(`${DEMO}/${p.team}/pool.json`);
  const base = `${DEMO}/${p.team}/${p.map}`;
  const by = DEMO_BY.find(k => p[k]);              // the ready-made answers have at most one of these filters
  if (what === "setups") return by ? (await load(`${base}/${p.side}-by-${by}.json`))[`${p.cats}|${p[by]}`]
    : (await load(`${base}/${p.side}-${p.window}.json`))[`${p.cats}|${p.round_type || ""}`];
  if (what === "operator" && by) return (await load(`${base}/operator-by.json`))[`${p.side}|${by}|${p[by]}`];
  const board = await load(`${base}/board.json`);
  return what === "operator" ? board.operator[`${p.side}|${p.round_type || ""}`] : board[what];
}
function setState(patch, rerender = true) {
  Object.assign(state, patch);
  const h = new URLSearchParams(Object.entries(state).filter(([, v]) => v !== "" && v != null && v !== 0)).toString();
  history.replaceState(null, "", "#" + h);
  if (rerender) render();
}
const isUs = () => US.includes(teamName());
const teamName = () => (TEAMS.find(t => t.id === state.team) || {}).name || "";
const accent = () => (isUs() ? SELF : OPP);

/* ---------------- map drawing ---------------- */
function frameOf(o) {
  const n = o.paths.join(" ").match(/-?\d+(\.\d+)?/g).map(Number);
  let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
  for (let i = 0; i < n.length; i += 2) { x0 = Math.min(x0, n[i]); x1 = Math.max(x1, n[i]); y0 = Math.min(y0, n[i + 1]); y1 = Math.max(y1, n[i + 1]); }
  const f = o.frame;
  const c = Math.cos(f.rot || 0), sn = Math.sin(f.rot || 0);
  const P = f.cx !== undefined
    ? (x, y) => { const wx = x - f.cx, wy = y - f.cy; return [(wx * c - wy * sn) * f.s, -(wx * sn + wy * c) * f.s]; }
    : (x, y) => [(x - f.x0) * f.s, (f.y1 - y) * f.s];
  // aim angles are world degrees; on screen they turn with the map and flip with SVG's y axis
  const A = deg => (-(deg + ((f.rot || 0) * 180) / Math.PI) * Math.PI) / 180;
  return { bb: [x0, y0, x1, y1], P, A, unit: Math.max(x1 - x0, y1 - y0) / 1000 };
}
/** Where the site letters and spawn names go: at their spot, or just beside it when a marker is there. */
function letterSpots(o, avoid) {
  const F = o._f || (o._f = frameOf(o)), u = F.unit, [x0, y0, x1, y1] = F.bb;
  const taken = [...avoid];
  const put = (id, p, r) => {
    const [cx, cy] = p;
    const free = (x, y) => x - r >= x0 && x + r <= x1 && y - r >= y0 && y + r <= y1 && taken.every(t => Math.hypot(t[0] - x, t[1] - y) >= t[2] + r);
    let at = p;
    search: for (const d of [0, 25, 45, 65, 85, 105]) for (let k = 0; k < (d ? 12 : 1); k++) {
      const x = cx + d * u * Math.cos(k * Math.PI / 6), y = cy + d * u * Math.sin(k * Math.PI / 6);
      if (free(x, y)) { at = [x, y]; break search; }
    }
    taken.push([...at, r]);
    return { id, x: at[0], y: at[1], r };
  };
  return { sites: (o.sites || []).map(s => put(s.id, F.P(s.x, s.y), 36 * u)),
    spawns: Object.entries(o.spawns || {}).map(([side, p]) => put(side === "attacker" ? "ATK" : "DEF", F.P(p[0], p[1]), 32 * u)) };
}
function placeLabels(o, paper, avoid) {
  const u = o._f.unit, ink = paper ? "#5B6267" : "var(--muted)";   // site letters: 3:1 on the map, enough for large text
  const { sites, spawns } = letterSpots(o, avoid);
  return sites.map(s => `<text x="${s.x}" y="${s.y + 26 * u}" text-anchor="middle" font-family="IBM Plex Sans, system-ui, sans-serif" font-size="${78 * u}" font-weight="700" fill="${ink}" fill-opacity="${paper ? ".8" : ".66"}">${s.id}</text>`).join("")
    + spawns.map(s => `<text x="${s.x}" y="${s.y + 9 * u}" text-anchor="middle" ${MONO} font-size="${26 * u}" letter-spacing="${3 * u}" fill="${ink}">${s.id}</text>`).join("");
}
/** The circles that markers cover: [x, y, radius] on the drawing. */
function circles(o, items, radius) {
  const F = o._f || (o._f = frameOf(o));
  return items.map(i => [...F.P(i.x, i.y), radius(i) * F.unit]);
}
const setupRadius = s => 14 + 46 * Math.min(1, s.share);
const setupCircles = (o, list) => circles(o, list, setupRadius);
const heatRadius = (h, max) => 16 + 36 * Math.max(0.18, h.rounds / max);
const heatCircles = (o, holds, max) => circles(o, holds, h => heatRadius(h, max));
function mapSVG(o, layers = "", { paper = false, pad = 26, label = "Map", interactive = false, avoid = [] } = {}) {
  const F = o._f || (o._f = frameOf(o));
  const [x0, y0, x1, y1] = F.bb;
  const box = `${x0 - pad} ${y0 - pad} ${x1 - x0 + 2 * pad} ${y1 - y0 + 2 * pad}`;
  const base = `<path d="${o.paths.join(" ")}" fill="${paper ? "#E4DFD4" : "var(--map-fill)"}" fill-rule="evenodd" stroke="${paper ? "#9AA0A3" : "var(--map-edge)"}" stroke-width="${2.2 * F.unit}" stroke-linejoin="round"/>${placeLabels(o, paper, avoid)}`;
  if (interactive) return `<svg role="group" aria-label="${esc(label)}" viewBox="${box}" xmlns="http://www.w3.org/2000/svg"><svg role="img" aria-label="${esc(label)}" x="${x0 - pad}" y="${y0 - pad}" width="100%" height="100%" viewBox="${box}">${base}</svg>${layers}</svg>`;
  return `<svg role="img" aria-label="${esc(label)}" viewBox="${box}" xmlns="http://www.w3.org/2000/svg">${base}${layers}</svg>`;
}
const MONO = `font-family="IBM Plex Mono, ui-monospace, monospace"`;

function setupLayer(o, list, color, selIdx = -1, labels = 4, paper = false, interactive = false) {
  const F = o._f || (o._f = frameOf(o));
  const u = F.unit;
  const placed = [];
  const hits = (x, y, w, h) => placed.some(p => x < p[0] + p[2] && x + w > p[0] && y < p[1] + p[3] && y + h > p[1]);
  const [bx0, by0, bx1, by1] = F.bb;
  const inside = (x, y, w, h) => x >= bx0 - 20 && x + w <= bx1 + 20 && y >= by0 - 20 && y + h <= by1 + 20;
  const place = (cx, cy, r, w, h) => {       // right of the ring, else left, else step up/down until free
    const step = h + 6 * u;
    for (const k of [0, -1, 1, -2, 2, -3, 3, -4, 4]) {
      for (const x of [cx + r + 10 * u, cx - r - 10 * u - w]) {
        const y = cy - h / 2 + k * step;
        if (inside(x, y, w, h) && !hits(x, y, w, h)) { placed.push([x, y, w, h]); return [x, y]; }
      }
    }
    placed.push([cx + r + 10 * u, cy - h / 2, w, h]);
    return [cx + r + 10 * u, cy - h / 2];
  };
  const rings = setupCircles(o, list), letters = letterSpots(o, rings);
  for (const [cx, cy, r] of [...rings, ...[...letters.sites, ...letters.spawns].map(l => [l.x, l.y, l.r])]) placed.push([cx - r, cy - r, 2 * r, 2 * r]);
  return list.map((s, i) => {
    const [cx, cy] = F.P(s.x, s.y);
    const r = setupRadius(s) * u;
    const dash = s.rounds < 4 ? ` stroke-dasharray="${5 * u} ${4 * u}"` : "";
    let tick = "";
    if (s.aim != null) {
      const a = F.A(s.aim), len = r + 26 * u;
      tick = `<line x1="${cx}" y1="${cy}" x2="${cx + Math.cos(a) * len}" y2="${cy + Math.sin(a) * len}" stroke="${color}" stroke-width="${3 * u}" stroke-linecap="round"/>`;
    }
    const pts = i === selIdx ? (s.points || []).map(p => { const [px, py] = F.P(p[0], p[1]); return `<circle cx="${px}" cy="${py}" r="${3 * u}" fill="${color}" fill-opacity=".6"/>`; }).join("") : "";
    const name = s.abilities.filter(a => a.rounds >= 0.3 * s.abilities[0].rounds).slice(0, 2).map(a => a.name).join(" + ");
    let lab = "";
    if (i < labels && s.rounds >= 4) {
      const w = (name.length + 9) * 13.4 * u, h = 34 * u;
      const [lx, ly] = place(cx, cy, r, w, h);
      const ax = lx > cx ? lx : lx + w;
      const lead = Math.abs(ly + h / 2 - cy) > 1 ? `<line x1="${cx + (lx > cx ? r : -r)}" y1="${cy}" x2="${ax}" y2="${ly + h / 2}" stroke="#5E6B75" stroke-width="${1.2 * u}"/>` : "";
      lab = `${lead}<g ${MONO} font-size="${22 * u}"><rect x="${lx}" y="${ly}" width="${w}" height="${h}" rx="${4 * u}" fill="#0E1317" fill-opacity=".92" stroke="#33414C" stroke-width="${u}"/><text x="${lx + 8 * u}" y="${ly + 24 * u}" fill="#E4E9ED">${esc(name)} <tspan fill="${color}">${s.rounds}/${Math.round(s.rounds / s.share)}</tspan></text></g>`;
    }
    return `<g class="ring${i === selIdx ? " sel" : ""}"${interactive ? ` data-i="${i}" role="button" tabindex="0" aria-pressed="${i === selIdx}" aria-label="${esc(`Spot ${i + 1}, ${name}, ${s.rounds} rounds`)}"` : ""}>${pts}
      <circle class="r" cx="${cx}" cy="${cy}" r="${r}" fill="${color}" fill-opacity="${(0.1 + 0.35 * Math.min(1, s.share)).toFixed(2)}" stroke="${color}" stroke-width="${2.4 * u}"${dash}/>
      ${tick}<text x="${cx}" y="${cy + 7 * u}" text-anchor="middle" ${MONO} font-size="${20 * u}" font-weight="600" fill="${paper ? "#1C2125" : "#F4F7F9"}">${i + 1}</text>${lab}</g>`;
  }).join("");
}
function heatLayer(o, holds, color, max) {
  const F = o._f || (o._f = frameOf(o));
  const u = F.unit;
  return holds.map(h => {
    const [cx, cy] = F.P(h.x, h.y);
    const a = Math.max(0.18, h.rounds / max);
    return `<circle cx="${cx}" cy="${cy}" r="${heatRadius(h, max) * u}" fill="${color}" fill-opacity="${(0.16 + 0.45 * a).toFixed(2)}"/><circle cx="${cx}" cy="${cy}" r="${(6 + 8 * a) * u}" fill="${color}" fill-opacity="${(0.55 + 0.45 * a).toFixed(2)}"/>`;
  }).join("");
}
function killLayer(o, kills, color) {
  const F = o._f || (o._f = frameOf(o));
  const u = 6 * F.unit;
  return kills.map(k => { const [x, y] = F.P(k.x, k.y); return `<path d="M${x - u},${y - u} L${x + u},${y + u} M${x + u},${y - u} L${x - u},${y + u}" stroke="${color}" stroke-width="${2.6 * F.unit}" stroke-linecap="round"/>`; }).join("");
}

/* ---------------- shared bits ---------------- */
const seg = (key, opts, cls = "") => `<div class="seg ${cls}">${opts.map(([v, l]) => `<button type="button" data-k="${key}" data-v="${v}" class="${state[key] === v ? "on" : ""}" aria-pressed="${state[key] === v}">${l}</button>`).join("")}</div>`;
const SIDES = [["defender", "Defence"], ["attacker", "Attack"]];
function mapSelect(pool) {
  return `<select data-k="map" aria-label="Map">${pool.maps.map(m => `<option value="${m.map}" ${m.map === state.map ? "selected" : ""}>${cap(m.map)} · ${m.maps}</option>`).join("")}</select>`;
}
/* ---- filters: every one narrows the rounds the numbers are counted over, except ability ---- */
const DEMO_BY = ["ability", "agent", "player", "comp", "patch", "last", "weapon"];
const FILTER_KEYS = ["round_type", ...DEMO_BY];
const agentName = a => (a === "kay/o" ? "KAY/O" : cap(a));
const mapsOf = n => `${n} map${n === 1 ? "" : "s"}`;
function filterOptions(key, flt, played) {
  switch (key) {
    case "round_type": return ["All buys", [["pistol", "Pistol"], ["eco", "Eco"], ["half", "Half buy"], ["full", "Full buy"]]];
    case "last": return ["All maps", ["10", "5", "3"].filter(n => +n < played).map(n => [n, `Last ${n} maps`])];
    case "ability": return ["All abilities", flt.abilities.filter(a => a.category === state.cats).map(a => [a.id, `${a.name} · ${a.rounds} rounds`])];
    case "agent": return ["All agents", flt.agents.map(a => [a.id, `${agentName(a.id)} · ${mapsOf(a.maps)}`])];
    case "player": return ["All players", flt.players.map(p => [p.id, `${p.name} · ${p.agents.map(agentName).join(", ")}`])];
    case "comp": return ["All comps", flt.comps.map(c => [c.id, `${c.agents.map(agentName).join(", ")} · ${mapsOf(c.maps)}`])];
    case "patch": return ["All patches", flt.patches.map(p => [p.id, `Patch ${p.id} · ${mapsOf(p.maps)}`])];
    case "weapon": return ["Operator", [["odin", "Odin"]]];
  }
}
const FILTER_LABEL = { round_type: "Buy type", last: "Recent maps", ability: "Ability", agent: "Agent", player: "Player", comp: "Composition", patch: "Patch", weapon: "Weapon" };
/** A filter chosen on another map or for another category may not exist here: drop it rather than show an empty map. */
function dropUnknown(keys, flt, played) {
  for (const k of keys) if (state[k] && !filterOptions(k, flt, played)[1].some(([v]) => v === String(state[k]))) state[k] = "";
  if (DEMO) { const on = keys.find(k => state[k]); keys.forEach(k => { if (k !== on) state[k] = ""; }); }
}
function filterRow(keys, flt, played, maps, rounds) {
  const selects = keys.map(k => {
    const [all, opts] = filterOptions(k, flt, played);
    if (!opts.length) return "";
    return `<select data-k="${k}" aria-label="${FILTER_LABEL[k]}"${state[k] ? ' class="on"' : ""}><option value="">${all}</option>${opts.map(([v, l]) => `<option value="${esc(v)}" ${String(state[k]) === v ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
  }).join("");
  const on = keys.some(k => state[k]);
  return `<div class="bar filters">${selects}${on ? '<button type="button" class="btn" id="clear">Clear</button>' : ""}
    ${DEMO ? '<span class="ev">one filter at a time in this demo</span>' : ""}<span class="sp"></span>
    <span class="ev"><b>${maps}</b> of ${mapsOf(played)} · <b>${rounds}</b> rounds</span>${rounds < 12 ? '<span class="chip low">small sample</span>' : ""}</div>`;
}
function keyboardButton(el, action) {
  el.setAttribute("role", "button");
  el.setAttribute("tabindex", "0");
  el.onclick = action;
  el.onkeydown = e => {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }
  };
}
function bindControls(root) {
  root.querySelectorAll(".seg button[data-k]").forEach(el => el.onclick = () => setState({ [el.dataset.k]: el.dataset.v, sel: 0 }));
  const none = () => Object.fromEntries(FILTER_KEYS.map(k => [k, ""]));
  root.querySelectorAll("select[data-k]").forEach(el => el.onchange = () => {
    const k = el.dataset.k;
    setState({ ...(DEMO && el.value && FILTER_KEYS.includes(k) ? none() : {}), [k]: el.value, sel: 0 });
  });
  const clear = root.querySelector("#clear");
  if (clear) clear.onclick = () => setState({ ...none(), sel: 0 });
}
function chip(n, of, cls = "") { return `<span class="chip ${n < 4 ? "low" : cls}">${n}/${of}</span>`; }
function liftTag(s) {
  if (s.league_share == null) return "";
  const d = s.share - s.league_share;
  return d >= 0.1 ? `<span class="lift up">+${Math.round(100 * d)} pts vs league</span>` : `<span class="lift same">like the league</span>`;
}
const fmtDate = d => (d || "").slice(0, 10);

/* ---------------- views ---------------- */
function roundRate(m) { const n = m.def_rounds + m.atk_rounds; return n ? (m.def_won + m.atk_won) / n : null; }

async function viewPrep(main) {
  const pool = await api("/api/pool", { team: state.team });
  const opp = TEAMS.find(t => t.id === state.team) || {};
  const gc = /game changers/i.test(opp.event || "");
  const usList = TEAMS.filter(t => US.includes(t.name));
  const usDefault = (usList.find(t => t.name === (gc ? "Cloud9 GC" : "Cloud9")) || usList[0] || {}).id || "";
  const vs = isUs() ? "" : (state.vs ?? usDefault);
  const ours = vs ? await api("/api/pool", { team: vs }).catch(() => null) : null;
  const ourMap = Object.fromEntries((ours ? ours.maps : []).map(m => [m.map, m]));
  const names = new Set([...pool.maps.map(m => m.map), ...Object.keys(ourMap)]);
  const rows = [...names].map(map => ({ map, t: pool.maps.find(m => m.map === map), u: ourMap[map] }))
    .sort((a, b) => (b.t ? b.t.maps : 0) - (a.t ? a.t.maps : 0) || (b.u ? b.u.maps : 0) - (a.u ? a.u.maps : 0))
    .map(({ map, t, u }) => {
      const tr = t && roundRate(t), ur = u && roundRate(u);
      const enough = t && u && t.maps >= 3 && u.maps >= 3;
      let edge = '<span class="ev">–</span>';
      if (tr != null && ur != null) {
        const d = Math.round(100 * (ur - tr));
        const cls = !enough ? "low" : d >= 5 ? "self" : d <= -5 ? "opp" : "";
        edge = `<span class="chip ${cls}">${d > 0 ? "+" : ""}${d} pts</span>`;
      }
      const tcell = t ? `<td class="n">${t.maps}</td><td class="n">${t.wins}–${t.maps - t.wins}</td>
        <td class="n">${pct(t.def_won, t.def_rounds)}% <span class="ev">(${t.def_won}/${t.def_rounds})</span></td>
        <td class="n">${pct(t.atk_won, t.atk_rounds)}% <span class="ev">(${t.atk_won}/${t.atk_rounds})</span></td>`
        : `<td class="n ev">0</td><td></td><td></td><td></td>`;
      const ucell = ours ? (u ? `<td class="n">${u.wins}–${u.maps - u.wins}</td><td class="n">${Math.round(100 * ur)}%</td><td class="n">${edge}</td>` : `<td class="n ev">–</td><td></td><td class="n">${edge}</td>`) : "";
      const thin = !t || t.maps < 4 ? '<span class="chip low">thin sample</span>' : '<span class="chip">enough data</span>';
      return `<tr class="click ${map === state.map ? "hl" : ""}" data-map="${map}" style="cursor:pointer"><td><button type="button" class="plain">${cap(map)}</button></td>${tcell}${ucell}<td>${thin}</td></tr>`;
    }).join("");
  const total = pool.maps.reduce((a, m) => a + m.maps, 0);
  const vsSel = isUs() ? "" : `<select id="vs" aria-label="Comparison team"><option value="">No comparison</option>${usList.map(t => `<option value="${t.id}" ${t.id === vs ? "selected" : ""}>Compare with ${esc(t.name)}</option>`).join("")}</select>`;
  const head = `<tr><th>Map</th><th class="n">Maps</th><th class="n">W–L</th><th class="n">Defence rounds</th><th class="n">Attack rounds</th>
    ${ours ? `<th class="n">${esc(ours.team)} W–L</th><th class="n">${esc(ours.team)} rounds won</th><th class="n">Our edge</th>` : ""}<th>Data</th></tr>`;
  const top = pool.maps.slice(0, 3).map(m => `<div class="row click" data-map="${m.map}"><span class="nm">${cap(m.map)}</span><span class="chip ${isUs() ? "self" : "opp"}">${m.maps} maps · ${m.wins}–${m.maps - m.wins}</span></div>`).join("");
  main.innerHTML = `<div class="bar"><span class="title">Match prep · ${esc(pool.team)}</span>${vsSel}<span class="sp"></span><span class="ev"><b>${total}</b> maps in the data</span></div>
    <div class="work${ours ? " compare" : ""}"><div class="pane" style="padding:0;align-self:start;overflow:auto"><table class="t">${head}${rows}</table></div>
    <div class="side"><div class="pane"><h4>Most played</h4>${top}</div>
    <div class="pane"><h4>How to read it</h4><div class="sub" style="font-size:13px;color:#C9D1D7">Pick a map to open its utility board. "Our edge" is our share of rounds won on the map minus theirs, in points; it is grey when either side has fewer than 3 maps there. Maps with fewer than 4 games are thin samples: read their patterns as hints, not habits.</div></div></div></div>`;
  main.querySelectorAll("[data-map]").forEach(el => {
    const open = () => setState({ map: el.dataset.map, view: "util", sel: 0 });
    if (el.tagName === "TR") el.onclick = open; else keyboardButton(el, open);   // a table row stays a row: its map name is the button
  });
  const vsel = main.querySelector("#vs");
  if (vsel) vsel.onchange = () => setState({ vs: vsel.value });
}

async function viewUtil(main) {
  const pool = await api("/api/pool", { team: state.team });
  if (!state.map && pool.maps.length) state.map = pool.maps[0].map;
  const played = (pool.maps.find(m => m.map === state.map) || { maps: 0 }).maps;
  const flt = await api("/api/filters", { team: state.team, map: state.map });
  const keys = DEMO && state.window !== "setup" ? []   // the demo has filters for the opening window only
    : ["round_type", "ability", "agent", "player", "comp", "patch", "last"];
  dropUnknown(keys, flt, played);
  const setupParams = { team: state.team, map: state.map, side: state.side, window: state.window, cats: state.cats,
    ...Object.fromEntries(keys.map(k => [k, state[k]])) };
  const setupQuery = new URLSearchParams(Object.entries(setupParams).filter(([, v]) => v !== "" && v != null));
  const [o, s] = await Promise.all([api(`/api/outline/${state.map}`), api("/api/setups", setupParams)]);
  const col = accent();
  const list = s.setups;
  const sel = list[state.sel] || list[0];
  const sideLabel = state.side === "defender" ? "defence" : "attack";
  const rows = list.map((x, i) => `<div class="row click ${x === sel ? "sel" : ""}" data-i="${i}" aria-pressed="${x === sel}"><div><div class="nm">${i + 1} · ${esc(x.abilities.filter(a => a.rounds >= 0.3 * x.abilities[0].rounds).slice(0, 2).map(a => a.name).join(" + "))}</div><div class="sub">${esc(x.players.slice(0, 2).map(p => p.name).join(", "))} ${liftTag(x)}</div></div>${chip(x.rounds, s.rounds, isUs() ? "self" : "opp")}</div>`).join("");
  let detail = "";
  if (sel) {
    const refs = sel.refs.map(r => `<div class="row${!DEMO || r.watch ? " click" : ""}"${!DEMO || r.watch ? ` data-game="${r.game_id}" data-round="${r.round}" title="Watch this round"` : ""}><span>${r.watch ? '<b class="watch">Watch</b> ' : ""}${fmtDate(r.date)} · vs ${esc(r.opponent)} · map ${r.game} · R${r.round}</span><span class="ev">${r.t == null ? "buy" : (r.t < 0 ? "buy" : Math.round(r.t) + " s")} · ${r.won ? "won" : "lost"}</span></div>`).join("");
    const league = sel.league_share != null ? `<div class="row"><span class="sub">Other teams${state.agent ? ` with ${agentName(state.agent)}` : ""}, same spot</span><span class="ev"><b>${pct(sel.league_share, 1)}%</b> of ${sel.league_rounds} rounds</span></div>` : "";
    detail = `<div class="pane"><h4>Spot ${list.indexOf(sel) + 1} · evidence</h4>
      <div class="ev" style="margin-bottom:6px"><b>${sel.rounds}</b> of <b>${s.rounds}</b> ${sideLabel} rounds · ${pct(sel.rounds, s.rounds)}% · ${s.maps} maps</div>
      <div class="row"><span class="sub">Abilities</span><span class="ev">${sel.abilities.map(a => `${esc(a.name)} ${a.rounds}`).join(" · ")}</span></div>
      <div class="row"><span class="sub">Placed by</span><span class="ev">${sel.players.map(p => `${esc(p.name)} ${p.rounds}`).join(" · ")}</span></div>
      <div class="row"><span class="sub">In the buy phase</span><span class="ev"><b>${sel.buy_phase}</b>/${sel.casts} casts</span></div>
      ${league}
      <div class="row"><span class="sub">Rounds won when set</span><span class="ev">${pct(sel.round_win_rate, 1)}%</span></div>
      <div class="refs">${refs}</div></div>`;
  }
  const empty = !list.length ? `<div class="empty">No spot used in 3 or more rounds with these filters.</div>` : "";
  main.innerHTML = `<div class="bar"><span class="title">Utility</span>${mapSelect(pool)}${seg("side", SIDES, isUs() ? "self" : "")}
      ${seg("window", [["setup", "Buy phase + 0–15 s"], ["early", "15–40 s"], ["late", "40 s +"], ["postplant", "Post-plant"]], isUs() ? "self" : "")}
      ${seg("cats", [["placeable", "Placeables"], ["recon", "Recon"], ["smoke", "Smokes"], ["stall", "Stall"], ["flash", "Flashes"]], isUs() ? "self" : "")}
      <span class="sp"></span>${DEMO ? "" : `<a class="btn" id="export-csv" href="/api/setups.csv?${esc(setupQuery)}">Export CSV</a>`}</div>
    ${keys.length ? filterRow(keys, flt, played, s.maps, s.rounds) : ""}
    <div class="work"><div class="mapbox">${empty || mapSVG(o, setupLayer(o, list, col, list.indexOf(sel), 4, false, true), { avoid: setupCircles(o, list), label: `${cap(state.map)}, ${sideLabel} setups, ${list.length} spots`, interactive: true })}
      <div class="legend over">ring = share of ${sideLabel} rounds · tick = aim · dashed = under 4 rounds</div></div>
    <div class="side"><div class="pane"><h4>Repeated setups · ${cap(state.map)} ${sideLabel}</h4>${rows || '<div class="sub">none</div>'}
      <div class="ev" style="margin-top:8px">${s.casts} casts in ${s.rounds} rounds · ${fmtDate(s.first)} – ${fmtDate(s.last)}</div></div>${detail}</div></div>`;
  bindControls(main);
  main.querySelectorAll("[data-i]").forEach(el => keyboardButton(el, () => setState({ sel: +el.dataset.i })));
  main.querySelectorAll("[data-game]").forEach(el => keyboardButton(el, () => openRound(el.dataset.game, +el.dataset.round)));
  const tip = $("#tip");
  main.querySelectorAll(".ring").forEach(el => {
    const x = list[+el.dataset.i];
    el.onmousemove = e => { tip.style.display = "block"; tip.style.left = e.clientX + 14 + "px"; tip.style.top = e.clientY + 14 + "px";
      tip.innerHTML = `<b>${x.rounds}/${s.rounds}</b> ${sideLabel} rounds<br>${esc(x.abilities.map(a => a.name).join(", "))}<br><span class="ev">${esc(x.players.map(p => p.name).join(", "))}</span>`; };
    el.onmouseleave = () => (tip.style.display = "none");
  });
}

async function viewOp(main) {
  const pool = await api("/api/pool", { team: state.team });
  if (!state.map && pool.maps.length) state.map = pool.maps[0].map;
  const played = (pool.maps.find(m => m.map === state.map) || { maps: 0 }).maps;
  const flt = await api("/api/filters", { team: state.team, map: state.map });
  const keys = ["weapon", "round_type", "agent", "player", "comp", "patch", "last"];
  dropUnknown(keys, flt, played);
  const [o, op] = await Promise.all([api(`/api/outline/${state.map}`), api("/api/operator", { team: state.team, map: state.map, side: state.side,
    ...Object.fromEntries(keys.map(k => [k, state[k]])) })]);
  const gun = state.weapon === "odin" ? "Odin" : "Operator";
  const one = state.agent || state.player;             // changes of holder mean nothing for a single holder
  const col = accent();
  const sideLabel = state.side === "defender" ? "defence" : "attack";
  const all = Object.values(op.holds).flatMap(w => w.holds);
  const max = Math.max(1, ...all.map(h => h.rounds));
  const spotMax = Math.max(4, ...(op.kill_spots || []).map(k => k.rounds));
  const mini = (k, label) => { const w = op.holds[k] || { rounds: 0, holds: [] };
    return `<div class="mini"><div class="k">${label} · ${w.rounds} rounds</div>${mapSVG(o, heatLayer(o, w.holds, col, max), { avoid: heatCircles(o, w.holds, max), label: `${cap(state.map)}, ${sideLabel} ${gun} holds, ${label}, ${w.rounds} rounds` })}</div>`; };
  const bars = op.by_player.slice(0, 5).map(([n, c]) => `<div class="b"><span>${esc(n)}</span><span class="t"><i style="width:${pct(c, op.rounds_with)}%;background:${col}"></i></span><span class="ev"><b>${c}</b>/${op.rounds_with}</span></div>`).join("");
  const agents = (op.by_agent || []).slice(0, 4).map(([a, c]) => `${esc(agentName(a))} <b>${c}</b>`).join(" · ");
  const types = ["pistol", "eco", "half", "full"].filter(t => op.by_round_type[t]).map(t => { const v = op.by_round_type[t];
    return `<div class="row"><span class="sub">${cap(t)} rounds</span><span class="ev"><b>${v.with}</b>/${v.of} · ${pct(v.with, v.of)}%</span></div>`; }).join("");
  const fw = f => f == null ? "" : f >= 0.45 ? "forward" : f >= 0.25 ? "mid" : "back";
  const early = (op.holds["0-20"] || { holds: [] }).holds.slice(0, 4).map((h, i) => `<div class="row"><span class="nm">Hold ${i + 1} <span class="sub">· ${fw(h.forward)}</span></span>${chip(h.rounds, op.rounds_with, isUs() ? "self" : "opp")}</div>`).join("");
  main.innerHTML = `<div class="bar"><span class="title">Operator</span>${mapSelect(pool)}${seg("side", SIDES, isUs() ? "self" : "")}</div>
    ${filterRow(keys, flt, played, op.maps, op.rounds)}
    <div class="work"><div class="minis">${mini("0-20", "0–20 s")}${mini("20-40", "20–40 s")}${mini("40+", "40 s +, pre-plant")}
      <div class="mini"><div class="k">${gun} kills · ${op.kills ? op.kills.length : op.kill_count}</div>${mapSVG(o, op.kills ? killLayer(o, op.kills, col) : heatLayer(o, op.kill_spots, col, spotMax), { avoid: op.kills ? circles(o, op.kills, () => 8) : heatCircles(o, op.kill_spots, spotMax), label: `${cap(state.map)}, ${sideLabel} ${gun} kills, ${op.kills ? op.kills.length : op.kill_count} kills` })}</div></div>
    <div class="side"><div class="pane"><h4>Who carries it</h4><div class="ev" style="margin-bottom:10px">${gun} in <b>${op.rounds_with}</b> of <b>${op.rounds}</b> ${sideLabel} rounds · ${pct(op.rounds_with, op.rounds)}%</div><div class="bars">${bars || '<span class="sub">not carried in these rounds</span>'}</div>
      ${agents ? `<div class="ev" style="margin-top:10px">as ${agents}</div>` : ""}
      <div class="ev" style="margin-top:${agents ? 4 : 10}px">${one ? "" : `${op.switches} change${op.switches === 1 ? "" : "s"} of holder between rounds · `}${op.mid_round_pickups} mid-round pick-up${op.mid_round_pickups === 1 ? "" : "s"}</div></div>
      <div class="pane"><h4>By round type</h4>${types}</div>
      <div class="pane"><h4>Early holds · first 20 s</h4>${early || '<span class="sub">no data</span>'}<div class="ev" style="margin-top:8px">forward / mid / back = how far toward the enemy spawn</div></div></div></div>`;
  bindControls(main);
}

function markerLayer(o, pts, color, aim) {
  const F = o._f || (o._f = frameOf(o));
  const u = F.unit;
  return pts.map(p => {
    const [x, y] = F.P(p[0], p[1]);
    let tick = "";
    if (aim != null) { const a = F.A(aim); tick = `<line x1="${x}" y1="${y}" x2="${x + Math.cos(a) * 150 * u}" y2="${y + Math.sin(a) * 150 * u}" stroke="${color}" stroke-width="${10 * u}" stroke-linecap="round"/>`; }
    return `<circle cx="${x}" cy="${y}" r="${80 * u}" fill="${color}" fill-opacity=".35" stroke="${color}" stroke-width="${9 * u}"/><circle cx="${x}" cy="${y}" r="${18 * u}" fill="${color}"/>${tick}`;
  }).join("");
}
function sideBars(f, col) {
  const r = f.rates || { def: f.n / f.of, atk: 0 };
  const bar = (x, v, op, lab) => `<rect x="${x}" y="${96 - v * 80}" width="40" height="${v * 80}" fill="${col}" fill-opacity="${op}"/>
    <text x="${x + 20}" y="${90 - v * 80}" text-anchor="middle" ${MONO} font-size="12" fill="#E4E9ED">${Math.round(v * 100)}%</text>
    <text x="${x + 20}" y="111" text-anchor="middle" ${MONO} font-size="11" fill="#8B98A3">${lab}</text>`;
  return `<svg aria-hidden="true" viewBox="0 0 150 116"><line x1="10" y1="96" x2="140" y2="96" stroke="#33414C"/>${bar(24, r.def, 1, "DEF")}${bar(86, r.atk, 0.5, "ATK")}</svg>`;
}
function statBox(f, col) {
  return `<svg aria-hidden="true" viewBox="0 0 150 116"><text x="75" y="62" text-anchor="middle" ${MONO} font-size="30" font-weight="600" fill="${col}">${f.n}/${f.of}</text>
    <text x="75" y="88" text-anchor="middle" ${MONO} font-size="12" fill="#8B98A3">rounds</text></svg>`;
}

async function viewFind(main) {
  const pool = await api("/api/pool", { team: state.team });
  if (!state.map && pool.maps.length) state.map = pool.maps[0].map;
  const [o, fd] = await Promise.all([api(`/api/outline/${state.map}`), api("/api/findings", { team: state.team, map: state.map })]);
  const col = accent(), self = isUs();
  const cards = fd.findings.map(f => {
    const vis = f.points && f.points.length ? mapSVG(o, markerLayer(o, f.points, col, f.aim), { pad: 40, avoid: circles(o, f.points.map(p => ({ x: p[0], y: p[1] })), () => 85), label: `${cap(state.map)}, ${f.title}` }) : f.kind === "side" ? sideBars(f, col) : statBox(f, col);
    const label = self ? "An opponent's plan" : "Counter";
    const thin = f.of < 20 ? ` <span class="chip low">small sample</span>` : "";
    return `<div class="finding ${self ? "self" : ""}"><div><div class="s"><b>${esc(f.title)}</b></div>
      <div style="margin-top:6px;font-size:14px;color:#C9D1D7">${esc(f.text)}</div>
      <div class="ev" style="margin-top:6px"><b>${f.n}</b> of <b>${f.of}</b>${thin}</div>
      <div class="c"><b>${label}:</b> ${esc(f.counter)}</div></div>${vis}</div>`;
  }).join("");
  const sites = fd.sites.length ? `sites ${fd.sites.map(s => s.id).join(", ")} estimated from plant spots, lettered left to right` : "";
  main.innerHTML = `<div class="bar"><span class="title">${self ? "Self-scout findings" : "Findings"} · ${esc(pool.team)}</span>${mapSelect(pool)}<span class="sp"></span>
      <span class="ev">${esc(sites)}</span><button type="button" class="btn" id="tocard">Print card</button></div>
    <div style="display:flex;flex-direction:column;gap:12px;max-width:1100px">${cards || '<div class="empty">Not enough rounds on this map for findings.</div>'}</div>`;
  bindControls(main);
  main.querySelector("#tocard").onclick = () => setState({ view: "card" });
}

async function viewCard(main) {
  const pool = await api("/api/pool", { team: state.team });
  if (!state.map && pool.maps.length) state.map = pool.maps[0].map;
  const q = { team: state.team, map: state.map };
  const [o, fd, sd, sa, op] = await Promise.all([
    api(`/api/outline/${state.map}`), api("/api/findings", q),
    api("/api/setups", { ...q, side: "defender", window: "setup", cats: "placeable,recon,smoke", baseline: false }),
    api("/api/setups", { ...q, side: "attacker", window: "setup", cats: "placeable,recon,smoke", baseline: false }),
    api("/api/operator", { ...q, side: "defender" }),
  ]);
  const ink = isUs() ? "#1F6FA8" : "#C2571F";
  const m = pool.maps.find(x => x.map === state.map) || { maps: 0, wins: 0 };
  const h = (op.holds["0-20"] || { holds: [] }).holds;
  const hMax = Math.max(1, ...h.map(x => x.rounds));
  const list = fd.findings.slice(0, 6).map(f => `<li>${esc(f.title)} · <span class="ev"><b>${f.n}/${f.of}</b></span><div class="ev" style="font-size:12px">${esc(f.counter)}</div></li>`).join("");
  const top = (s) => s.setups.slice(0, 4).map((x, i) => `<li>${esc(x.abilities.slice(0, 2).map(a => a.name).join(" + "))} · <span class="ev"><b>${x.rounds}/${s.rounds}</b></span></li>`).join("");
  main.innerHTML = `<div class="bar noprint"><span class="title">Print card</span>${mapSelect(pool)}<span class="sp"></span><button type="button" class="btn" id="doprint">Print</button></div>
    <div class="paper" id="card"><h5>${esc(pool.team)} · ${cap(state.map)} · scouting card</h5>
      <div class="pm">${m.maps} maps (${m.wins}–${m.maps - m.wins}) · ${sd.rounds} defence and ${sa.rounds} attack rounds · ${fmtDate(sd.first)} – ${fmtDate(sd.last)} · numbers are rounds seen / rounds played</div>
      <div class="cols">
        <div class="pc"><div class="k">Defence setups</div>${mapSVG(o, setupLayer(o, sd.setups.slice(0, 4), ink, -1, 0, true), { paper: true, avoid: setupCircles(o, sd.setups.slice(0, 4)), label: `${cap(state.map)}, defence setups, ${Math.min(4, sd.setups.length)} spots` })}<ol>${top(sd)}</ol></div>
        <div class="pc"><div class="k">Attack setups</div>${mapSVG(o, setupLayer(o, sa.setups.slice(0, 4), ink, -1, 0, true), { paper: true, avoid: setupCircles(o, sa.setups.slice(0, 4)), label: `${cap(state.map)}, attack setups, ${Math.min(4, sa.setups.length)} spots` })}<ol>${top(sa)}</ol></div>
        <div class="pc"><div class="k">Operator on defence · first 20 s</div>${op.rounds_with >= 3 ? mapSVG(o, heatLayer(o, h, ink, hMax), { paper: true, avoid: heatCircles(o, h, hMax), label: `${cap(state.map)}, defence Operator holds, first 20 seconds` }) : mapSVG(o, "", { paper: true, label: `${cap(state.map)}, no Operator holds mapped` }) + '<div class="ev">Too few Operator rounds to map where it is held.</div>'}
          <div class="ev" style="margin-top:6px">Operator in <b>${op.rounds_with}/${op.rounds}</b> defence rounds${op.by_player.length ? " · " + esc(op.by_player.slice(0, 2).map(([n, c]) => `${n} ${c}`).join(", ")) : ""}</div></div>
      </div>
      <div class="pc" style="margin-top:18px"><div class="k">What to prepare</div><ol class="two">${list}</ol></div>
    </div>`;
  bindControls(main);
  main.querySelector("#doprint").onclick = () => window.print();
}

/* ---------------- round viewer ---------------- */
let viewer = null;
let viewerRequest = 0;
function closeRound() {
  viewerRequest++;
  if (!viewer) return;
  cancelAnimationFrame(viewer.raf);
  viewer.el.remove();
  document.removeEventListener("keydown", viewer.key);
  document.removeEventListener("focusin", viewer.focus);
  const opener = viewer.opener;
  viewer = null;
  if (opener && opener.isConnected) opener.focus();
}
async function openRound(game, round) {
  const opener = viewer ? viewer.opener : document.activeElement;
  closeRound();
  const request = viewerRequest;
  const r = await api("/api/round", { game, round });
  const o = await api(`/api/outline/${r.game.map}`);
  if (request !== viewerRequest) return;
  const F = o._f || (o._f = frameOf(o));
  const u = F.unit;
  const mine = r.teams.find(t => t.team_id === state.team) || r.teams[0];
  const other = r.teams.find(t => t !== mine) || {};
  const col = accent(), grey = "#9AA6AF";
  const pl = Object.fromEntries(r.players.map(p => [p.id, p]));
  const colorOf = pid => ((pl[pid] || {}).team_id === mine.team_id ? col : grey);
  const tracks = Object.entries(r.tracks);
  const deaths = Object.fromEntries(r.kills.map(k => [k.victim, k]));
  let t0 = Math.max(-20, Math.min(...tracks.map(([, tr]) => tr[0][0])));
  const t1 = Math.max(...tracks.map(([, tr]) => tr[tr.length - 1][0]));
  const at = (tr, t) => {
    if (t <= tr[0][0]) return tr[0];
    for (let i = 1; i < tr.length; i++) if (tr[i][0] >= t) {
      const a = tr[i - 1], b = tr[i], f = (t - a[0]) / Math.max(1e-6, b[0] - a[0]);
      return [t, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f];
    }
    return tr[tr.length - 1];
  };
  const fmt = t => (t < 0 ? `buy ${Math.round(-t)} s left` : `${t.toFixed(0)} s`);
  const events = [
    ...r.casts.map(c => ({ t: c.t, html: `<b style="color:${colorOf(c.player)}">${esc((pl[c.player] || {}).name)}</b> ${esc(c.name)}` })),
    ...r.kills.map(k => ({ t: k.t, html: `<b style="color:${colorOf(k.killer)}">${esc((pl[k.killer] || {}).name)}</b> killed <b style="color:${colorOf(k.victim)}">${esc((pl[k.victim] || {}).name)}</b> <span class="ev">${esc(k.weapon || "")}</span>` })),
    ...(r.plant ? [{ t: r.plant.t, html: "<b>Spike planted</b>" }] : []),
  ].filter(e => e.t != null).sort((a, b) => a.t - b.t);
  const roster = tm => r.players.filter(p => p.team_id === tm.team_id).map(p => `<div class="row"><span><b style="color:${colorOf(p.id)}">●</b> ${esc(p.name)}</span><span class="ev">${cap(p.agent || "")}${(tm.op_holders || []).includes(p.id) ? " · Operator" : ""}</span></div>`).join("");
  const el = document.createElement("div");
  el.className = "viewer";
  el.innerHTML = `<div class="vbox" role="dialog" aria-modal="true" aria-labelledby="vtitle">
    <div class="bar"><span class="title" id="vtitle">${esc(mine.team)} vs ${esc(other.team || "")} · ${cap(r.game.map)} · round ${r.round}</span>
      <span class="ev">${fmtDate(r.game.started_at)} · map ${r.game.game_number} · ${esc(mine.team)} ${mine.side === "defender" ? "defending" : "attacking"} · ${mine.won ? "won" : "lost"}</span><span class="sp"></span><button type="button" class="btn" id="vclose">Close</button></div>
    <div class="vbody"><div class="mapbox" id="vmap">${mapSVG(o, '<g id="dyn"></g>', { label: `${cap(r.game.map)}, round ${r.round} replay` })}</div>
      <div class="side"><div class="pane"><h4>${esc(mine.team)}</h4>${roster(mine)}</div><div class="pane"><h4>${esc(other.team || "")}</h4>${roster(other)}</div>
      <div class="pane"><h4>Events</h4><div class="refs" id="vev">${events.map((e, i) => `<div class="row click" data-t="${e.t}"><span>${e.html}</span><span class="ev">${fmt(e.t)}</span></div>`).join("")}</div></div></div></div>
    <div class="vctl"><button type="button" class="btn" id="vplay">Pause</button><input type="range" id="vslider" aria-label="Round time" min="${t0}" max="${t1}" step="0.1" value="${t0}"><span class="ev" id="vtime"></span>
      <div class="seg" id="vspeed" role="group" aria-label="Playback speed"><button type="button" data-s="1" aria-pressed="false">1×</button><button type="button" data-s="2" class="on" aria-pressed="true">2×</button><button type="button" data-s="4" aria-pressed="false">4×</button></div><span class="ev">←/→ 1 s · Shift+←/→ event</span></div></div>`;
  document.body.appendChild(el);
  const dyn = el.querySelector("#dyn"), slider = el.querySelector("#vslider"), tlab = el.querySelector("#vtime");
  const state2 = { t: t0, playing: true, speed: 2, last: performance.now() };
  function draw(t) {
    let g = "";
    if (r.plant && t >= r.plant.t) { const [x, y] = F.P(r.plant.x, r.plant.y); g += `<rect x="${x - 16 * u}" y="${y - 16 * u}" width="${32 * u}" height="${32 * u}" fill="#E4E9ED" transform="rotate(45 ${x} ${y})"/>`; }
    for (const c of r.casts) if (c.t <= t && t < c.t + 4) {
      const [x, y] = F.P(c.x, c.y), cc = colorOf(c.player);
      let tick = "";
      if (c.dx != null) { const a = F.A((Math.atan2(c.dy, c.dx) * 180) / Math.PI); tick = `<line x1="${x}" y1="${y}" x2="${x + Math.cos(a) * 60 * u}" y2="${y + Math.sin(a) * 60 * u}" stroke="${cc}" stroke-width="${3 * u}"/>`; }
      g += `${tick}<rect x="${x - 9 * u}" y="${y - 9 * u}" width="${18 * u}" height="${18 * u}" fill="none" stroke="${cc}" stroke-width="${3 * u}" transform="rotate(45 ${x} ${y})"/><text x="${x + 16 * u}" y="${y - 12 * u}" ${MONO} font-size="${17 * u}" fill="${cc}">${esc(c.name)}</text>`;
    }
    for (const k of r.kills) if (k.t <= t && t < k.t + 1.5 && k.kx != null && k.vx != null) {
      const [ax, ay] = F.P(k.kx, k.ky), [bx, by] = F.P(k.vx, k.vy);
      g += `<line x1="${ax}" y1="${ay}" x2="${bx}" y2="${by}" stroke="#E4E9ED" stroke-opacity=".6" stroke-width="${2 * u}" stroke-dasharray="${6 * u} ${5 * u}"/>`;
    }
    for (const [pid, tr] of tracks) {
      const d = deaths[pid], cc = colorOf(pid);
      if (d && t >= d.t) {
        const p = d.vx != null ? [d.vx, d.vy] : at(tr, d.t).slice(1);
        const [x, y] = F.P(p[0], p[1]), w = 10 * u;
        g += `<path d="M${x - w},${y - w} L${x + w},${y + w} M${x + w},${y - w} L${x - w},${y + w}" stroke="${cc}" stroke-opacity=".7" stroke-width="${4 * u}"/>`;
        continue;
      }
      const [, px, py] = at(tr, t), [x, y] = F.P(px, py);
      g += `<circle cx="${x}" cy="${y}" r="${15 * u}" fill="${cc}" stroke="#0E1317" stroke-width="${3 * u}"/><text x="${x}" y="${y - 22 * u}" text-anchor="middle" ${MONO} font-size="${17 * u}" fill="#E4E9ED">${esc((pl[pid] || {}).name || "")}</text>`;
    }
    dyn.innerHTML = g;
    slider.value = t;
    tlab.textContent = fmt(t);
  }
  function loop(now) {
    if (state2.playing) {
      const dt = Math.min(0.1, (now - state2.last) / 1000);   // a hidden tab pauses frames: never jump ahead
      state2.t = Math.min(t1, state2.t + dt * state2.speed);
      if (state2.t >= t1) { state2.playing = false; el.querySelector("#vplay").textContent = "Play"; }
      draw(state2.t);
    }
    state2.last = now;
    viewer.raf = requestAnimationFrame(loop);
  }
  const key = e => {
    if (e.key === "Escape") { e.preventDefault(); closeRound(); return; }
    if (e.key === "Tab") {
      const focusable = [...el.querySelectorAll('button:not([disabled]), input:not([disabled]), [role="button"][tabindex="0"]')];
      const first = focusable[0], last = focusable[focusable.length - 1];
      if (e.shiftKey && (document.activeElement === first || !el.contains(document.activeElement))) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && (document.activeElement === last || !el.contains(document.activeElement))) { e.preventDefault(); first.focus(); }
    }
    if (e.key === " " && !e.target.closest?.('button, input, select, textarea, a[href], [role="button"]')) { e.preventDefault(); el.querySelector("#vplay").click(); }
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
      e.preventDefault();
      const dir = e.key === "ArrowLeft" ? -1 : 1;
      const event = e.shiftKey ? (dir < 0 ? [...events].reverse().find(x => x.t < state2.t) : events.find(x => x.t > state2.t)) : null;
      const t = e.shiftKey ? (event ? event.t : state2.t) : state2.t + dir;
      state2.t = Math.max(t0, Math.min(t1, t));
      state2.playing = false; el.querySelector("#vplay").textContent = "Play"; draw(state2.t);
    }
  };
  const focus = e => { if (!el.contains(e.target)) el.querySelector("#vclose").focus(); };
  viewer = { el, raf: 0, key, focus, opener };
  document.addEventListener("keydown", key);
  document.addEventListener("focusin", focus);
  el.querySelector("#vclose").onclick = closeRound;
  el.onclick = e => { if (e.target === el) closeRound(); };
  el.querySelector("#vplay").onclick = () => {
    if (state2.t >= t1) state2.t = t0;
    state2.playing = !state2.playing;
    el.querySelector("#vplay").textContent = state2.playing ? "Pause" : "Play";
  };
  slider.oninput = () => { state2.t = +slider.value; state2.playing = false; el.querySelector("#vplay").textContent = "Play"; draw(state2.t); };
  el.querySelectorAll("#vspeed button").forEach(sp => sp.onclick = () => {
    state2.speed = +sp.dataset.s;
    el.querySelectorAll("#vspeed button").forEach(x => { x.classList.toggle("on", x === sp); x.setAttribute("aria-pressed", x === sp); });
  });
  el.querySelectorAll("#vev [data-t]").forEach(row => keyboardButton(row, () => {
    state2.t = Math.max(t0, +row.dataset.t - 2); state2.playing = true; el.querySelector("#vplay").textContent = "Pause";
    draw(state2.t);
  }));
  draw(t0);
  viewer.raf = requestAnimationFrame(loop);
  el.querySelector("#vclose").focus();
}

const VIEWS = { prep: viewPrep, util: viewUtil, op: viewOp, find: viewFind, card: viewCard };
let seq = 0;
function focusKey(el) {
  if (!el) return "";
  if (el.dataset.k) return `${el.tagName}:${el.dataset.k}:${el.dataset.v || ""}`;
  if (el.dataset.i != null) return `${el.classList.contains("ring") ? "ring" : "row"}:${el.dataset.i}`;
  if (el.dataset.map) return `${el.tagName}:${el.dataset.map}`;
  return el.id ? `id:${el.id}` : "other";
}
async function render() {
  document.querySelectorAll(".nav [data-view]").forEach(a => {
    a.classList.toggle("on", a.dataset.view === state.view);
    if (a.dataset.view === state.view) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  document.body.classList.toggle("self", isUs());
  const main = $("#main");
  const focused = main.contains(document.activeElement) ? document.activeElement : null;
  const focusId = focusKey(focused);
  const my = ++seq;
  main.classList.add("loading");
  if (!main.firstElementChild) main.innerHTML = '<div class="empty">Loading…</div>';
  try {
    const tmp = document.createElement("div");
    tmp.className = "main-inner";
    await (VIEWS[state.view] || viewPrep)(tmp);
    if (my !== seq) return;
    const restoreFocus = focused && document.activeElement === focused && focusId;
    main.replaceChildren(...tmp.childNodes);
    main.style.display = "flex";
    main.style.flexDirection = "column";
    main.style.gap = "14px";
    if (restoreFocus) {
      const target = [...main.querySelectorAll("[data-k], [data-i], [data-map], [id]")].find(el => focusKey(el) === focusId)
        || main.querySelector('select, button, a[href], [role="button"][tabindex="0"]');
      target?.focus();
    }
  } catch (e) {
    main.innerHTML = `<div class="empty">Could not load: ${esc(e)}</div>`;
  } finally {
    if (my === seq) main.classList.remove("loading");
  }
}

async function init() {
  TEAMS = await api("/api/teams");
  const us = TEAMS.filter(t => US.includes(t.name)), rest = TEAMS.filter(t => !US.includes(t.name));
  const opt = t => `<option value="${t.id}">${esc(t.name)} · ${t.maps}</option>`;
  $("#team").innerHTML = `<optgroup label="Opponents">${rest.map(opt).join("")}</optgroup><optgroup label="Self-scout">${us.map(opt).join("")}</optgroup>`;
  if (!state.team) state.team = (rest.find(t => t.name === "Sentinels") || rest[0] || {}).id || "";
  $("#team").value = state.team;
  $("#team").onchange = e => setState({ team: e.target.value, map: "", sel: 0, ...Object.fromEntries(FILTER_KEYS.map(k => [k, ""])) });
  document.querySelectorAll(".nav [data-view]").forEach(a => a.onclick = () => setState({ view: a.dataset.view, sel: 0 }));
  const about = $("#about");
  if (DEMO) $("#aboutdata").textContent = "This demo keeps nothing about you.";
  $("#aboutbtn").onclick = () => about.showModal();
  about.onclick = e => { if (e.target === about) about.close(); };   // a click beside the box
  window.addEventListener("hashchange", () => {
    Object.assign(state, Object.fromEntries(new URLSearchParams(location.hash.slice(1))));
    state.sel = +state.sel || 0;
    $("#team").value = state.team;
    render();
  });
  render();
}
init().catch(e => { $("#main").innerHTML = `<div class="empty">Could not load: ${esc(e)}</div>`; });
