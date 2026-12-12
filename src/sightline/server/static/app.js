// Sightline board: one small module, no build step. State lives in the URL hash.
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const pct = (a, b) => (b ? Math.round((100 * a) / b) : 0);
const cap = s => (s ? s.charAt(0).toUpperCase() + s.slice(1) : "");
const OPP = "#F0A04B", SELF = "#4DA8E8";
const US = ["Cloud9", "Cloud9 GC"];

const state = Object.assign(
  { view: "prep", team: "", map: "", side: "defender", window: "setup", cats: "placeable", round_type: "", player: "", sel: 0 },
  Object.fromEntries(new URLSearchParams(location.hash.slice(1)))
);
state.sel = +state.sel || 0;
const cache = new Map();
let TEAMS = [];

async function api(path, params = {}) {
  const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== "" && v != null)).toString();
  const key = path + "?" + q;
  if (!cache.has(key)) cache.set(key, fetch(key).then(r => (r.ok ? r.json() : r.json().then(e => Promise.reject(e.detail || r.statusText)))));
  return cache.get(key);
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
function mapSVG(o, layers = "", { paper = false, pad = 26 } = {}) {
  const F = o._f || (o._f = frameOf(o));
  const [x0, y0, x1, y1] = F.bb;
  return `<svg viewBox="${x0 - pad} ${y0 - pad} ${x1 - x0 + 2 * pad} ${y1 - y0 + 2 * pad}" xmlns="http://www.w3.org/2000/svg">
    <path d="${o.paths.join(" ")}" fill="${paper ? "#E4DFD4" : "var(--map-fill)"}" fill-rule="evenodd" stroke="${paper ? "#9AA0A3" : "var(--map-edge)"}" stroke-width="${2.2 * F.unit}" stroke-linejoin="round"/>
    ${layers}</svg>`;
}
const MONO = `font-family="IBM Plex Mono, ui-monospace, monospace"`;

