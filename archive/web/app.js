// 過去の天気図(そら読み)。目録 index/days.json・index/YYYY-MM-DD.json と画像を /a/ から読む。
// 画面: #/ カレンダー、#/d/日付 1日の表、#/v/日付/時刻/図 閲覧、#/c/日付/時刻/図/日付/時刻/図 並べて比べる
"use strict";

const BASE = new URLSearchParams(location.search).get("base") || "../a/";

// 図の並び。fc = 予想図(時刻は初期値)の予想時間
const CHARTS = [
  { id: "ASAS", grp: "地上", name: "地上 実況", sub: "ASAS" },
  { id: "FSAS24", grp: "地上", name: "地上 24時間予想", sub: "FSAS24", fc: 24 },
  { id: "FSAS48", grp: "地上", name: "地上 48時間予想", sub: "FSAS48", fc: 48 },
  { id: "AUPA20", grp: "高層 実況", name: "200hPa", sub: "AUPA20" },
  // AUPQ35・AUPQ78 は上下2段の図なので、気圧面ごとに切り分けて見せる(src=元の図、crop=ページの高さに対する上端・下端)
  { id: "AUPQ35_300", src: "AUPQ35", crop: [0.033, 0.5122], grp: "高層 実況", name: "300hPa", sub: "AUPQ35" },
  { id: "AUPQ35_500", src: "AUPQ35", crop: [0.5122, 1], grp: "高層 実況", name: "500hPa", sub: "AUPQ35" },
  { id: "AUPQ78_700", src: "AUPQ78", crop: [0.033, 0.5122], grp: "高層 実況", name: "700hPa", sub: "AUPQ78" },
  { id: "AUPQ78_850", src: "AUPQ78", crop: [0.5122, 1], grp: "高層 実況", name: "850hPa", sub: "AUPQ78" },
  { id: "AXFE578", grp: "高層 実況", name: "500渦度／850気温・700上昇流", sub: "AXFE578" },
  { id: "FUPA302", grp: "数値予報", name: "300hPa 24時間", sub: "FUPA302", fc: 24 },
  { id: "FXFE502", grp: "数値予報", name: "500渦度／地上 12・24h", sub: "FXFE502", fc: 12 },
  { id: "FXFE504", grp: "数値予報", name: "500渦度／地上 36・48h", sub: "FXFE504", fc: 36 },
  { id: "FXFE507", grp: "数値予報", name: "500渦度／地上 72h", sub: "FXFE507", fc: 72 },
  { id: "FXFE5782", grp: "数値予報", name: "500気温・700湿数／850 12・24h", sub: "FXFE5782", fc: 12 },
  { id: "FXFE5784", grp: "数値予報", name: "500気温・700湿数／850 36・48h", sub: "FXFE5784", fc: 36 },
  { id: "FXFE577", grp: "数値予報", name: "500気温・700湿数／850 72h", sub: "FXFE577", fc: 72 },
  { id: "FXJP854", grp: "数値予報", name: "850相当温位・風 12〜48h", sub: "FXJP854", fc: 12 },
  { id: "KAISETSU", grp: "解説", name: "1日2回・全ページ", sub: "短期予報解説資料", doc: true },
];
const CH = Object.fromEntries(CHARTS.map((c) => [c.id, c]));
CH.AUPQ35 = CH.AUPQ35_300; CH.AUPQ78 = CH.AUPQ78_700; // 古いリンク(#/v/…/AUPQ35)も開けるように
const SRC = (id) => (CH[id] && CH[id].src) || id;
const PAGE_R = 1060.23 / 725.67; // AUPQ35・78 の PDF の縦横比
// 切り分けた図: 枠で上下を隠して1面だけ見せる
function pic(url, id, alt, lazy) {
  const c = CH[id];
  const tag = `<img${lazy ? ' loading="lazy"' : ""} src="${url}" alt="${esc(alt)}"`;
  if (!c || !c.crop) return tag + ">";
  const [a, b] = c.crop;
  return `<span class="crop" style="aspect-ratio:1/${((b - a) * PAGE_R).toFixed(4)}">${tag} style="top:${(-a / (b - a) * 100).toFixed(3)}%"></span>`;
}

