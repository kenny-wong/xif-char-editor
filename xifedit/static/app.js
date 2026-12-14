"use strict";
// XI Forever character editor page. Edits queue up as requests; the server previews them (with the prerequisite
// steps it adds) and writes them only on Apply.

const TOKEN = window.EDITOR_TOKEN;
const S = { status: null, chars: [], catalog: null, state: null, charid: null, queue: [], bypass: [], tab: "identity",
            plan: null, ui: {}, lang: null };

// ---------------------------------------------------------------- helpers
const $ = (sel, root = document) => root.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const num = (n) => Number(n).toLocaleString();
// The page's words are English. On the Japanese page (the server's language) the names of game things are the game's
// Japanese ones: most come from the server already in that language; G picks one the page writes itself.
const G = (en, ja) => (S.lang === "ja" ? ja : en);
// a job id used in requests ("PLD") shown the way the page's language writes it ("PLD" / "ナ"), and its full name
const jobShort = (abbr) => S.catalog?.jobs.find((j) => j.abbr === abbr)?.short || abbr;
const jobName = (abbr) => S.catalog?.jobs.find((j) => j.abbr === abbr)?.name || abbr;
// a job in a sentence: "PLD" in English, its full Japanese name on the Japanese page
const jobWord = (abbr) => G(abbr, jobName(abbr));
const questStatus = (v) => ({ none: "not started", active: "in progress", done: "complete" }[v]);
const PEND = () => `<span class="tag pend">pending</span>`;
const QUEUED = () => "Queued ✓";