function setupLayer(o, list, color, selIdx = -1, labels = 4) {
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
  list.forEach(s => { const [cx, cy] = F.P(s.x, s.y); const r = (14 + 46 * Math.min(1, s.share)) * u; placed.push([cx - r, cy - r, 2 * r, 2 * r]); });
  return list.map((s, i) => {
    const [cx, cy] = F.P(s.x, s.y);
    const r = (14 + 46 * Math.min(1, s.share)) * u;
    const dash = s.rounds < 4 ? ` stroke-dasharray="${5 * u} ${4 * u}"` : "";
    let tick = "";
    if (s.aim != null) {
      const a = F.A(s.aim), len = r + 26 * u;
      tick = `<line x1="${cx}" y1="${cy}" x2="${cx + Math.cos(a) * len}" y2="${cy + Math.sin(a) * len}" stroke="${color}" stroke-width="${3 * u}" stroke-linecap="round"/>`;
    }
    const pts = i === selIdx ? s.points.map(p => { const [px, py] = F.P(p[0], p[1]); return `<circle cx="${px}" cy="${py}" r="${3 * u}" fill="${color}" fill-opacity=".6"/>`; }).join("") : "";
    const name = s.abilities.filter(a => a.rounds >= 0.3 * s.abilities[0].rounds).slice(0, 2).map(a => a.name).join(" + ");
    let lab = "";
    if (i < labels && s.rounds >= 4) {
      const w = (name.length + 9) * 13.4 * u, h = 34 * u;
      const [lx, ly] = place(cx, cy, r, w, h);
      const ax = lx > cx ? lx : lx + w;
      const lead = Math.abs(ly + h / 2 - cy) > 1 ? `<line x1="${cx + (lx > cx ? r : -r)}" y1="${cy}" x2="${ax}" y2="${ly + h / 2}" stroke="#5E6B75" stroke-width="${1.2 * u}"/>` : "";
      lab = `${lead}<g ${MONO} font-size="${22 * u}"><rect x="${lx}" y="${ly}" width="${w}" height="${h}" rx="${4 * u}" fill="#0E1317" fill-opacity=".92" stroke="#33414C" stroke-width="${u}"/><text x="${lx + 8 * u}" y="${ly + 24 * u}" fill="#E4E9ED">${esc(name)} <tspan fill="${color}">${s.rounds}/${Math.round(s.rounds / s.share)}</tspan></text></g>`;
    }
    return `<g class="ring${i === selIdx ? " sel" : ""}" data-i="${i}">${pts}
      <circle class="r" cx="${cx}" cy="${cy}" r="${r}" fill="${color}" fill-opacity="${(0.1 + 0.35 * Math.min(1, s.share)).toFixed(2)}" stroke="${color}" stroke-width="${2.4 * u}"${dash}/>
      ${tick}<text x="${cx}" y="${cy + 7 * u}" text-anchor="middle" ${MONO} font-size="${20 * u}" font-weight="600" fill="#0E1317">${i + 1}</text>${lab}</g>`;
  }).join("");
}
function heatLayer(o, holds, color, max) {
  const F = o._f || (o._f = frameOf(o));
  const u = F.unit;
  return holds.map(h => {
    const [cx, cy] = F.P(h.x, h.y);
    const a = Math.max(0.18, h.rounds / max);
    return `<circle cx="${cx}" cy="${cy}" r="${(16 + 36 * a) * u}" fill="${color}" fill-opacity="${(0.16 + 0.45 * a).toFixed(2)}"/><circle cx="${cx}" cy="${cy}" r="${(6 + 8 * a) * u}" fill="${color}" fill-opacity="${(0.55 + 0.45 * a).toFixed(2)}"/>`;
  }).join("");
}
function killLayer(o, kills, color) {
  const F = o._f || (o._f = frameOf(o));
  const u = 6 * F.unit;
  return kills.map(k => { const [x, y] = F.P(k.x, k.y); return `<path d="M${x - u},${y - u} L${x + u},${y + u} M${x + u},${y - u} L${x - u},${y + u}" stroke="${color}" stroke-width="${2.6 * F.unit}" stroke-linecap="round"/>`; }).join("");
}