const app = document.getElementById("app");
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// ---------- 時刻 ----------
const toDate = (d, t) => new Date(`${d}T${t.slice(0, 2)}:${t.slice(2, 4)}:00Z`);
const fromDate = (x) => [x.toISOString().slice(0, 10), x.toISOString().slice(11, 13) + x.toISOString().slice(14, 16) + "Z"];
const addH = (d, t, h) => fromDate(new Date(toDate(d, t).getTime() + h * 3600e3));
function label(d, t) {
  const u = toDate(d, t);
  const j = new Date(u.getTime() + 9 * 3600e3);
  return `${u.getUTCMonth() + 1}月${u.getUTCDate()}日 ${String(u.getUTCHours()).padStart(2, "0")}UTC（日本時間 ${j.getUTCDate()}日${j.getUTCHours()}時）`;
}
const dayTitle = (d) => { const [y, m, x] = d.split("-").map(Number); return `${y}年${m}月${x}日`; };
const shortLabel = (t) => `${t.slice(0, 2)}UTC`;
const jstLabel = (d, t) => {
  const j = new Date(toDate(d, t).getTime() + 9 * 3600e3);
  return `${j.getUTCDate()}日${j.getUTCHours()}時`;
};

// ---------- データ ----------
let DAYS = null;
const dayCache = {};
async function getJSON(url) {
  // サーバー側のキャッシュを通さないよう、10分ごとに変わる印を付けて読む
  const r = await fetch(url + (url.includes("?") ? "&" : "?") + "t=" + Math.floor(Date.now() / 600e3), { cache: "no-cache" });
  if (!r.ok) throw new Error(`${r.status} ${url}`);
  return r.json();
}
async function days() {
  if (!DAYS) DAYS = await getJSON(BASE + "index/days.json").catch(() => ({}));
  return DAYS;
}
function day(d) {
  if (!dayCache[d]) dayCache[d] = getJSON(`${BASE}index/${d}.json`).catch(() => ({ date: d, times: {} }));
  return dayCache[d];
}
let EVENTS = null;
async function events() {
  if (!EVENTS) EVENTS = await getJSON("events.json").catch(() => []);
  return EVENTS;
}
const path = (d, t, id) => `${d.replace(/-/g, "/")}/${t}/${id}`;
const img = (d, t, id) => `${BASE}${path(d, t, SRC(id))}.webp`;
const thumb = (d, t, id) => `${BASE}thumb/${path(d, t, SRC(id))}.webp`;
const pdf = (d, t, id) => `${BASE}${path(d, t, SRC(id))}.pdf`;

async function has(d, t, id) {
  return !!((await day(d)).times[t] || {})[SRC(id)];
}

// 同じ図の前(dir=-1)・後(dir=+1)の時刻を探す。見つからなければ null
async function step(d, t, id, dir) {
  const keys = Object.keys(await days()).sort();
  let i = keys.indexOf(d);
  if (i < 0) {
    keys.push(d);
    keys.sort();
    i = keys.indexOf(d);
  }
  for (let n = 0; n < 20 && i >= 0 && i < keys.length; n++, i += dir) {
    const dd = keys[i];
    const idx = await day(dd);
    const ts = Object.keys(idx.times).filter((x) => idx.times[x][SRC(id)]).sort();
    const cand = dir > 0 ? ts.filter((x) => dd > d || x > t) : ts.filter((x) => dd < d || x < t).reverse();
    if (cand.length) return [dd, cand[0]];
  }
  return null;
}

// ---------- 画面 ----------
async function route() {
  const p = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  window.onkeydown = null;
  try {
    if (p[0] === "d" && p[1]) await viewDay(p[1]);
    else if (p[0] === "v" && p.length >= 4) await viewOne(p[1], p[2], p[3]);
    else if (p[0] === "c" && p.length >= 7) await viewCompare([p[1], p[2], p[3]], [p[4], p[5], p[6]]);
    else await viewCalendar();
  } catch (e) {
    app.innerHTML = `<p>読み込めませんでした。時間をおいて開き直してください。</p><p class="muted">${esc(e.message)}</p>`;
  }
  window.scrollTo(0, 0);
}
function go(hash, replace) {
  if (replace) {
    history.replaceState(null, "", hash);
    route();
  } else location.hash = hash;
}