function applyLang() {
  document.documentElement.lang = S.lang;
  const pick = $("#langPick");
  if (pick) {
    pick.setAttribute("aria-label", "Language");
    pick.querySelectorAll("[data-lang]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.lang === S.lang)));
  }
}
// After a language change everything that carries names is read again and drawn again (the preview too: the server
// writes its lines in the current language).
async function reloadLang() {
  S.ui.ibData = null; S.ui.kCat = ""; S.ui.ingame = null; S.plan = null;
  banner("");
  await boot();
  await relabelQueue();
  drawUpdate();
}
// Queued items keep the name they were added under: give them their name in the new language.
async function relabelQueue() {
  if (!S.state || !S.queue.length) return;
  const ids = [...new Set(S.queue.filter((r) => ["add_item", "delivery_send"].includes(r.op) && r.label && r.item !== "gil").map((r) => r.item))];
  let names = {};
  if (ids.length) { try { names = await api(`/api/items/names?ids=${ids.join(",")}`); } catch { names = {}; } }
  const gil = (n) => `${num(n)} gil`;
  S.queue = S.queue.map((r) => {
    if (!r.label) return r;
    if ((r.op === "add_item" || r.op === "delivery_send") && names[r.item]) return { ...r, label: names[r.item] };
    if (r.op === "remove_item") {
      const it = S.state.bags.find((b) => b.id === r.container)?.items.find((x) => x.slot === r.slot);
      return it ? { ...r, label: it.name } : r;
    }
    if (r.op === "delivery_remove" || r.op === "delivery_collect") {
      const d = S.state.delivery.find((x) => x.box === 1 && x.slot === r.slot);
      return d ? { ...r, label: d.item === 65535 ? gil(d.qty) : `${d.name}${d.qty > 1 ? ` × ${d.qty}` : ""}` } : r;
    }
    return r;
  });
  saveQueue();
  drawQueue();
  render();
}
async function setLang(lang) {
  if (lang === S.lang) return;
  S.langSeq = (S.langSeq || 0) + 1;
  const btns = document.querySelectorAll("#langPick button");
  btns.forEach((b) => { b.disabled = true; });
  try {
    S.status = await api("/api/lang", { lang });
    S.lang = S.status.lang === "ja" ? "ja" : "en";
  } catch (e) { banner(esc(e.message), "bad"); return; }
  finally { btns.forEach((b) => { b.disabled = false; }); }
  applyLang();
  await reloadLang();
}

async function api(path, body) {
  const opts = { headers: { "X-Editor-Token": TOKEN } };
  if (body !== undefined) {
    opts.method = "POST";
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const r = await fetch(path, opts);
  const data = await r.json().catch(() => ({ error: `HTTP ${r.status}` }));
  if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
  return data;
}

// In-page yes/no (window.confirm is not shown by every browser view: some embedded views answer it "Cancel")
function ask(text, okLabel = "OK", field = null) {
  return new Promise((resolve) => {
    const m = $("#modal");
    $("#modalText").textContent = text;
    $("#modalYes").textContent = okLabel;
    m.classList.remove("hidden");
    const done = (v) => { m.classList.add("hidden"); document.removeEventListener("keydown", key); resolve(v); };
    const key = (e) => {
      if (e.key === "Escape") done(false);
      else if (e.key === "Enter" && field && e.target === field) { e.preventDefault(); done(true); }
    };
    $("#modalYes").onclick = () => done(true);
    $("#modalNo").onclick = () => done(false);
    document.addEventListener("keydown", key);
    if (field) { field.focus(); field.select(); } else $("#modalYes").focus();
  });
}
// the same with a number box (own 0.15.0): the whole number typed (1 or more), or 0 for Cancel
async function askNumber(text, value, okLabel = "OK") {
  const box = $("#modalNum");
  box.value = value;
  box.classList.remove("hidden");
  const ok = await ask(text, okLabel, box);
  box.classList.add("hidden");
  const n = Math.floor(Number(box.value));
  return ok && n >= 1 ? n : 0;
}

// the queue and the requirements bypassed survive a reload of the page (per character, this browser tab only)
const QKEY = (id) => `xifedit-queue-${id}`;
const BKEY = (id) => `xifedit-bypass-${id}`;
const options = () => ({ bypass: S.bypass });
// what the server gets: the queue in its order, without the page's own notes (keys starting with "_")
const requests = () => S.queue.map((r) => Object.fromEntries(Object.entries(r).filter(([k]) => !k.startsWith("_"))));
const reqKey = (r) => JSON.stringify(Object.fromEntries(Object.entries(r).filter(([k]) => !k.startsWith("_"))));
function saveQueue() {
  if (!S.charid) return;
  sessionStorage.setItem(QKEY(S.charid), JSON.stringify(S.queue));
  sessionStorage.setItem(BKEY(S.charid), JSON.stringify(S.bypass));
}
function loadQueue() {
  try { S.queue = JSON.parse(sessionStorage.getItem(QKEY(S.charid)) || "[]"); } catch { S.queue = []; }
  try { S.bypass = JSON.parse(sessionStorage.getItem(BKEY(S.charid)) || "[]"); } catch { S.bypass = []; }
}

function banner(text, kind = "") {
  const b = $("#banner");
  if (!text) { b.classList.add("hidden"); return; }
  b.className = "banner " + kind;
  b.innerHTML = text;
}

function jobAbbr(id) { const j = S.catalog?.jobs.find((x) => x.id === id); return j ? (j.short || j.abbr) : (id ? `job ${id}` : "—"); }

// ---------------------------------------------------------------- queue
function describe(r) {
  const c = S.catalog;
  const bag = (id) => c.containers.find((x) => x.id === id)?.name;
  const from = r.sender || "Moogle";
  switch (r.op) {
    case "set_level": return `${jobWord(r.job)} → level ${r.level}`;
    case "unlock_job": return `Unlock ${jobWord(r.job)}`;
    case "lock_job": return `Lock ${jobWord(r.job)}`;
    case "set_genkai": return `Level cap → ${r.cap}`;
    case "subjob": return r.on ? "Unlock support jobs" : "Lock support jobs";
    case "set_main": return `Main job → ${jobWord(r.job)}`;
    case "set_sub": return r.job ? `Support job → ${jobWord(r.job)}` : "Remove support job";
    case "set_quest": { const q = (c.quests[r.log] || []).find((x) => x.id === r.quest);
      return `Quest “${q ? q.name : r.quest}” → ${questStatus(r.status)}`; }
    case "learn_spell": return `Learn ${spellName(r.spell)}`;
    case "forget_spell": return `Forget ${spellName(r.spell)}`;
    case "learn_all": return `Learn all spells for current levels (${{ all: "every job", main: "main job", main_sub: "main + support" }[r.scope] || r.scope}${r.avatars ? ", with avatars" : ""})`;
    case "set_gil": return `Gil → ${num(r.amount)}`;
    case "add_item": return `Give ${r.qty} × ${r.label || r.item} → ${bag(r.container)}`;
    case "remove_item": return `Remove ${r.label || "item"} (${bag(r.container)} slot ${r.slot})`;
    case "delivery_send": return r.item === "gil"
      ? `Send ${num(r.qty)} gil → delivery box (from ${from})`
      : `Send ${r.qty} × ${r.label || r.item} → delivery box (from ${from})`;
    case "delivery_remove": return `Remove ${r.label || "item"} from the delivery box (deleted)`;
    case "delivery_collect": { const gil = / gil$|ギル$/.test(r.label || "");
      return `Collect ${r.label || "item"} from the delivery box → ${gil ? "gil" : bag(0)}`; }
    case "delivery_collect_all": return r.slots
      ? `Collect ${r.slots.length} selected deliver${r.slots.length > 1 ? "ies" : "y"} → ${bag(0)}`
      : `Collect everything in the delivery box → ${bag(0)}`;
    case "delivery_remove_all": return r.slots
      ? `Remove ${r.slots.length} selected deliver${r.slots.length > 1 ? "ies" : "y"} (deleted)`
      : "Remove everything from the delivery box (deleted)";
    case "delivery_renumber": return "Repair the delivery box numbering";
    case "delivery_collect_gil": return "Collect the gil waiting in the delivery box";
    case "set_fame": { const a = c.fame_areas.find((x) => x.key === r.area)?.name;
      return `${a} fame → level ${r.level}`; }
    case "key_item": return r.on ? `Give key item “${kiName(r.ki)}”`
      : `Take key item “${kiName(r.ki)}”`;
    case "title": return r.current ? `Show title “${titleName(r.title)}”`
      : `Earn title “${titleName(r.title)}”`;
    case "rename": return `Rename → ${r.name}`;
    case "set_look": return "Appearance: " + [r.race != null && raceLabel(r.race),
      r.face != null && "face " + S.catalog.faces[r.face].label, r.size != null && S.catalog.sizes[r.size]].filter(Boolean).join(", ");
    case "gobbiebag": return r.parts ? `Gobbiebag → Parts I–${ROMAN[r.parts]} done`
      : "Gobbiebag → no part done";
    case "mog_locker": {
      const access = r.access != null && r.state !== "closed" ? c.features.locker_access.find((a) => a.id === r.access)?.name : null;
      return "Mog Locker → " + ({ closed: "never opened", expired: "opened, lease run out" }[r.state]
        || `leased ${r.days === "max" ? "for good" : `for ${r.days} days`}`) + (access != null ? ` (${access})` : "");
    }
    case "mog_sack": return r.size ? `Mog Sack → ${r.size} slots` : "Mog Sack → not bought";
    case "outpost": { const o = r.region === "all" ? "all" : c.features.outposts.find((x) => x.id === r.region)?.name;
      return `${r.on ? "Open" : "Close"} outpost warp: ${o}`; }
    case "runic_portal": { const o = r.portal === "all" ? "all" : c.features.runic_portals.find((x) => x.id === r.portal)?.name;
      return `${r.on ? "Attune" : "Unattune"} runic portal: ${o}`; }
    case "set_skill": { const k = c.skills.find((x) => x.key === r.skill)?.name || r.skill;
      return `${k} skill → ${r.level}`; }
    case "skills_to_cap": return `Every skill to its cap (${{ all: "every unlocked job", main: "main job" }[r.scope] || r.scope})`;
    case "set_craft": { const k = c.crafts.find((x) => x.id === r.craft)?.name || r.craft;
      return `${k} → ${r.level} (${craftRank(r.level)})`; }
    case "weaponskill": { const w = c.weaponskills.find((x) => x.id === r.ws)?.name || r.ws;
      return `${r.on ? "Learn" : "Forget"} weapon skill ${w}`; }
    case "home_point": { const h = r.point === "all" ? "all" : c.home_points.find((x) => x.id === r.point)?.name;
      return `${r.on ? "Register" : "Unregister"} Home Point: ${h}`; }
    case "survival_guide": { const h = r.guide === "all" ? "all" : c.survival_guides.find((x) => x.id === r.guide)?.name;
      return `${r.on ? "Register" : "Unregister"} Survival Guide: ${h}`; }
    case "attachment": { const a = r.item === "all" ? "all" : c.attachments.find((x) => x.id === r.item)?.name;
      return `${r.on ? "Unlock" : "Lock"} attachment: ${a}`; }
    case "assault": return `Assault ${r.on ? "cleared" : "not cleared"}: ${r.mission === "all" ? "all" : c.assaults.find((a) => a.id === r.mission)?.name}`;
    case "set_points": return `${c.points.find((p) => p.column === r.column)?.name} → ${num(r.amount)}`;
    case "send_home": return "Send home (to the home point)";
    case "set_nation": return `Allegiance → ${c.nations[r.nation]}`;
    case "set_missions": { const ml = c.mission_logs.find((l) => l.id === r.log), m = ml?.missions[r.done - 1];
      return `${ml?.name} missions → done through ${m ? `${m.number} ${m.name}` : "none"}`; }
    case "set_merit": return `Merit ${meritInfo(r.merit)?.name || r.merit} → ${r.upgrades}`;
    case "merit_points": return `Unspent merit points → ${r.points}`;
  }
  return r.op;
}
const meritInfo = (id) => { for (const cat of S.catalog.merit_categories) { const m = cat.merits.find((x) => x.id === id); if (m) return { ...m, cat }; } return null; };
const craftRank = (level) => S.catalog.craft_ranks[Math.max(0, Math.ceil(level / 10) - 1)] || "";
const ROMAN = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"];
const spellName = (id) => S.catalog.spells.find((s) => s.id === id)?.name || id;
// ---- the item browser (Items tab): filters live in S.ui.ib, the server filters the world's whole item list
const IB_DEFAULT = { q: "", cat: null, group: null, job: 0, max_level: 0, hide_rare: false, hide_ex: false, giveable: true, sort: "name" };
function ib() { return S.ui.ib || (S.ui.ib = { ...IB_DEFAULT, open: {} }); }
async function browseItems(keepFocus) {
  const f = ib(), ask = ++S.ui.ibAsk || (S.ui.ibAsk = 1);
  const q = new URLSearchParams({ q: f.q, cat: f.cat || "", group: f.group || "", job: f.job, max_level: f.max_level,
    hide_rare: f.hide_rare ? 1 : 0, hide_ex: f.hide_ex ? 1 : 0, giveable: f.giveable ? 1 : 0, sort: f.sort });
  S.ui.ibLoading = true;
  try {
    const data = await api(`/api/items/browse?${q}`);
    if (ask !== S.ui.ibAsk) return;                 // a newer filter is on its way
    S.ui.ibData = data;
  } catch (err) {
    banner(esc(err.message), "bad");
    S.ui.ibData = S.ui.ibData || { total: 0, all: 0, items: [], tree: [] };     // (no retry loop on every render)
  } finally { S.ui.ibLoading = false; }
  render();
  if (keepFocus) { const i = $("#itemQ"); if (i) { i.focus(); i.setSelectionRange(i.value.length, i.value.length); } }
}
const kiName = (id) => S.catalog.key_items.find((s) => s.id === id)?.name || id;
const titleName = (id) => S.catalog.titles.find((s) => s.id === id)?.name || id;
const raceLabel = (id) => { const r = S.catalog.races.find((x) => x.id === id); return r ? (r.label || `${r.race} ${r.gender}`) : id; };

// one request per thing: a later edit of the same thing replaces the earlier one
function keyOf(r) {
  switch (r.op) {
    case "set_level": return "lvl:" + r.job;
    case "unlock_job": case "lock_job": return "lock:" + r.job;
    case "set_quest": return `q:${r.log}:${r.quest}`;
    case "learn_spell": case "forget_spell": return "sp:" + r.spell;
    case "key_item": return "ki:" + r.ki;
    case "set_fame": return "fame:" + r.area;
    case "remove_item": return `rm:${r.container}:${r.slot}`;
    case "add_item": return null;
    case "delivery_send": return null;
    case "delivery_remove": case "delivery_collect": return `dbox:${r.slot}`;
    case "delivery_collect_all": case "delivery_remove_all": return r.slots ? null : "dbox:all";
    case "delivery_renumber": return "drn";
    case "delivery_collect_gil": return "dcg";
    case "learn_all": return "la:" + r.scope;
    case "title": return r.current ? "title:current" : "title:" + r.title;
    case "outpost": return "op:" + r.region;
    case "runic_portal": return "rp:" + r.portal;
    case "set_skill": return "sk:" + r.skill;
    case "set_craft": return "cr:" + r.craft;
    case "skills_to_cap": return "stc:" + r.scope;
    case "weaponskill": return "ws:" + r.ws;
    case "home_point": return "hp:" + r.point;
    case "survival_guide": return "sg:" + r.guide;
    case "attachment": return "at:" + r.item;
    case "assault": return "as:" + r.mission;
    case "set_points": return "pt:" + r.column;
    case "set_missions": return "ms:" + r.log;
    case "set_merit": return "mr:" + r.merit;
    default: return r.op;
  }
}

function enqueue(r) {
  const k = keyOf(r);
  if (k) S.queue = S.queue.filter((x) => keyOf(x) !== k);
  // "all" replaces each single outpost / portal queued before it
  if (r.op === "outpost" && r.region === "all") S.queue = S.queue.filter((x) => x.op !== "outpost");
  if (r.op === "runic_portal" && r.portal === "all") S.queue = S.queue.filter((x) => x.op !== "runic_portal");
  // everything in the delivery box replaces each delivery queued one by one (or a batch of them)
  if ((r.op === "delivery_collect_all" || r.op === "delivery_remove_all") && !r.slots)
    S.queue = S.queue.filter((x) => !["delivery_collect", "delivery_remove", "delivery_collect_all", "delivery_remove_all"].includes(x.op));
  for (const [op, f] of [["home_point", "point"], ["survival_guide", "guide"], ["attachment", "item"], ["assault", "mission"]])
    if (r.op === op && r[f] === "all") S.queue = S.queue.filter((x) => x.op !== op || x === r);
  S.queue.push(r);
  queueChanged();
}

function unqueue(pred) { S.queue = S.queue.filter((x) => !pred(x)); queueChanged(); }

// The queue shows each change with what it does (from the last preview), in the order it will be written.
function drawQueue() {
  const ol = $("#queue"), p = S.plan;
  const fresh = p && p.n === S.queue.length;
  const byIndex = {};
  if (fresh) {
    p.log.forEach((l) => { if (l.index != null) (byIndex[l.index] ||= []).push(l); });
    p.errors.forEach((e) => (byIndex[e.index] ||= []).push({ kind: "error", ...e }));
  }
  ol.innerHTML = S.queue.map((r, i) => {
    const lines = (byIndex[i] || []).map((l) => {
      if (l.kind === "error") return `<div class="error">${esc(l.text)}${l.req
        ? `<br><button class="bypass" data-bypass="${esc(l.req)}" title="${esc(l.label)}">Bypass this requirement</button>` : ""}</div>`;
      if (l.kind === "bypass") return `<div class="bypass">${esc(l.text)} <button class="ghost" data-unbypass="${esc(l.req)}">Undo</button></div>`;
      return `<div class="${l.kind}">${esc(l.text)}</div>`;
    }).join("");
    // the changes it moved below are kept as requests (not as text), so they still match after a language change
    const before = S.queue.slice(0, i).map(reqKey);
    const after = r._moved ? r._moved.after.filter((d) => before.includes(d)).map((d) => { try { return describe(JSON.parse(d)); } catch { return d; } }) : [];
    const moved = after.length
      ? `<div class="moved">${esc`↓ moved below “${after.join("”, “")}”: ${r._moved.why}`}</div>` : "";
    const quiet = fresh && !lines ? `<div class="muted small">no change</div>` : "";
    return `<li><div class="qhead"><span>${esc(describe(r))}</span><button class="ghost" data-del="${i}" title="Remove">×</button></div>
      ${moved}<div class="preview">${lines}${quiet}</div></li>`;
  }).join("");
  $("#queueEmpty").classList.toggle("hidden", S.queue.length > 0);
  ol.querySelectorAll("[data-del]").forEach((b) => b.onclick = () => { S.queue.splice(+b.dataset.del, 1); queueChanged(); });
  ol.querySelectorAll("[data-bypass]").forEach((b) => b.onclick = () => {
    if (!S.bypass.includes(b.dataset.bypass)) S.bypass.push(b.dataset.bypass);
    saveQueue(); schedulePlan(0);
  });
  ol.querySelectorAll("[data-unbypass]").forEach((b) => b.onclick = () => {
    S.bypass = S.bypass.filter((x) => x !== b.dataset.unbypass);
    saveQueue(); schedulePlan(0);
  });
  const reqs = fresh ? p.errors.filter((e) => e.req && !S.bypass.includes(e.req)) : [];
  $("#bypassAll").classList.toggle("hidden", reqs.length < 2);
  $("#bypassAll").onclick = () => { reqs.forEach((e) => S.bypass.includes(e.req) || S.bypass.push(e.req)); saveQueue(); schedulePlan(0); };
}

function queueChanged() {
  if (S.plan) S.plan.n = -1;                       // the preview no longer matches the queue
  saveQueue();
  drawQueue();
  schedulePlan();
  render();
}

let planTimer = null;
function schedulePlan(ms = 250) {
  clearTimeout(planTimer);
  planTimer = setTimeout(runPlan, ms);
}

async function runPlan() {
  const box = $("#preview");
  if (!S.charid || !S.queue.length) {
    S.plan = null; box.innerHTML = "—"; box.classList.add("muted"); $("#applyBtn").disabled = true;
    if (S.bypass.length) { S.bypass = []; saveQueue(); }
    drawQueue(); return;
  }
  const sent = S.queue.slice(), sentBypass = S.bypass.join("\n");
  try {
    const p = await api("/api/plan", { charid: S.charid, requests: requests(), options: options() });
    // the queue or the bypasses moved on meanwhile: a newer preview is on its way
    if (sent.length !== S.queue.length || sent.some((r, i) => r !== S.queue[i]) || sentBypass !== S.bypass.join("\n")) return;
    // a change that had to wait for one queued below it moves under it, so the list reads in the order it is written
    const order = p.order || [];
    if (order.length === S.queue.length && order.some((v, i) => v !== i)) {
      S.queue = order.map((i) => {
        const r = S.queue[i], m = p.moved?.[String(i)];
        return m ? { ...r, _moved: { after: m.after.map((j) => reqKey(S.queue[j])), why: m.why } } : r;
      });
      saveQueue();
      render();
      schedulePlan(0);                               // preview again, in the new order
      return;
    }
    // bypasses no longer needed (their change is gone, or its requirement is met now) are dropped
    const used = new Set(p.bypassed || []);
    if (S.bypass.some((b) => !used.has(b))) { S.bypass = S.bypass.filter((b) => used.has(b)); saveQueue(); }
    p.n = S.queue.length;
    S.plan = p;
    box.classList.remove("muted");
    const lines = [];
    p.blockers.forEach((b) => lines.push(`<div class="blocker">${esc(b)}</div>`));
    p.log.filter((l) => l.index == null).forEach((l) => lines.push(`<div class="${l.kind}">${esc(l.text)}</div>`));
    if (p.errors.length) lines.push(`<div class="error">${p.errors.length} change${p.errors.length > 1 ? "s" : ""} can't be made yet (see above): fix or remove ${p.errors.length > 1 ? "them" : "it"} to apply.</div>`);
    const n = p.log.filter((l) => l.kind !== "warn").length;
    if (!p.errors.length && n) lines.push(`<div class="change">${n} step${n > 1 ? "s" : ""} in all, written top to bottom in one go.</div>`);
    box.innerHTML = lines.join("") || `<span class='muted'>No change.</span>`;
    $("#applyBtn").disabled = !!(p.errors.length || p.blockers.length || !p.log.some((l) => l.kind !== "warn"));
  } catch (e) {
    box.innerHTML = `<div class="error">${esc(e.message)}</div>`;
    $("#applyBtn").disabled = true;
  }
  drawQueue();
}

async function apply() {
  if (!S.queue.length) return;
  const n = S.queue.length, b = S.bypass.length;
  if (!await ask(`Write ${n} change${n > 1 ? "s" : ""} to ${S.state.name}, in the order listed${b ? `, with ${b} requirement${b > 1 ? "s" : ""} bypassed` : ""}? A backup of the character is made first.`,
  "Write changes")) return;
  $("#applyBtn").disabled = true;
  try {
    const r = await api("/api/apply", { charid: S.charid, requests: requests(), options: options() });
    S.queue = []; S.bypass = [];
    banner(r.written ? `Written. Backup: <code>${esc(r.backup)}</code> (Backups tab, or the launcher's Co-op › Restore, puts it back).`
      : "Nothing to write.", "ok");
    await loadChars();
    await loadState();
    queueChanged();
  } catch (e) {
    banner(esc(e.message), "bad");
    schedulePlan();
  }
}

// ---------------------------------------------------------------- loading
async function loadStatus() {
  const seq = S.langSeq;
  S.status = await api("/api/status");
  const st = S.status;
  const was = S.lang;
  // (a status asked for before a language switch answered after it: its language is the old one)
  if (seq === S.langSeq) S.lang = st.lang === "ja" ? "ja" : "en";
  applyLang();
  const pills = [];
  pills.push(st.db_up ? `<span class="pill ok">Database running (port ${st.db_port})${st.started_db ? ` <button id="stopDb">Stop</button>` : ""}</span>`
    : `<span class="pill bad">Database stopped <button id="startDb">Start database</button></span>`);
  pills.push(st.map_running ? `<span class="pill bad">World running — edits blocked (STOP it in the launcher)</span>`
    : `<span class="pill ok">World stopped — safe to edit</span>`);
  pills.push(`<span class="pill">Era: ${esc(st.era.join(", "))} · cap ${st.max_level}</span>`);
  if (S.restarts && !S.restartBusy) drawRestarts();                // its texts follow a language switch
  if (S.lang === "ja" && st.names_ja === false)
    pills.push(`<span class="pill note">Game names come from the FFXI client, which could not be read: they are shown in English</span>`);
  $("#status").innerHTML = pills.join("");
  const sb = $("#startDb"); if (sb) sb.onclick = async () => { sb.disabled = true; sb.textContent = "Starting…"; $("#panel").innerHTML = "<p class='muted'>Starting the database…</p>"; try { await api("/api/start-db", {}); await boot(); } catch (e) { banner(esc(e.message), "bad"); } };
  const xb = $("#stopDb"); if (xb) xb.onclick = async () => { await api("/api/stop-db", {}); await loadStatus(); };
  // the language was changed elsewhere (another tab of the editor): read the names again
  if (was && was !== S.lang && S.catalog) reloadLang();
}

async function loadState() {
  S.state = await api(`/api/state?charid=${S.charid}`);
  render();
}

async function loadChars() {
  S.chars = await api("/api/characters");
  const sel = $("#charSelect");
  sel.innerHTML = S.chars.map((c) => `<option value="${c.charid}">${esc(c.name)} — ${esc(c.job)}${c.hardcore ? " [HC]" : ""}</option>`).join("");
  if (!S.chars.some((c) => c.charid === S.charid)) S.charid = S.chars[0]?.charid ?? null;
  if (S.charid) sel.value = S.charid;
}

async function boot() {
  try {
    await loadStatus();
    if (!S.status.db_up) { $("#panel").innerHTML = "<p class='muted'>Start the database to load characters.</p>"; return; }
    if (!S.catalog) $("#panel").innerHTML = "<p class='muted'>Loading characters…</p>";
    S.catalog = await api("/api/catalog");
    await loadChars();
    if (!S.chars.length) { $("#panel").innerHTML = `<p>No characters on your accounts yet.</p>`; return; }
    const sel = $("#charSelect");
    sel.onchange = async () => {
      const next = +sel.value;
      if (S.queue.length && !await ask("Drop the pending changes and switch character?", "Switch")) { sel.value = S.charid; return; }
      S.queue = []; S.bypass = []; saveQueue();
      S.charid = next; loadQueue(); banner(""); await loadState(); queueChanged();
    };
    loadQueue();
    await loadState();
    queueChanged();
  } catch (e) {
    banner(esc(e.message), "bad");
  }
}

// ---------------------------------------------------------------- updates
// One look at GitHub's latest release when the editor opens (it can be turned off on the Backups tab).
async function checkUpdate(force = false) {
  try { S.update = await api("/api/update" + (force ? "?force=1" : "")); }
  catch (e) { S.update = { error: e.message }; }
  drawUpdate();
  if (S.tab === "backups") render();
}
function drawUpdate() {
  const u = S.update, el = $("#update");
  if (!u || !u.newer || S.updateLater) { el.className = "banner update hidden"; el.innerHTML = ""; return; }
  el.className = "banner update";
  const mb = (u.size / 1048576).toFixed(1);
  el.innerHTML = `<span><b>Version ${esc(u.latest)} is out</b> (this is ${esc(u.current)}).</span>
    ${u.can_install ? `<button id="updNow">Update now</button><span class="muted small">downloads ${mb} MB from GitHub, then the editor restarts</span>`
      : `<span class="muted small">${esc(u.why_not || "")}</span>`}
    <a href="${esc(u.notes_url)}" target="_blank" rel="noopener">What's new</a><button id="updLater">Later</button>`;
  $("#updLater").onclick = () => { S.updateLater = true; drawUpdate(); };
  const now = $("#updNow");
  if (now) now.onclick = async () => {
    const n = S.queue.length;
    if (!await ask(`Update to ${u.latest}? The editor closes and opens again by itself in a few seconds${n ? `; the ${n} change${n > 1 ? "s" : ""} not yet applied will be lost` : ""}.`,
    "Update now")) return;
    now.disabled = true; now.textContent = "Downloading…";
    try {
      await api("/api/update", { action: "install" });
      el.innerHTML = `<span><b>Installing ${esc(u.latest)}…</b> The editor closes now and opens again by itself.</span>`;
    } catch (e) { now.disabled = false; now.textContent = "Update now"; banner(esc(e.message), "bad"); }
  };
}
// What runs old code: this editor (its files on disk are newer) and the world's map server (it loaded an older server
// half of the in-game editor than this editor needs). A bar offers to restart each; looked at now and every 30 s.
async function checkRestarts() {
  if (S.restartBusy) return;
  try { S.restarts = await api("/api/restarts"); } catch { return; }
  drawRestarts();
}
function drawRestarts(note = "", kind = "") {
  const r = S.restarts, el = $("#restarts");
  const lines = [], later = S.ui.restartLater || {};
  const laterBtn = (what) => `<button class="ghost" data-rlater="${what}">Later</button>`;
  if (r?.editor.newer && r.editor.can_restart && later.editor !== r.editor.on_disk)
    lines.push(`<div class="rline"><span><b>Editor ${esc(r.editor.on_disk)} is on this PC</b>; this page runs ${esc(r.editor.running)}.</span>
      <button id="rsEditor">Restart editor</button>
      <span class="muted small">a few seconds; pending changes stay</span>${laterBtn("editor")}</div>`);
  if (r?.world.outdated && later.world !== `${r.world.loaded}>${r.world.bundled}`) {
    const w = r.world, loaded = w.loaded ? esc(w.loaded) : "an older one (before 2.4.0)";
    // before 2.4.0 the world can't take removals while you play; from 2.4.0 on a restart only brings the newer copy
    const why = w.loaded ? "a restart brings it in when it suits you"
      : "needed to remove items while you play";
    const hint = note ? "" : w.launcher === "running" ? "You're in the game: quit it first (the map server stays up), or STOP and PLAY in the launcher."
      : w.launcher == null ? "The launcher isn't taking requests (is it open?): STOP and PLAY there instead."
      : "Nobody is in the world now: the restart takes about a minute.";
    lines.push(`<div class="rline"><span><b>The map server runs the in-game editor's server half ${loaded}</b>; this editor needs ${esc(w.bundled)} or newer (${why}).</span>
      <button id="rsWorld" ${w.launcher === "kept" || w.launcher === "idle" ? "" : "class=\"ghost\""}>Restart map server</button>
      ${hint ? `<span class="muted small">${hint}</span>` : ""}${laterBtn("world")}</div>`);
  }
  if (note) lines.push(`<div class="rline ${kind}">${note}</div>`);
  el.className = lines.length ? "banner update" : "banner update hidden";
  el.innerHTML = lines.join("");
  const ed = $("#rsEditor");
  if (ed) ed.onclick = restartEditor;
  const wb = $("#rsWorld");
  if (wb) wb.onclick = restartWorld;
  // "Later": this version is not offered again until the page is opened again
  el.querySelectorAll("[data-rlater]").forEach((b) => b.onclick = () => {
    S.ui.restartLater = { ...(S.ui.restartLater || {}),
      [b.dataset.rlater]: b.dataset.rlater === "editor" ? r.editor.on_disk : `${r.world.loaded}>${r.world.bundled}` };
    drawRestarts();
  });
}
async function restartWorld() {
  S.restartBusy = true;
  drawRestarts("Asking the launcher…");
  let r;
  try { r = await api("/api/restart-world", {}); } catch (e) { S.restartBusy = false; drawRestarts(esc(e.message), "bad"); return; }
  if (!r.ok) { S.restartBusy = false; await checkRestarts(); drawRestarts(esc(r.message), "bad"); return; }
  drawRestarts(`${esc(r.message)} <span class="muted small">Waiting for the map server…</span>`);
  // the launcher has started it: wait until the new server half says it is loaded
  for (let i = 0; i < 60; i++) {
    await new Promise((res) => setTimeout(res, 3000));
    try { S.restarts = await api("/api/restarts"); } catch { continue; }
    if (!S.restarts.world.outdated && S.restarts.world.map_running) {
      S.restartBusy = false;
      drawRestarts(esc(`The map server is up with server half ${S.restarts.world.loaded}. Removing items while you play works now.`), "ok");
      await loadStatus();
      if (S.charid) await loadState();
      return;
    }
  }
  S.restartBusy = false;
  drawRestarts(esc("The map server hasn't come up with the new server half yet: look at the launcher's window."), "bad");
}
async function restartEditor() {
  const want = S.restarts?.editor.on_disk;
  S.restartBusy = true;
  drawRestarts(`Restarting the editor on ${esc(want)}…`);
  try { await api("/api/restart-editor", {}); } catch (e) { S.restartBusy = false; drawRestarts(esc(e.message), "bad"); return; }
  // the new copy has a new page (and a new key): reload once it serves its own version (index.html's editor-version)
  for (let i = 0; i < 60; i++) {
    await new Promise((res) => setTimeout(res, 700));
    try {
      const page = await (await fetch("/", { cache: "no-store" })).text();
      if (page.includes(`v${want} `)) { location.reload(); return; }
    } catch { /* between the two copies */ }
  }
  S.restartBusy = false;
  drawRestarts(esc("The editor didn't come back: start it again from the launcher (or run_editor)."), "bad");
}

function updateCard() {
  const u = S.update || {};
  const line = u.error ? esc(u.error) : !u.enabled ? "Not checking."
    : u.newer ? `Version ${esc(u.latest)} is out (see the bar at the top).`
    : u.latest ? `This is the latest version (${esc(u.current)}).` : "Checking…";
  return `<div class="card"><h3>Updates</h3>
    <div class="row"><label><input type="checkbox" id="updAuto" ${u.enabled !== false ? "checked" : ""}> Check for a new version when the editor opens</label>
      <button id="updCheck">Check now</button></div>
    <p class="muted small">${line} The check asks GitHub for the editor's latest release, and nothing else; updating downloads it from there and checks it against GitHub's checksum.</p></div>`;
}

// ---------------------------------------------------------------- tabs
function render() {
  if (!S.state || !S.catalog) return;
  const fn = TABS[S.tab];
  const panel = $("#panel");
  // A redraw after each click would put every scrolling list back at the top: each one's place is kept, found again
  // by the heading it sits under (a bag's name, "Delivery box"...), and the page's own scroll too.
  const listKey = (el, i) => {
    const h = el.closest(".card, .bag")?.querySelector("h3, h4");
    const text = h ? [...h.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent).join("").trim() : "";
    return `${S.tab}|${text || "#" + i}`;
  };
  const kept = {};
  panel.querySelectorAll(".list").forEach((el, i) => { if (el.scrollTop) kept[listKey(el, i)] = el.scrollTop; });
  const pageY = window.scrollY, panelY = panel.scrollTop;
  // the Bags tab takes the pending changes' column while nothing is queued (removals while playing don't queue)
  $("main").classList.toggle("wide", S.tab === "bags" && !S.queue.length);
  panel.innerHTML = fn.html();
  fn.bind?.(panel);
  panel.querySelectorAll(".list").forEach((el, i) => { const y = kept[listKey(el, i)]; if (y) el.scrollTop = y; });
  if (panel.scrollTop !== panelY) panel.scrollTop = panelY;
  if (window.scrollY !== pageY) window.scrollTo(0, pageY);
}

const queued = (pred) => S.queue.find(pred);

// ---------------------------------------------------------------- bags: icons, sorting, picking several, item windows
// An item's icon as the game draws it, read from the player's client (none without one).
const iconImg = (id) => S.state?.item_icons ? `<img class="icon" src="/icons/${id}.png" alt="" loading="lazy" width="32" height="32" draggable="false">` : "";
// [key, label, first direction]: a second click on the same one turns it round
const BAG_SORTS = () => [["slot", "Bag order", 1], ["name", "Name", 1], ["got", "Got", -1],
  ["type", "Type", 1], ["level", "Level", -1], ["qty", "Qty", -1]];
const gotText = (t) => t == null ? "before tracking"
  : new Date(t * 1000).toLocaleString(undefined, { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
// the groups of each sort (none for bag order, name and quantity)
const dayText = (t) => {
  if (t == null) return "Before tracking";
  const d = new Date(t * 1000), today = new Date(), y = new Date(Date.now() - 86400000);
  if (d.toDateString() === today.toDateString()) return "Today";
  if (d.toDateString() === y.toDateString()) return "Yesterday";
  return d.toLocaleDateString(undefined, { year: "numeric", month: "long", day: "numeric", weekday: "short" });
};
// an item's menu split in two: "Weapons: Sword" -> ["Weapons", "Sword"] (the Japanese menu's "武器：片手剣" too)
const typeParts = (it) => {
  const t = it.type || "Other", m = /: |：/.exec(t);
  return m ? [t.slice(0, m.index), t.slice(m.index + m[0].length)] : [t, ""];
};
const BAG_GROUPS = {
  type: (it) => typeParts(it)[0],
  got: (it) => dayText(it.got),
  level: (it) => (it.level ? `Lv ${Math.max(1, Math.floor(it.level / 10) * 10)}–${Math.floor(it.level / 10) * 10 + 9}` : "No level (not gear)"),
};
// a bag item's key: its place and what is there (a pick stays only while the same item is in that place)
const bagKey = (bag, it) => `${bag}:${it.slot}:${it.item}`;

function sortBagItems(items) {
  const key = S.ui.bagSort || "slot";
  const first = BAG_SORTS().find((x) => x[0] === key)?.[2] ?? 1;
  const dir = S.ui.bagDir ?? first;
  const coll = new Intl.Collator(S.lang === "ja" ? "ja" : "en", { numeric: true, sensitivity: "base" });
  const cmp = {
    slot: (a, b) => a.slot - b.slot,
    name: (a, b) => coll.compare(a.name, b.name),
    got: (a, b) => (a.got ?? 0) - (b.got ?? 0),
    type: (a, b) => (a.type_key < b.type_key ? -1 : a.type_key > b.type_key ? 1 : 0),
    level: (a, b) => a.level - b.level,
    qty: (a, b) => a.qty - b.qty,
  }[key] || ((a, b) => a.slot - b.slot);
  return [...items].sort((a, b) => dir * cmp(a, b) || coll.compare(a.name, b.name) || a.slot - b.slot);
}

// The Bags tab shows a bag with every item of it on one screen (a bag holds at most 80): small tiles in columns. Since
// (own 0.9.0) two bags side by side (the Inventory and the Mog Safe, at first): drag a tile onto the other bag, or onto any
// bag's tab, to move it there (picked items go together). "Side by side" turns the second bag off.
const bagById = (s, id) => s.bags.find((b) => b.id === id);
function shownBags(s) {
  const left = bagById(s, S.ui.bagShown) || s.bags[0];
  S.ui.bagShown = left.id;
  if (S.ui.bagSide === false || s.bags.length < 2) return [left];
  let right = bagById(s, S.ui.bagShown2);
  if (!right || right.id === left.id)
    right = (left.id !== 1 && bagById(s, 1)) || (left.id !== 0 && bagById(s, 0)) || s.bags.find((b) => b.id !== left.id);
  S.ui.bagShown2 = right.id;
  return [left, right];
}
const canChangeItems = (s) => ["live", "stopped"].includes((s.live || {}).mode);

function bagsHtml(s) {
  const all = new Set(s.bags.flatMap((b) => b.items.map((it) => bagKey(b.id, it))));
  S.ui.isel = (S.ui.isel || []).filter((k) => all.has(k));         // picks of items no longer there are dropped
  const sel = new Set(S.ui.isel);
  const live = s.live || { mode: "stopped" };
  if (!s.bags.length) return `<h2>Bags</h2><p class="muted">No bags.</p>`;
  const panes = shownBags(s);
  const list = !!S.ui.adPane;                     // the auto-drop list in place of the second bag
  if (list) panes.length = 1;
  const two = list || panes.length > 1;
  const key = S.ui.bagSort || "slot";
  const dirNow = S.ui.bagDir ?? (BAG_SORTS().find((x) => x[0] === key)?.[2] ?? 1);
  const sorts = BAG_SORTS().map(([k, label]) => `<button data-bagsort="${k}" class="${k === key ? "on" : ""}">${label}${k === key && k !== "slot" ? (dirNow > 0 ? " ↑" : " ↓") : ""}</button>`).join("");
  const picksIn = (b) => b.items.filter((it) => sel.has(bagKey(b.id, it))).length;
  const tabs = s.bags.map((b) => `<button data-bagshow="${b.id}" data-drop="${b.id}" class="${b.id === panes[0].id ? "on" : ""} ${two && b.id === panes[1]?.id ? "on2" : ""}">${esc(b.name)} <span class="muted small">${b.items.length}/${b.size}</span>${picksIn(b) ? ` <span class="tag pend">${picksIn(b)}</span>` : ""}</button>`).join("");
  const n = sel.size;
  const mode = {
    live: `<span class="pill ok" title="Moves and removals happen in the game at once (a backup is saved before a removal).">Playing: changes at once</span>`,
    stopped: `<span class="pill" title="Moves are written at once; removals line up under Pending changes and Apply writes them.">World stopped</span>`,
  }[live.mode] || `<span class="pill warn" title="${esc(live.why || "")}">World running: can't change items now</span>`;
  const canChange = canChangeItems(s);
  const help = `Move items: drag an item onto the other bag, or onto any bag's tab at the top. Picked items go together when you drag one of them. Or pick items and choose a bag under "Move picked to". Each goes to the first free slot of that bag, as in the game's own menu. While you play, it happens in the game at once (from anywhere, the Mog Safe too).
Pick items: tick an item's box (or Ctrl+click it), Shift+click for every item between, drag a box over several (starting on a picked item unpicks), or a group's box for the whole group.
Keyboard: arrows move (Up/Down down the list, Left/Right across), Space picks, Shift+arrow picks while moving, Ctrl+A picks the bag, Esc clears, Delete removes the picked items.
Hover over an item (or move to it with the arrows) for the game's item window, with what the item is used for. Click the item to keep the window open: its names (NMs, quests, missions, NPCs) open their wiki page in your browser. ×, Esc or a click elsewhere closes it.
More: + on an item (when you point at it) adds more of it to that bag, at first enough to fill its stack. With the world stopped it waits under Pending changes; while you play it happens in the game at once.
Stack: a bag with part stacks of the same item shows a Stack button at its top. It merges them, as the game's own Sort does. While you play, the in-game add-on asks the game to do it.
Auto drop: pick items and press "Auto drop picked", or drag them onto the Auto-drop list tab. From then on the in-game add-on throws every one of them away as soon as it is in the Inventory, the ones there now too. Other bags are left alone. The tab opens the list beside the bag: ✕ on an item takes it off, so it is kept again.
The time under each item is when the editor first saw it in the bag: the world doesn't record it. "Before tracking": it was there before ${gotText(s.items_since)}.`;
  const moveTo = s.bags.map((b) => `<option value="${b.id}">${esc(b.name)} (${b.size - b.used} free)</option>`).join("");
  const adTab = `<button data-pane2="auto" data-drop="auto" class="adtab" title="Show the items thrown away automatically in the second pane (drag items here to add them)">Auto-drop list <span class="muted small">${autoDrop(s).items.length}</span></button>`;
  return `<div class="bagtabs">${tabs}${two ? "" : adTab}<span class="grow"></span>${mode}</div>
    <div class="bagbar"><span class="muted small">Sort</span>${sorts}
      <span class="help" tabindex="0" title="${esc(help)}${live.why && !canChange ? esc("\n\n" + live.why) : ""}">?</span>
      <span class="grow"></span>
      <label class="small"><input type="checkbox" id="bagSide" ${two ? "checked" : ""} ${s.bags.length < 2 ? "disabled" : ""}> Two bags side by side</label></div>
    <div class="pickbar">
      <span class="picked ${n ? "" : "muted"}">${n} picked</span>
      <select id="movePicked" ${n && canChange ? "" : "disabled"} title="Move the picked items to another bag">
        <option value="">Move ${n || ""} picked to…</option>${moveTo}</select>
      <button class="danger big" id="rmPicked" ${n && canChange ? "" : "disabled"}>Remove ${n || ""} picked</button>
      <button class="big" id="adPicked" ${n ? "" : "disabled"} title="Put the picked items on the auto-drop list: the in-game add-on throws them away whenever they are in the Inventory">Auto drop ${n || ""} picked</button>
      <button class="ghost" id="pickNone" ${n ? "" : "disabled"}>Clear</button>
      <span class="muted small">drag an item to another bag: move · box / Ctrl+click · Shift+click · drag a box · arrows + Space · Delete</span></div>
    <div class="bagpanes ${two ? "two" : ""}">${panes.map((b, i) => bagPane(s, b, i, sel, two)).join("")}${list ? autoDropPane(s) : ""}</div>`;
}

// The second pane's tabs: every bag, then the auto-drop list. Items can be dropped on them, as on the bags' tabs above.
function paneTabs(s, shown) {
  const tab = (id, name, title) => `<button data-pane2="${id}" data-drop="${id}" class="${id === shown ? "on" : ""}" title="${esc(title)}">${esc(name)}</button>`;
  return `<div class="panetabs">${s.bags.map((b) => tab(b.id, b.name, `${b.items.length}/${b.size}`)).join("")}${tab("auto", "Auto-drop list", "Items thrown away automatically (drag items here to add them)")}</div>`;
}

// Stacking (own 0.14.0): how many slots the bag's Stack button frees. Part stacks of the same item (not worn) merge, as
// the game's own Sort does: n part stacks holding q in all become ceil(q / stack size).
function stackFrees(bag) {
  const parts = {};
  for (const it of bag.items) {
    if (it.equipped || it.moving || !(it.stack > 1) || it.qty >= it.stack) continue;
    const g = (parts[it.item] ||= { n: 0, q: 0, size: it.stack });
    g.n++; g.q += it.qty;
  }
  return Object.values(parts).reduce((sum, g) => sum + g.n - Math.ceil(g.q / g.size), 0);
}
// More of an item (own 0.15.0): the tile's + asks how many (at first, enough to fill its stack). With the world stopped
// it is a Give under Pending changes, which tops up the stacks in that bag first; while you play it happens in the game at
// once (the world's server half gives it, moves it to the bag, and the in-game add-on stacks the bag).
async function addMore(bagId, slot) {
  const s = S.state, b = bagById(s, bagId), it = b?.items.find((x) => x.slot === slot);
  if (!it) return;
  const mode = (s.live || {}).mode;
  if (!canChangeItems(s)) { banner(esc((s.live || {}).why || "Items can't be added now."), "bad"); return; }
  const stack = it.stack || 1;
  const fill = stack > 1 && it.qty < stack ? stack - it.qty : stack;
  const what = stack > 1 ? `${it.name}? It has ${it.qty} here; a full stack is ${stack}.` : `${it.name}?`;
  const when = mode === "live" ? "It happens in the game at once." : "It waits under Pending changes until you press Apply.";
  const n = await askNumber(`Add how many ${what} ${when}`, fill, "Add");
  if (!n) return;
  if (mode === "stopped") {
    enqueue({ op: "add_item", item: it.item, qty: n, container: bagId, label: it.name });
    banner(esc(`Under Pending changes: give ${n} × ${it.name} → ${b.name}. Press Apply to write it.`), "ok");
    return;
  }
  await giveNow(it.item, n, bagId, it.name);
}
// While you play (own 0.15.0): gives at once in the game, through the world's server half, as removals and moves are done
// (the Bags tab's + and the Items & Gil tab's Add).
async function giveNow(item, qty, bagId, name) {
  banner(esc(`Adding ${qty} × ${name} in the game…`));
  try {
    const r = await api("/api/live-give", { charid: S.charid, item, qty, bag: bagId });
    banner(esc(r.text), r.kind === "ok" ? "ok" : "bad");
  } catch (e) { banner(esc(e.message), "bad"); }
  await loadState();
}

async function stackBags(bags) {
  banner("Stacking…");
  try {
    const r = await api("/api/stack", { charid: S.charid, bags });
    banner(r.results.map((x) => esc(x.text)).join("<br>"), "ok");
  } catch (e) { banner(esc(e.message), "bad"); }
  await loadState();
}

// One bag: its header (which bag, how full, a box for all of it) and its tiles. The whole pane takes items dropped on it.
function bagPane(s, bag, side, sel, two) {
  const live = s.live || { mode: "stopped" };
  const key = S.ui.bagSort || "slot";
  const queuedRm = (it) => live.mode === "stopped" && queued((r) => r.op === "remove_item" && r.container === bag.id && r.slot === it.slot);
  const items = sortBagItems(bag.items);
  const free = items.filter((it) => !queuedRm(it));
  const dropped = new Set(autoDrop(s).items.map((x) => x.item));
  const allOn = free.length > 0 && free.every((it) => sel.has(bagKey(bag.id, it)));
  // grouped by what they are sorted by, a header (one tile's room, with a box for the whole group) before each group;
  // the second line says what the sort is about first
  const groupOf = BAG_GROUPS[key];
  const groups = {};
  if (groupOf) items.forEach((it) => (groups[groupOf(it)] ||= []).push(it));
  const focus = items.some((it) => bagKey(bag.id, it) === S.ui.bagFocus) ? S.ui.bagFocus : (items[0] && bagKey(bag.id, items[0]));
  let lastGroup = null;
  const tiles = items.map((it) => {
    const rq = queuedRm(it), k = bagKey(bag.id, it);
    const lv = it.level ? `Lv${it.level}` : "";
    const sub = ({
      type: [typeParts(it)[1], lv, it.jobs, it.level ? "" : gotText(it.got)],
      level: [lv, it.jobs, it.type],
      got: [gotText(it.got), it.type],
      qty: [it.qty > 1 ? `${it.qty} in the stack` : "", it.type],
    }[key] || [it.type, lv, gotText(it.got)]).filter(Boolean).join(" · ");
    let head = "";
    if (groupOf && groupOf(it) !== lastGroup) {
      lastGroup = groupOf(it);
      const members = groups[lastGroup].filter((x) => !queuedRm(x));
      const on = members.length > 0 && members.every((x) => sel.has(bagKey(bag.id, x)));
      head = `<div class="ghead" title="Pick or unpick the whole group"><label class="gpick"><input type="checkbox" tabindex="-1" ${on ? "checked" : ""} ${members.length ? "" : "disabled"}><span>${esc(lastGroup)}</span></label><b>${groups[lastGroup].length}</b></div>`;
    }
    return `${head}<div class="tile ${rq ? "pending" : ""} ${it.moving ? "moving" : ""} ${sel.has(k) ? "sel" : ""}" data-iid="${it.item}" data-k="${k}" tabindex="${k === focus ? 0 : -1}">
      <input type="checkbox" data-isel="${k}" tabindex="-1" ${sel.has(k) ? "checked" : ""} ${rq || it.moving ? "disabled" : ""} aria-label="pick">
      ${iconImg(it.item)}<span class="tname"><span class="tline">${esc(it.name)}${it.qty > 1 ? `<b class="qty"> ×${it.qty}</b>` : ""}${it.equipped ? `<span class="tag main">E</span>` : ""}</span><span class="tsub">${dropped.has(it.item) ? `<span class="tag drop" title="On the auto-drop list">auto drop</span>` : ""}${esc(sub)}</span></span>
      ${it.rare ? "" : `<button class="more" data-more="${bag.id}:${it.slot}" tabindex="-1" ${rq || it.moving ? "disabled" : ""} title="Add more of this item to this bag">+</button>`}
      <button class="x" data-rm="${bag.id}:${it.slot}" tabindex="-1" data-label="${esc(it.name)}" ${rq || it.moving ? "disabled" : ""} title="Remove this item">✕</button></div>`;
  }).join("");
  const frees = stackFrees(bag);
  const which = two && side === 1
    ? paneTabs(s, bag.id)
    : `<b>${esc(bag.name)}</b>`;
  return `<section class="bagpane" data-drop="${bag.id}">
      <div class="panehead">${which}<span class="muted small">${bag.items.length}/${bag.size}</span><span class="grow"></span>
        ${frees ? `<button class="small" data-stack="${bag.id}" title="Merge the part stacks of the same item, as the game's own Sort does (${frees} slot${frees === 1 ? "" : "s"} freed). While you play, the in-game add-on asks the game to do it.">Stack <span class="muted">frees ${frees}</span></button>` : ""}
        ${items.length ? `<label class="pickall small"><input type="checkbox" data-bagall="${bag.id}" ${allOn ? "checked" : ""} ${free.length ? "" : "disabled"}> All</label>` : ""}</div>
      ${items.length ? `<div class="tiles" data-bag="${bag.id}">${tiles}</div>`
    : `<p class="muted empty">This bag is empty.${two ? " Drag items here." : ""}</p>`}
    </section>`;
}

// what to remove ([{bag, slot, item, name}]) for these bag keys
const bagPicks = (keys) => keys.map((k) => {
  const [bag, slot] = k.split(":").map(Number);
  const it = S.state.bags.find((b) => b.id === bag)?.items.find((x) => x.slot === slot);
  return it && { bag, slot, item: it.item, name: it.name, equipped: it.equipped };
}).filter(Boolean);

// Removing: with the world stopped, onto the queue as before; while playing, straight into the game (after a yes).
async function removeFromBags(picks) {
  if (!picks.length) return;
  if ((S.state.live || {}).mode !== "live") {
    for (const p of picks) {
      S.queue = S.queue.filter((x) => keyOf(x) !== `rm:${p.bag}:${p.slot}`);
      S.queue.push({ op: "remove_item", container: p.bag, slot: p.slot, label: p.name });
    }
    S.ui.isel = [];
    queueChanged();
    return;
  }
  const names = picks.slice(0, 6).map((p) => p.name).join(", ") + (picks.length > 6 ? ` and ${picks.length - 6} more` : "");
  const worn = picks.some((p) => p.equipped) ? " Equipped items are refused: take them off in the game first." : "";
  if (!await ask(`Remove ${picks.length} item${picks.length === 1 ? "" : "s"} from the game now? ${names}. A backup is saved first.${worn}`, "Remove now")) return;
  banner(`Removing ${picks.length} item(s) in the game…`);
  try {
    const r = await api("/api/live-remove", { charid: S.charid, items: picks.map(({ bag, slot, item }) => ({ bag, slot, item })) });
    const ok = r.results.filter((x) => x.kind === "ok"), bad = r.results.filter((x) => x.kind !== "ok");
    S.ui.isel = [];
    banner(`${esc(`Removed in the game: ${ok.length} of ${r.results.length}. Backup: ${r.backup}`)}
      ${bad.length ? `<br>${bad.map((x) => esc(x.text)).join("<br>")}` : ""}`, bad.length ? "bad" : "ok");
  } catch (e) { banner(esc(e.message), "bad"); }
  await loadState();
}

// The auto-drop list (own 0.12.0): items the in-game add-on throws away whenever they are in the Inventory. The list
// is kept by the editor and works with the world stopped or running. The Auto-drop list tab opens it as the second pane, in
// place of the second bag; items dragged onto the pane or the tab go on it.
const autoDrop = (s) => s.autodrop || { on: true, items: [], why: null };
function autoDropPane(s) {
  const ad = autoDrop(s);
  const tiles = ad.items.map((x) => {
    const held = s.bags.map((b) => [b.name, b.items.filter((it) => it.item === x.item).reduce((n, it) => n + it.qty, 0)]).filter(([, n]) => n);
    return `<div class="tile" data-iid="${x.item}" data-k="drop:${x.item}" tabindex="0">${iconImg(x.item)}<span class="tname"><span class="tline">${esc(x.name)}</span>
      <span class="tsub">${esc(held.map(([bag, n]) => `${bag} ×${n}`).join(" · ") || "none in your bags")}</span></span>
      <button class="x" data-adoff="${x.item}" tabindex="-1" title="Take ${esc(x.name)} off the list: it is kept again" aria-label="Take ${esc(x.name)} off the list">✕</button></div>`;
  }).join("");
  return `<section class="bagpane adpane ${ad.on ? "" : "off"}" data-drop="auto">
      <div class="panehead">${paneTabs(s, "auto")}<span class="muted small">${ad.items.length}</span>
        <label class="small" title="Off: nothing is thrown away, and the list is kept"><input type="checkbox" id="adOn" ${ad.on ? "checked" : ""}> ${ad.on ? "On" : "Off"}</label>
        <span class="grow"></span><button class="ghost" id="adClose" title="Close the list" aria-label="Close the auto-drop list">✕ Close</button></div>
      ${ad.why && ad.items.length ? `<div class="warnline small">${esc(ad.why)}</div>` : ""}
      ${tiles ? `<div class="tiles">${tiles}</div>` : `<p class="muted empty">Nothing on the list. Drag items here, or pick them and press "Auto drop picked".</p>`}
    </section>`;
}
async function changeAutoDrop(change, said) {
  try {
    S.state.autodrop = await api("/api/autodrop", { charid: S.charid, ...change });
    if (said) banner(esc(said), "ok");
  } catch (e) { banner(esc(e.message), "bad"); }
  render();
}
async function addAutoDrop(picks) {
  const listed = new Set(autoDrop(S.state).items.map((x) => x.item));
  const worn = new Set(picks.filter((p) => p.equipped).map((p) => p.item));
  const fresh = new Map(picks.filter((p) => !listed.has(p.item) && !worn.has(p.item)).map((p) => [p.item, p.name]));
  const wornText = worn.size ? " What you are wearing is left out: take it off in the game first." : "";
  if (!fresh.size) { banner(esc(worn.size ? wornText.trim() : "Already on the auto-drop list."), worn.size ? "bad" : ""); return; }
  const all = [...fresh.values()], names = all.slice(0, 6).join(", ") + (all.length > 6 ? ` and ${all.length - 6} more` : "");
  const elsewhere = picks.some((p) => p.bag !== 0 && fresh.has(p.item)) ? " Those in other bags stay there until you remove them or move them to the Inventory." : "";
  // (own 0.13.4) added at once, no yes/no: the list opens beside the bag, where ✕ takes a wrong pick off again
  S.ui.isel = [];
  S.ui.adPane = true;
  await changeAutoDrop({ add: [...fresh.keys()] }, `On the auto-drop list: ${names}.${elsewhere}${wornText}`);
}

// Moving (own 0.9.0): at once, with the world stopped (straight into the database) or while playing (in the game, through
// the world's server half). No question and no backup: a move takes nothing away, and dragging it back undoes it. The
// tiles go to the other bag straight away, marked as moving, until the editor or the world answers.
async function moveItems(picks, to) {
  const s = S.state;
  const target = bagById(s, to);
  if (!target) return;
  const worn = picks.filter((p) => p.equipped && p.bag !== to);
  picks = picks.filter((p) => p.bag !== to && !p.equipped);
  if (!picks.length) {
    if (worn.length) banner(esc("Equipped items stay where they are: take them off in the game first."), "bad");
    return;
  }
  if (!canChangeItems(s)) { banner(esc((s.live || {}).why || "Items can't be moved now."), "bad"); return; }
  const used = new Set(target.items.map((it) => it.slot));
  if (to === 0) used.add(0);
  for (const p of picks) {
    const src = bagById(s, p.bag), i = src?.items.findIndex((x) => x.slot === p.slot && x.item === p.item) ?? -1;
    let slot = 1;
    while (used.has(slot)) slot++;
    if (i < 0 || slot > target.size) continue;            // (a full bag: the answer says so)
    const [it] = src.items.splice(i, 1);
    used.add(slot);
    target.items.push({ ...it, slot, moving: true });
    src.used--;
    target.used++;
  }
  S.ui.isel = [];
  render();
  try {
    const r = await api("/api/move", { charid: S.charid, items: picks.map(({ bag, slot, item }) => ({ bag, slot, item })), to });
    const ok = r.results.filter((x) => x.kind === "ok"), bad = r.results.filter((x) => x.kind !== "ok");
    const name = target.name, where = r.live ? " in the game" : "";
    const said = ok.length === 1 && !bad.length
      ? `Moved ${picks[0].name} to the ${name}${where}.`
      : `Moved ${ok.length} of ${r.results.length} items to the ${name}${where}.`;
    const extra = bad.map((x) => `${esc(bagById(s, x.bag)?.items.find((it) => it.slot === x.slot)?.name || picks.find((p) => p.bag === x.bag && p.slot === x.slot)?.name || "")}: ${esc(x.text)}`)
      .concat(worn.length ? [esc(`${worn.length} equipped item(s) stayed: take them off first.`)] : []);
    banner(`${esc(said)}${extra.length ? `<br>${extra.join("<br>")}` : ""}`, bad.length || worn.length ? "bad" : "ok");
  } catch (e) { banner(esc(e.message), "bad"); }
  await loadState();
}

// Every item of a bag on one screen: as many columns as it takes for the rows to fit the window's height (tiles no
// narrower than 150 px; past that the page scrolls).
// As big as the screen allows: the tallest tiles (32 to 64 px; their text and icon grow with them) whose rows fit the
// window's height, each tile at least 5 times as wide as it is tall. Tiles run down the columns, like a list, so a
// group's header (one tile's room) sits above its items; a header that would end a column moves to the next one.
// Past the smallest size the page scrolls. With two bags side by side each fits its own half.
const TILE_MIN_H = 32, TILE_MAX_H = 64, TILE_RATIO = 5, TILE_NARROWEST = 130;
function fitTiles() {
  document.querySelectorAll("#panel .tiles").forEach((grid) => fitGrid(grid));
}
function fitGrid(grid, reserve = 0) {
  grid.querySelectorAll(".gap").forEach((e) => e.remove());
  const cells = [...grid.children].filter((c) => !c.classList.contains("marquee"));
  // the room under the grid: the panel's padding and border, then the page's margin
  const px = (el, prop) => parseFloat(getComputedStyle(el)[prop]) || 0;
  const below = px($("#panel"), "paddingBottom") + px($("#panel"), "borderBottomWidth") + px($("main"), "paddingBottom") + 2;
  const availH = innerHeight - (grid.getBoundingClientRect().top + window.scrollY) - below - reserve, W = grid.clientWidth;
  const lay = (rows) => {                       // where the gaps go, and how many cells that makes
    const gaps = [];
    let at = 0;
    cells.forEach((c, i) => {
      if (c.classList.contains("ghead") && rows > 1 && at % rows === rows - 1) { gaps.push(i); at++; }
      at++;
    });
    return { rows, gaps, cols: Math.ceil(at / rows) };
  };
  let pick = null;
  for (let h = TILE_MAX_H; h >= TILE_MIN_H && !pick; h -= 2) {
    const l = lay(Math.max(1, Math.floor(availH / h)));
    if (W / l.cols >= h * TILE_RATIO) pick = { ...l, h };
  }
  if (!pick) {                                  // a small window: the smallest tiles, a little narrower if that fits it all
    const l = lay(Math.max(1, Math.floor(availH / TILE_MIN_H)));
    if (W / l.cols >= TILE_NARROWEST) pick = { ...l, h: TILE_MIN_H };
  }
  if (!pick) {                                  // smaller still: as many columns as fit, and the page scrolls
    const cols = Math.max(1, Math.floor(W / (TILE_MIN_H * TILE_RATIO)));
    let rows = Math.ceil(cells.length / cols), l = lay(rows);
    while (l.cols > cols) l = lay(++rows);
    pick = { ...l, h: TILE_MIN_H };
  }
  pick.gaps.reverse().forEach((i) => { const g = document.createElement("div"); g.className = "gap"; cells[i].before(g); });
  grid.style.setProperty("--th", `${pick.h}px`);
  grid.style.gridTemplateRows = `repeat(${pick.rows}, ${pick.h}px)`;
  grid.style.gridTemplateColumns = `repeat(${pick.cols}, minmax(0, 1fr))`;
  // whatever sits below the grid in the panel (its padding, the page's margin) must fit too: if the panel still ends
  // below the window, fit again in that much less height
  const over = Math.ceil($("#panel").getBoundingClientRect().bottom + parseFloat(getComputedStyle($("main")).paddingBottom) - innerHeight);
  if (over > 0 && !reserve && pick.h > TILE_MIN_H) fitGrid(grid, over + 2);
}
window.addEventListener("resize", () => { if (S.tab === "bags") fitTiles(); });

function bindBags(p) {
  fitTiles();
  const allRows = [...p.querySelectorAll(".tile")];
  const usable = (r) => !r.querySelector("[data-isel]").disabled;
  const picked = () => S.ui.isel || [];
  // every change of the picks redraws; the keyboard's place (the focused item) is found again afterwards
  const setPicks = (keys) => {
    S.ui.isel = [...new Set(keys)];
    if (document.activeElement?.closest?.(".tiles")) S.ui.bagRefocus = true;
    render();
  };
  const pickRun = (keys, on) => setPicks(on ? [...picked(), ...keys] : picked().filter((x) => !keys.includes(x)));
  if (S.ui.bagRefocus) {
    S.ui.bagRefocus = false;
    const again = allRows.find((r) => r.dataset.k === S.ui.bagFocus);
    if (again) {
      again.focus({ preventScroll: true });
      if (again.matches(":focus-visible")) S.tipFor?.(again);       // (keyboard picks: its window stays open)
    }
  }
  p.querySelectorAll("[data-bagshow]").forEach((b) => b.onclick = () => {
    const id = +b.dataset.bagshow;
    if (id === S.ui.bagShown2) S.ui.bagShown2 = S.ui.bagShown;        // the bag shown on the right swaps sides
    S.ui.bagShown = id;
    render();
  });
  p.querySelectorAll("[data-pane2]").forEach((b) => b.onclick = () => {
    S.ui.adPane = b.dataset.pane2 === "auto";
    if (S.ui.adPane) { render(); return; }
    const id = +b.dataset.pane2;
    if (id === S.ui.bagShown) S.ui.bagShown = S.ui.bagShown2;
    S.ui.bagShown2 = id;
    render();
  });
  const side = $("#bagSide", p);
  if (side) side.onchange = () => { S.ui.bagSide = side.checked; if (!side.checked) S.ui.adPane = false; render(); };
  p.querySelectorAll("[data-bagsort]").forEach((b) => b.onclick = () => {
    const k = b.dataset.bagsort, first = BAG_SORTS().find((x) => x[0] === k)[2];
    if ((S.ui.bagSort || "slot") === k) S.ui.bagDir = -(S.ui.bagDir ?? first);
    else { S.ui.bagSort = k; S.ui.bagDir = first; }
    render();
  });
  p.querySelectorAll("[data-more]").forEach((b) => b.onclick = () => {
    const [bag, slot] = b.dataset.more.split(":").map(Number);
    addMore(bag, slot);
  });
  p.querySelectorAll("[data-stack]").forEach((b) => b.onclick = () => { b.disabled = true; stackBags([Number(b.dataset.stack)]); });
  p.querySelectorAll("[data-bagall]").forEach((box) => box.onchange = () => {
    const rows = [...p.querySelectorAll(`.tiles[data-bag="${box.dataset.bagall}"] .tile`)];
    pickRun(rows.filter(usable).map((r) => r.dataset.k), box.checked);
  });
  const none = $("#pickNone", p);
  if (none) none.onclick = () => setPicks([]);
  const rm = $("#rmPicked", p);
  if (rm) rm.onclick = () => removeFromBags(bagPicks(picked()));
  const adAdd = $("#adPicked", p);
  if (adAdd) adAdd.onclick = () => addAutoDrop(bagPicks(picked()));
  const adClose = $("#adClose", p);
  if (adClose) adClose.onclick = () => { S.ui.adPane = false; render(); };
  p.querySelectorAll(".adpane .tile").forEach((row) => {
    row.onclick = (e) => { if (!e.target.closest("button")) S.pinTip?.(row, e); };
    row.onkeydown = (e) => { if (e.key === "Delete") { e.preventDefault(); changeAutoDrop({ remove: [+row.dataset.iid] }); } };
  });
  const adOn = $("#adOn", p);
  if (adOn) adOn.onchange = () => changeAutoDrop({ on: adOn.checked });
  p.querySelectorAll("[data-adoff]").forEach((b) => b.onclick = () => changeAutoDrop({ remove: [+b.dataset.adoff] }));
  const mv = $("#movePicked", p);
  if (mv) mv.onchange = () => { if (mv.value !== "") moveItems(bagPicks(picked()), +mv.value); };
  p.querySelectorAll("[data-rm]").forEach((b) => b.onclick = () => {
    const [bag, slot] = b.dataset.rm.split(":").map(Number);
    removeFromBags(bagPicks([`${bag}:${slot}:${bagById(S.state, bag)?.items.find((x) => x.slot === slot)?.item}`]));
  });
  // a group's header (or its box) picks or unpicks the whole group
  const groupKeys = (h) => {
    const keys = [];
    for (let el = h.nextElementSibling; el && !el.classList.contains("ghead"); el = el.nextElementSibling)
      if (el.classList.contains("tile") && usable(el)) keys.push(el.dataset.k);
    return keys;
  };
  p.querySelectorAll(".ghead").forEach((h) => h.onclick = (e) => {
    e.preventDefault();
    const keys = groupKeys(h);
    pickRun(keys, keys.some((k) => !picked().includes(k)));
  });
  p.querySelectorAll(".tiles[data-bag]").forEach((grid) => bindBagGrid(grid, { usable, picked, setPicks, pickRun }));
}

// One bag's tiles: clicks, the keyboard, a box dragged over them to pick, and an item dragged out to another bag.
function bindBagGrid(grid, { usable, picked, setPicks, pickRun }) {
  const rows = [...grid.querySelectorAll(".tile")];
  const bag = +grid.dataset.bag;
  // a click on a tile's box (or Ctrl+click) picks it; Shift picks the run from the last one picked, in the order shown.
  // A plain click on the tile keeps its item window open (with its links).
  rows.forEach((row) => {
    row.onclick = (e) => {
      if (S.ui.dragged || e.target.closest("button")) return;
      if (!e.target.matches("[data-isel]") && !e.shiftKey && !e.ctrlKey && !e.metaKey) { S.pinTip?.(row, e); return; }
      if (!usable(row)) return;
      if (e.target.matches("[data-isel]")) e.preventDefault();          // the redraw sets the box
      const k = row.dataset.k, on = !picked().includes(k);
      let keys = [k];
      const a = e.shiftKey ? rows.findIndex((r) => r.dataset.k === S.ui.iselLast) : -1;
      if (a >= 0) { const b = rows.indexOf(row); keys = rows.slice(Math.min(a, b), Math.max(a, b) + 1).filter(usable).map((r) => r.dataset.k); }
      S.ui.iselLast = k;
      S.ui.bagFocus = k;
      pickRun(keys, on);
    };
    row.onfocus = () => { S.ui.bagFocus = row.dataset.k; };
  });

  // the keyboard: Up/Down go down the list (the tiles run down the columns), Left/Right to the nearest tile of the next
  // column; Space picks, Shift+arrow picks on the way, Ctrl+A the bag, Esc clears, Delete removes the picked items
  const across = (cur, dir) => {
    const r = cur.getBoundingClientRect(), cy = r.top + r.height / 2;
    let best = null, score = Infinity;
    for (const t of rows) {
      const b = t.getBoundingClientRect();
      const dx = dir * (b.left - r.left);
      if (dx < r.width / 2) continue;
      const s = dx + Math.abs(b.top + b.height / 2 - cy) * 6;
      if (s < score) { score = s; best = t; }
    }
    return best;
  };
  grid.onkeydown = (e) => {
    const cur = e.target.closest?.(".tile");
    if (!cur) return;
    const i = rows.indexOf(cur);
    let next = null;
    if (e.key === "ArrowDown") next = rows[i + 1];
    else if (e.key === "ArrowUp") next = rows[i - 1];
    else if (e.key === "ArrowRight") next = across(cur, 1);
    else if (e.key === "ArrowLeft") next = across(cur, -1);
    else if (e.key === "Home") next = rows[0];
    else if (e.key === "End") next = rows[rows.length - 1];
    else if (e.key === " ") {
      e.preventDefault();
      if (usable(cur)) { S.ui.iselLast = cur.dataset.k; pickRun([cur.dataset.k], !picked().includes(cur.dataset.k)); }
      return;
    } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a") {
      e.preventDefault();
      pickRun(rows.filter(usable).map((r) => r.dataset.k), true);
      return;
    } else if (e.key === "Escape") {
      setPicks([]);
      return;
    } else if (e.key === "Delete") {
      e.preventDefault();
      if (picked().length) removeFromBags(bagPicks(picked()));
      return;
    } else return;
    e.preventDefault();
    if (!next) return;
    rows.forEach((r) => { r.tabIndex = -1; });
    next.tabIndex = 0;
    next.focus({ preventScroll: true });
    if (e.shiftKey && usable(next)) pickRun([next.dataset.k], true);
  };

  // A press that moves drags a box over the tiles: every tile it touches is picked (unpicked, when it starts on a picked
  // tile). Started on an item and taken over another bag (the other side, or a bag's tab), it carries the item there
  // instead, with every picked item of this bag when it started on a picked one; let go to move them. A press that
  // doesn't move is an ordinary click.
  grid.onmousedown = (e) => {
    if (e.button !== 0 || e.target.closest("button") || e.target.closest(".ghead") || e.target.matches("[data-isel]")) return;
    const start = { x: e.clientX, y: e.clientY };
    const from = e.target.closest(".tile");
    const unpick = !!from && picked().includes(from.dataset.k);
    const carried = !from || !usable(from) ? [] : unpick
      ? rows.filter((r) => usable(r) && picked().includes(r.dataset.k)).map((r) => r.dataset.k)
      : [from.dataset.k];
    let box = null, ghost = null, over = null, touched = [];
    const dropAt = (x, y) => {
      const t = document.elementFromPoint(x, y)?.closest?.("[data-drop]");
      if (!t || !carried.length) return null;
      return t.dataset.drop === "auto" || (+t.dataset.drop !== bag && canChangeItems(S.state)) ? t : null;
    };
    const move = (m) => {
      if (!box && !ghost && Math.hypot(m.clientX - start.x, m.clientY - start.y) < 6) return;
      m.preventDefault();
      $("#itip")?.classList.add("hidden");
      const target = dropAt(m.clientX, m.clientY);
      if (over && over !== target) over.classList.remove("dropover");
      over = target;
      if (target) {                                          // carrying items to another bag
        target.classList.add("dropover");
        rows.forEach((t) => t.classList.remove("drag-on", "drag-off"));
        if (box) box.style.display = "none";
        if (!ghost) {
          ghost = document.createElement("div");
          ghost.className = "dragghost";
          document.body.appendChild(ghost);
        }
        const first = rows.find((r) => r.dataset.k === carried[0]);
        const name = first?.querySelector(".tline")?.firstChild?.textContent || "";
        const to = target.dataset.drop === "auto" ? "Auto-drop list" : bagById(S.state, +target.dataset.drop)?.name || "";
        ghost.innerHTML = `${first?.querySelector(".icon")?.outerHTML || ""}<span>${esc(carried.length > 1
          ? `${carried.length} items → ${to}` : `${name} → ${to}`)}</span>`;
        Object.assign(ghost.style, { left: `${m.clientX + 14}px`, top: `${m.clientY + 10}px`, display: "" });
        return;
      }
      if (ghost) ghost.style.display = "none";
      if (!box) {
        box = document.createElement("div");
        box.className = "marquee";
        grid.appendChild(box);
      }
      box.style.display = "";
      const g = grid.getBoundingClientRect();
      const x1 = Math.min(start.x, m.clientX), x2 = Math.max(start.x, m.clientX);
      const y1 = Math.min(start.y, m.clientY), y2 = Math.max(start.y, m.clientY);
      Object.assign(box.style, { left: `${x1 - g.left}px`, top: `${y1 - g.top}px`, width: `${x2 - x1}px`, height: `${y2 - y1}px` });
      touched = rows.filter((t) => {
        const b = t.getBoundingClientRect();
        const hit = b.right > x1 && b.left < x2 && b.bottom > y1 && b.top < y2 && usable(t);
        t.classList.toggle(unpick ? "drag-off" : "drag-on", hit);
        return hit;
      });
    };
    const up = (u) => {
      document.removeEventListener("mousemove", move);
      document.removeEventListener("mouseup", up);
      if (!box && !ghost) return;                         // a click: the tile's own handler does it
      S.ui.dragged = true;
      setTimeout(() => { S.ui.dragged = false; }, 0);     // (the click that follows this mouseup is not a pick)
      const target = dropAt(u.clientX, u.clientY);
      box?.remove();
      ghost?.remove();
      over?.classList.remove("dropover");
      if (target?.dataset.drop === "auto") addAutoDrop(bagPicks(carried));
      else if (target) moveItems(bagPicks(carried), +target.dataset.drop);
      else if (box && box.style.display !== "none") pickRun(touched.map((t) => t.dataset.k), !unpick);
      else rows.forEach((t) => t.classList.remove("drag-on", "drag-off"));
    };
    document.addEventListener("mousemove", move);
    document.addEventListener("mouseup", up);
  };
}

// While the world runs, the Bags tab looks again every 15 s: items got in the game show up, and a world that wasn't
// ready (still starting, the character not logged in yet) is noticed once it is. Not while an item window is open.
setInterval(() => {
  if (S.tab !== "bags" || (S.state?.live || {}).mode === "stopped" || document.hidden) return;
  if (!$("#itip")?.classList.contains("hidden") || !$("#modal").classList.contains("hidden")) return;
  if (document.querySelector(".dragghost, .marquee")) return;          // (not in the middle of a drag)
  loadState().catch(() => {});
}, 15000);

// The item window: what the game shows for an item (name, slot, races, its help text, level and jobs), then where it
// is. One box for the page, kept outside the panel so redraws leave it alone.
const itemInfoCache = {};
function itemTip() {
  let tip = $("#itip");
  if (!tip) { tip = document.createElement("div"); tip.id = "itip"; tip.className = "hidden"; document.body.appendChild(tip); }
  return tip;
}
async function itemInfo(id) {
  const key = `${S.lang}:${id}`;
  if (!itemInfoCache[key]) itemInfoCache[key] = api(`/api/item?id=${id}`).catch((e) => { delete itemInfoCache[key]; throw e; });
  return itemInfoCache[key];
}
// What the item is for (service.item_uses + _craft_uses): one line per use, the same NPC in many areas on one line.
// Names are links to a wiki page (the window opens them once it is kept open by a click): the Japanese page's Japanese
// names to FF11用語辞典, everything else (and NM / NPC names, which are English there too) to BG Wiki, by English name.
const USE_MAX = 8;
const WIKI_EN = (q) => `https://www.bg-wiki.com/index.php?search=${encodeURIComponent(q)}&title=Special%3ASearch&go=Go`;
const WIKI_JA = (q) => `https://wiki.ffo.jp/search.cgi?CCC=%E6%84%9B&Command=Search&qf=${encodeURIComponent(q)}&order=match&ffotype=title&type=title`;
function wikiUrl(shown, en) {
  return S.lang === "ja" && /[^\x00-\x7f]/.test(shown) ? WIKI_JA(shown) : WIKI_EN(en || shown);
}
function wikiLink(shown, en, cls = "") {
  if (!shown || shown === "???" || /^(a door|扉)$/.test(shown)) return esc(shown);         // (nothing to look up)
  return `<a class="wiki ${cls}" href="${esc(wikiUrl(shown, en))}" target="_blank" rel="noopener">${esc(shown)}</a>`;
}
function usesLines(uses) {
  const lines = [], trades = new Map();
  const k = (label) => `<span class="iuse-k">${label}</span>`;
  const range = (lv) => (lv[0] === lv[1] ? `Lv${lv[0]}` : `Lv${lv[0]}–${lv[1]}`);
  const paren = (a) => ` (${esc(a)})`;
  for (const u of uses || []) {
    if (u.k === "trade") {
      if (!trades.has(u.name)) trades.set(u.name, []);
      if (!trades.get(u.name).includes(u.area)) trades.get(u.name).push(u.area);
      continue;
    }
    if (u.k === "pop") {
      const nm = wikiLink(u.name, u.name, "iuse-nm");
      lines.push(`${k("Pops")} <b>${nm}</b> at ${esc(u.npc)} (${esc(u.area)})`);
    } else if (u.k === "battle") {
      lines.push(`${k("Opens")} ${wikiLink(u.name, u.name)}${paren(u.area)}`);
    } else if (u.k === "quest") {
      lines.push(`${k("Quest")} ${wikiLink(u.name, u.en)}${paren(u.area)}`);
    } else if (u.k === "mission") {
      lines.push(`${k("Mission")} ${wikiLink(u.name, u.en)}${paren(u.area)}`);
    } else if (u.k === "guild") {
      lines.push(`${k("Guild")} ${esc(u.name)} guild takes it for points (${esc(u.rank)}+, ${u.points} each)`);
    } else if (u.k === "synth" || u.k === "desynth") {
      const eg = u.eg.map(esc).join(", ") + (u.more ? ` +${u.more} more` : "");
      lines.push(u.k === "synth"
        ? `${k("Craft")} ${esc(u.name)} ${range(u.lv)}, ${u.n} recipe${u.n > 1 ? "s" : ""}: ${eg}`
        : `${k("Desynth")} ${esc(u.name)} ${range(u.lv)} → ${eg}`);
    } else if (u.k === "crystal") {
      lines.push(`${k("Craft")} the crystal of ${u.n} recipes`);
    }
  }
  for (const [npc, areas] of trades) {
    const where = areas.length > 2 ? `in ${areas.length} areas` : areas.map(esc).join(", ");
    lines.push(`${k("Trade")} to ${wikiLink(npc, npc)} (${where})`);
  }
  return lines;
}
// at most `max` lines and then "+N more" (a window kept open shows them all)
function usesHtml(uses, max = USE_MAX) {
  const lines = usesLines(uses);
  if (!lines.length) return "";
  const shown = lines.slice(0, max);
  return `<div class="itip-uses"><div class="itip-uses-h">Used for</div>
    ${shown.map((t) => `<div class="iuse">${t}</div>`).join("")}
    ${lines.length > shown.length ? `<div class="iuse muted">+${lines.length - shown.length} more (click the item)</div>` : ""}</div>`;
}
function tipHtml(info, row, pinned = false) {
  const g = info.gear;
  const head = g ? [g.slots.length ? `[${g.slots.join("/")}]` : "", g.skill ? `(${g.skill})` : "", g.races || ""].filter(Boolean).join(" ") : "";
  const lines = [];
  if (g && g.dmg) lines.push(G(`DMG:${g.dmg} Delay:${g.delay}`, `Ｄ${g.dmg} 隔${g.delay}`));
  const where = [];
  if (row?.dataset.k) {
    const [bag, slot] = row.dataset.k.split(":").map(Number);
    const b = S.state.bags.find((x) => x.id === bag), it = b?.items.find((x) => x.slot === slot);
    if (it) {
      where.push(`${esc(b.name)}${it.qty > 1 ? ` × ${it.qty}` : ""}${it.worn ? ` · equipped（${esc(it.worn)}）` : ""}`);
      where.push(`Got: ${gotText(it.got)}`);
    }
  }
  return `${pinned ? `<button class="itip-x" data-tipclose title="Close (Esc)">×</button>` : ""}
    <div class="itip-top">${info.icon ? `<img class="icon" src="/icons/${info.id}.png" alt="" width="32" height="32">` : ""}
      <div><b>${wikiLink(info.name, info.wiki)}</b>${info.rare ? ' <span class="tag">Rare</span>' : ""}${info.ex ? ' <span class="tag">Ex</span>' : ""}
      ${info.en ? `<div class="muted small">${esc(info.en)}</div>` : ""}</div></div>
    ${head ? `<div class="itip-slot">${esc(head)}</div>` : ""}
    ${info.help || lines.length ? `<div class="itip-help">${esc([...lines, info.help || ""].filter(Boolean).join("\n"))}</div>` : ""}
    ${g && (g.level || g.jobs) ? `<div class="itip-jobs">Lv.${g.level} ${esc(g.jobs)}</div>` : ""}
    ${usesHtml(info.uses, pinned ? Infinity : USE_MAX)}
    <div class="itip-more muted small">${[info.type ? esc(info.type) : "", info.stack > 1 ? `stacks to ${info.stack}` : ""].filter(Boolean).join("  ·  ")}
      ${where.length ? `<br>${where.join("<br>")}` : ""}
      <div class="itip-hint">${pinned ? "Names open their wiki page in your browser."
        : "Click the item to keep this open and use its links."}</div></div>`;
}
// Bound once on the panel (it outlives redraws): a redraw only hides the window, and the next move over a row shows it.
// A click on an item keeps its window open (S.pinTip) until ×, Esc, a click elsewhere, or a click on the item again;
// while it is kept, pointing at other items leaves it alone and its links can be clicked.
function bindItemTips(p) {
  const tip = itemTip();
  if (!S.tipPinned) tip.classList.add("hidden");
  if (p.dataset.tips) return;
  p.dataset.tips = "1";
  p.addEventListener("error", (e) => { if (e.target.tagName === "IMG") e.target.classList.add("gone"); }, true);
  let shown = null, at = { clientX: 0, clientY: 0 };
  const place = (e) => {
    const pad = 16, w = tip.offsetWidth, h = tip.offsetHeight;
    let x = e.clientX + pad, y = e.clientY + pad;
    if (x + w > innerWidth - 8) x = e.clientX - w - pad;
    if (y + h > innerHeight - 8) y = Math.max(8, innerHeight - h - 8);
    tip.style.left = `${Math.max(8, x)}px`; tip.style.top = `${y}px`;
  };
  const show = async (row, spot, pinned = false) => {
    shown = row;
    try {
      const info = await itemInfo(row.dataset.iid);
      if (shown !== row || !row.isConnected) return;
      tip.innerHTML = tipHtml(info, row, pinned);
      tip.classList.toggle("pinned", pinned);
      tip.classList.remove("hidden");
      place(spot);
    } catch { /* no window for this one */ }
  };
  p.addEventListener("mouseover", (e) => {
    if (S.tipPinned) return;
    const row = e.target.closest("[data-iid]");
    if (row === shown) return;
    if (!row) { shown = null; tip.classList.add("hidden"); return; }
    show(row, at);
  });
  const beside = (row) => { const b = row.getBoundingClientRect(); return { clientX: b.right - 8, clientY: b.top + 4 }; };
  // moving through the Bags tab with the keyboard: the window of the item the keyboard is on, beside it
  S.tipFor = (row) => { S.unpinTip(); show(row, beside(row)); };
  S.pinTip = (row, e) => {
    const again = S.tipPinned && S.tipPinned === (row.dataset.k || `i${row.dataset.iid}`);
    S.unpinTip();
    if (again) return;
    S.tipPinned = row.dataset.k || `i${row.dataset.iid}`;
    show(row, e && e.clientX ? { clientX: e.clientX, clientY: e.clientY } : beside(row), true);
  };
  p.addEventListener("click", (e) => {            // (the Bags tab's tiles call S.pinTip themselves: a click there may pick)
    const row = e.target.closest("[data-iid]:not(.tile)");
    if (row && !e.target.closest("button, input, a, select")) S.pinTip(row, e);
  });
  p.addEventListener("focusin", (e) => {
    const row = e.target.closest?.(".tile[data-iid]");
    if (row && row.matches(":focus-visible")) S.tipFor(row);
  });
  p.addEventListener("focusout", (e) => {
    if (!S.tipPinned && !e.relatedTarget?.closest?.(".tile")) { shown = null; tip.classList.add("hidden"); }
  });
  p.addEventListener("mousemove", (e) => {
    at = { clientX: e.clientX, clientY: e.clientY };
    if (shown && !S.tipPinned && !tip.classList.contains("hidden")) place(e);
  });
  p.addEventListener("mouseleave", () => { if (!S.tipPinned) { shown = null; tip.classList.add("hidden"); } });
  if (!S.unpinTip) {                               // once for the page: closing a kept window
    S.unpinTip = () => {
      if (!S.tipPinned) return;
      S.tipPinned = null;
      shown = null;
      tip.classList.remove("pinned");
      tip.classList.add("hidden");
    };
    tip.addEventListener("click", (e) => { if (e.target.closest("[data-tipclose]")) S.unpinTip(); });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && S.tipPinned) { e.stopPropagation(); e.preventDefault(); S.unpinTip(); }
    }, true);
    document.addEventListener("mousedown", (e) => {   // a press outside the window and its item closes it
      if (!S.tipPinned || tip.contains(e.target)) return;
      const row = e.target.closest?.("[data-iid]");
      if (!row || (row.dataset.k || `i${row.dataset.iid}`) !== S.tipPinned) S.unpinTip();
    }, true);
  }
}