/* ---------------- shared bits ---------------- */
const seg = (key, opts, cls = "") => `<div class="seg ${cls}">${opts.map(([v, l]) => `<span data-k="${key}" data-v="${v}" class="${state[key] === v ? "on" : ""}">${l}</span>`).join("")}</div>`;
const SIDES = [["defender", "Defence"], ["attacker", "Attack"]];
function mapSelect(pool) {
  return `<select data-k="map">${pool.maps.map(m => `<option value="${m.map}" ${m.map === state.map ? "selected" : ""}>${cap(m.map)} · ${m.maps}</option>`).join("")}</select>`;
}
function roundSelect() {
  const o = [["", "All buys"], ["pistol", "Pistol"], ["eco", "Eco"], ["half", "Half buy"], ["full", "Full buy"]];
  return `<select data-k="round_type">${o.map(([v, l]) => `<option value="${v}" ${state.round_type === v ? "selected" : ""}>${l}</option>`).join("")}</select>`;
}
function bindControls(root) {
  root.querySelectorAll(".seg span[data-k]").forEach(el => el.onclick = () => setState({ [el.dataset.k]: el.dataset.v, sel: 0 }));
  root.querySelectorAll("select[data-k]").forEach(el => el.onchange = () => setState({ [el.dataset.k]: el.value, sel: 0 }));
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
      return `<tr class="click ${map === state.map ? "hl" : ""}" data-map="${map}" style="cursor:pointer"><td>${cap(map)}</td>${tcell}${ucell}<td>${thin}</td></tr>`;
    }).join("");
  const total = pool.maps.reduce((a, m) => a + m.maps, 0);
  const vsSel = isUs() ? "" : `<select id="vs"><option value="">No comparison</option>${usList.map(t => `<option value="${t.id}" ${t.id === vs ? "selected" : ""}>Compare with ${esc(t.name)}</option>`).join("")}</select>`;
  const head = `<tr><th>Map</th><th class="n">Maps</th><th class="n">W–L</th><th class="n">Defence rounds</th><th class="n">Attack rounds</th>
    ${ours ? `<th class="n">${esc(ours.team)} W–L</th><th class="n">${esc(ours.team)} rounds won</th><th class="n">Our edge</th>` : ""}<th>Data</th></tr>`;
  const top = pool.maps.slice(0, 3).map(m => `<div class="row click" data-map="${m.map}"><span class="nm">${cap(m.map)}</span><span class="chip ${isUs() ? "self" : "opp"}">${m.maps} maps · ${m.wins}–${m.maps - m.wins}</span></div>`).join("");
  main.innerHTML = `<div class="bar"><span class="title">Match prep · ${esc(pool.team)}</span>${vsSel}<span class="sp"></span><span class="ev"><b>${total}</b> maps in the data</span></div>
    <div class="work"><div class="pane" style="padding:0;align-self:start;overflow:auto"><table class="t">${head}${rows}</table></div>
    <div class="side"><div class="pane"><h4>Most played</h4>${top}</div>
    <div class="pane"><h4>How to read it</h4><div class="sub" style="font-size:13px;color:#C9D1D7">Pick a map to open its utility board. "Our edge" is our share of rounds won on the map minus theirs, in points; it is grey when either side has fewer than 3 maps there. Maps with fewer than 4 games are thin samples: read their patterns as hints, not habits.</div></div></div></div>`;
  main.querySelectorAll("[data-map]").forEach(el => el.onclick = () => setState({ map: el.dataset.map, view: "util", sel: 0 }));
  const vsel = main.querySelector("#vs");
  if (vsel) vsel.onchange = () => setState({ vs: vsel.value });
}