// カレンダー
let tagFilter = null;
async function viewCalendar() {
  const [ds, evs] = await Promise.all([days(), events()]);
  const keys = Object.keys(ds).sort();
  if (!keys.length) {
    app.innerHTML = `<h1>過去の天気図</h1><p>まだ天気図がたまっていません。</p>`;
    return;
  }
  const evDays = {};
  for (const e of evs) {
    let x = new Date(e.date + "T00:00:00Z");
    const end = new Date((e.end || e.date) + "T00:00:00Z");
    for (; x <= end; x = new Date(x.getTime() + 864e5)) (evDays[x.toISOString().slice(0, 10)] ||= []).push(e);
  }
  const allTags = [...new Set(evs.flatMap((e) => e.tags || []))];
  const max = Math.max(...Object.values(ds));
  const months = [...new Set(keys.map((k) => k.slice(0, 7)))].reverse();
  const mhtml = months.map((m) => {
    const [y, mo] = m.split("-").map(Number);
    const first = new Date(Date.UTC(y, mo - 1, 1)).getUTCDay();
    const n = new Date(Date.UTC(y, mo, 0)).getUTCDate();
    let cells = "日月火水木金土".split("").map((w) => `<span class="w">${w}</span>`).join("");
    cells += "<span></span>".repeat(first);
    for (let i = 1; i <= n; i++) {
      const k = `${m}-${String(i).padStart(2, "0")}`;
      const ev = evDays[k];
      const dim = tagFilter && !(ev || []).some((e) => (e.tags || []).includes(tagFilter));
      cells += ds[k]
        ? `<a class="d${ev ? " ev" : ""}${dim ? " dim" : ""}" href="#/d/${k}" title="${ds[k]}枚${ev ? "・" + esc(ev.map((e) => e.title).join("・")) : ""}">${i}<i style="width:${Math.max(15, (ds[k] / max) * 80)}%"></i></a>`
        : `<span class="d">${i}</span>`;
    }
    return `<div class="card month"><h3>${y}年${mo}月</h3><div class="cal">${cells}</div></div>`;
  }).join("");
  const tags = allTags.length
    ? `<div class="tags">${allTags.map((t) => `<button class="tag${t === tagFilter ? " on" : ""}" data-t="${esc(t)}">${esc(t)}</button>`).join("")}</div>`
    : "";
  const list = evs.length
    ? `<h2>事例</h2><div class="card"><ul class="events">${evs.slice().sort((a, b) => (a.date < b.date ? 1 : -1))
        .filter((e) => !tagFilter || (e.tags || []).includes(tagFilter))
        .map((e) => `<li><a href="#/d/${e.date}">${esc(e.date)}${e.end && e.end !== e.date ? "〜" + esc(e.end.slice(5)) : ""}</a> ${esc(e.title)} <span class="muted">${esc((e.tags || []).join("・"))}</span></li>`).join("")}</ul></div>`
    : "";
  app.innerHTML = `<h1>過去の天気図</h1>
    <p class="lead">気象庁の地上天気図・高層天気図・数値予報図を、毎日ためています。日付を押すと、その日の図が時刻ごとに並びます。日付は世界標準時(UTC)です。</p>
    ${tags}<div class="months">${mhtml}</div>${list}`;
  app.querySelectorAll(".tag").forEach((b) => (b.onclick = () => {
    tagFilter = tagFilter === b.dataset.t ? null : b.dataset.t;
    viewCalendar();
  }));
}