// a card of on/off things (warps, attachments...): one request per item, or one "all" request
// items with an "area" are listed under a heading per area
function checklist(op, field, items, have, title, note, attr) {
  const all = queued((r) => r.op === op && r[field] === "all");
  const on = (id) => { const q = queued((r) => r.op === op && r[field] === id); return q ? q.on : all ? all.on : have.includes(id); };
  const n = items.filter((i) => on(i.id)).length;
  const grid = (list) => `<div class="grid3">${list.map((i) => `<label><input type="checkbox" data-${attr}="${esc(i.id)}" ${on(i.id) ? "checked" : ""}> ${esc(i.name)}</label>`).join("")}</div>`;
  const areas = [...new Set(items.map((i) => i.area).filter(Boolean))];
  return `<div class="card"><h3>${title} <span class="muted small">${n} of ${items.length}</span></h3>
    <div class="row"><button data-${attr}all="1">All</button><button data-${attr}all="0">None</button></div>
    ${areas.length ? areas.map((a) => `<h4>${esc(a)}</h4>${grid(items.filter((i) => i.area === a))}`).join("") : grid(items)}
    <p class="muted small">${note}</p></div>`;
}
function bindChecklist(p, op, field, have, attr, parse = (v) => v) {
  p.querySelectorAll(`[data-${attr}]`).forEach((cb) => cb.onchange = () => {
    const id = parse(cb.dataset[attr]), all = queued((r) => r.op === op && r[field] === "all");
    if (!all && cb.checked === have.includes(id)) unqueue((r) => r.op === op && r[field] === id);
    else enqueue({ op, [field]: id, on: cb.checked });
  });
  p.querySelectorAll(`[data-${attr}all]`).forEach((b) => b.onclick = () => enqueue({ op, [field]: "all", on: b.dataset[attr + "all"] === "1" }));
}