async function viewUtil(main) {
  const pool = await api("/api/pool", { team: state.team });
  if (!state.map && pool.maps.length) state.map = pool.maps[0].map;
  const [o, s, flt] = await Promise.all([
    api(`/api/outline/${state.map}`),
    api("/api/setups", { team: state.team, map: state.map, side: state.side, window: state.window, cats: state.cats, round_type: state.round_type, player: state.player }),
    api("/api/filters", { team: state.team, map: state.map }),
  ]);
  const col = accent();
  const list = s.setups;
  const sel = list[state.sel] || list[0];
  const sideLabel = state.side === "defender" ? "defence" : "attack";
  const players = `<select data-k="player"><option value="">All players</option>${flt.players.map(p => `<option value="${p.id}" ${p.id === state.player ? "selected" : ""}>${esc(p.name)} · ${p.agents.map(cap).join(", ")}</option>`).join("")}</select>`;
  const rows = list.map((x, i) => `<div class="row click ${x === sel ? "sel" : ""}" data-i="${i}"><div><div class="nm">${i + 1} · ${esc(x.abilities.filter(a => a.rounds >= 0.3 * x.abilities[0].rounds).slice(0, 2).map(a => a.name).join(" + "))}</div><div class="sub">${esc(x.players.slice(0, 2).map(p => p.name).join(", "))} ${liftTag(x)}</div></div>${chip(x.rounds, s.rounds, isUs() ? "self" : "opp")}</div>`).join("");
  let detail = "";
  if (sel) {
    const refs = sel.refs.map(r => `<div class="row"><span>${fmtDate(r.date)} · vs ${esc(r.opponent)} · map ${r.game} · R${r.round}</span><span class="ev">${r.t == null ? "buy" : (r.t < 0 ? "buy" : Math.round(r.t) + " s")} · ${r.won ? "won" : "lost"}</span></div>`).join("");
    const league = sel.league_share != null ? `<div class="row"><span class="sub">Other teams, same spot</span><span class="ev"><b>${pct(sel.league_share, 1)}%</b> of ${sel.league_rounds} rounds</span></div>` : "";
    detail = `<div class="pane"><h4>Spot ${list.indexOf(sel) + 1} · evidence</h4>
      <div class="ev" style="margin-bottom:6px"><b>${sel.rounds}</b> of <b>${s.rounds}</b> ${sideLabel} rounds · ${pct(sel.rounds, s.rounds)}% · ${s.maps} maps</div>
      <div class="row"><span class="sub">Abilities</span><span class="ev">${sel.abilities.map(a => `${esc(a.name)} ${a.rounds}`).join(" · ")}</span></div>
      <div class="row"><span class="sub">Placed by</span><span class="ev">${sel.players.map(p => `${esc(p.name)} ${p.rounds}`).join(" · ")}</span></div>
      <div class="row"><span class="sub">In the buy phase</span><span class="ev"><b>${sel.buy_phase}</b>/${sel.casts} casts</span></div>
      ${league}
      <div class="row"><span class="sub">Rounds won when set</span><span class="ev">${pct(sel.round_win_rate, 1)}%</span></div>
      <div class="refs">${refs}</div></div>`;
  }
  const empty = !list.length ? `<div class="empty">No ${state.cats} utility found for these filters.</div>` : "";
  main.innerHTML = `<div class="bar"><span class="title">Utility</span>${mapSelect(pool)}${seg("side", SIDES, isUs() ? "self" : "")}
      ${seg("window", [["setup", "Buy phase + 0–15 s"], ["early", "15–40 s"], ["late", "40 s +"], ["postplant", "Post-plant"]], isUs() ? "self" : "")}
      ${seg("cats", [["placeable", "Placeables"], ["recon", "Recon"], ["smoke", "Smokes"], ["stall", "Stall"], ["flash", "Flashes"]], isUs() ? "self" : "")}
      ${roundSelect()}${players}</div>
    <div class="work"><div class="mapbox">${empty || mapSVG(o, setupLayer(o, list, col, list.indexOf(sel)))}
      <div class="legend" style="position:absolute;left:16px;top:12px">ring = share of ${sideLabel} rounds · tick = aim · dashed = under 4 rounds</div></div>
    <div class="side"><div class="pane"><h4>Repeated setups · ${cap(state.map)} ${sideLabel}</h4>${rows || '<div class="sub">none</div>'}
      <div class="ev" style="margin-top:8px">${s.casts} casts in ${s.rounds} rounds · ${fmtDate(s.first)} – ${fmtDate(s.last)}</div></div>${detail}</div></div>`;
  bindControls(main);
  main.querySelectorAll("[data-i]").forEach(el => el.onclick = () => setState({ sel: +el.dataset.i }));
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
  const [o, op] = await Promise.all([api(`/api/outline/${state.map}`), api("/api/operator", { team: state.team, map: state.map, side: state.side, round_type: state.round_type })]);
  const col = accent();
  const sideLabel = state.side === "defender" ? "defence" : "attack";
  const all = Object.values(op.holds).flatMap(w => w.holds);
  const max = Math.max(1, ...all.map(h => h.rounds));
  const mini = (k, label) => { const w = op.holds[k] || { rounds: 0, holds: [] };
    return `<div class="mini"><div class="k">${label} · ${w.rounds} rounds</div>${mapSVG(o, heatLayer(o, w.holds, col, max))}</div>`; };
  const bars = op.by_player.slice(0, 5).map(([n, c]) => `<div class="b"><span>${esc(n)}</span><span class="t"><i style="width:${pct(c, op.rounds_with)}%;background:${col}"></i></span><span class="ev"><b>${c}</b>/${op.rounds_with}</span></div>`).join("");
  const types = ["pistol", "eco", "half", "full"].filter(t => op.by_round_type[t]).map(t => { const v = op.by_round_type[t];
    return `<div class="row"><span class="sub">${cap(t)} rounds</span><span class="ev"><b>${v.with}</b>/${v.of} · ${pct(v.with, v.of)}%</span></div>`; }).join("");
  const fw = f => f == null ? "" : f >= 0.45 ? "forward" : f >= 0.25 ? "mid" : "back";
  const early = (op.holds["0-20"] || { holds: [] }).holds.slice(0, 4).map((h, i) => `<div class="row"><span class="nm">Hold ${i + 1} <span class="sub">· ${fw(h.forward)}</span></span>${chip(h.rounds, op.rounds_with, isUs() ? "self" : "opp")}</div>`).join("");
  main.innerHTML = `<div class="bar"><span class="title">Operator</span>${mapSelect(pool)}${seg("side", SIDES, isUs() ? "self" : "")}${roundSelect()}<span class="sp"></span>
      <span class="ev">${op.rounds} ${sideLabel} rounds</span></div>
    <div class="work"><div class="minis">${mini("0-20", "0–20 s")}${mini("20-40", "20–40 s")}${mini("40+", "40 s +")}
      <div class="mini"><div class="k">Operator kills · ${op.kills.length}</div>${mapSVG(o, killLayer(o, op.kills, col))}</div></div>
    <div class="side"><div class="pane"><h4>Who carries it</h4><div class="ev" style="margin-bottom:10px">Operator in <b>${op.rounds_with}</b> of <b>${op.rounds}</b> ${sideLabel} rounds · ${pct(op.rounds_with, op.rounds)}%</div><div class="bars">${bars || '<span class="sub">never bought</span>'}</div>
      <div class="ev" style="margin-top:10px">${op.switches} hand-overs between rounds · ${op.mid_round_pickups} mid-round pick-ups</div></div>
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
  return `<svg viewBox="0 0 150 116"><line x1="10" y1="96" x2="140" y2="96" stroke="#33414C"/>${bar(24, r.def, 1, "DEF")}${bar(86, r.atk, 0.5, "ATK")}</svg>`;
}
function statBox(f, col) {
  return `<svg viewBox="0 0 150 116"><text x="75" y="62" text-anchor="middle" ${MONO} font-size="30" font-weight="600" fill="${col}">${f.n}/${f.of}</text>
    <text x="75" y="88" text-anchor="middle" ${MONO} font-size="12" fill="#8B98A3">rounds</text></svg>`;
}

async function viewFind(main) {
  const pool = await api("/api/pool", { team: state.team });
  if (!state.map && pool.maps.length) state.map = pool.maps[0].map;
  const [o, fd] = await Promise.all([api(`/api/outline/${state.map}`), api("/api/findings", { team: state.team, map: state.map })]);
  const col = accent(), self = isUs();
  const cards = fd.findings.map(f => {
    const vis = f.points && f.points.length ? mapSVG(o, markerLayer(o, f.points, col, f.aim), { pad: 40 }) : f.kind === "side" ? sideBars(f, col) : statBox(f, col);
    const label = self ? "An opponent would" : "Counter";
    const thin = f.of < 20 ? ` <span class="chip low">small sample</span>` : "";
    return `<div class="finding ${self ? "self" : ""}"><div><div class="s"><b>${esc(f.title)}</b></div>
      <div style="margin-top:6px;font-size:14px;color:#C9D1D7">${esc(f.text)}</div>
      <div class="ev" style="margin-top:6px"><b>${f.n}</b> of <b>${f.of}</b>${thin}</div>
      <div class="c"><b>${label}:</b> ${esc(f.counter)}</div></div>${vis}</div>`;
  }).join("");
  const sites = fd.sites.length ? `sites ${fd.sites.map(s => s.id).join(", ")} estimated from plant spots, west to east` : "";
  main.innerHTML = `<div class="bar"><span class="title">${self ? "Self-scout findings" : "Findings"} · ${esc(pool.team)}</span>${mapSelect(pool)}<span class="sp"></span>
      <span class="ev">${esc(sites)}</span><span class="btn" id="tocard">Print card</span></div>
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
  const list = fd.findings.slice(0, 6).map(f => `<li>${esc(f.title)} · <span class="ev"><b>${f.n}/${f.of}</b></span><div class="ev" style="font-size:12px">${esc(f.counter)}</div></li>`).join("");
  const top = (s) => s.setups.slice(0, 4).map((x, i) => `<li>${esc(x.abilities.slice(0, 2).map(a => a.name).join(" + "))} · <span class="ev"><b>${x.rounds}/${s.rounds}</b></span></li>`).join("");
  main.innerHTML = `<div class="bar noprint"><span class="title">Print card</span>${mapSelect(pool)}<span class="sp"></span><span class="btn" id="doprint">Print</span></div>
    <div class="paper" id="card"><h5>${esc(pool.team)} · ${cap(state.map)} · scouting card</h5>
      <div class="pm">${m.maps} maps (${m.wins}–${m.maps - m.wins}) · ${sd.rounds} defence and ${sa.rounds} attack rounds · ${fmtDate(sd.first)} – ${fmtDate(sd.last)} · numbers are rounds seen / rounds played</div>
      <div class="cols">
        <div class="pc"><div class="k">Defence setups</div>${mapSVG(o, setupLayer(o, sd.setups.slice(0, 4), ink, -1, 0), { paper: true })}<ol>${top(sd)}</ol></div>
        <div class="pc"><div class="k">Attack setups</div>${mapSVG(o, setupLayer(o, sa.setups.slice(0, 4), ink, -1, 0), { paper: true })}<ol>${top(sa)}</ol></div>
        <div class="pc"><div class="k">Operator on defence · first 20 s</div>${op.rounds_with >= 3 ? mapSVG(o, heatLayer(o, h, ink, Math.max(1, ...h.map(x => x.rounds))), { paper: true }) : mapSVG(o, "", { paper: true }) + '<div class="ev">Too few Operator rounds to map where it is held.</div>'}
          <div class="ev" style="margin-top:6px">Operator in <b>${op.rounds_with}/${op.rounds}</b> defence rounds${op.by_player.length ? " · " + esc(op.by_player.slice(0, 2).map(([n, c]) => `${n} ${c}`).join(", ")) : ""}</div></div>
      </div>
      <div class="pc" style="margin-top:18px"><div class="k">What to prepare</div><ol class="two">${list}</ol></div>
    </div>`;
  bindControls(main);
  main.querySelector("#doprint").onclick = () => window.print();
}