// その日の天気(概況の文章・主な地点・全国の極値) a/day/日付.json
const fmt = (v, u) => (v === null || v === undefined ? "—" : `${v}${u || ""}`);
function gaikyoHTML(g) {
  if (!g || (!g.text && !g.cities && !g.extremes)) return "";
  const t = g.text;
  const ex = g.extremes || {};
  const exItems = [["tmax", "最高気温"], ["tmin", "最低気温"], ["prec", "日降水量"], ["snow", "積雪の深さ"], ["wind", "最大風速"]]
    .filter(([k]) => ex[k] && ex[k].top && ex[k].top.length)
    .map(([k, lab]) => `<div class="ex"><b>${lab}</b>${ex[k].top.slice(0, 3).map((e, i) =>
      `<span>${i + 1}. ${esc(e.name)}<small>（${esc(e.pref.replace(/地方$/, ""))}）</small> ${e.v}${esc(ex[k].unit)}${e.dir ? " " + esc(e.dir) : ""}</span>`).join("")}</div>`).join("");
  const rows = (g.cities || []).map((c) => `<tr><th>${esc(c.name)}</th><td>${esc(c.day || "—")}</td><td>${esc(c.night || "—")}</td>
      <td class="n hi">${fmt(c.tmax)}</td><td class="n lo">${fmt(c.tmin)}</td><td class="n">${c.prec === null ? "—" : c.prec}</td><td class="n">${fmt(c.snowdepth)}</td></tr>`).join("");
  return `<section class="card gaikyo">
    <h2>この日の天気</h2>
    ${t ? `<p class="midashi">${esc(t.title)}</p><p class="honbun">${esc(t.body)}</p><p class="by">${esc(t.by || "")}</p>` : `<p class="muted">概況の文章はまだありません。</p>`}
    ${exItems ? `<h3>全国の記録（アメダス・上位3地点）</h3><div class="exs">${exItems}</div>` : ""}
    ${rows ? `<h3>主な地点</h3><div class="scroll"><table class="cities"><tr><th></th><th>昼(6〜18時)</th><th>夜(18〜翌6時)</th><th>最高℃</th><th>最低℃</th><th>降水mm</th><th>積雪cm</th></tr>${rows}</table></div>` : ""}
  </section>`;
}

// 1日の表
async function viewDay(d) {
  const [ds, idx, evs, g] = await Promise.all([days(), day(d), events(), getJSON(`${BASE}day/${d}.json`).catch(() => null)]);
  const keys = Object.keys(ds).sort();
  const i = keys.indexOf(d);
  const prev = keys[i - 1], next = keys[i + 1];
  const times = Object.keys(idx.times).sort();
  const cols = CHARTS.filter((c) => times.some((t) => idx.times[t][SRC(c.id)]));
  const grps = [];
  for (const c of cols) {
    if (grps.length && grps[grps.length - 1].g === c.grp) grps[grps.length - 1].n++;
    else grps.push({ g: c.grp, n: 1 });
  }
  const ev = evs.filter((e) => e.date <= d && d <= (e.end || e.date));
  const rows = times.map((t) => `<tr><td class="t">${shortLabel(t)}<span>${jstLabel(d, t)}</span></td>${cols.map((c) =>
    idx.times[t][SRC(c.id)]
      ? `<td><a href="#/v/${d}/${t}/${c.id}">${pic(thumb(d, t, c.id), c.id, c.sub + " " + t, true)}</a></td>`
      : `<td class="no"></td>`).join("")}</tr>`).join("");
  app.innerHTML = `<h1>${dayTitle(d)}の天気図</h1>
    ${ev.map((e) => `<p class="lead">事例：${esc(e.title)}（${esc((e.tags || []).join("・"))}）${e.note ? " " + esc(e.note) : ""}</p>`).join("")}
    <div class="daynav">
      <a class="btn sub${prev ? "" : " off"}" href="#/d/${prev || ""}">◀ 前の日</a>
      <a class="btn sub" href="#/">カレンダー</a>
      <a class="btn sub${next ? "" : " off"}" href="#/d/${next || ""}">次の日 ▶</a>
    </div>
    ${times.length ? `<p class="lead">予想図(FSAS・数値予報)は初期値の時刻の行にあります。図を押すと大きく開きます。</p>
    <div class="scroll card"><table class="day">
      <tr><th class="t"></th>${grps.map((g) => `<th class="grp" colspan="${g.n}">${esc(g.g)}</th>`).join("")}</tr>
      <tr><th class="t">時刻</th>${cols.map((c) => `<th>${esc(c.sub)}<br><span class="muted">${esc(c.name)}</span></th>`).join("")}</tr>
      ${rows}</table></div>` : "<p>この日の図はありません。</p>"}
    ${gaikyoHTML(g)}`;
}