// The delivery box card on the Items tab: what waits to be taken out (removable), what the character sent (read only).
function deliveryCard() {
  const s = S.state;
  const inc = s.delivery.filter((d) => d.box === 1), out = s.delivery.filter((d) => d.box === 2);
  const gil = (n) => `${num(n)} gil`;
  const what = (d) => d.item === 65535 ? gil(d.qty) : `${esc(d.name)}${d.qty > 1 ? ` × ${d.qty}` : ""}`;
  const sel = (S.ui.dsel ||= []).filter((n) => inc.some((d) => d.slot === n));
  S.ui.dsel = sel;
  // what the queue already does with a delivery: "collect", "remove" or nothing
  const fate = (slot) => {
    const r = queued((r) => ["delivery_collect", "delivery_remove"].includes(r.op) && r.slot === slot)
      || queued((r) => ["delivery_collect_all", "delivery_remove_all"].includes(r.op) && (!r.slots || r.slots.includes(slot)));
    return r ? (r.op.startsWith("delivery_collect") ? "collect" : "remove") : null;
  };
  const rows = inc.map((d) => {
    const f = fate(d.slot);
    const label = d.item === 65535 ? gil(d.qty) : `${d.name}${d.qty > 1 ? ` × ${d.qty}` : ""}`;
    return `<div class="item ${f ? "pending" : ""}"><input type="checkbox" data-dsel="${d.slot}" ${sel.includes(d.slot) ? "checked" : ""} ${f ? "disabled" : ""}>
      <span class="grow">${what(d)} <span class="muted small">from ${esc(d.sender || "?")}</span>
      ${d.waiting ? `<span class="tag">waiting for room</span>` : ""}${f ? `<span class="tag">${f === "collect" ? "to collect" : "to remove"}</span>` : ""}</span>
      <button data-dcl="${d.slot}" data-label="${esc(label)}" ${f === "collect" ? "disabled" : ""}>Collect</button>
      <button class="danger" data-drm="${d.slot}" data-label="${esc(label)}" ${f === "remove" ? "disabled" : ""}>Remove</button></div>`;
  }).join("");
  const allQ = queued((r) => ["delivery_collect_all", "delivery_remove_all"].includes(r.op) && !r.slots);
  const batch = inc.length ? `<div class="row">
      <button id="dColAll" ${allQ && allQ.op === "delivery_collect_all" ? "disabled" : ""}>Collect all</button>
      <button id="dRmAll" class="danger" ${allQ && allQ.op === "delivery_remove_all" ? "disabled" : ""}>Remove all</button>
      ${sel.length ? `<span class="muted small">${sel.length} selected:</span><button id="dColSel">Collect selected</button>
        <button id="dRmSel" class="danger">Remove selected</button><button id="dSelNone">Clear</button>`
        : `<span class="muted small">or tick deliveries to collect or remove just those</span>`}</div>` : "";
  const sent = out.map((d) => `<div class="item"><span class="grow">${what(d)}</span><span class="muted small">${d.received ? "taken by the other side" : d.sent ? "sent" : "not sent yet"}</span></div>`).join("");
  const bad = s.delivery_unreadable;
  return `<div class="card"><h3>Delivery box <span class="muted small">${inc.length} to take out</span></h3>
    ${bad ? `<div class="error">${bad} item${bad > 1 ? "s are" : " is"} numbered past 255 in the box, where the
      server can't read ${bad > 1 ? "them" : "it"}: in the game, taking things out fails with "You can only hold one item of that type."
      <button id="dFix" ${queued((r) => r.op === "delivery_renumber") ? "disabled" : ""}>Repair numbering</button></div>` : ""}
    ${s.delivery_gil[0] ? `<div class="row"><button id="dCollect" ${queued((r) => r.op === "delivery_collect_gil") ? "disabled" : ""}>Collect ${num(s.delivery_gil[1])} gil</button>
      <span class="muted small">from ${s.delivery_gil[0]} deliver${s.delivery_gil[0] > 1 ? "ies" : "y"} (auction sales, mostly), straight into ${esc(s.name)}'s gil</span></div>` : ""}
    ${batch}
    ${rows ? `<div class="list">${rows}</div>` : `<p class="muted small">Nothing in the incoming box.</p>`}
    <div class="row"><label>Send gil <input id="dGil" type="number" min="1" max="999999999" style="width:150px"></label>
      <button id="dGilSend">Send</button><span class="muted small">from ${esc(S.ui.sender || "Moogle")}</span></div>
    ${sent ? `<h4>Sent by ${esc(s.name)}</h4><div class="list">${sent}</div><p class="muted small">The outgoing box is shown only: those items are on their way to other characters.</p>` : ""}
    <p class="muted small">The box shows 8 at a time; the rest wait for room (marked) and move up as it empties. Collect takes a delivery
      out the way the game does: into the Inventory (gil into the gil), keeping its charges; what doesn't fit, or a second Rare item,
      stays in the box. Remove deletes it. To give items by mail, pick "Delivery box" under Give items.</p></div>`;
}

const TABS = {
  identity: {
    html() {
      const s = S.state, c = S.catalog;
      const pendLook = queued((r) => r.op === "set_look") || {};
      const race = pendLook.race ?? s.race, face = pendLook.face ?? s.face, size = pendLook.size ?? s.size;
      const pendName = queued((r) => r.op === "rename");
      return `<h2>${esc(s.name)} ${s.hardcore ? `<span class="tag hc">hardcore</span>` : ""}</h2>
        <div class="card"><h3>Name</h3>
          <div class="row"><input id="nameIn" type="text" maxlength="15" value="${esc(pendName ? pendName.name : s.name)}">
          <button id="nameBtn">Queue rename</button></div>
          <p class="muted small">3–15 letters, capital first. Must not be taken by any character in this world (bots included).
          A backup made before a rename only restores under the old name: rename back first to restore it.</p></div>
        <div class="card"><h3>Appearance</h3>
          <div class="row">
            <label>Race / gender <select id="raceIn">${c.races.map((r) => `<option value="${r.id}" ${r.id === race ? "selected" : ""}>${esc(r.label || `${r.race} ${r.gender}`)}</option>`).join("")}</select></label>
            <label>Size <select id="sizeIn">${c.sizes.map((z, i) => `<option value="${i}" ${i === size ? "selected" : ""}>${z}</option>`).join("")}</select></label>
            <span class="muted small">Face: ${esc(c.faces[face].label)}${face !== s.face || race !== s.race ? " (pending)" : ""}</span>
          </div>
          <div class="faces">${c.faces.map((f) => {
            const prefix = c.races.find((r) => r.id === race).face_prefix;
            const file = `${prefix}${Math.floor(f.id / 2) + 1}${"ab"[f.id % 2]}.jpg`;
            const cls = [f.id === s.face && race === s.race ? "current" : "", f.id === face && (face !== s.face || race !== s.race) ? "chosen" : ""].join(" ");
            const t = `Face ${f.label}`;
            return `<button class="face ${cls}" data-face="${f.id}" title="${t}"><img src="/faces/${file}" alt="${t}" loading="lazy"><span>${f.label}</span></button>`;
          }).join("")}</div>
          <p class="muted small">Gender comes with the race (Mithra are female, Galka male). Gear stays as it is.
          Stats are never edited here: the server works them out from race, jobs, levels and gear.</p></div>
        <div class="card"><h3>Allegiance</h3>
          <div class="row"><select id="nationIn">${c.nations.map((n, i) => `<option value="${i}" ${i === (queued((r) => r.op === "set_nation")?.nation ?? s.nation) ? "selected" : ""}>${esc(n)}</option>`).join("")}</select>
            ${queued((r) => r.op === "set_nation") ? PEND() : ""}
            <span class="muted small">rank ${s.ranks[s.nation] ?? "—"} · ${s.rank_points} rank points</span></div>
          <p class="muted small">As at a nation's consulate: only between missions, rank points go back to 0 and Expeditionary Force insignias are returned.
            The gil it costs at rank 1–3 isn't charged. Rank itself follows the nation's missions (Missions tab).</p></div>
        <div class="card"><h3>Send home</h3>
          <div class="row"><button id="homeBtn" ${s.home.zone ? "" : "disabled"}>${queued((r) => r.op === "send_home") ? QUEUED() : "Send to the home point"}</button>
            <span class="muted small">${s.home.zone ? (s.home.at_home ? "already in its home point's zone"
              : `now in zone ${s.home.zone_now}, home point in zone ${s.home.zone}`) : "no home point set yet"}</span></div>
          <p class="muted small">Moves the character to its home point, as returning home after a KO does: for one stuck where it can't load or move.</p></div>
        <div class="card"><h3>Summary</h3>
          <p>${esc(jobAbbr(s.mjob))} ${s.mlvl}${s.sjob ? ` / ${esc(jobAbbr(s.sjob))} ${s.slvl}` : ""} · level cap ${s.genkai} · ${num(s.gil)} gil · ${s.spells.length} spells</p></div>`;
    },
    bind(p) {
      $("#nationIn", p).onchange = (e) => { const v = +e.target.value; if (v === S.state.nation) unqueue((r) => r.op === "set_nation"); else enqueue({ op: "set_nation", nation: v }); };
      $("#homeBtn", p).onclick = () => enqueue({ op: "send_home" });
      $("#nameBtn", p).onclick = () => {
        const v = $("#nameIn", p).value.trim();
        if (v === S.state.name) unqueue((r) => r.op === "rename"); else enqueue({ op: "rename", name: v });
      };
      const look = (face) => {
        const r = { op: "set_look" }, s = S.state, pend = queued((x) => x.op === "set_look") || {};
        const race = +$("#raceIn", p).value, size = +$("#sizeIn", p).value;
        face = face ?? pend.face ?? s.face;
        if (race !== s.race) r.race = race;
        if (face !== s.face) r.face = face;
        if (size !== s.size) r.size = size;
        if (Object.keys(r).length > 1) enqueue(r); else unqueue((x) => x.op === "set_look");
      };
      ["#raceIn", "#sizeIn"].forEach((id) => $(id, p).onchange = () => look());
      p.querySelectorAll("[data-face]").forEach((b) => b.onclick = () => look(+b.dataset.face));
    },
  },

  jobs: {
    html() {
      const s = S.state, c = S.catalog;
      const capQ = queued((r) => r.op === "set_genkai");
      const subQ = queued((r) => r.op === "subjob");
      const rows = c.jobs.map((j) => {
        const unlocked = s.unlocked.includes(j.id);
        const lq = queued((r) => r.op === "set_level" && r.job === j.abbr);
        const lockQ = queued((r) => (r.op === "lock_job" || r.op === "unlock_job") && r.job === j.abbr);
        const lvl = lq ? lq.level : s.levels[j.abbr];
        const tags = (s.mjob === j.id ? `<span class="tag main">main</span>` : "") + (s.sjob === j.id ? `<span class="tag sub">support</span>` : "")
          + (lq || lockQ ? PEND() : "");
        const lockBtn = j.base ? `<span class="muted small">starting job</span>`
          : unlocked ? `<button data-lock="${j.abbr}" class="danger">Lock</button>` : `<button data-unlock="${j.abbr}">Unlock</button>`;
        return `<tr class="${unlocked ? "" : "locked"}"><td><b>${esc(j.short || j.abbr)}</b> <span class="muted">${esc(j.name)}</span> ${tags}</td>
          <td><input type="number" min="1" max="${c.max_level}" value="${lvl || ""}" placeholder="—" data-lvl="${j.abbr}"></td>
          <td>${lockBtn}</td>
          <td><button data-main="${j.abbr}" ${s.mjob === j.id ? "disabled" : ""}>Main</button>
              <button data-sub="${j.abbr}" ${s.sjob === j.id || s.mjob === j.id ? "disabled" : ""}>Support</button></td></tr>`;
      }).join("");
      return `<h2>Jobs</h2>
        <div class="card"><div class="row">
          <span>Level cap <b>${capQ ? capQ.cap : s.genkai}</b>${capQ ? " " + PEND() : ""}</span>
          <span>Support jobs <b>${(subQ ? subQ.on : s.subjob_unlocked) ? "unlocked" : "locked"}</b>${subQ ? " " + PEND() : ""}</span>
          <button id="toFeatures" class="ghost">Change in Feature Unlocks →</button>
          <button id="noSub" ${s.sjob ? "" : "disabled"}>Remove support job</button>
        </div>
        <p class="muted small">Raising a level past the cap does the Limit Break quests for you; unlocking a job flags its quest
          (and gives its gesture key item and title). Advanced jobs need another job at ${c.advanced_job_level} first, as in the game:
          queue that job's level too (it moves above the unlock by itself), or bypass the requirement in Pending changes.
          Experience inside the level resets to 0 when a level changes.</p></div>
        <table><thead><tr><th>Job</th><th>Level</th><th>Unlock</th><th>Use as</th></tr></thead><tbody>${rows}</tbody></table>`;
    },
    bind(p) {
      const s = S.state;
      p.querySelectorAll("[data-lvl]").forEach((inp) => inp.onchange = () => {
        const job = inp.dataset.lvl, v = parseInt(inp.value, 10);
        if (!v || v === s.levels[job]) unqueue((r) => r.op === "set_level" && r.job === job);
        else enqueue({ op: "set_level", job, level: v });
      });
      p.querySelectorAll("[data-lock]").forEach((b) => b.onclick = () => enqueue({ op: "lock_job", job: b.dataset.lock }));
      p.querySelectorAll("[data-unlock]").forEach((b) => b.onclick = () => enqueue({ op: "unlock_job", job: b.dataset.unlock }));
      p.querySelectorAll("[data-main]").forEach((b) => b.onclick = () => enqueue({ op: "set_main", job: b.dataset.main }));
      p.querySelectorAll("[data-sub]").forEach((b) => b.onclick = () => enqueue({ op: "set_sub", job: b.dataset.sub }));
      $("#noSub", p).onclick = () => enqueue({ op: "set_sub", job: null });
      $("#toFeatures", p).onclick = () => showTab("features");
    },
  },

  features: {
    html() {
      const s = S.state, c = S.catalog, F = c.features, f = s.features;
      const pend = (op) => queued((r) => r.op === op);
      const tag = (q) => q ? " " + PEND() : "";
      const slots = (n) => `${n} slots`;
      // level cap and Limit Breaks
      const capQ = pend("set_genkai"), cap = capQ ? capQ.cap : s.genkai;
      const lbRows = F.limit_breaks.map((lb) => `<tr class="${s.genkai >= lb.cap ? "" : "locked"}"><td>${lb.cap}</td><td>${esc(lb.quest)}</td>
          <td class="muted">a job at ${lb.needs}</td><td>${s.genkai >= lb.cap ? `<span class="st-done">done</span>` : "—"}</td></tr>`).join("");
      const subQ = pend("subjob"), sub = subQ ? subQ.on : s.subjob_unlocked;
      // Gobbiebag
      const gq = pend("gobbiebag"), parts = gq ? gq.parts : f.gobbiebag.parts;
      const gOpts = [`<option value="0" ${parts === 0 ? "selected" : ""}>no part done (${Math.max(F.start_inventory, 30)} slots)</option>`]
        .concat(F.gobbiebag.map((g) => `<option value="${g.part}" ${g.part === parts ? "selected" : ""}>Parts I–${ROMAN[g.part]} · ${g.size} slots · needs Jeuno fame ${g.fame}</option>`)).join("");
      // Mog Locker
      const lq = pend("mog_locker"), lk = f.locker;
      const lState = lq ? lq.state : lk.state, lDays = lq ? lq.days : (lk.forever ? "max" : Math.max(lk.days_left, 30));
      const lAccess = lq?.access ?? lk.access;
      // Mog Sack
      const sq = pend("mog_sack"), sack = sq ? sq.size : f.sack;
      const sackOpts = [0, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80].map((n) => `<option value="${n}" ${n === sack ? "selected" : ""}>${n ? slots(n) : "not bought"}</option>`).join("");
      // outposts / portals: a single queued change wins over an "all" one
      const opAll = queued((r) => r.op === "outpost" && r.region === "all"), rpAll = queued((r) => r.op === "runic_portal" && r.portal === "all");
      const opOn = (id) => { const q = queued((r) => r.op === "outpost" && r.region === id); return q ? q.on : opAll ? opAll.on : f.outposts.includes(id); };
      const rpOn = (id) => { const q = queued((r) => r.op === "runic_portal" && r.portal === id); return q ? q.on : rpAll ? rpAll.on : f.runic_portals.includes(id); };
      const nation = G(["San d'Oria", "Bastok", "Windurst"][s.nation], c.nations[s.nation]) || "no nation";
      return `<h2>Feature Unlocks</h2>
        <div class="card"><h3>Level cap · Limit Breaks</h3>
          <div class="row"><label>Level cap <select id="capIn">${c.genkai_steps.map((g) => `<option ${g === cap ? "selected" : ""}>${g}</option>`).join("")}</select></label>${tag(capQ)}
            <span class="muted small">now ${s.genkai} · starts at ${F.initial_cap}</span></div>
          <table><thead><tr><th>Cap</th><th>Limit Break quest</th><th>Needs</th><th>Status</th></tr></thead><tbody>${lbRows}</tbody></table>
          <p class="muted small">Each quest is flagged complete for you (${jobWord("BLU")}, ${jobWord("COR")} and ${jobWord("PUP")}'s own quest for 75 when that is the main job).
            Lowering the cap lowers jobs above it. A job's level set past the cap breaks the limit too, with no extra requirement.</p></div>
        <div class="card"><h3>Support jobs</h3>
          <div class="row"><label><input type="checkbox" id="subIn" ${sub ? "checked" : ""}> Support jobs unlocked</label>${tag(subQ)}</div>
          <p class="muted small">Flags Elder Memories (The Old Lady for Windurst). The game needs a job at ${c.subjob_quest_level} first.</p></div>
        <div class="card"><h3>Gobbiebag</h3>
          <div class="row"><select id="gobIn">${gOpts}</select>${tag(gq)}</div>
          <p class="muted small">Now: Parts done ${f.gobbiebag.parts}/10 · inventory ${f.gobbiebag.inventory} · satchel ${f.gobbiebag.satchel || "not open"} · Jeuno fame ${f.gobbiebag.jeuno_fame}.
            Each part grows the inventory (and the satchel) by 5, up to 80. ${F.start_inventory > 30 ? `This world starts every bag at ${F.start_inventory}, so below that the parts only change the quest log.` : ""}
            A bag is never cut below items it holds.</p></div>
        ${F.toau ? `<div class="card"><h3>Mog Locker</h3>
          <div class="row"><select id="lkState">${[["closed", "never opened"], ["expired", "opened, lease run out"], ["lease", "leased"]].map(([v, t]) => `<option value="${v}" ${v === lState ? "selected" : ""}>${t}</option>`).join("")}</select>
            <span id="lkLease" class="row ${lState === "lease" ? "" : "hidden"}" style="margin:0">
              <label><input type="checkbox" id="lkForever" ${lDays === "max" ? "checked" : ""}> for good</label>
              <label>for <input type="number" id="lkDays" min="1" max="9999" value="${lDays === "max" ? 30 : lDays}" ${lDays === "max" ? "disabled" : ""}> days from now</label></span>
            <label>Access <select id="lkAccess">${F.locker_access.map((a) => `<option value="${a.id}" ${a.id === lAccess ? "selected" : ""}>${esc(a.name)}</option>`).join("")}</select></label>
            <button id="lkBtn">${lq ? "Update" : "Queue"}</button>${tag(lq)}</div>
          <p class="muted small">Now: ${esc(lk.text)}, ${f.locker_size ? `${f.locker_size} slots` : "no slots"}. In the game Fubruhn in Aht Urhgan Whitegate opens it and
            each Imperial Bronze Piece adds 7 days (Al Zahbi only) or 5 (all areas). Opening it gives 30 slots.</p></div>` : ""}
        <div class="card"><h3>Mog Sack</h3>
          <div class="row"><select id="sackIn">${sackOpts}</select>${tag(sq)}</div>
          <p class="muted small">Now: ${f.sack ? `${f.sack} slots` : "not bought"}. The Artisan Moogle sells it at 30 slots (9,980 gil, not charged here) and grows it up to the inventory's size.</p></div>
        <div class="card"><h3>Mog House exits</h3>
          ${f.mog_exits.map((e) => { const q = queued((r) => r.op === "set_quest" && r.log === e.log && r.quest === e.quest);
            const on = q ? q.status === "done" : e.status === "done";
            return `<div class="row" style="margin:4px 0"><label><input type="checkbox" data-exit="${e.log}:${e.quest}" ${on ? "checked" : ""}> ${esc(e.log_name)}: ${esc(e.name)}</label>${tag(q)}</div>`; }).join("")}
          <p class="muted small">Each exit comes with its quest: ticking flags the quest complete and opens the exit.</p></div>
        <div class="card"><h3>Outpost warps <span class="muted small">(${esc(nation)}'s)</span></h3>
          <div class="row"><button data-opall="1">All</button><button data-opall="0">None</button></div>
          <div class="grid3">${F.outposts.map((o) => `<label><input type="checkbox" data-op="${o.id}" ${opOn(o.id) ? "checked" : ""}> ${esc(o.name)}</label>`).join("")}</div>
          <p class="muted small">An outpost's warp opens when you talk to its guard. Warping there still needs the region in your nation's (or an ally's) hands, as in the game.
            ${F.unlock_outpost_warps ? "This world's UNLOCK_OUTPOST_WARPS setting already opens some for everyone." : ""}</p></div>
        ${F.toau ? `<div class="card"><h3>Runic portals (staging points)</h3>
          <div class="row"><button data-rpall="1">All</button><button data-rpall="0">None</button></div>
          <div class="grid3">${F.runic_portals.map((o) => `<label><input type="checkbox" data-rp="${o.id}" ${rpOn(o.id) ? "checked" : ""}> ${esc(o.name)}</label>`).join("")}</div>
          <p class="muted small">The staging points the Runic Portal in Aht Urhgan Whitegate can take you to. A trip still needs what the game asks: assault orders, a Runic Portal Use Permit, or 200 Imperial Standing (free with the Captain badge). The portals back stay shut before the mission Immortal Sentries and while you hold its Supplies Package: hand it to the Immortal by the portal (there is none at Nyzul Isle).</p></div>` : ""}
        ${F.toau && c.assaults.length ? checklist("assault", "mission", c.assaults, s.assaults, "Assaults cleared",
          "Flags each assault as cleared, as finishing it does. A Second Lieutenant or higher who has cleared every assault up to Nyzul Isle Investigation can hold 4 assault tags. Mercenary rank is the Wildcat Badge you hold (Key Items tab); assault points are on the Items &amp; Points tab.", "as") : ""}
        ${checklist("home_point", "point", c.home_points, s.home_points, "Home Point warps",
          "Registered by touching each crystal. This world has the Home Point teleport switched on (a later addition to the game); warping still costs what the crystal asks.", "hp")}
        ${checklist("survival_guide", "guide", c.survival_guides, s.survival_guides, "Survival Guides",
          "Registered by reading each guide. Warping still costs gil or tabs, as in the game.", "sg")}
        ${F.toau ? checklist("attachment", "item", c.attachments, s.attachments, "Automaton attachments",
          `Unlocked by trading the attachment as a ${jobName("PUP")} (it needs ${jobWord("PUP")} unlocked). The heads and frames are not edited here.`, "at") : ""}`;
    },
    bind(p) {
      const s = S.state, f = s.features;
      $("#capIn", p).onchange = (e) => { const v = +e.target.value; if (v === s.genkai) unqueue((r) => r.op === "set_genkai"); else enqueue({ op: "set_genkai", cap: v }); };
      $("#subIn", p).onchange = (e) => { if (e.target.checked === s.subjob_unlocked) unqueue((r) => r.op === "subjob"); else enqueue({ op: "subjob", on: e.target.checked }); };
      $("#gobIn", p).onchange = (e) => { const v = +e.target.value; if (v === f.gobbiebag.parts) unqueue((r) => r.op === "gobbiebag"); else enqueue({ op: "gobbiebag", parts: v }); };
      $("#sackIn", p).onchange = (e) => { const v = +e.target.value; if (v === f.sack) unqueue((r) => r.op === "mog_sack"); else enqueue({ op: "mog_sack", size: v }); };
      const lk = $("#lkState", p);
      if (lk) {
        lk.onchange = () => $("#lkLease", p).classList.toggle("hidden", lk.value !== "lease");
        $("#lkForever", p).onchange = (e) => { $("#lkDays", p).disabled = e.target.checked; };
        $("#lkBtn", p).onclick = () => {
          const r = { op: "mog_locker", state: lk.value, access: +$("#lkAccess", p).value };
          if (r.state === "lease") r.days = $("#lkForever", p).checked ? "max" : Math.max(1, parseInt($("#lkDays", p).value, 10) || 30);
          enqueue(r);
        };
      }
      p.querySelectorAll("[data-exit]").forEach((cb) => cb.onchange = () => {
        const [log, quest] = cb.dataset.exit.split(":").map(Number);
        const cur = f.mog_exits.find((e) => e.log === log && e.quest === quest).status;
        const want = cb.checked ? "done" : "none";
        if (want === cur || (!cb.checked && cur === "active")) unqueue((r) => r.op === "set_quest" && r.log === log && r.quest === quest);
        else enqueue({ op: "set_quest", log, quest, status: want });
      });
      const toggle = (op, field, id, on, have) => {
        const all = queued((r) => r.op === op && r[field] === "all");
        if (!all && on === have) unqueue((r) => r.op === op && r[field] === id);
        else enqueue({ op, [field]: id, on });
      };
      p.querySelectorAll("[data-op]").forEach((cb) => cb.onchange = () => toggle("outpost", "region", +cb.dataset.op, cb.checked, f.outposts.includes(+cb.dataset.op)));
      p.querySelectorAll("[data-rp]").forEach((cb) => cb.onchange = () => toggle("runic_portal", "portal", +cb.dataset.rp, cb.checked, f.runic_portals.includes(+cb.dataset.rp)));
      p.querySelectorAll("[data-opall]").forEach((b) => b.onclick = () => enqueue({ op: "outpost", region: "all", on: b.dataset.opall === "1" }));
      p.querySelectorAll("[data-rpall]").forEach((b) => b.onclick = () => enqueue({ op: "runic_portal", portal: "all", on: b.dataset.rpall === "1" }));
      bindChecklist(p, "home_point", "point", s.home_points, "hp", Number);
      bindChecklist(p, "survival_guide", "guide", s.survival_guides, "sg");
      bindChecklist(p, "attachment", "item", s.attachments, "at", Number);
      bindChecklist(p, "assault", "mission", s.assaults, "as", Number);
    },
  },

  spells: {
    html() {
      const s = S.state, c = S.catalog, ui = S.ui;
      const job = ui.spellJob || "";
      const text = (ui.spellText || "").toLowerCase();
      const known = new Set(s.spells);
      let list = c.spells.filter((sp) => (!job || sp.levels[job]) && (!text || sp.name.toLowerCase().includes(text)));
      if (job) list = list.slice().sort((a, b) => a.levels[job] - b.levels[job] || a.id - b.id);
      const shown = list.slice(0, 400);
      const items = shown.map((sp) => {
        const q = queued((r) => (r.op === "learn_spell" || r.op === "forget_spell") && r.spell === sp.id);
        const has = q ? q.op === "learn_spell" : known.has(sp.id);
        const lv = Object.entries(sp.levels).map(([j, l]) => `${jobShort(j)}${l}`).join(" ");
        return `<div class="item ${q ? "pending" : ""}"><input type="checkbox" data-sp="${sp.id}" ${has ? "checked" : ""}>
          <span class="grow">${esc(sp.name)} ${sp.quest ? `<span class="tag">quest/fight</span>` : ""}</span><span class="muted small">${esc(lv)}</span></div>`;
      }).join("");
      const la = queued((r) => r.op === "learn_all" && r.scope === (S.ui.laScope || "all"));
      return `<h2>Spells <span class="muted small">${s.spells.length} known</span></h2>
        <div class="card"><h3>Learn everything the levels allow</h3><div class="row">
          <select id="laScope"><option value="all">every unlocked job</option><option value="main">main job only</option><option value="main_sub">main + support job</option>
            <optgroup label="one job">${c.jobs.map((j) => {
              const lq = queued((r) => r.op === "set_level" && r.job === j.abbr);
              const lvl = lq ? lq.level : s.levels[j.abbr];
              const open = s.unlocked.includes(j.id) || lq || queued((r) => r.op === "unlock_job" && r.job === j.abbr);
              return `<option value="${j.abbr}" ${S.ui.laScope === j.abbr ? "selected" : ""}>${j.abbr} ${j.name}${open ? ` (level ${lvl || 1})` : " (locked)"}</option>`;
            }).join("")}</optgroup></select>
          <label><input type="checkbox" id="laAv"> include avatars (normally from quests)</label>
          <button id="laBtn">${la ? QUEUED() : "Queue"}</button></div>
          <p class="muted small">Only spells of this world's era, at or below each job's current level. Apply level changes in the same batch first: the preview counts them.</p></div>
        <div class="row"><select id="spJob"><option value="">all jobs</option>${c.jobs.map((j) => `<option value="${j.abbr}" ${j.abbr === job ? "selected" : ""}>${esc(j.short || j.abbr)}</option>`).join("")}</select>
          <input id="spText" type="search" placeholder="search spells" value="${esc(ui.spellText || "")}">
          <span class="muted small">${list.length} spells${list.length > shown.length ? ` (first ${shown.length} shown)` : ""}</span></div>
        <div class="list">${items}</div>`;
    },
    bind(p) {
      $("#laScope", p).onchange = (e) => { S.ui.laScope = e.target.value; render(); };
      if (S.ui.laScope) $("#laScope", p).value = S.ui.laScope;
      $("#laBtn", p).onclick = () => enqueue({ op: "learn_all", scope: $("#laScope", p).value, avatars: $("#laAv", p).checked });
      $("#spJob", p).onchange = (e) => { S.ui.spellJob = e.target.value; render(); };
      $("#spText", p).oninput = (e) => { S.ui.spellText = e.target.value; clearTimeout(S.ui.t); S.ui.t = setTimeout(() => { render(); const i = $("#spText"); i.focus(); i.setSelectionRange(i.value.length, i.value.length); }, 200); };
      p.querySelectorAll("[data-sp]").forEach((cb) => cb.onchange = () => {
        const id = +cb.dataset.sp, has = S.state.spells.includes(id);
        if (cb.checked === has) unqueue((r) => (r.op === "learn_spell" || r.op === "forget_spell") && r.spell === id);
        else enqueue({ op: cb.checked ? "learn_spell" : "forget_spell", spell: id });
      });
    },
  },

  skills: {
    html() {
      const s = S.state, c = S.catalog;
      const pend = (op, f, v) => queued((r) => r.op === op && r[f] === v);
      const scope = S.ui.capScope || "all";
      const capQ = queued((r) => r.op === "skills_to_cap" && r.scope === scope);
      const rows = s.skills.map((k) => {
        const q = pend("set_skill", "skill", k.key);
        const jobs = c.skills.find((x) => x.id === k.id)?.jobs || {};
        return `<tr class="${k.cap ? "" : "locked"}"><td><b>${esc(k.name)}</b>${q ? " " + PEND() : ""}</td>
          <td>${k.level}</td>
          <td class="nowrap">${k.cap ? `${k.cap} <span class="muted small">${esc(k.cap_job)}</span>` : `<span class="muted small">no job has it</span>`}</td>
          <td class="nowrap"><input type="number" min="0" value="${q ? q.level : k.level}" data-skill="${k.key}" style="width:70px">
            <button data-skillmax="${k.key}" ${k.cap && k.cap !== k.level ? "" : "disabled"}>Cap</button></td>
          <td class="muted small">${esc(Object.entries(jobs).map(([j, r]) => `${jobShort(j)} ${r}`).join(" · "))}${k.key.startsWith("automaton_") ? " (best frame and head)" : ""}</td></tr>`;
      }).join("");
      const craftRows = c.crafts.map((cr) => {
        const now = s.crafts.find((x) => x.id === cr.id), q = pend("set_craft", "craft", cr.id);
        return `<tr><td><b>${esc(cr.name)}</b>${q ? " " + PEND() : ""}</td>
          <td>${now.level} <span class="muted small">${esc(now.rank_name)}</span></td>
          <td class="nowrap"><input type="number" min="0" max="${c.craft_max}" value="${q ? q.level : now.level}" data-craft="${cr.id}" style="width:70px">
            <span class="muted small">${q ? esc(craftRank(q.level)) : ""}</span></td></tr>`;
      }).join("");
      const rk = c.craft_ranks || [];
      return `<h2>Skills</h2>
        <div class="card"><h3>Raise every skill to its cap</h3><div class="row">
          <select id="capScope"><option value="all">every unlocked job</option><option value="main">main job only</option>
            <optgroup label="one job">${c.jobs.map((j) => `<option value="${j.abbr}" ${scope === j.abbr ? "selected" : ""}>${j.abbr} ${esc(j.name)} (level ${s.levels[j.abbr] || 0})</option>`).join("")}</optgroup></select>
          <button id="capBtn">${capQ ? QUEUED() : "Queue"}</button></div>
          <p class="muted small">A skill goes up to the highest cap among the character's jobs at their levels, as skill gained on one job stays.
            The cap comes from the job's rank in the skill (A+ … G) and its level, from the world's own tables.
            Skills are only raised, never lowered. Levels changed in the same batch count: the preview uses them.</p></div>
        <div class="card"><h3>Combat and magic skills</h3>
          <table><thead><tr><th>Skill</th><th>Now</th><th>Cap</th><th>Set to</th><th>Ranks</th></tr></thead><tbody>${rows}</tbody></table>
          <p class="muted small">The cap shown is for the current levels. In a fight the server uses the cap of the job you are on,
            so a skill above it counts from the moment that job reaches it. The automaton's skills are kept on the Puppetmaster and go up to what
            the best frame and head allow at its level; the automaton uses as much as the frame and head it wears allow.</p></div>
        <div class="card"><h3>Weapon skills from quests</h3>
          <div class="grid3">${c.weaponskills.map((w) => { const q = queued((r) => r.op === "weaponskill" && r.ws === w.id);
            const on = q ? q.on : s.weaponskills.includes(w.id);
            return `<label title="${esc(w.quest.log_name)}: ${esc(w.quest.name)}"><input type="checkbox" data-ws="${w.id}" ${on ? "checked" : ""}> ${esc(w.name)} <span class="muted small">${esc(w.quest.name)}</span></label>`; }).join("")}</div>
          <p class="muted small">Each is taught by its quest, so the two stay in step: learning one flags its quest complete, and flagging the quest (Quests tab) teaches it.
            Using it still needs the skill level the game asks for.</p></div>
        <div class="card"><h3>Crafts</h3>
          <table><thead><tr><th>Craft</th><th>Now</th><th>Set to</th></tr></thead><tbody>${craftRows}</tbody></table>
          <p class="muted small">0 to ${c.craft_max}. The guild rank goes with the level (${esc(rk[0] || "Amateur")} up to 10, ${esc(rk[1] || "Recruit")} 11–20 … ${esc(rk[9] || "Veteran")} 91–100), as the guild's tests
            would have given it. Above ${c.craft_common_cap} the crafts (not fishing) share ${c.craft_specialization} levels in this world.</p></div>`;
    },
    bind(p) {
      const s = S.state;
      p.querySelectorAll("[data-ws]").forEach((cb) => cb.onchange = () => {
        const ws = +cb.dataset.ws;
        if (cb.checked === s.weaponskills.includes(ws)) unqueue((r) => r.op === "weaponskill" && r.ws === ws);
        else enqueue({ op: "weaponskill", ws, on: cb.checked });
      });
      $("#capScope", p).onchange = (e) => { S.ui.capScope = e.target.value; render(); };
      $("#capBtn", p).onclick = () => enqueue({ op: "skills_to_cap", scope: $("#capScope", p).value });
      p.querySelectorAll("[data-skill]").forEach((inp) => inp.onchange = () => {
        const key = inp.dataset.skill, v = parseInt(inp.value, 10), now = s.skills.find((k) => k.key === key).level;
        if (isNaN(v) || v === now) unqueue((r) => r.op === "set_skill" && r.skill === key);
        else enqueue({ op: "set_skill", skill: key, level: v });
      });
      p.querySelectorAll("[data-skillmax]").forEach((b) => b.onclick = () => {
        const k = s.skills.find((x) => x.key === b.dataset.skillmax);
        enqueue({ op: "set_skill", skill: k.key, level: k.cap });
      });
      p.querySelectorAll("[data-craft]").forEach((inp) => inp.onchange = () => {
        const id = +inp.dataset.craft, v = parseInt(inp.value, 10), now = s.crafts.find((x) => x.id === id).level;
        if (isNaN(v) || v === now) unqueue((r) => r.op === "set_craft" && r.craft === id);
        else enqueue({ op: "set_craft", craft: id, level: v });
      });
    },
  },

  missions: {
    html() {
      const s = S.state, c = S.catalog;
      const pendNation = queued((r) => r.op === "set_nation")?.nation ?? s.nation;
      const cards = c.mission_logs.map((ml) => {
        const st = s.missions[ml.id], q = queued((r) => r.op === "set_missions" && r.log === ml.id);
        const done = q ? q.done : st.done;
        const mine = !ml.nation || ml.id === pendNation;
        if (ml.nation && !mine) return "";
        const opts = [`<option value="0" ${done === 0 ? "selected" : ""}>none done</option>`].concat(ml.missions.map((m, i) =>
          `<option value="${i + 1}" ${i + 1 === done ? "selected" : ""}>through ${esc(m.number)} ${esc(m.name)}${m.rank ? ` (rank ${m.rank})` : ""}</option>`)).join("");
        return `<div class="card"><h3>${esc(ml.name)}${ml.nation ? " (the character's nation)" : ""}</h3>
          <div class="row"><label>Done <select data-ms="${ml.id}">${opts}</select></label>${q ? PEND() : ""}
            <span class="muted small">now ${st.done} of ${ml.missions.length} done${st.current ? ` · current: ${esc(st.current)}` : ""}${ml.nation ? ` · rank ${s.ranks[ml.id]}` : ""}</span></div></div>`;
      }).join("");
      return `<h2>Missions</h2>
        <p class="muted small">Pick how far each story is done: those missions are flagged complete in order and the next one becomes current
          (a nation's next mission is taken from a gate guard). The rank, titles and key items they give come with them, less the key items they use up; gil and gear don't.
          Chains of Promathia has no flags: the game counts every mission before the current one as done, so only the current mission moves.
          Only the character's own nation's missions can be done.</p>
        ${cards}`;
    },
    bind(p) {
      p.querySelectorAll("[data-ms]").forEach((sel) => sel.onchange = () => {
        const log = +sel.dataset.ms, v = +sel.value;
        if (v === S.state.missions[log].done) unqueue((r) => r.op === "set_missions" && r.log === log);
        else enqueue({ op: "set_missions", log, done: v });
      });
    },
  },

  merits: {
    html() {
      const s = S.state, c = S.catalog;
      const val = (id) => queued((r) => r.op === "set_merit" && r.merit === id)?.upgrades ?? (s.merits[String(id)] || 0);
      const mpQ = queued((r) => r.op === "merit_points");
      const cats = c.merit_categories.map((cat) => {
        const used = cat.merits.reduce((n, m) => n + val(m.id), 0);
        return `<div class="card"><h3>${esc(cat.name)} <span class="muted small">${used} of ${cat.max}</span></h3><div class="grid3">${cat.merits.map((m) => {
          const pend = queued((r) => r.op === "set_merit" && r.merit === m.id);
          return `<label>${esc(m.name)} <select data-merit="${m.id}">${Array.from({ length: m.max + 1 }, (_, i) => `<option ${i === val(m.id) ? "selected" : ""}>${i}</option>`).join("")}</select>${pend ? " " + PEND() : ""}</label>`;
        }).join("")}</div></div>`;
      }).join("");
      return `<h2>Merits</h2>
        <div class="card"><div class="row"><label>Unspent merit points <input type="number" id="mpIn" min="0" max="${c.max_merit_points}" value="${mpQ ? mpQ.points : s.merit_points}"></label>
          <span class="muted small">0 – ${c.max_merit_points} (map.lua MAX_MERIT_POINTS)</span></div>
          <p class="muted small">Merit points come from limit points at level ${c.max_level}: raising merits or points needs a job there (bypassable).
            Each merit and each group has the era's limit. The points a merit costs aren't taken. Job merits work only on that job, as in the game.</p></div>
        ${cats}`;
    },
    bind(p) {
      p.querySelectorAll("[data-merit]").forEach((sel) => sel.onchange = () => {
        const id = +sel.dataset.merit, v = +sel.value;
        if (v === (S.state.merits[String(id)] || 0)) unqueue((r) => r.op === "set_merit" && r.merit === id);
        else enqueue({ op: "set_merit", merit: id, upgrades: v });
      });
      $("#mpIn", p).onchange = (e) => { const v = parseInt(e.target.value, 10); if (isNaN(v) || v === S.state.merit_points) unqueue((r) => r.op === "merit_points"); else enqueue({ op: "merit_points", points: v }); };
    },
  },

  items: {
    html() {
      const s = S.state, c = S.catalog, ui = S.ui;
      const gq = queued((r) => r.op === "set_gil");
      const f = ib(), data = ui.ibData;
      if (!data && !ui.ibLoading) browseItems();
      const results = data ? data.items.map((it) => {
        // (Japanese page: the English name too, since some items share a Japanese name, e.g. both ケアル scrolls)
        const sub = [it.en || "", it.level ? `Lv ${it.level}` : "", it.jobs, it.stack > 1 ? `stack ${it.stack}` : ""].filter(Boolean).join("  ·  ");
        return `<div class="item" data-iid="${it.id}">${iconImg(it.id)}<span class="grow"><span class="${it.blocked ? "muted" : ""}">${esc(it.name)}</span>
          ${it.rare ? '<span class="tag">Rare</span>' : ""}${it.ex ? '<span class="tag">Ex</span>' : ""}
          ${sub ? `<br><span class="muted small">${esc(sub)}</span>` : ""}</span>
          ${it.blocked ? `<span class="muted small">${esc(it.blocked)}</span>` : `<button data-add="${it.id}" data-label="${esc(it.name)}" data-rare="${it.rare ? 1 : 0}">Add</button>`}</div>`;
      }).join("") : "";
      const tree = data ? `<button class="cat ${!f.cat && !f.group ? "active" : ""}" data-ibgroup="">All items <span class="muted">(${num(data.all)})</span></button>` +
        data.tree.map((g) => {
          const open = f.open[g.name];
          return `<button class="cat ${f.group === g.name && !f.cat ? "active" : ""}" data-ibgroup="${esc(g.name)}">${g.cats.length ? (open ? "▾" : "▸") : "&nbsp;"} ${esc(g.label || g.name)} <span class="muted">(${num(g.count)})</span></button>` +
            (open ? g.cats.map((c) => `<button class="cat sub ${f.cat === c.key ? "active" : ""}" data-ibcat="${esc(c.key)}">${esc(c.label)} <span class="muted">(${num(c.count)})</span></button>`).join("") : "");
        }).join("") : "";
      const count = !data ? "Reading the item list…"
        : `${num(data.total)} item${data.total === 1 ? "" : "s"}${data.total > data.items.length ? ` — the first ${data.items.length} shown; narrow it down with the filters` : ""}`;
      return `<h2>Items, Gil &amp; Points</h2>
        <div class="card"><div class="row"><label>Gil <input id="gilIn" type="number" min="0" max="999999999" style="width:150px" value="${gq ? gq.amount : s.gil}"></label>
          <span class="muted small">Gil is carried, not stored: it lives in the inventory only (0 – 999,999,999).</span></div></div>
        <div class="card"><h3>Points</h3>
          ${[...new Set(c.points.map((x) => x.group))].map((g) => `<h4>${esc(g)}</h4><div class="grid3">${c.points.filter((x) => x.group === g).map((x) => {
            const q = queued((r) => r.op === "set_points" && r.column === x.column);
            return `<label>${esc(x.name)} <input type="number" min="0" max="${c.points_max}" style="width:110px" data-pt="${x.column}" value="${q ? q.amount : s.points[x.column]}">${q ? " " + PEND() : ""}</label>`; }).join("")}</div>`).join("")}
          <p class="muted small">Balances the game counts and spends (0 – ${num(c.points_max)}). Spending them still goes through the game's NPCs.</p></div>
        <div class="card"><h3>Give items</h3><div class="row">
          <input id="itemQ" type="search" placeholder="search by name" value="${esc(f.q)}">
          <label>Qty <input id="itemQty" type="number" min="1" value="${ui.itemQty || 1}"></label>
          <label>to <select id="itemBag">${s.bags.map((b) => `<option value="${b.id}" ${b.id === (ui.itemBag ?? 0) ? "selected" : ""}>${esc(b.name)} (${b.size - b.used} free)</option>`).join("")}
            <option value="delivery" ${ui.itemBag === "delivery" ? "selected" : ""}>Delivery box (as mail)</option></select></label>
          ${ui.itemBag === "delivery" ? `<label>from <input id="itemSender" maxlength="15" style="width:120px" value="${esc(ui.sender || "Moogle")}"></label>` : ""}
          ${ui.itemBag !== "delivery" && (s.live || {}).mode === "live" ? `<span class="pill ok" title="You are playing: Add puts the item in the game at once, with the game's own checks (no Pending changes, no Apply).">Playing: Add gives at once</span>` : ""}</div>
          <div class="row">
            <label>Job <select id="ibJob"><option value="0">Any</option>${c.jobs.map((j) => `<option value="${j.id}" ${f.job === j.id ? "selected" : ""}>${esc(j.short || j.abbr)}</option>`).join("")}</select></label>
            <label>Up to level <input id="ibLvl" type="number" min="0" max="99" value="${f.max_level}"></label>
            <button id="ibMine">My job &amp; level</button><button id="ibClear" class="ghost">Clear filters</button></div>
          <div class="row">
            <label><input type="checkbox" id="ibRare" ${f.hide_rare ? "checked" : ""}> Hide Rare</label>
            <label><input type="checkbox" id="ibEx" ${f.hide_ex ? "checked" : ""}> Hide Ex</label>
            <label><input type="checkbox" id="ibGive" ${f.giveable ? "checked" : ""}> Only what can be given</label>
            <span class="muted small">Sort</span>
            <button data-ibsort="name" class="${f.sort === "name" ? "on" : ""}">Name</button><button data-ibsort="level" class="${f.sort === "level" ? "on" : ""}">Level</button></div>
          <div class="browser"><div class="cats">${tree}</div>
            <div><p class="muted small" style="margin:0 0 6px">${count}</p>${results ? `<div class="list">${results}</div>` : ""}</div></div>
          <p class="muted small">Categories are the auction house's; gear it doesn't sell is filed by its weapon skill or slot. Stacks fill up to the item's
            stack size; Rare items only once per character; gear above level ${c.max_level}, currencies and linkshells can't be given.
            Sent to the delivery box, items arrive as mail from the name you give and are taken out in the game, at any Mog House or delivery moogle.</p></div>
        ${deliveryCard()}
        <p class="muted small">What the bags hold, and removing items: the Bags tab.</p>`;
    },
    bind(p) {
      const s = S.state;
      $("#gilIn", p).onchange = (e) => { const v = parseInt(e.target.value, 10); if (isNaN(v) || v === s.gil) unqueue((r) => r.op === "set_gil"); else enqueue({ op: "set_gil", amount: v }); };
      p.querySelectorAll("[data-pt]").forEach((inp) => inp.onchange = () => {
        const col = inp.dataset.pt, v = parseInt(inp.value, 10);
        if (isNaN(v) || v === s.points[col]) unqueue((r) => r.op === "set_points" && r.column === col);
        else enqueue({ op: "set_points", column: col, amount: v });
      });
      $("#itemQty", p).onchange = (e) => S.ui.itemQty = Math.max(1, parseInt(e.target.value, 10) || 1);
      $("#itemBag", p).onchange = (e) => { S.ui.itemBag = e.target.value === "delivery" ? "delivery" : +e.target.value; render(); };
      const snd = $("#itemSender", p);
      if (snd) snd.onchange = (e) => S.ui.sender = e.target.value.trim();
      p.querySelectorAll("[data-drm]").forEach((b) => b.onclick = () => enqueue({ op: "delivery_remove", slot: +b.dataset.drm, label: b.dataset.label }));
      p.querySelectorAll("[data-dcl]").forEach((b) => b.onclick = () => enqueue({ op: "delivery_collect", slot: +b.dataset.dcl, label: b.dataset.label }));
      p.querySelectorAll("[data-dsel]").forEach((cb) => cb.onchange = () => {
        const n = +cb.dataset.dsel;
        S.ui.dsel = cb.checked ? [...new Set([...S.ui.dsel, n])] : S.ui.dsel.filter((x) => x !== n);
        render();
      });
      const dbatch = (id, make) => { const b = $(id, p); if (b) b.onclick = make; };
      dbatch("#dColAll", () => enqueue({ op: "delivery_collect_all" }));
      dbatch("#dRmAll", () => enqueue({ op: "delivery_remove_all" }));
      dbatch("#dColSel", () => { const slots = [...S.ui.dsel].sort((a, b) => a - b); S.ui.dsel = []; enqueue({ op: "delivery_collect_all", slots }); });
      dbatch("#dRmSel", () => { const slots = [...S.ui.dsel].sort((a, b) => a - b); S.ui.dsel = []; enqueue({ op: "delivery_remove_all", slots }); });
      dbatch("#dSelNone", () => { S.ui.dsel = []; render(); });
      const fix = $("#dFix", p);
      if (fix) fix.onclick = () => enqueue({ op: "delivery_renumber" });
      const col = $("#dCollect", p);
      if (col) col.onclick = () => enqueue({ op: "delivery_collect_gil" });
      const gs = $("#dGilSend", p);
      if (gs) gs.onclick = () => {
        const v = parseInt($("#dGil", p).value, 10);
        if (v > 0) enqueue({ op: "delivery_send", item: "gil", qty: v, sender: S.ui.sender || "Moogle" });
      };
      const f = ib();
      $("#itemQ", p).oninput = (e) => {
        f.q = e.target.value;
        clearTimeout(S.ui.it);
        S.ui.it = setTimeout(() => browseItems(true), 250);
      };
      const set = (k, v) => { f[k] = v; browseItems(); };
      $("#ibJob", p).onchange = (e) => set("job", +e.target.value);
      $("#ibLvl", p).onchange = (e) => set("max_level", Math.max(0, Math.min(99, parseInt(e.target.value, 10) || 0)));
      $("#ibRare", p).onchange = (e) => set("hide_rare", e.target.checked);
      $("#ibEx", p).onchange = (e) => set("hide_ex", e.target.checked);
      $("#ibGive", p).onchange = (e) => set("giveable", e.target.checked);
      $("#ibMine", p).onclick = () => { f.job = S.state.mjob; f.max_level = S.state.mlvl; browseItems(); };
      $("#ibClear", p).onclick = () => { Object.assign(f, IB_DEFAULT, { open: f.open }); browseItems(); };
      p.querySelectorAll("[data-ibsort]").forEach((b) => b.onclick = () => set("sort", b.dataset.ibsort));
      p.querySelectorAll("[data-ibgroup]").forEach((b) => b.onclick = () => {
        const g = b.dataset.ibgroup;
        if (g) f.open[g] = !(f.group === g && !f.cat && f.open[g]);
        f.group = g || null; f.cat = null; browseItems();
      });
      p.querySelectorAll("[data-ibcat]").forEach((b) => b.onclick = () => { f.cat = b.dataset.ibcat; f.group = null; browseItems(); });
      p.querySelectorAll("[data-add]").forEach((b) => b.onclick = () => {
        const qty = b.dataset.rare === "1" ? 1 : (S.ui.itemQty || 1);
        if (S.ui.itemBag === "delivery") enqueue({ op: "delivery_send", item: +b.dataset.add, qty, sender: S.ui.sender || "Moogle", label: b.dataset.label });
        else if ((S.state.live || {}).mode === "live") giveNow(+b.dataset.add, qty, S.ui.itemBag ?? 0, b.dataset.label);
        else enqueue({ op: "add_item", item: +b.dataset.add, qty, container: S.ui.itemBag ?? 0, label: b.dataset.label });
      });
      bindItemTips(p);
    },
  },

  bags: {
    html() { return bagsHtml(S.state); },
    bind(p) { bindItemTips(p); bindBags(p); },          // (the item window first: bindBags may open it again)
  },

  fame: {
    html() {
      const s = S.state, c = S.catalog;
      const rows = c.fame_areas.map((a) => {
        const q = queued((r) => r.op === "set_fame" && r.area === a.key);
        const lv = q ? q.level : s.fame[a.key].level;
        return `<tr><td>${esc(a.name)}</td><td><select data-fame="${a.key}">${[1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => `<option ${n === lv ? "selected" : ""}>${n}</option>`).join("")}</select>
          ${q ? PEND() : ""}</td><td class="muted">${s.fame[a.key].points} points</td></tr>`;
      }).join("");
      return `<h2>Fame</h2>
        <table><thead><tr><th>Area</th><th>Fame level</th><th>Now</th></tr></thead><tbody>${rows}
        ${Object.entries(s.fame_derived).map(([k, v]) => `<tr><td>${esc(k)}</td><td>${v}</td><td class="muted">follows from the nations</td></tr>`).join("")}</tbody></table>
        <p class="muted small">A new level sets the area's points to the start of that level (${c.fame_points.join(", ")}).
          Jeuno is (San d'Oria + Bastok + Windurst) ÷ 2 and Selbina/Rabao (San d'Oria + Bastok) × 2 ÷ 3, as the server works them out.</p>`;
    },
    bind(p) {
      p.querySelectorAll("[data-fame]").forEach((sel) => sel.onchange = () => {
        const area = sel.dataset.fame, v = +sel.value;
        if (v === S.state.fame[area].level) unqueue((r) => r.op === "set_fame" && r.area === area);
        else enqueue({ op: "set_fame", area, level: v });
      });
    },
  },

  quests: {
    html() {
      const s = S.state, c = S.catalog, ui = S.ui;
      const log = ui.qLog ?? c.quest_logs[0].id;
      const flt = ui.qFilter || "all", text = (ui.qText || "").toLowerCase();
      const st = s.quests[log] || {};
      const list = (c.quests[log] || []).filter((q) => {
        const cur = st[q.id] || "none";
        return (flt === "all" || flt === cur) && (!text || q.name.toLowerCase().includes(text));
      });
      const items = list.map((q) => {
        const p = queued((r) => r.op === "set_quest" && r.log === log && r.quest === q.id);
        const cur = p ? p.status : (st[q.id] || "none");
        // the client's quest summary (Japanese only): a tooltip, and one muted line under the name
        const info = q.info ? `<span class="info">${esc(q.info)}</span>` : "";
        return `<div class="item ${p ? "pending" : ""}"${q.info ? ` title="${esc(q.info)}"` : ""}><span class="grow${info ? " clip" : ""}">${esc(q.name)} ${q.implemented ? ""
          : `<span class="tag" title="not scripted on this server">not scripted</span>`}${info}</span>
          <select data-q="${q.id}" class="st-${cur}">${["none", "active", "done"].map((v) => `<option value="${v}" ${v === cur ? "selected" : ""}>${questStatus(v)}</option>`).join("")}</select></div>`;
      }).join("");
      return `<h2>Quests</h2>
        <div class="row"><select id="qLog">${c.quest_logs.map((l) => `<option value="${l.id}" ${l.id === log ? "selected" : ""}>${esc(l.name)}</option>`).join("")}</select>
          <select id="qFilter">${[["all", "all"], ["done", questStatus("done")], ["active", questStatus("active")], ["none", questStatus("none")]].map(([v, t]) => `<option value="${v}" ${v === flt ? "selected" : ""}>${t}</option>`).join("")}</select>
          <input id="qText" type="search" placeholder="search quests" value="${esc(ui.qText || "")}"><span class="muted small">${list.length} quests</span></div>
        <p class="muted small">Quests that unlock something keep it in step: a job's unlock quest unlocks or locks the job, Limit Break quests move the level cap,
          the support job quests unlock support jobs, and the Mog House exit quests open the exits. A quest's own progress inside it is cleared when its flag changes.
          Rewards other than those (items, gil, fame) are not given.</p>
        <div class="list">${items}</div>`;
    },
    bind(p) {
      const log = S.ui.qLog ?? S.catalog.quest_logs[0].id;
      $("#qLog", p).onchange = (e) => { S.ui.qLog = +e.target.value; render(); };
      $("#qFilter", p).onchange = (e) => { S.ui.qFilter = e.target.value; render(); };
      $("#qText", p).oninput = (e) => { S.ui.qText = e.target.value; clearTimeout(S.ui.t); S.ui.t = setTimeout(() => { render(); const i = $("#qText"); i.focus(); i.setSelectionRange(i.value.length, i.value.length); }, 200); };
      p.querySelectorAll("[data-q]").forEach((sel) => sel.onchange = () => {
        const q = +sel.dataset.q, cur = (S.state.quests[log] || {})[q] || "none";
        if (sel.value === cur) unqueue((r) => r.op === "set_quest" && r.log === log && r.quest === q);
        else enqueue({ op: "set_quest", log, quest: q, status: sel.value });
      });
    },
  },

  keyitems: {
    html() {
      const s = S.state, c = S.catalog, ui = S.ui;
      const owned = new Set(s.key_items), text = (ui.kText || "").toLowerCase(), only = !!ui.kOwned;
      const later = !!ui.kLater, cat = ui.kCat || "";
      const pool = c.key_items.filter((k) => (later || k.era || owned.has(k.id)));
      const counts = {}; pool.forEach((k) => { counts[k.cat] = (counts[k.cat] || 0) + 1; });
      const list = pool.filter((k) => (!only || owned.has(k.id)) && (!cat || k.cat === cat) && (!text || k.name.toLowerCase().includes(text)));
      const shown = list.slice(0, 500);
      return `<h2>Key Items <span class="muted small">${owned.size} owned</span></h2>
        <div class="row"><select id="kCat"><option value="">all categories (${pool.length})</option>${c.ki_categories.filter((x) => counts[x]).map((x) => `<option ${x === cat ? "selected" : ""} value="${esc(x)}">${esc(x)} (${counts[x]})</option>`).join("")}</select>
          <input id="kText" type="search" placeholder="search key items" value="${esc(ui.kText || "")}">
          <label><input type="checkbox" id="kOwned" ${only ? "checked" : ""}> owned only</label>
          <label><input type="checkbox" id="kLater" ${later ? "checked" : ""}> show later expansions</label>
          <span class="muted small">${list.length}${list.length > shown.length ? ` (first ${shown.length} shown)` : ""}</span></div>
        <p class="muted small">Key items are given as already seen. Categories come from the scripts that use each one (a mission, a quest, a zone's events) or its kind
          (maps, claim slips…). Ones from expansions this world doesn't have are hidden unless shown; the server ignores what it has no use for.</p>
        <div class="list">${shown.map((k) => {
          const q = queued((r) => r.op === "key_item" && r.ki === k.id);
          const has = q ? q.on : owned.has(k.id);
          return `<div class="item ${q ? "pending" : ""}"${k.info ? ` title="${esc(k.info)}"` : ""}><input type="checkbox" data-ki="${k.id}" ${has ? "checked" : ""}><span class="grow">${esc(k.name)}</span><span class="muted small">#${k.id}</span></div>`;
        }).join("")}</div>`;
    },
    bind(p) {
      $("#kText", p).oninput = (e) => { S.ui.kText = e.target.value; clearTimeout(S.ui.t); S.ui.t = setTimeout(() => { render(); const i = $("#kText"); i.focus(); i.setSelectionRange(i.value.length, i.value.length); }, 200); };
      $("#kOwned", p).onchange = (e) => { S.ui.kOwned = e.target.checked; render(); };
      $("#kLater", p).onchange = (e) => { S.ui.kLater = e.target.checked; render(); };
      $("#kCat", p).onchange = (e) => { S.ui.kCat = e.target.value; render(); };
      p.querySelectorAll("[data-ki]").forEach((cb) => cb.onchange = () => {
        const ki = +cb.dataset.ki;
        if (cb.checked === S.state.key_items.includes(ki)) unqueue((r) => r.op === "key_item" && r.ki === ki);
        else enqueue({ op: "key_item", ki, on: cb.checked });
      });
    },
  },

  titles: {
    html() {
      const s = S.state, c = S.catalog, ui = S.ui;
      const owned = new Set(s.titles), text = (ui.tText || "").toLowerCase(), only = !!ui.tOwned;
      const cq = queued((r) => r.op === "title" && r.current);
      const current = cq ? cq.title : s.title;
      const list = c.titles.filter((t) => (!only || owned.has(t.id)) && (!text || t.name.toLowerCase().includes(text)));
      const shown = list.slice(0, 500);
      return `<h2>Titles <span class="muted small">${owned.size} earned · showing “${esc(titleName(current) || "none")}”</span></h2>
        <div class="row"><input id="tText" type="search" placeholder="search titles" value="${esc(ui.tText || "")}">
          <label><input type="checkbox" id="tOwned" ${only ? "checked" : ""}> earned only</label></div>
        <div class="list">${shown.map((t) => {
          const q = queued((r) => r.op === "title" && !r.current && r.title === t.id);
          const has = owned.has(t.id) || !!q || current === t.id;
          return `<div class="item ${q ? "pending" : ""}"><span class="grow">${esc(t.name)}</span>
            ${has ? `<span class="muted small">earned</span>` : `<button data-earn="${t.id}">Earn</button>`}
            <button data-show="${t.id}" ${current === t.id ? "disabled" : ""}>Show</button></div>`;
        }).join("")}</div>`;
    },
    bind(p) {
      $("#tText", p).oninput = (e) => { S.ui.tText = e.target.value; clearTimeout(S.ui.t); S.ui.t = setTimeout(() => { render(); const i = $("#tText"); i.focus(); i.setSelectionRange(i.value.length, i.value.length); }, 200); };
      $("#tOwned", p).onchange = (e) => { S.ui.tOwned = e.target.checked; render(); };
      p.querySelectorAll("[data-earn]").forEach((b) => b.onclick = () => enqueue({ op: "title", title: +b.dataset.earn }));
      p.querySelectorAll("[data-show]").forEach((b) => b.onclick = () => enqueue({ op: "title", title: +b.dataset.show, current: true }));
    },
  },

  backups: {
    html() {
      const s = S.state;
      return `<h2>Backups of ${esc(s.name)}</h2>
        <p class="muted small">Every Apply writes one first, in the launcher's own format (folder: ${esc(S.status.backup_dir)}).
          Restoring puts the whole character back as it was then; it needs the world stopped.</p>
        ${s.backups.length ? `<div class="list">${s.backups.map((f) => `<div class="item"><span class="grow">${esc(f)}</span><button data-restore="${esc(f)}" class="danger">Restore</button></div>`).join("")}</div>`
          : `<p class="muted">No backups yet.</p>`}
        ${updateCard()}`;
    },
    bind(p) {
      $("#updAuto", p).onchange = async (e) => {
        try { S.update = await api("/api/update", { action: "auto", on: e.target.checked }); S.updateLater = false; drawUpdate(); render(); }
        catch (err) { banner(esc(err.message), "bad"); }
      };
      $("#updCheck", p).onclick = () => { S.updateLater = false; checkUpdate(true); };
      p.querySelectorAll("[data-restore]").forEach((b) => b.onclick = async () => {
        if (!await ask(`Put ${S.state.name} back exactly as saved in ${b.dataset.restore}? Everything since then is replaced.`, "Restore")) return;
        try { await api("/api/restore", { charid: S.charid, file: b.dataset.restore }); banner(`Restored from ${esc(b.dataset.restore)}.`, "ok"); S.queue = []; await loadChars(); await loadState(); queueChanged(); }
        catch (e) { banner(esc(e.message), "bad"); }
      });
    },
  },
  ingame: {
    html() {
      const g = S.ui.ingame;
      const h2 = `<h2>In-game add-on</h2>`;
      if (S.ui.igError) return `${h2}<div class="error">${esc(S.ui.igError)}</div>`;
      if (!g) { loadIngame(); return `${h2}<p class="muted">Looking in the XI Forever Offline folder…</p>`; }
      const v = (x) => x ? `v${esc(x)}` : `<span class="muted">not installed</span>`;
      const installed = g.installed.server || g.installed.addon;
      const label = !installed ? "Install the add-on" : g.current ? "Install again"
        : "Update";
      const state = (half) => `${v(g.installed[half])} ${g.needs[half] ? `<span class="tag hc">needs v${esc(g.bundled[half] || "?")}</span>` : `<span class="muted small">up to date</span>`}`;
      const after = [
        g.map_running ? "<b>Restart the world</b>: STOP in the launcher, then PLAY. The world loads the server half only when it starts."
          : "<b>Start the world</b> with PLAY in the launcher. It loads the server half when it starts.",
        g.autoload ? "<b>The add-on loads by itself</b> when the game starts, and says so in the chat log. Game already open? Type <code>/addon load xifedit</code> once (<code>/addon reload xifedit</code> after an update)."
          : "<b>Load the add-on</b>: in the game, type <code>/addon load xifedit</code>. You'll need to do that each time the game starts; tick \"Load it with the game\" and press the button again to have it load by itself.",
        "<b>Type <code>/xifedit</code></b> in the chat line to open the editor window. The same command closes it.",
      ];
      return `${h2}
        <p>The same editor inside the game: an Ashita window (<code>/xifedit</code>) with its own tabs, that changes your character
          while you play. It talks only to a world running on this PC.</p>
        ${g.kit_ok ? "" : `<div class="error">No XI Forever Offline found at ${esc(S.status.kit)}: it needs its Ashita and server folders.</div>`}
        <div class="card"><h3>What's installed</h3>
          <div class="kv">
            <span>Server module <span class="muted small">(the world's half)</span></span><span>${state("server")}</span>
            <span>Ashita add-on <span class="muted small">(the game's half)</span></span><span>${state("addon")}</span>
            <span>Loads with the game</span><span>${g.autoload == null ? `<span class="muted">no startup script found</span>` : g.autoload ? "yes" : "no"}</span>
            <span>This editor supports</span><span>server module v${esc(g.bundled.server || "?")}, add-on v${esc(g.bundled.addon || "?")} (or newer)</span>
          </div>
          <div class="row">
            <button id="igInstall" class="primary" ${g.kit_ok ? "" : "disabled"}>${label}</button>
            <label><input type="checkbox" id="igAuto" ${S.ui.igAuto !== false ? "checked" : ""}> Load it with the game</label>
            ${installed ? `<button id="igRemove" class="danger">Remove</button>` : ""}
          </div>
          <p class="muted small">Puts <code>${esc(g.server_file)}</code> and <code>${esc(g.addon_folder)}</code> in place${g.script ? `, and with
            "Load it with the game" one line, <code>/addon load xifedit</code>, in Ashita's startup script (${esc(g.script)}); the launcher's Addons tab
            shows it as on and can turn it off` : ""}. Nothing else changes.</p></div>
        ${installed ? `<div class="card"><h3>Opening it in the game</h3><ol class="steps">${after.map((x) => `<li>${x}</li>`).join("")}</ol></div>` : ""}
        <p class="muted small">By hand instead: copy <code>ingame\\server\\xifedit.lua</code> into <code>server\\modules\\custom\\late\\</code> and the
          <code>ingame\\addon\\xifedit</code> folder into <code>Ashita\\addons\\</code>, restart the world, then <code>/addon load xifedit</code> in the game.</p>`;
    },
    bind(p) {
      const run = async (body, done) => {
        try { S.ui.ingame = await api("/api/ingame", body); banner(done, "ok"); }
        catch (e) { banner(esc(e.message), "bad"); }
        render();
      };
      $("#igAuto", p) && ($("#igAuto", p).onchange = (e) => { S.ui.igAuto = e.target.checked; });
      $("#igInstall", p) && ($("#igInstall", p).onclick = () => run({ action: "install", autoload: S.ui.igAuto !== false },
        (S.ui.ingame.map_running ? "Installed. Restart the world (STOP, then PLAY), then type <b>/xifedit</b> in the game."
          : "Installed. Start the world, then type <b>/xifedit</b> in the game.")
        + " The steps are under \"Opening it in the game\"."));
      $("#igRemove", p) && ($("#igRemove", p).onclick = async () => {
        if (!await ask("Take the in-game add-on out of the XI Forever Offline folder (both halves and its startup line)?", "Remove")) return;
        run({ action: "uninstall" }, "Removed. The world drops the server half when it next starts.");
      });
    },
  },
};

async function loadIngame() {
  if (S.ui.igLoading) return;
  S.ui.igLoading = true;
  try { S.ui.ingame = await api("/api/ingame"); S.ui.igError = null; } catch (e) { S.ui.igError = e.message; }
  finally { S.ui.igLoading = false; }
  render();
}

// ---------------------------------------------------------------- wire up
function showTab(tab) {
  document.querySelectorAll("#tabs button").forEach((x) => x.classList.toggle("active", x.dataset.tab === tab));
  S.tab = tab;
  if (tab === "ingame") S.ui.ingame = S.ui.igError = null;     // look again: it may have changed outside the app
  render();
}
// an error in the page itself: shown in the red bar and written to editor.log beside the steps the page asked for
function pageError(what) {
  const text = String(what || "unknown error");
  try { banner(esc("The page ran into an error: " + text), "bad"); } catch (_) { /* the banner itself failed */ }
  api("/api/log", { text }).catch(() => {});
}
window.addEventListener("error", (e) => pageError(e.message + (e.filename ? ` (${e.filename.split("/").pop()}:${e.lineno})` : "")));
window.addEventListener("unhandledrejection", (e) => pageError(e.reason && e.reason.message || e.reason));
document.querySelectorAll("#tabs button").forEach((b) => b.onclick = () => showTab(b.dataset.tab));
document.querySelectorAll("#langPick [data-lang]").forEach((b) => b.onclick = () => setLang(b.dataset.lang));
$("#applyBtn").onclick = apply;
$("#clearBtn").onclick = () => { S.queue = []; S.bypass = []; queueChanged(); };
// (own 0.11.2) the database came back, or the world stopped or started (a server restart from elsewhere, STOP or PLAY
// in the launcher): the characters, or the open character, are read again as a page reload would, not only the status
// pills. (own 0.13.4) PLAY too: the Bags tab kept "World stopped", and its own refresh skips a stopped world.
async function pollStatus() {
  const was = S.status;
  await loadStatus();
  const st = S.status;
  if (S.restartBusy || !was) { /* the restart bar reads them itself */ }
  else if (!was.db_up && st.db_up) { await boot(); return; }
  else if (was.map_running !== st.map_running && st.db_up && S.charid) await loadState();
  if (S.queue.length) schedulePlan();
}
setInterval(() => pollStatus().catch(() => {}), 15000);
boot().then(checkRestarts);              // (after the status: the bar is written in the page's language)
checkUpdate();
setInterval(checkRestarts, 30000);