const VIEWS = { prep: viewPrep, util: viewUtil, op: viewOp, find: viewFind, card: viewCard };
let seq = 0;
async function render() {
  document.querySelectorAll(".nav a").forEach(a => a.classList.toggle("on", a.dataset.view === state.view));
  const main = $("#main");
  const my = ++seq;
  main.classList.add("loading");
  if (!main.firstElementChild) main.innerHTML = '<div class="empty">Loading…</div>';
  try {
    const tmp = document.createElement("div");
    tmp.className = "main-inner";
    await (VIEWS[state.view] || viewPrep)(tmp);
    if (my !== seq) return;
    main.replaceChildren(...tmp.childNodes);
    main.style.display = "flex";
    main.style.flexDirection = "column";
    main.style.gap = "14px";
    bindControls(main);
    main.querySelectorAll("[data-map]").forEach(el => el.onclick = () => setState({ map: el.dataset.map, view: "util", sel: 0 }));
    main.querySelectorAll(".row.click[data-i], .ring[data-i]").forEach(el => el.onclick = () => setState({ sel: +el.dataset.i }));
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
  $("#team").onchange = e => setState({ team: e.target.value, map: "", player: "", sel: 0 });
  document.querySelectorAll(".nav a").forEach(a => a.onclick = () => setState({ view: a.dataset.view, sel: 0 }));
  window.addEventListener("hashchange", () => {
    Object.assign(state, Object.fromEntries(new URLSearchParams(location.hash.slice(1))));
    state.sel = +state.sel || 0;
    $("#team").value = state.team;
    render();
  });
  render();
}
init();