// 図1枚(またはペインの片方)
async function renderPane(el, st, onmove) {
  const [d, t, id] = st;
  const c = CH[id] || { id, name: id, sub: id };
  const ok = await has(d, t, id);
  const there = Object.keys((await day(d)).times[t] || {});
  const timesHere = CHARTS.map((x) => x.id).filter((x) => there.includes(SRC(x)));
  const valid = !c.fc ? "" : c.id.startsWith("FSAS")
    ? `<small>予想の時刻 ${label(...addH(d, t, c.fc))}／初期値 ${label(d, t)}</small>`
    : `<small>初期値 ${label(d, t)}</small>`;
  el.innerHTML = `<div class="head">
      <button class="btn sub" data-k="prev">◀ 前</button>
      <button class="btn sub" data-k="next">次 ▶</button>
      <select>${CHARTS.map((x) => `<option value="${x.id}"${x.id === id ? " selected" : ""}${timesHere.includes(x.id) ? "" : " disabled"}>${esc(x.sub)}　${esc(x.name)}</option>`).join("")}</select>
      ${ok ? `<a class="btn sub" href="${pdf(d, t, id)}" target="_blank" rel="noopener">PDF 原本</a>` : ""}
    </div>
    <div class="when">${esc(c.sub)}${c.crop ? " " + esc(c.name) : ""}　${c.fc ? "" : label(d, t)}${valid}</div>
    ${ok ? `<a href="${img(d, t, id)}" target="_blank" rel="noopener">${pic(img(d, t, id), id, c.sub + " " + label(d, t))}</a>`
      : `<div class="missing">この時刻の ${esc(c.sub)} はありません。<br>◀ ▶ で近い時刻へ移れます。</div>`}`;
  const move = async (dir) => {
    const s = await step(d, t, id, dir);
    if (s) onmove([s[0], s[1], id]);
  };
  el.querySelector('[data-k="prev"]').onclick = () => move(-1);
  el.querySelector('[data-k="next"]').onclick = () => move(1);
  el.querySelector("select").onchange = (e) => onmove([d, t, e.target.value]);
  // 次の図を先に読んでおく(コマ送りを速く)
  step(d, t, id, 1).then((s) => { if (s) new Image().src = img(s[0], s[1], id); });
  return { move, cycle: (dir) => {
    const ids = CHARTS.map((x) => x.id).filter((x) => timesHere.includes(x));
    const k = ids.indexOf(id);
    const n = ids[(k + dir + ids.length) % ids.length];
    if (n && n !== id) onmove([d, t, n]);
  } };
}

function compareTarget([d, t, id]) {
  const c = CH[id] || {};
  if (id.startsWith("FSAS")) return [...addH(d, t, c.fc), "ASAS"]; // 予想 → その時刻の実況(答え合わせ)
  return [...addH(d, t, -24), id];
}

async function viewOne(d, t, id) {
  app.innerHTML = `<div class="daynav">
      <a class="btn sub" href="#/d/${d}">${esc(d)} の表へ</a>
      <a class="btn" href="#/c/${[d, t, id, ...compareTarget([d, t, id])].join("/")}">並べて比べる</a>
    </div>
    <div class="viewer"><div class="pane card" id="p1"></div></div>
    <p class="keys">キーボード：← → 同じ図の前後の時刻　↑ ↓ 同じ時刻のほかの図</p>`;
  const p = await renderPane(document.getElementById("p1"), [d, t, id], (s) => go(`#/v/${s.join("/")}`, true));
  window.onkeydown = (e) => {
    if (e.target.tagName === "SELECT") return;
    if (e.key === "ArrowLeft") p.move(-1);
    else if (e.key === "ArrowRight") p.move(1);
    else if (e.key === "ArrowUp") { e.preventDefault(); p.cycle(-1); }
    else if (e.key === "ArrowDown") { e.preventDefault(); p.cycle(1); }
  };
}

async function viewCompare(a, b) {
  app.innerHTML = `<div class="daynav">
      <a class="btn sub" href="#/v/${a.join("/")}">左の図だけ見る</a>
      <a class="btn sub" href="#/d/${a[0]}">${esc(a[0])} の表へ</a>
    </div>
    <p class="lead">左右それぞれ ◀ ▶ と図の選択で動かせます。FSAS(予想)から開くと、右にはその予想時刻の実況(ASAS)が出ます。</p>
    <div class="viewer two"><div class="pane card" id="p1"></div><div class="pane card" id="p2"></div></div>`;
  await Promise.all([
    renderPane(document.getElementById("p1"), a, (s) => go(`#/c/${[...s, ...b].join("/")}`, true)),
    renderPane(document.getElementById("p2"), b, (s) => go(`#/c/${[...a, ...s].join("/")}`, true)),
  ]);
}

window.addEventListener("hashchange", route);
route();
