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
// the page's two languages: both texts are written at the call site, the server's language picks one
const L = (en, ja) => (S.lang === "ja" ? ja : en);
// a job id used in requests ("PLD") shown the way the page's language writes it ("PLD" / "ナ"), and its full name
const jobShort = (abbr) => S.catalog?.jobs.find((j) => j.abbr === abbr)?.short || abbr;
const jobName = (abbr) => S.catalog?.jobs.find((j) => j.abbr === abbr)?.name || abbr;
const questStatus = (v) => ({ none: L("not started", "未受注"), active: L("in progress", "進行中"), done: L("complete", "完了") }[v]);
const PEND = () => `<span class="tag pend">${L("pending", "予定")}</span>`;
const QUEUED = () => L("Queued ✓", "予定に追加済み ✓");

// The static texts of index.html carry their Japanese in data-ja; the English is kept in data-en on the first swap.
let langShown = "en";
function applyLang() {
  document.documentElement.lang = S.lang;
  const pick = $("#langPick");
  if (pick) {
    pick.setAttribute("aria-label", L("Language", "言語"));
    pick.querySelectorAll("[data-lang]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.lang === S.lang)));
  }
  if (langShown === S.lang) return;
  langShown = S.lang;
  document.querySelectorAll("[data-ja]").forEach((el) => {
    if (el.dataset.en == null) el.dataset.en = el.textContent;
    el.textContent = S.lang === "ja" ? el.dataset.ja : el.dataset.en;
  });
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
  const gil = (n) => L(`${num(n)} gil`, `${num(n)}ギル`);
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
function ask(text, okLabel = L("OK", "OK")) {
  return new Promise((resolve) => {
    const m = $("#modal");
    $("#modalText").textContent = text;
    $("#modalYes").textContent = okLabel;
    m.classList.remove("hidden");
    const done = (v) => { m.classList.add("hidden"); document.removeEventListener("keydown", key); resolve(v); };
    const key = (e) => { if (e.key === "Escape") done(false); };
    $("#modalYes").onclick = () => done(true);
    $("#modalNo").onclick = () => done(false);
    document.addEventListener("keydown", key);
    $("#modalYes").focus();
  });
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

function jobAbbr(id) { const j = S.catalog?.jobs.find((x) => x.id === id); return j ? (j.short || j.abbr) : (id ? L(`job ${id}`, `ジョブ${id}`) : "—"); }

// ---------------------------------------------------------------- queue
function describe(r) {
  const c = S.catalog;
  const bag = (id) => c.containers.find((x) => x.id === id)?.name;
  const from = r.sender || "Moogle";
  switch (r.op) {
    case "set_level": return L(`${r.job} → level ${r.level}`, `${jobName(r.job)}のレベル → ${r.level}`);
    case "unlock_job": return L(`Unlock ${r.job}`, `${jobName(r.job)}を取得`);
    case "lock_job": return L(`Lock ${r.job}`, `${jobName(r.job)}を未取得に戻す`);
    case "set_genkai": return L(`Level cap → ${r.cap}`, `レベル上限 → ${r.cap}`);
    case "subjob": return r.on ? L("Unlock support jobs", "サポートジョブを解放") : L("Lock support jobs", "サポートジョブを未解放に戻す");
    case "set_main": return L(`Main job → ${r.job}`, `メインジョブ → ${jobName(r.job)}`);
    case "set_sub": return r.job ? L(`Support job → ${r.job}`, `サポートジョブ → ${jobName(r.job)}`) : L("Remove support job", "サポートジョブを外す");
    case "set_quest": { const q = (c.quests[r.log] || []).find((x) => x.id === r.quest);
      return L(`Quest “${q ? q.name : r.quest}” → ${questStatus(r.status)}`, `クエスト「${q ? q.name : r.quest}」→ ${questStatus(r.status)}`); }
    case "learn_spell": return L(`Learn ${spellName(r.spell)}`, `「${spellName(r.spell)}」を習得`);
    case "forget_spell": return L(`Forget ${spellName(r.spell)}`, `「${spellName(r.spell)}」を忘れる`);
    case "learn_all": return L(
      `Learn all spells for current levels (${{ all: "every job", main: "main job", main_sub: "main + support" }[r.scope] || r.scope}${r.avatars ? ", with avatars" : ""})`,
      `今のレベルで覚えられる魔法をすべて習得（${{ all: "全ジョブ", main: "メインジョブ", main_sub: "メイン＋サポート" }[r.scope] || jobName(r.scope)}${r.avatars ? "、召喚獣も" : ""}）`);
    case "set_gil": return L(`Gil → ${num(r.amount)}`, `ギル → ${num(r.amount)}`);
    case "add_item": return L(`Give ${r.qty} × ${r.label || r.item} → ${bag(r.container)}`, `「${r.label || r.item}」×${r.qty} → ${bag(r.container)}`);
    case "remove_item": return L(`Remove ${r.label || "item"} (${bag(r.container)} slot ${r.slot})`,
      `「${r.label || "アイテム"}」を削除（${bag(r.container)}の${r.slot}番目）`);
    case "delivery_send": return r.item === "gil"
      ? L(`Send ${num(r.qty)} gil → delivery box (from ${from})`, `${num(r.qty)}ギルをポストへ送る（差出人：${from}）`)
      : L(`Send ${r.qty} × ${r.label || r.item} → delivery box (from ${from})`, `「${r.label || r.item}」×${r.qty}をポストへ送る（差出人：${from}）`);
    case "delivery_remove": return L(`Remove ${r.label || "item"} from the delivery box (deleted)`, `「${r.label || "アイテム"}」をポストから削除（消えます）`);
    case "delivery_collect": { const gil = / gil$|ギル$/.test(r.label || "");
      return L(`Collect ${r.label || "item"} from the delivery box → ${gil ? "gil" : "Inventory"}`,
        `「${r.label || "アイテム"}」をポストから受け取る → ${gil ? "ギル" : "かばん"}`); }
    case "delivery_collect_all": return r.slots
      ? L(`Collect ${r.slots.length} selected deliver${r.slots.length > 1 ? "ies" : "y"} → Inventory`, `選んだ${r.slots.length}件をポストから受け取る → かばん`)
      : L("Collect everything in the delivery box → Inventory", "ポストの中身をすべて受け取る → かばん");
    case "delivery_remove_all": return r.slots
      ? L(`Remove ${r.slots.length} selected deliver${r.slots.length > 1 ? "ies" : "y"} (deleted)`, `選んだ${r.slots.length}件をポストから削除（消えます）`)
      : L("Remove everything from the delivery box (deleted)", "ポストの中身をすべて削除（消えます）");
    case "delivery_renumber": return L("Repair the delivery box numbering", "ポストの番号を修復");
    case "delivery_collect_gil": return L("Collect the gil waiting in the delivery box", "ポストに届いているギルを受け取る");
    case "set_fame": { const a = c.fame_areas.find((x) => x.key === r.area)?.name;
      return L(`${a} fame → level ${r.level}`, `${a}の名声 → レベル${r.level}`); }
    case "key_item": return r.on ? L(`Give key item “${kiName(r.ki)}”`, `だいじなもの「${kiName(r.ki)}」を入手`)
      : L(`Take key item “${kiName(r.ki)}”`, `だいじなもの「${kiName(r.ki)}」を削除`);
    case "title": return r.current ? L(`Show title “${titleName(r.title)}”`, `称号「${titleName(r.title)}」を表示`)
      : L(`Earn title “${titleName(r.title)}”`, `称号「${titleName(r.title)}」を獲得`);
    case "rename": return L(`Rename → ${r.name}`, `名前 → ${r.name}`);
    case "set_look": return L("Appearance: ", "外見：") + [r.race != null && raceLabel(r.race),
      r.face != null && L("face ", "フェイス ") + S.catalog.faces[r.face].label, r.size != null && S.catalog.sizes[r.size]].filter(Boolean).join(L(", ", "、"));
    case "gobbiebag": return r.parts ? L(`Gobbiebag → Parts I–${ROMAN[r.parts]} done`, `ゴブリンのかばん → その1〜${r.parts}まで完了`)
      : L("Gobbiebag → no part done", "ゴブリンのかばん → 未着手");
    case "mog_locker": {
      const access = r.access != null && r.state !== "closed" ? c.features.locker_access.find((a) => a.id === r.access)?.name : null;
      return L("Mog Locker → " + ({ closed: "never opened", expired: "opened, lease run out" }[r.state]
        || `leased ${r.days === "max" ? "for good" : `for ${r.days} days`}`) + (access != null ? ` (${access})` : ""),
      "モグロッカー → " + ({ closed: "未開設", expired: "開設済み・契約切れ" }[r.state]
        || (r.days === "max" ? "無期限で契約" : `${r.days}日間契約`)) + (access != null ? `（${access}）` : ""));
    }
    case "mog_sack": return r.size ? L(`Mog Sack → ${r.size} slots`, `モグサック → ${r.size}枠`) : L("Mog Sack → not bought", "モグサック → 未購入");
    case "outpost": { const o = r.region === "all" ? L("all", "すべて") : c.features.outposts.find((x) => x.id === r.region)?.name;
      return L(`${r.on ? "Open" : "Close"} outpost warp: ${o}`, `アウトポストワープを${r.on ? "開通" : "閉鎖"}：${o}`); }
    case "runic_portal": { const o = r.portal === "all" ? L("all", "すべて") : c.features.runic_portals.find((x) => x.id === r.portal)?.name;
      return L(`${r.on ? "Attune" : "Unattune"} runic portal: ${o}`, `移送の幻灯を${r.on ? "登録" : "登録解除"}：${o}`); }
    case "set_skill": { const k = c.skills.find((x) => x.key === r.skill)?.name || r.skill;
      return L(`${k} skill → ${r.level}`, `${k}スキル → ${r.level}`); }
    case "skills_to_cap": return L(`Every skill to its cap (${{ all: "every unlocked job", main: "main job" }[r.scope] || r.scope})`,
      `すべてのスキルを上限まで（${{ all: "取得済みの全ジョブ", main: "メインジョブ" }[r.scope] || jobName(r.scope)}）`);
    case "set_craft": { const k = c.crafts.find((x) => x.id === r.craft)?.name || r.craft;
      return L(`${k} → ${r.level} (${craftRank(r.level)})`, `${k} → ${r.level}（${craftRank(r.level)}）`); }
    case "weaponskill": { const w = c.weaponskills.find((x) => x.id === r.ws)?.name || r.ws;
      return L(`${r.on ? "Learn" : "Forget"} weapon skill ${w}`, `ウェポンスキル「${w}」を${r.on ? "習得" : "忘れる"}`); }
    case "home_point": { const h = r.point === "all" ? L("all", "すべて") : c.home_points.find((x) => x.id === r.point)?.name;
      return L(`${r.on ? "Register" : "Unregister"} Home Point: ${h}`, `ホームポイント${r.on ? "を登録" : "の登録を解除"}：${h}`); }
    case "survival_guide": { const h = r.guide === "all" ? L("all", "すべて") : c.survival_guides.find((x) => x.id === r.guide)?.name;
      return L(`${r.on ? "Register" : "Unregister"} Survival Guide: ${h}`, `サバイバルガイド${r.on ? "を登録" : "の登録を解除"}：${h}`); }
    case "attachment": { const a = r.item === "all" ? L("all", "すべて") : c.attachments.find((x) => x.id === r.item)?.name;
      return L(`${r.on ? "Unlock" : "Lock"} attachment: ${a}`, `アタッチメント${r.on ? "を解放" : "を未解放に戻す"}：${a}`); }
    case "set_points": return `${c.points.find((p) => p.column === r.column)?.name} → ${num(r.amount)}`;
    case "send_home": return L("Send home (to the home point)", "ホームポイントへ戻す");
    case "set_nation": return L(`Allegiance → ${c.nations[r.nation]}`, `所属国 → ${c.nations[r.nation]}`);
    case "set_missions": { const ml = c.mission_logs.find((l) => l.id === r.log), m = ml?.missions[r.done - 1];
      return L(`${ml?.name} missions → done through ${m ? `${m.number} ${m.name}` : "none"}`,
        `${ml?.name} → ${m ? `${m.number}「${m.name}」まで完了` : "未着手"}`); }
    case "set_merit": return L(`Merit ${meritInfo(r.merit)?.name || r.merit} → ${r.upgrades}`, `メリットポイント「${meritInfo(r.merit)?.name || r.merit}」→ ${r.upgrades}`);
    case "merit_points": return L(`Unspent merit points → ${r.points}`, `未使用のメリットポイント → ${r.points}`);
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
  for (const [op, f] of [["home_point", "point"], ["survival_guide", "guide"], ["attachment", "item"]])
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
        ? `<br><button class="bypass" data-bypass="${esc(l.req)}" title="${esc(l.label)}">${L("Bypass this requirement", "この条件を無視")}</button>` : ""}</div>`;
      if (l.kind === "bypass") return `<div class="bypass">${esc(l.text)} <button class="ghost" data-unbypass="${esc(l.req)}">${L("Undo", "元に戻す")}</button></div>`;
      return `<div class="${l.kind}">${esc(l.text)}</div>`;
    }).join("");
    // the changes it moved below are kept as requests (not as text), so they still match after a language change
    const before = S.queue.slice(0, i).map(reqKey);
    const after = r._moved ? r._moved.after.filter((d) => before.includes(d)).map((d) => { try { return describe(JSON.parse(d)); } catch { return d; } }) : [];
    const moved = after.length
      ? `<div class="moved">${esc(L(`↓ moved below “${after.join("”, “")}”: ${r._moved.why}`, `↓「${after.join("」「")}」の後に移動：${r._moved.why}`))}</div>` : "";
    const quiet = fresh && !lines ? `<div class="muted small">${L("no change", "変更なし")}</div>` : "";
    return `<li><div class="qhead"><span>${esc(describe(r))}</span><button class="ghost" data-del="${i}" title="${L("Remove", "予定から外す")}">×</button></div>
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
    if (p.errors.length) lines.push(`<div class="error">${L(`${p.errors.length} change${p.errors.length > 1 ? "s" : ""} can't be made yet (see above): fix or remove ${p.errors.length > 1 ? "them" : "it"} to apply.`,
      `まだ書き込めない変更が${p.errors.length}件あります（上を参照）。直すか予定から外すと書き込めます。`)}</div>`);
    const n = p.log.filter((l) => l.kind !== "warn").length;
    if (!p.errors.length && n) lines.push(`<div class="change">${L(`${n} step${n > 1 ? "s" : ""} in all, written top to bottom in one go.`,
      `全${n}ステップを、上から順にまとめて書き込みます。`)}</div>`);
    box.innerHTML = lines.join("") || `<span class='muted'>${L("No change.", "変更はありません。")}</span>`;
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
  if (!await ask(L(`Write ${n} change${n > 1 ? "s" : ""} to ${S.state.name}, in the order listed${b ? `, with ${b} requirement${b > 1 ? "s" : ""} bypassed` : ""}? A backup of the character is made first.`,
    `${S.state.name}に${n}件の変更を、並んでいる順に書き込みますか？${b ? `（${b}件の条件を無視します）` : ""}書き込む前にキャラクターのバックアップを取ります。`),
  L("Write changes", "書き込む"))) return;
  $("#applyBtn").disabled = true;
  try {
    const r = await api("/api/apply", { charid: S.charid, requests: requests(), options: options() });
    S.queue = []; S.bypass = [];
    banner(r.written ? L(`Written. Backup: <code>${esc(r.backup)}</code> (Backups tab, or the launcher's Co-op › Restore, puts it back).`,
      `書き込みました。バックアップ：<code>${esc(r.backup)}</code>（バックアップタブか、ランチャーの Co-op › Restore で元に戻せます）`)
      : L("Nothing to write.", "書き込む変更はありませんでした。"), "ok");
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
  pills.push(st.db_up ? `<span class="pill ok">${L(`Database running (port ${st.db_port})`, `データベース起動中（ポート ${st.db_port}）`)}${st.started_db ? ` <button id="stopDb">${L("Stop", "停止")}</button>` : ""}</span>`
    : `<span class="pill bad">${L("Database stopped", "データベース停止中")} <button id="startDb">${L("Start database", "データベースを起動")}</button></span>`);
  pills.push(st.map_running ? `<span class="pill bad">${L("World running — edits blocked (STOP it in the launcher)", "ワールド起動中：編集できません（ランチャーで STOP してください）")}</span>`
    : `<span class="pill ok">${L("World stopped — safe to edit", "ワールド停止中：編集できます")}</span>`);
  pills.push(`<span class="pill">${L(`Era: ${esc(st.era.join(", "))} · cap ${st.max_level}`, `時代設定：${esc(st.era.join("、"))} · レベル上限 ${st.max_level}`)}</span>`);
  if (S.restarts && !S.restartBusy) drawRestarts();                // its texts follow a language switch
  if (S.lang === "ja" && st.names_ja === false)
    pills.push(`<span class="pill note">ゲーム内の名前はFFXIのクライアントから読み込みますが、読み込めなかったため英語で表示しています</span>`);
  $("#status").innerHTML = pills.join("");
  const sb = $("#startDb"); if (sb) sb.onclick = async () => { sb.disabled = true; sb.textContent = L("Starting…", "起動中…"); try { await api("/api/start-db", {}); await boot(); } catch (e) { banner(esc(e.message), "bad"); } };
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
    if (!S.status.db_up) { $("#panel").innerHTML = `<p class='muted'>${L("Start the database to load characters.", "キャラクターを読み込むには、データベースを起動してください。")}</p>`; return; }
    S.catalog = await api("/api/catalog");
    await loadChars();
    if (!S.chars.length) { $("#panel").innerHTML = `<p>${L("No characters on your accounts yet.", "アカウントにキャラクターがまだいません。")}</p>`; return; }
    const sel = $("#charSelect");
    sel.onchange = async () => {
      const next = +sel.value;
      if (S.queue.length && !await ask(L("Drop the pending changes and switch character?", "変更予定を破棄して、キャラクターを切り替えますか？"), L("Switch", "切り替える"))) { sel.value = S.charid; return; }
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
  el.innerHTML = `<span>${L(`<b>Version ${esc(u.latest)} is out</b> (this is ${esc(u.current)}).`, `<b>バージョン ${esc(u.latest)} が出ています</b>（今は ${esc(u.current)}）。`)}</span>
    ${u.can_install ? `<button id="updNow">${L("Update now", "今すぐ更新")}</button><span class="muted small">${L(`downloads ${mb} MB from GitHub, then the editor restarts`, `GitHubから ${mb} MB をダウンロードして、エディターを再起動します`)}</span>`
      : `<span class="muted small">${esc(u.why_not || "")}</span>`}
    <a href="${esc(u.notes_url)}" target="_blank" rel="noopener">${L("What's new", "更新内容")}</a><button id="updLater">${L("Later", "あとで")}</button>`;
  $("#updLater").onclick = () => { S.updateLater = true; drawUpdate(); };
  const now = $("#updNow");
  if (now) now.onclick = async () => {
    const n = S.queue.length;
    if (!await ask(L(`Update to ${u.latest}? The editor closes and opens again by itself in a few seconds${n ? `; the ${n} change${n > 1 ? "s" : ""} not yet applied will be lost` : ""}.`,
      `${u.latest} に更新しますか？エディターはいったん閉じて、数秒後に自動で開き直します。${n ? `まだ書き込んでいない${n}件の変更は失われます。` : ""}`),
    L("Update now", "今すぐ更新"))) return;
    now.disabled = true; now.textContent = L("Downloading…", "ダウンロード中…");
    try {
      await api("/api/update", { action: "install" });
      el.innerHTML = `<span>${L(`<b>Installing ${esc(u.latest)}…</b> The editor closes now and opens again by itself.`, `<b>${esc(u.latest)} をインストール中…</b> エディターはこのまま閉じて、自動で開き直します。`)}</span>`;
    } catch (e) { now.disabled = false; now.textContent = L("Update now", "今すぐ更新"); banner(esc(e.message), "bad"); }
  };
}
// What runs old code: this editor (its files on disk are newer) and the world's map server (it loaded an older server
// half of the in-game editor than this editor carries). A bar offers to restart each; looked at now and every 30 s.
async function checkRestarts() {
  if (S.restartBusy) return;
  try { S.restarts = await api("/api/restarts"); } catch { return; }
  drawRestarts();
}
function drawRestarts(note = "", kind = "") {
  const r = S.restarts, el = $("#restarts");
  const lines = [], later = S.ui.restartLater || {};
  const laterBtn = (what) => `<button class="ghost" data-rlater="${what}">${L("Later", "あとで")}</button>`;
  if (r?.editor.newer && r.editor.can_restart && later.editor !== r.editor.on_disk)
    lines.push(`<div class="rline"><span>${L(`<b>Editor ${esc(r.editor.on_disk)} is on this PC</b>; this page runs ${esc(r.editor.running)}.`,
      `<b>エディター ${esc(r.editor.on_disk)} がこのPCにあります</b>（このページは ${esc(r.editor.running)}）。`)}</span>
      <button id="rsEditor">${L("Restart editor", "エディターを再起動")}</button>
      <span class="muted small">${L("a few seconds; pending changes stay", "数秒で終わります。変更予定はそのまま残ります")}</span>${laterBtn("editor")}</div>`);
  if (r?.world.outdated && later.world !== `${r.world.loaded}>${r.world.bundled}`) {
    const w = r.world, loaded = w.loaded ? esc(w.loaded) : L("an older one (before 2.4.0)", "古いもの（2.4.0 より前）");
    // before 2.4.0 the world can't take removals while you play; from 2.4.0 on a restart only brings the newer copy
    const why = w.loaded ? L("a restart brings it in when it suits you", "都合のよいときに再起動すれば読み込まれます")
      : L("needed to remove items while you play", "プレイ中の削除に必要");
    const hint = note ? "" : w.launcher === "running" ? L("You're in the game: quit it first (the map server stays up), or STOP and PLAY in the launcher.", "ゲーム中です。先にゲームを終了するか（マップサーバーは動き続けます）、ランチャーで STOP してから PLAY してください。")
      : w.launcher == null ? L("The launcher isn't taking requests (is it open?): STOP and PLAY there instead.", "ランチャーがリクエストを受け付けていません（開いていますか？）。代わりにランチャーで STOP してから PLAY してください。")
      : L("Nobody is in the world now: the restart takes about a minute.", "今はワールドに誰もいません。再起動は1分ほどで終わります。");
    lines.push(`<div class="rline"><span>${L(`<b>The map server runs the in-game editor's server half ${loaded}</b>; this editor carries ${esc(w.bundled)} (${why}).`,
      `<b>マップサーバーが読み込んでいるゲーム内エディターのサーバー側は ${loaded}</b> です。このエディターは ${esc(w.bundled)} を持っています（${why}）。`)}</span>
      <button id="rsWorld" ${w.launcher === "kept" || w.launcher === "idle" ? "" : "class=\"ghost\""}>${L("Restart map server", "マップサーバーを再起動")}</button>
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
  drawRestarts(L("Asking the launcher…", "ランチャーに依頼しています…"));
  let r;
  try { r = await api("/api/restart-world", {}); } catch (e) { S.restartBusy = false; drawRestarts(esc(e.message), "bad"); return; }
  if (!r.ok) { S.restartBusy = false; await checkRestarts(); drawRestarts(esc(r.message), "bad"); return; }
  drawRestarts(`${esc(r.message)} <span class="muted small">${L("Waiting for the map server…", "マップサーバーを待っています…")}</span>`);
  // the launcher has started it: wait until the new server half says it is loaded
  for (let i = 0; i < 60; i++) {
    await new Promise((res) => setTimeout(res, 3000));
    try { S.restarts = await api("/api/restarts"); } catch { continue; }
    if (!S.restarts.world.outdated && S.restarts.world.map_running) {
      S.restartBusy = false;
      drawRestarts(esc(L(`The map server is up with server half ${S.restarts.world.loaded}. Removing items while you play works now.`,
        `マップサーバーがサーバー側 ${S.restarts.world.loaded} で起動しました。プレイ中の削除が使えます。`)), "ok");
      await loadStatus();
      if (S.charid) await loadState();
      return;
    }
  }
  S.restartBusy = false;
  drawRestarts(esc(L("The map server hasn't come up with the new server half yet: look at the launcher's window.", "新しいサーバー側でマップサーバーがまだ起動していません。ランチャーの画面を確認してください。")), "bad");
}
async function restartEditor() {
  const want = S.restarts?.editor.on_disk;
  S.restartBusy = true;
  drawRestarts(L(`Restarting the editor on ${esc(want)}…`, `エディターを ${esc(want)} で再起動しています…`));
  try { await api("/api/restart-editor", {}); } catch (e) { S.restartBusy = false; drawRestarts(esc(e.message), "bad"); return; }
  // the new copy has a new page (and a new key): reload once it serves its own version
  for (let i = 0; i < 60; i++) {
    await new Promise((res) => setTimeout(res, 700));
    try {
      const page = await (await fetch("/", { cache: "no-store" })).text();
      if (page.includes(`v${want} `)) { location.reload(); return; }
    } catch { /* between the two copies */ }
  }
  S.restartBusy = false;
  drawRestarts(esc(L("The editor didn't come back: start it again from the launcher (or run_editor).", "エディターが戻りませんでした。ランチャー（または run_editor）からもう一度起動してください。")), "bad");
}

function updateCard() {
  const u = S.update || {};
  const line = u.error ? esc(u.error) : !u.enabled ? L("Not checking.", "確認していません。")
    : u.newer ? L(`Version ${esc(u.latest)} is out (see the bar at the top).`, `バージョン ${esc(u.latest)} が出ています（上のバーを見てください）。`)
    : u.latest ? L(`This is the latest version (${esc(u.current)}).`, `最新バージョンです（${esc(u.current)}）。`) : L("Checking…", "確認中…");
  return `<div class="card"><h3>${L("Updates", "アップデート")}</h3>
    <div class="row"><label><input type="checkbox" id="updAuto" ${u.enabled !== false ? "checked" : ""}> ${L("Check for a new version when the editor opens", "エディターを開いたときに新しいバージョンを確認する")}</label>
      <button id="updCheck">${L("Check now", "今すぐ確認")}</button></div>
    <p class="muted small">${line} ${L("The check asks GitHub for the editor's latest release, and nothing else; updating downloads it from there and checks it against GitHub's checksum.",
      "確認ではGitHubにエディターの最新リリースを問い合わせるだけで、ほかには何も送りません。更新はGitHubからダウンロードし、GitHubのチェックサムと照合します。")}</p></div>`;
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
const BAG_SORTS = () => [["slot", L("Bag order", "収納順"), 1], ["name", L("Name", "名前"), 1], ["got", L("Got", "入手日時"), -1],
  ["type", L("Type", "種類"), 1], ["level", L("Level", "レベル"), -1], ["qty", L("Qty", "個数"), -1]];
const gotText = (t) => t == null ? L("before tracking", "記録開始前")
  : new Date(t * 1000).toLocaleString(S.lang === "ja" ? "ja-JP" : undefined, { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
// the groups of each sort (none for bag order, name and quantity)
const dayText = (t) => {
  if (t == null) return L("Before tracking", "記録開始前");
  const d = new Date(t * 1000), today = new Date(), y = new Date(Date.now() - 86400000);
  if (d.toDateString() === today.toDateString()) return L("Today", "今日");
  if (d.toDateString() === y.toDateString()) return L("Yesterday", "昨日");
  return d.toLocaleDateString(S.lang === "ja" ? "ja-JP" : undefined, { year: "numeric", month: "long", day: "numeric", weekday: "short" });
};
// an item's menu split in two: "武器：片手剣" -> ["武器", "片手剣"] ("Weapons: Sword" -> ["Weapons", "Sword"])
const typeParts = (it) => {
  const t = it.type || L("Other", "その他"), sep = L(": ", "："), i = t.indexOf(sep);
  return i < 0 ? [t, ""] : [t.slice(0, i), t.slice(i + sep.length)];
};
const BAG_GROUPS = {
  type: (it) => typeParts(it)[0],
  got: (it) => dayText(it.got),
  level: (it) => (it.level ? `Lv ${Math.max(1, Math.floor(it.level / 10) * 10)}–${Math.floor(it.level / 10) * 10 + 9}` : L("No level (not gear)", "レベルなし（装備以外）")),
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
// 2.9.0 two bags side by side (the Inventory and the Mog Safe, at first): drag a tile onto the other bag, or onto any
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
  if (!s.bags.length) return `<h2>${L("Bags", "収納")}</h2><p class="muted">${L("No bags.", "収納がありません。")}</p>`;
  const panes = shownBags(s);
  const two = panes.length > 1;
  const key = S.ui.bagSort || "slot";
  const dirNow = S.ui.bagDir ?? (BAG_SORTS().find((x) => x[0] === key)?.[2] ?? 1);
  const sorts = BAG_SORTS().map(([k, label]) => `<button data-bagsort="${k}" class="${k === key ? "on" : ""}">${label}${k === key && k !== "slot" ? (dirNow > 0 ? " ↑" : " ↓") : ""}</button>`).join("");
  const picksIn = (b) => b.items.filter((it) => sel.has(bagKey(b.id, it))).length;
  const tabs = s.bags.map((b) => `<button data-bagshow="${b.id}" data-drop="${b.id}" class="${b.id === panes[0].id ? "on" : ""} ${two && b.id === panes[1].id ? "on2" : ""}">${esc(b.name)} <span class="muted small">${b.items.length}/${b.size}</span>${picksIn(b) ? ` <span class="tag pend">${picksIn(b)}</span>` : ""}</button>`).join("");
  const n = sel.size;
  const mode = {
    live: `<span class="pill ok" title="${L("Moves and removals happen in the game at once (a backup is saved before a removal).", "移動と削除はすぐにゲームに反映されます（削除の前にバックアップを保存します）。")}">${L("Playing: changes at once", "ゲーム中：すぐ反映")}</span>`,
    stopped: `<span class="pill" title="${L("Moves are written at once; removals line up under Pending changes and Apply writes them.", "移動はすぐに書き込みます。削除は「変更予定」に並び、「書き込む」で書き込みます。")}">${L("World stopped", "ワールド停止中")}</span>`,
  }[live.mode] || `<span class="pill warn" title="${esc(live.why || "")}">${L("World running: can't change items now", "ワールド起動中：今は変更不可")}</span>`;
  const canChange = canChangeItems(s);
  const help = L(`Move items: drag an item onto the other bag, or onto any bag's tab at the top. Picked items go together when you drag one of them. Or pick items and choose a bag under "Move picked to". Each goes to the first free slot of that bag, as in the game's own menu. While you play, it happens in the game at once (from anywhere, the Mog Safe too).
Pick items: tick an item's box (or Ctrl+click it), Shift+click for every item between, drag a box over several (starting on a picked item unpicks), or a group's box for the whole group.
Keyboard: arrows move (Up/Down down the list, Left/Right across), Space picks, Shift+arrow picks while moving, Ctrl+A picks the bag, Esc clears, Delete removes the picked items.
Hover over an item (or move to it with the arrows) for the game's item window, with what the item is used for. Click the item to keep the window open: its names (NMs, quests, missions, NPCs) open their wiki page in your browser. ×, Esc or a click elsewhere closes it.
The time under each item is when the editor first saw it in the bag: the world doesn't record it. "Before tracking": it was there before ${gotText(s.items_since)}.`,
    `移動：アイテムをもう一方の収納へ、または上の収納のタブへドラッグします。選択したアイテムのどれかをドラッグすると、選択したものがまとめて移ります。または選択してから「選択したものを移動」で収納を選びます。ゲームのメニューと同じく、移動先の最初の空き枠に入ります。ゲーム中はすぐにゲームに反映されます（どこにいてもモグ金庫へも移せます）。
選択：チェックボックス（または Ctrl+クリック）で1つ、Shift+クリックで間をまとめて、ドラッグで囲んだものをまとめて（選択済みのアイテムから始めると解除）、グループの見出しのチェックでグループごと。
キーボード：矢印で移動（上下はリストの順、左右は隣の列）、Space で選択・解除、Shift+矢印で移動しながら選択、Ctrl+A で収納のすべて、Esc で解除、Delete で選択したアイテムを削除。
アイテムにマウスを乗せる（または矢印で移る）と、ゲームのアイテム説明と用途が出ます。アイテムをクリックすると説明が残り、名前（NM、クエスト、ミッション、NPC）をクリックするとブラウザで Wiki のページが開きます。×、Esc、ほかの場所のクリックで閉じます。
各アイテムの日時は、エディターが収納の中に初めて見つけた日時です（ワールドには記録されません）。「記録開始前」は ${gotText(s.items_since)} より前からあったものです。`);
  const moveTo = s.bags.map((b) => `<option value="${b.id}">${esc(b.name)}${L(` (${b.size - b.used} free)`, `（空き${b.size - b.used}）`)}</option>`).join("");
  return `<div class="bagtabs">${tabs}<span class="grow"></span>${mode}</div>
    <div class="bagbar"><span class="muted small">${L("Sort", "並び順")}</span>${sorts}
      <span class="help" tabindex="0" title="${esc(help)}${live.why && !canChange ? esc("\n\n" + live.why) : ""}">?</span>
      <span class="grow"></span>
      <label class="small"><input type="checkbox" id="bagSide" ${two ? "checked" : ""} ${s.bags.length < 2 ? "disabled" : ""}> ${L("Two bags side by side", "2つの収納を並べる")}</label></div>
    <div class="pickbar">
      <span class="picked ${n ? "" : "muted"}">${L(`${n} picked`, `${n}件を選択中`)}</span>
      <select id="movePicked" ${n && canChange ? "" : "disabled"} title="${L("Move the picked items to another bag", "選択したアイテムをほかの収納へ移動")}">
        <option value="">${L(`Move ${n || ""} picked to…`, `選択した${n || ""}件を移動…`)}</option>${moveTo}</select>
      <button class="danger big" id="rmPicked" ${n && canChange ? "" : "disabled"}>${L(`Remove ${n || ""} picked`, `選択した${n || ""}件を削除`)}</button>
      <button class="ghost" id="pickNone" ${n ? "" : "disabled"}>${L("Clear", "解除")}</button>
      <span class="muted small">${L("drag an item to another bag: move · box / Ctrl+click · Shift+click · drag a box · arrows + Space · Delete", "アイテムをほかの収納へドラッグ：移動・チェック／Ctrl+クリック・Shift+クリック・囲む・矢印＋Space・Delete")}</span></div>
    <div class="bagpanes ${two ? "two" : ""}">${panes.map((b, i) => bagPane(s, b, i, sel, two)).join("")}</div>`;
}

// One bag: its header (which bag, how full, a box for all of it) and its tiles. The whole pane takes items dropped on it.
function bagPane(s, bag, side, sel, two) {
  const live = s.live || { mode: "stopped" };
  const key = S.ui.bagSort || "slot";
  const queuedRm = (it) => live.mode === "stopped" && queued((r) => r.op === "remove_item" && r.container === bag.id && r.slot === it.slot);
  const items = sortBagItems(bag.items);
  const free = items.filter((it) => !queuedRm(it));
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
      qty: [it.qty > 1 ? L(`${it.qty} in the stack`, `${it.qty}個`) : "", it.type],
    }[key] || [it.type, lv, gotText(it.got)]).filter(Boolean).join(" · ");
    let head = "";
    if (groupOf && groupOf(it) !== lastGroup) {
      lastGroup = groupOf(it);
      const members = groups[lastGroup].filter((x) => !queuedRm(x));
      const on = members.length > 0 && members.every((x) => sel.has(bagKey(bag.id, x)));
      head = `<div class="ghead" title="${L("Pick or unpick the whole group", "グループをまとめて選択・解除")}"><label class="gpick"><input type="checkbox" tabindex="-1" ${on ? "checked" : ""} ${members.length ? "" : "disabled"}><span>${esc(lastGroup)}</span></label><b>${groups[lastGroup].length}</b></div>`;
    }
    return `${head}<div class="tile ${rq ? "pending" : ""} ${it.moving ? "moving" : ""} ${sel.has(k) ? "sel" : ""}" data-iid="${it.item}" data-k="${k}" tabindex="${k === focus ? 0 : -1}">
      <input type="checkbox" data-isel="${k}" tabindex="-1" ${sel.has(k) ? "checked" : ""} ${rq || it.moving ? "disabled" : ""} aria-label="${L("pick", "選択")}">
      ${iconImg(it.item)}<span class="tname"><span class="tline">${esc(it.name)}${it.qty > 1 ? `<b class="qty"> ×${it.qty}</b>` : ""}${it.equipped ? `<span class="tag main">${L("E", "装")}</span>` : ""}</span><span class="tsub">${esc(sub)}</span></span>
      <button class="x" data-rm="${bag.id}:${it.slot}" tabindex="-1" data-label="${esc(it.name)}" ${rq || it.moving ? "disabled" : ""} title="${L("Remove this item", "このアイテムを削除")}">✕</button></div>`;
  }).join("");
  const which = two && side === 1
    ? `<select data-paneshow title="${L("The bag on this side", "こちら側の収納")}">${s.bags.map((b) => `<option value="${b.id}" ${b.id === bag.id ? "selected" : ""}>${esc(b.name)}</option>`).join("")}</select>`
    : `<b>${esc(bag.name)}</b>`;
  return `<section class="bagpane" data-drop="${bag.id}">
      <div class="panehead">${which}<span class="muted small">${bag.items.length}/${bag.size}</span><span class="grow"></span>
        ${items.length ? `<label class="pickall small"><input type="checkbox" data-bagall="${bag.id}" ${allOn ? "checked" : ""} ${free.length ? "" : "disabled"}> ${L("All", "すべて")}</label>` : ""}</div>
      ${items.length ? `<div class="tiles" data-bag="${bag.id}">${tiles}</div>`
    : `<p class="muted empty">${L("This bag is empty.", "この収納は空です。")}${two ? L(" Drag items here.", "ここへアイテムをドラッグできます。") : ""}</p>`}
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
  const names = picks.slice(0, 6).map((p) => p.name).join(L(", ", "、")) + (picks.length > 6 ? L(` and ${picks.length - 6} more`, ` ほか${picks.length - 6}件`) : "");
  const worn = picks.some((p) => p.equipped) ? L(" Equipped items are refused: take them off in the game first.", "装備中のアイテムは削除されません（先にゲームで外してください）。") : "";
  if (!await ask(L(`Remove ${picks.length} item${picks.length === 1 ? "" : "s"} from the game now? ${names}. A backup is saved first.${worn}`,
    `${picks.length}件のアイテムを今すぐゲームから削除しますか？ ${names}。先にバックアップを保存します。${worn}`), L("Remove now", "今すぐ削除"))) return;
  banner(L(`Removing ${picks.length} item(s) in the game…`, `ゲーム内で${picks.length}件を削除しています…`));
  try {
    const r = await api("/api/live-remove", { charid: S.charid, items: picks.map(({ bag, slot, item }) => ({ bag, slot, item })) });
    const ok = r.results.filter((x) => x.kind === "ok"), bad = r.results.filter((x) => x.kind !== "ok");
    S.ui.isel = [];
    banner(`${esc(L(`Removed in the game: ${ok.length} of ${r.results.length}. Backup: ${r.backup}`, `ゲーム内で削除：${r.results.length}件中${ok.length}件。バックアップ：${r.backup}`))}
      ${bad.length ? `<br>${bad.map((x) => esc(x.text)).join("<br>")}` : ""}`, bad.length ? "bad" : "ok");
  } catch (e) { banner(esc(e.message), "bad"); }
  await loadState();
}

// Moving (2.9.0): at once, with the world stopped (straight into the database) or while playing (in the game, through
// the world's server half). No question and no backup: a move takes nothing away, and dragging it back undoes it. The
// tiles go to the other bag straight away, marked as moving, until the editor or the world answers.
async function moveItems(picks, to) {
  const s = S.state;
  const target = bagById(s, to);
  if (!target) return;
  const worn = picks.filter((p) => p.equipped && p.bag !== to);
  picks = picks.filter((p) => p.bag !== to && !p.equipped);
  if (!picks.length) {
    if (worn.length) banner(esc(L("Equipped items stay where they are: take them off in the game first.", "装備中のアイテムは移動できません（先にゲームで外してください）。")), "bad");
    return;
  }
  if (!canChangeItems(s)) { banner(esc((s.live || {}).why || L("Items can't be moved now.", "今はアイテムを移動できません。")), "bad"); return; }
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
    const name = target.name, where = r.live ? L(" in the game", "（ゲーム内）") : "";
    const said = ok.length === 1 && !bad.length
      ? L(`Moved ${picks[0].name} to the ${name}${where}.`, `「${picks[0].name}」を${name}へ移動しました${where}。`)
      : L(`Moved ${ok.length} of ${r.results.length} items to the ${name}${where}.`, `${r.results.length}件中${ok.length}件を${name}へ移動しました${where}。`);
    const extra = bad.map((x) => `${esc(bagById(s, x.bag)?.items.find((it) => it.slot === x.slot)?.name || picks.find((p) => p.bag === x.bag && p.slot === x.slot)?.name || "")}: ${esc(x.text)}`)
      .concat(worn.length ? [esc(L(`${worn.length} equipped item(s) stayed: take them off first.`, `装備中の${worn.length}件は移動していません（先に外してください）。`))] : []);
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
  const right = $("[data-paneshow]", p);
  if (right) right.onchange = () => {
    const id = +right.value;
    if (id === S.ui.bagShown) S.ui.bagShown = S.ui.bagShown2;
    S.ui.bagShown2 = id;
    render();
  };
  const side = $("#bagSide", p);
  if (side) side.onchange = () => { S.ui.bagSide = side.checked; render(); };
  p.querySelectorAll("[data-bagsort]").forEach((b) => b.onclick = () => {
    const k = b.dataset.bagsort, first = BAG_SORTS().find((x) => x[0] === k)[2];
    if ((S.ui.bagSort || "slot") === k) S.ui.bagDir = -(S.ui.bagDir ?? first);
    else { S.ui.bagSort = k; S.ui.bagDir = first; }
    render();
  });
  p.querySelectorAll("[data-bagall]").forEach((box) => box.onchange = () => {
    const rows = [...p.querySelectorAll(`.tiles[data-bag="${box.dataset.bagall}"] .tile`)];
    pickRun(rows.filter(usable).map((r) => r.dataset.k), box.checked);
  });
  const none = $("#pickNone", p);
  if (none) none.onclick = () => setPicks([]);
  const rm = $("#rmPicked", p);
  if (rm) rm.onclick = () => removeFromBags(bagPicks(picked()));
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
  p.querySelectorAll(".tiles").forEach((grid) => bindBagGrid(grid, { usable, picked, setPicks, pickRun }));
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
      return t && +t.dataset.drop !== bag && carried.length && canChangeItems(S.state) ? t : null;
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
        const to = bagById(S.state, +target.dataset.drop)?.name || "";
        ghost.innerHTML = `${first?.querySelector(".icon")?.outerHTML || ""}<span>${esc(carried.length > 1
          ? L(`${carried.length} items → ${to}`, `${carried.length}件 → ${to}`) : `${name} → ${to}`)}</span>`;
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
      if (target) moveItems(bagPicks(carried), +target.dataset.drop);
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
  const k = (en, ja) => `<span class="iuse-k">${L(en, ja)}</span>`;
  const range = (lv) => (lv[0] === lv[1] ? `Lv${lv[0]}` : `Lv${lv[0]}–${lv[1]}`);
  const paren = (a) => L(` (${esc(a)})`, `（${esc(a)}）`);
  for (const u of uses || []) {
    if (u.k === "trade") {
      if (!trades.has(u.name)) trades.set(u.name, []);
      if (!trades.get(u.name).includes(u.area)) trades.get(u.name).push(u.area);
      continue;
    }
    if (u.k === "pop") {
      const nm = wikiLink(u.name, u.name, "iuse-nm");
      lines.push(L(`${k("Pops", "NM")} <b>${nm}</b> at ${esc(u.npc)} (${esc(u.area)})`,
        `${k("NM", "NM")} ${esc(u.area)}の${esc(u.npc)}にトレード → <b>${nm}</b>`));
    } else if (u.k === "battle") {
      lines.push(`${k("Opens", "入場")} ${wikiLink(u.name, u.name)}${paren(u.area)}`);
    } else if (u.k === "quest") {
      lines.push(`${k("Quest", "クエスト")} ${wikiLink(u.name, u.en)}${paren(u.area)}`);
    } else if (u.k === "mission") {
      lines.push(`${k("Mission", "ミッション")} ${wikiLink(u.name, u.en)}${paren(u.area)}`);
    } else if (u.k === "guild") {
      lines.push(L(`${k("Guild", "ギルド")} ${esc(u.name)} guild takes it for points (${esc(u.rank)}+, ${u.points} each)`,
        `${k("ギルド", "ギルド")} ${esc(u.name)}ギルドのポイント対象（${esc(u.rank)}以上・1個 ${u.points}pt）`));
    } else if (u.k === "synth" || u.k === "desynth") {
      const eg = u.eg.map(esc).join(", ") + (u.more ? L(` +${u.more} more`, ` ほか${u.more}`) : "");
      lines.push(u.k === "synth"
        ? L(`${k("Craft", "合成")} ${esc(u.name)} ${range(u.lv)}, ${u.n} recipe${u.n > 1 ? "s" : ""}: ${eg}`,
          `${k("合成", "合成")} ${esc(u.name)} ${range(u.lv)}・${u.n}レシピ: ${eg}`)
        : L(`${k("Desynth", "分解")} ${esc(u.name)} ${range(u.lv)} → ${eg}`, `${k("分解", "分解")} ${esc(u.name)} ${range(u.lv)} → ${eg}`));
    } else if (u.k === "crystal") {
      lines.push(L(`${k("Craft", "合成")} the crystal of ${u.n} recipes`, `${k("合成", "合成")} ${u.n}レシピのクリスタル`));
    }
  }
  for (const [npc, areas] of trades) {
    const where = areas.length > 2 ? L(`in ${areas.length} areas`, `${areas.length}エリア`) : areas.map(esc).join(", ");
    lines.push(L(`${k("Trade", "トレード")} to ${wikiLink(npc, npc)} (${where})`, `${k("トレード", "トレード")} ${wikiLink(npc, npc)}（${where}）`));
  }
  return lines;
}
// at most `max` lines and then "+N more" (a window kept open shows them all)
function usesHtml(uses, max = USE_MAX) {
  const lines = usesLines(uses);
  if (!lines.length) return "";
  const shown = lines.slice(0, max);
  return `<div class="itip-uses"><div class="itip-uses-h">${L("Used for", "用途")}</div>
    ${shown.map((t) => `<div class="iuse">${t}</div>`).join("")}
    ${lines.length > shown.length ? `<div class="iuse muted">${L(`+${lines.length - shown.length} more (click the item)`, `ほか${lines.length - shown.length}件（アイテムをクリック）`)}</div>` : ""}</div>`;
}
function tipHtml(info, row, pinned = false) {
  const g = info.gear;
  const head = g ? [g.slots.length ? `[${g.slots.join("/")}]` : "", g.skill ? `(${g.skill})` : "", g.races || ""].filter(Boolean).join(" ") : "";
  const lines = [];
  if (g && g.dmg) lines.push(L(`DMG:${g.dmg} Delay:${g.delay}`, `Ｄ${g.dmg} 隔${g.delay}`));
  const where = [];
  if (row?.dataset.k) {
    const [bag, slot] = row.dataset.k.split(":").map(Number);
    const b = S.state.bags.find((x) => x.id === bag), it = b?.items.find((x) => x.slot === slot);
    if (it) {
      where.push(`${esc(b.name)}${it.qty > 1 ? ` × ${it.qty}` : ""}${it.worn ? ` · ${L("equipped", "装備中")}（${esc(it.worn)}）` : ""}`);
      where.push(`${L("Got", "入手日時")}: ${gotText(it.got)}`);
    }
  }
  return `${pinned ? `<button class="itip-x" data-tipclose title="${L("Close (Esc)", "閉じる（Esc）")}">×</button>` : ""}
    <div class="itip-top">${info.icon ? `<img class="icon" src="/icons/${info.id}.png" alt="" width="32" height="32">` : ""}
      <div><b>${wikiLink(info.name, info.wiki)}</b>${info.rare ? ' <span class="tag">Rare</span>' : ""}${info.ex ? ' <span class="tag">Ex</span>' : ""}
      ${info.en ? `<div class="muted small">${esc(info.en)}</div>` : ""}</div></div>
    ${head ? `<div class="itip-slot">${esc(head)}</div>` : ""}
    ${info.help || lines.length ? `<div class="itip-help">${esc([...lines, info.help || ""].filter(Boolean).join("\n"))}</div>` : ""}
    ${g && (g.level || g.jobs) ? `<div class="itip-jobs">Lv.${g.level} ${esc(g.jobs)}</div>` : ""}
    ${usesHtml(info.uses, pinned ? Infinity : USE_MAX)}
    <div class="itip-more muted small">${[info.type ? esc(info.type) : "", info.stack > 1 ? L(`stacks to ${info.stack}`, `スタック ${info.stack}`) : ""].filter(Boolean).join("  ·  ")}
      ${where.length ? `<br>${where.join("<br>")}` : ""}
      <div class="itip-hint">${pinned ? L("Names open their wiki page in your browser.", "名前をクリックすると、ブラウザで Wiki のページが開きます。")
        : L("Click the item to keep this open and use its links.", "アイテムをクリックすると、この説明が残り、リンクを開けます。")}</div></div>`;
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
function checklist(op, field, items, have, title, note, attr) {
  const all = queued((r) => r.op === op && r[field] === "all");
  const on = (id) => { const q = queued((r) => r.op === op && r[field] === id); return q ? q.on : all ? all.on : have.includes(id); };
  const n = items.filter((i) => on(i.id)).length;
  return `<div class="card"><h3>${title} <span class="muted small">${L(`${n} of ${items.length}`, `${n} / ${items.length}`)}</span></h3>
    <div class="row"><button data-${attr}all="1">${L("All", "すべて")}</button><button data-${attr}all="0">${L("None", "すべて外す")}</button></div>
    <div class="grid3">${items.map((i) => `<label><input type="checkbox" data-${attr}="${esc(i.id)}" ${on(i.id) ? "checked" : ""}> ${esc(i.name)}</label>`).join("")}</div>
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
  const gil = (n) => L(`${num(n)} gil`, `${num(n)}ギル`);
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
      <span class="grow">${what(d)} <span class="muted small">${L(`from ${esc(d.sender || "?")}`, `差出人：${esc(d.sender || "?")}`)}</span>
      ${d.waiting ? `<span class="tag">${L("waiting for room", "空き待ち")}</span>` : ""}${f ? `<span class="tag">${f === "collect" ? L("to collect", "受け取り予定") : L("to remove", "削除予定")}</span>` : ""}</span>
      <button data-dcl="${d.slot}" data-label="${esc(label)}" ${f === "collect" ? "disabled" : ""}>${L("Collect", "受け取る")}</button>
      <button class="danger" data-drm="${d.slot}" data-label="${esc(label)}" ${f === "remove" ? "disabled" : ""}>${L("Remove", "削除")}</button></div>`;
  }).join("");
  const allQ = queued((r) => ["delivery_collect_all", "delivery_remove_all"].includes(r.op) && !r.slots);
  const batch = inc.length ? `<div class="row">
      <button id="dColAll" ${allQ && allQ.op === "delivery_collect_all" ? "disabled" : ""}>${L("Collect all", "すべて受け取る")}</button>
      <button id="dRmAll" class="danger" ${allQ && allQ.op === "delivery_remove_all" ? "disabled" : ""}>${L("Remove all", "すべて削除")}</button>
      ${sel.length ? `<span class="muted small">${L(`${sel.length} selected:`, `${sel.length}件を選択中：`)}</span><button id="dColSel">${L("Collect selected", "選んだものを受け取る")}</button>
        <button id="dRmSel" class="danger">${L("Remove selected", "選んだものを削除")}</button><button id="dSelNone">${L("Clear", "選択を解除")}</button>`
        : `<span class="muted small">${L("or tick deliveries to collect or remove just those", "チェックを入れた宅配だけを受け取る・削除することもできます")}</span>`}</div>` : "";
  const sent = out.map((d) => `<div class="item"><span class="grow">${what(d)}</span><span class="muted small">${d.received ? L("taken by the other side", "相手が受け取り済み") : d.sent ? L("sent", "送信済み") : L("not sent yet", "未送信")}</span></div>`).join("");
  const bad = s.delivery_unreadable;
  return `<div class="card"><h3>${L("Delivery box", "ポスト")} <span class="muted small">${L(`${inc.length} to take out`, `受け取れるもの ${inc.length}件`)}</span></h3>
    ${bad ? `<div class="error">${L(`${bad} item${bad > 1 ? "s are" : " is"} numbered past 255 in the box, where the
      server can't read ${bad > 1 ? "them" : "it"}: in the game, taking things out fails with "You can only hold one item of that type."`,
      `ポストの中に、番号が255を超えていてサーバーが読めないアイテムが${bad}件あります。ゲーム内で取り出そうとすると「そのアイテムは1つしか持てません」という旨のメッセージが出て失敗します。`)}
      <button id="dFix" ${queued((r) => r.op === "delivery_renumber") ? "disabled" : ""}>${L("Repair numbering", "番号を修復")}</button></div>` : ""}
    ${s.delivery_gil[0] ? `<div class="row"><button id="dCollect" ${queued((r) => r.op === "delivery_collect_gil") ? "disabled" : ""}>${L(`Collect ${num(s.delivery_gil[1])} gil`, `${num(s.delivery_gil[1])}ギルを受け取る`)}</button>
      <span class="muted small">${L(`from ${s.delivery_gil[0]} deliver${s.delivery_gil[0] > 1 ? "ies" : "y"} (auction sales, mostly), straight into ${esc(s.name)}'s gil`,
        `${s.delivery_gil[0]}件の宅配から（ほとんどは競売の売上）。${esc(s.name)}の所持ギルに直接入ります`)}</span></div>` : ""}
    ${batch}
    ${rows ? `<div class="list">${rows}</div>` : `<p class="muted small">${L("Nothing in the incoming box.", "受け取れるものはありません。")}</p>`}
    <div class="row"><label>${L("Send gil", "ギルを送る")} <input id="dGil" type="number" min="1" max="999999999" style="width:150px"></label>
      <button id="dGilSend">${L("Send", "送る")}</button><span class="muted small">${L(`from ${esc(S.ui.sender || "Moogle")}`, `差出人：${esc(S.ui.sender || "Moogle")}`)}</span></div>
    ${sent ? `<h4>${L(`Sent by ${esc(s.name)}`, `${esc(s.name)}が送ったもの`)}</h4><div class="list">${sent}</div><p class="muted small">${L("The outgoing box is shown only: those items are on their way to other characters.",
      "送信側は表示だけです。これらのアイテムはほかのキャラクターへ届けられる途中です。")}</p>` : ""}
    <p class="muted small">${L(`The box shows 8 at a time; the rest wait for room (marked) and move up as it empties. Collect takes a delivery
      out the way the game does: into the Inventory (gil into the gil), keeping its charges; what doesn't fit, or a second Rare item,
      stays in the box. Remove deletes it. To give items by mail, pick "Delivery box" under Give items.`,
      `ポストに表示されるのは一度に8件までで、残りは空き待ち（印付き）になり、空くと繰り上がります。「受け取る」はゲームと同じように取り出します。
      アイテムはかばんへ（ギルは所持ギルへ）、使用回数もそのままです。入りきらないものや2つ目のRareアイテムはポストに残ります。「削除」はアイテムを消します。
      宅配でアイテムを送るには、「アイテムを渡す」で送り先に「ポスト」を選んでください。`)}</p></div>`;
}

const TABS = {
  identity: {
    html() {
      const s = S.state, c = S.catalog;
      const pendLook = queued((r) => r.op === "set_look") || {};
      const race = pendLook.race ?? s.race, face = pendLook.face ?? s.face, size = pendLook.size ?? s.size;
      const pendName = queued((r) => r.op === "rename");
      return `<h2>${esc(s.name)} ${s.hardcore ? `<span class="tag hc">${L("hardcore", "ハードコア")}</span>` : ""}</h2>
        <div class="card"><h3>${L("Name", "名前")}</h3>
          <div class="row"><input id="nameIn" type="text" maxlength="15" value="${esc(pendName ? pendName.name : s.name)}">
          <button id="nameBtn">${L("Queue rename", "名前の変更を予定に追加")}</button></div>
          <p class="muted small">${L(`3–15 letters, capital first. Must not be taken by any character in this world (bots included).
          A backup made before a rename only restores under the old name: rename back first to restore it.`,
          `アルファベット3〜15文字で、1文字目は大文字です。このワールドのほかのキャラクター（ボットを含む）と同じ名前は使えません。
          名前を変える前のバックアップは古い名前でしか復元できません。復元するときは、先に名前を元に戻してください。`)}</p></div>
        <div class="card"><h3>${L("Appearance", "外見")}</h3>
          <div class="row">
            <label>${L("Race / gender", "種族・性別")} <select id="raceIn">${c.races.map((r) => `<option value="${r.id}" ${r.id === race ? "selected" : ""}>${esc(r.label || `${r.race} ${r.gender}`)}</option>`).join("")}</select></label>
            <label>${L("Size", "サイズ")} <select id="sizeIn">${c.sizes.map((z, i) => `<option value="${i}" ${i === size ? "selected" : ""}>${z}</option>`).join("")}</select></label>
            <span class="muted small">${L("Face: ", "フェイス：")}${esc(c.faces[face].label)}${face !== s.face || race !== s.race ? L(" (pending)", "（予定）") : ""}</span>
          </div>
          <div class="faces">${c.faces.map((f) => {
            const prefix = c.races.find((r) => r.id === race).face_prefix;
            const file = `${prefix}${Math.floor(f.id / 2) + 1}${"ab"[f.id % 2]}.jpg`;
            const cls = [f.id === s.face && race === s.race ? "current" : "", f.id === face && (face !== s.face || race !== s.race) ? "chosen" : ""].join(" ");
            const t = L(`Face ${f.label}`, `フェイス ${f.label}`);
            return `<button class="face ${cls}" data-face="${f.id}" title="${t}"><img src="/faces/${file}" alt="${t}" loading="lazy"><span>${f.label}</span></button>`;
          }).join("")}</div>
          <p class="muted small">${L(`Gender comes with the race (Mithra are female, Galka male). Gear stays as it is.
          Stats are never edited here: the server works them out from race, jobs, levels and gear.`,
          `性別は種族で決まります（ミスラは女性、ガルカは男性）。装備はそのままです。
          ステータスはここでは編集しません。種族・ジョブ・レベル・装備からサーバーが計算します。`)}</p></div>
        <div class="card"><h3>${L("Allegiance", "所属国")}</h3>
          <div class="row"><select id="nationIn">${c.nations.map((n, i) => `<option value="${i}" ${i === (queued((r) => r.op === "set_nation")?.nation ?? s.nation) ? "selected" : ""}>${esc(n)}</option>`).join("")}</select>
            ${queued((r) => r.op === "set_nation") ? PEND() : ""}
            <span class="muted small">${L(`rank ${s.ranks[s.nation] ?? "—"} · ${s.rank_points} rank points`, `ランク ${s.ranks[s.nation] ?? "—"} · ランクポイント ${s.rank_points}`)}</span></div>
          <p class="muted small">${L(`As at a nation's consulate: only between missions, rank points go back to 0 and Expeditionary Force insignias are returned.
            The gil it costs at rank 1–3 isn't charged. Rank itself follows the nation's missions (Missions tab).`,
            `領事館での手続きと同じく、ミッションの合間にだけ変えられます。ランクポイントは0に戻り、遠征軍の徽章は返却されます。
            ランク1〜3でかかるギルはここでは引かれません。ランクそのものは所属国のミッションで決まります（ミッションタブ）。`)}</p></div>
        <div class="card"><h3>${L("Send home", "ホームポイントへ戻す")}</h3>
          <div class="row"><button id="homeBtn" ${s.home.zone ? "" : "disabled"}>${queued((r) => r.op === "send_home") ? QUEUED() : L("Send to the home point", "ホームポイントへ戻す")}</button>
            <span class="muted small">${s.home.zone ? (s.home.at_home ? L("already in its home point's zone", "すでにホームポイントのあるエリアにいます")
              : L(`now in zone ${s.home.zone_now}, home point in zone ${s.home.zone}`, `今はエリア ${s.home.zone_now}、ホームポイントはエリア ${s.home.zone}`)) : L("no home point set yet", "ホームポイントが未設定です")}</span></div>
          <p class="muted small">${L("Moves the character to its home point, as returning home after a KO does: for one stuck where it can't load or move.",
            "戦闘不能からホームポイントに戻るときと同じように、キャラクターをホームポイントへ移動します。読み込めない場所や動けない場所で詰まったときに使います。")}</p></div>
        <div class="card"><h3>${L("Summary", "概要")}</h3>
          <p>${esc(jobAbbr(s.mjob))} ${s.mlvl}${s.sjob ? ` / ${esc(jobAbbr(s.sjob))} ${s.slvl}` : ""} · ${L(`level cap ${s.genkai} · ${num(s.gil)} gil · ${s.spells.length} spells`,
            `レベル上限 ${s.genkai} · ${num(s.gil)}ギル · 魔法 ${s.spells.length}`)}</p></div>`;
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
        const tags = (s.mjob === j.id ? `<span class="tag main">${L("main", "メイン")}</span>` : "") + (s.sjob === j.id ? `<span class="tag sub">${L("support", "サポート")}</span>` : "")
          + (lq || lockQ ? PEND() : "");
        const lockBtn = j.base ? `<span class="muted small">${L("starting job", "基本ジョブ")}</span>`
          : unlocked ? `<button data-lock="${j.abbr}" class="danger">${L("Lock", "未取得に戻す")}</button>` : `<button data-unlock="${j.abbr}">${L("Unlock", "取得")}</button>`;
        return `<tr class="${unlocked ? "" : "locked"}"><td><b>${esc(j.short || j.abbr)}</b> <span class="muted">${esc(j.name)}</span> ${tags}</td>
          <td><input type="number" min="1" max="${c.max_level}" value="${lvl || ""}" placeholder="—" data-lvl="${j.abbr}"></td>
          <td>${lockBtn}</td>
          <td><button data-main="${j.abbr}" ${s.mjob === j.id ? "disabled" : ""}>${L("Main", "メイン")}</button>
              <button data-sub="${j.abbr}" ${s.sjob === j.id || s.mjob === j.id ? "disabled" : ""}>${L("Support", "サポート")}</button></td></tr>`;
      }).join("");
      return `<h2>${L("Jobs", "ジョブ")}</h2>
        <div class="card"><div class="row">
          <span>${L("Level cap", "レベル上限")} <b>${capQ ? capQ.cap : s.genkai}</b>${capQ ? " " + PEND() : ""}</span>
          <span>${L("Support jobs", "サポートジョブ")} <b>${(subQ ? subQ.on : s.subjob_unlocked) ? L("unlocked", "解放済み") : L("locked", "未解放")}</b>${subQ ? " " + PEND() : ""}</span>
          <button id="toFeatures" class="ghost">${L("Change in Feature Unlocks →", "各種解放で変更 →")}</button>
          <button id="noSub" ${s.sjob ? "" : "disabled"}>${L("Remove support job", "サポートジョブを外す")}</button>
        </div>
        <p class="muted small">${L(`Raising a level past the cap does the Limit Break quests for you; unlocking a job flags its quest
          (and gives its gesture key item and title). Advanced jobs need another job at ${c.advanced_job_level} first, as in the game:
          queue that job's level too (it moves above the unlock by itself), or bypass the requirement in Pending changes.
          Experience inside the level resets to 0 when a level changes.`,
          `レベル上限を超えてレベルを上げると、限界突破クエストを自動でこなします。ジョブを取得すると、そのジョブのクエストが完了になります
          （ジェスチャーのだいじなものと称号も手に入ります）。エクストラジョブは、ゲームと同じく先にほかのジョブをレベル${c.advanced_job_level}にする必要があります。
          そのジョブのレベルも予定に追加するか（取得より上に自動で並びます）、変更予定で条件を無視してください。
          レベルが変わると、そのレベル内の経験値は0に戻ります。`)}</p></div>
        <table><thead><tr><th>${L("Job", "ジョブ")}</th><th>${L("Level", "レベル")}</th><th>${L("Unlock", "取得")}</th><th>${L("Use as", "設定")}</th></tr></thead><tbody>${rows}</tbody></table>`;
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
      const slots = (n) => L(`${n} slots`, `${n}枠`);
      // level cap and Limit Breaks
      const capQ = pend("set_genkai"), cap = capQ ? capQ.cap : s.genkai;
      const lbRows = F.limit_breaks.map((lb) => `<tr class="${s.genkai >= lb.cap ? "" : "locked"}"><td>${lb.cap}</td><td>${esc(lb.quest)}</td>
          <td class="muted">${L(`a job at ${lb.needs}`, `いずれかのジョブがレベル${lb.needs}`)}</td><td>${s.genkai >= lb.cap ? `<span class="st-done">${L("done", "完了")}</span>` : "—"}</td></tr>`).join("");
      const subQ = pend("subjob"), sub = subQ ? subQ.on : s.subjob_unlocked;
      // Gobbiebag
      const gq = pend("gobbiebag"), parts = gq ? gq.parts : f.gobbiebag.parts;
      const gOpts = [`<option value="0" ${parts === 0 ? "selected" : ""}>${L(`no part done (${Math.max(F.start_inventory, 30)} slots)`, `未着手（${Math.max(F.start_inventory, 30)}枠）`)}</option>`]
        .concat(F.gobbiebag.map((g) => `<option value="${g.part}" ${g.part === parts ? "selected" : ""}>${L(`Parts I–${ROMAN[g.part]} · ${g.size} slots · needs Jeuno fame ${g.fame}`,
          `その1〜${g.part} · ${g.size}枠 · ジュノの名声${g.fame}が必要`)}</option>`)).join("");
      // Mog Locker
      const lq = pend("mog_locker"), lk = f.locker;
      const lState = lq ? lq.state : lk.state, lDays = lq ? lq.days : (lk.forever ? "max" : Math.max(lk.days_left, 30));
      const lAccess = lq?.access ?? lk.access;
      // Mog Sack
      const sq = pend("mog_sack"), sack = sq ? sq.size : f.sack;
      const sackOpts = [0, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80].map((n) => `<option value="${n}" ${n === sack ? "selected" : ""}>${n ? slots(n) : L("not bought", "未購入")}</option>`).join("");
      // outposts / portals: a single queued change wins over an "all" one
      const opAll = queued((r) => r.op === "outpost" && r.region === "all"), rpAll = queued((r) => r.op === "runic_portal" && r.portal === "all");
      const opOn = (id) => { const q = queued((r) => r.op === "outpost" && r.region === id); return q ? q.on : opAll ? opAll.on : f.outposts.includes(id); };
      const rpOn = (id) => { const q = queued((r) => r.op === "runic_portal" && r.portal === id); return q ? q.on : rpAll ? rpAll.on : f.runic_portals.includes(id); };
      const nation = L(["San d'Oria", "Bastok", "Windurst"][s.nation] || "no nation", c.nations[s.nation] || "所属国なし");
      return `<h2>${L("Feature Unlocks", "各種解放")}</h2>
        <div class="card"><h3>${L("Level cap · Limit Breaks", "レベル上限 · 限界突破")}</h3>
          <div class="row"><label>${L("Level cap", "レベル上限")} <select id="capIn">${c.genkai_steps.map((g) => `<option ${g === cap ? "selected" : ""}>${g}</option>`).join("")}</select></label>${tag(capQ)}
            <span class="muted small">${L(`now ${s.genkai} · starts at ${F.initial_cap}`, `現在 ${s.genkai} · 初期値 ${F.initial_cap}`)}</span></div>
          <table><thead><tr><th>${L("Cap", "上限")}</th><th>${L("Limit Break quest", "限界突破クエスト")}</th><th>${L("Needs", "条件")}</th><th>${L("Status", "状態")}</th></tr></thead><tbody>${lbRows}</tbody></table>
          <p class="muted small">${L(`Each quest is flagged complete for you (BLU, COR and PUP's own quest for 75 when that is the main job).
            Lowering the cap lowers jobs above it. A job's level set past the cap breaks the limit too, with no extra requirement.`,
            `各クエストを完了にします（メインジョブが${jobName("BLU")}・${jobName("COR")}・${jobName("PUP")}なら、75へはそのジョブ専用のクエストを使います）。
            上限を下げると、それより高いジョブのレベルも下がります。ジョブのレベルを上限より上に設定しても、追加の条件なしで限界突破します。`)}</p></div>
        <div class="card"><h3>${L("Support jobs", "サポートジョブ")}</h3>
          <div class="row"><label><input type="checkbox" id="subIn" ${sub ? "checked" : ""}> ${L("Support jobs unlocked", "サポートジョブを解放")}</label>${tag(subQ)}</div>
          <p class="muted small">${L(`Flags Elder Memories (The Old Lady for Windurst). The game needs a job at ${c.subjob_quest_level} first.`,
            `サポートジョブのクエスト（ウィンダスは別のクエスト）を完了にします。ゲームでは、先にいずれかのジョブをレベル${c.subjob_quest_level}にする必要があります。`)}</p></div>
        <div class="card"><h3>${L("Gobbiebag", "ゴブリンのかばん")}</h3>
          <div class="row"><select id="gobIn">${gOpts}</select>${tag(gq)}</div>
          <p class="muted small">${L(`Now: Parts done ${f.gobbiebag.parts}/10 · inventory ${f.gobbiebag.inventory} · satchel ${f.gobbiebag.satchel || "not open"} · Jeuno fame ${f.gobbiebag.jeuno_fame}.
            Each part grows the inventory (and the satchel) by 5, up to 80. ${F.start_inventory > 30 ? `This world starts every bag at ${F.start_inventory}, so below that the parts only change the quest log.` : ""}
            A bag is never cut below items it holds.`,
            `現在：${f.gobbiebag.parts}/10 完了 · かばん ${f.gobbiebag.inventory} · モグサッチェル ${f.gobbiebag.satchel || "未開放"} · ジュノの名声 ${f.gobbiebag.jeuno_fame}。
            1つ完了するごとに、かばん（とモグサッチェル）が5枠ずつ増えます（最大80）。${F.start_inventory > 30 ? `このワールドではどのかばんも${F.start_inventory}枠から始まるため、それ以下ではクエストの記録が変わるだけです。` : ""}
            入っているアイテムより小さくなることはありません。`)}</p></div>
        ${F.toau ? `<div class="card"><h3>${L("Mog Locker", "モグロッカー")}</h3>
          <div class="row"><select id="lkState">${[["closed", L("never opened", "未開設")], ["expired", L("opened, lease run out", "開設済み・契約切れ")], ["lease", L("leased", "契約中")]].map(([v, t]) => `<option value="${v}" ${v === lState ? "selected" : ""}>${t}</option>`).join("")}</select>
            <span id="lkLease" class="row ${lState === "lease" ? "" : "hidden"}" style="margin:0">
              <label><input type="checkbox" id="lkForever" ${lDays === "max" ? "checked" : ""}> ${L("for good", "無期限")}</label>
              <label>${L("for ", "")}<input type="number" id="lkDays" min="1" max="9999" value="${lDays === "max" ? 30 : lDays}" ${lDays === "max" ? "disabled" : ""}>${L(" days from now", " 日間（今日から）")}</label></span>
            <label>${L("Access", "利用範囲")} <select id="lkAccess">${F.locker_access.map((a) => `<option value="${a.id}" ${a.id === lAccess ? "selected" : ""}>${esc(a.name)}</option>`).join("")}</select></label>
            <button id="lkBtn">${lq ? L("Update", "更新") : L("Queue", "予定に追加")}</button>${tag(lq)}</div>
          <p class="muted small">${L(`Now: ${esc(lk.text)}, ${f.locker_size ? `${f.locker_size} slots` : "no slots"}. In the game Fubruhn in Aht Urhgan Whitegate opens it and
            each Imperial Bronze Piece adds 7 days (Al Zahbi only) or 5 (all areas). Opening it gives 30 slots.`,
            `現在：${esc(lk.text)}、${f.locker_size ? `${f.locker_size}枠` : "枠なし"}。ゲームではアトルガン白門で開設し、
            延長用の硬貨1枚ごとに7日（アルザビのみ）または5日（全エリア）延長されます。開設すると30枠になります。`)}</p></div>` : ""}
        <div class="card"><h3>${L("Mog Sack", "モグサック")}</h3>
          <div class="row"><select id="sackIn">${sackOpts}</select>${tag(sq)}</div>
          <p class="muted small">${L(`Now: ${f.sack ? `${f.sack} slots` : "not bought"}. The Artisan Moogle sells it at 30 slots (9,980 gil, not charged here) and grows it up to the inventory's size.`,
            `現在：${f.sack ? `${f.sack}枠` : "未購入"}。ゲームではモーグリから30枠で買え（9,980ギル、ここでは引かれません）、かばんと同じ大きさまで広げられます。`)}</p></div>
        <div class="card"><h3>${L("Mog House exits", "モグハウスの出口")}</h3>
          ${f.mog_exits.map((e) => { const q = queued((r) => r.op === "set_quest" && r.log === e.log && r.quest === e.quest);
            const on = q ? q.status === "done" : e.status === "done";
            return `<div class="row" style="margin:4px 0"><label><input type="checkbox" data-exit="${e.log}:${e.quest}" ${on ? "checked" : ""}> ${esc(e.log_name)}${L(": ", "：")}${esc(e.name)}</label>${tag(q)}</div>`; }).join("")}
          <p class="muted small">${L("Each exit comes with its quest: ticking flags the quest complete and opens the exit.",
            "出口はそれぞれのクエストとセットです。チェックを入れるとクエストが完了になり、出口が開きます。")}</p></div>
        <div class="card"><h3>${L("Outpost warps", "アウトポストワープ")} <span class="muted small">${L(`(${esc(nation)}'s)`, `（${esc(nation)}）`)}</span></h3>
          <div class="row"><button data-opall="1">${L("All", "すべて")}</button><button data-opall="0">${L("None", "すべて外す")}</button></div>
          <div class="grid3">${F.outposts.map((o) => `<label><input type="checkbox" data-op="${o.id}" ${opOn(o.id) ? "checked" : ""}> ${esc(o.name)}</label>`).join("")}</div>
          <p class="muted small">${L(`An outpost's warp opens when you talk to its guard. Warping there still needs the region in your nation's (or an ally's) hands, as in the game.
            ${F.unlock_outpost_warps ? "This world's UNLOCK_OUTPOST_WARPS setting already opens some for everyone." : ""}`,
            `アウトポストのワープは、そこの門番に話しかけると開通します。ワープするには、ゲームと同じくその地方が自国（または同盟国）の支配下である必要があります。
            ${F.unlock_outpost_warps ? "このワールドでは UNLOCK_OUTPOST_WARPS の設定で、いくつかが最初から全員に開通しています。" : ""}`)}</p></div>
        ${F.toau ? `<div class="card"><h3>${L("Runic portals", "移送の幻灯")}</h3>
          <div class="row"><button data-rpall="1">${L("All", "すべて")}</button><button data-rpall="0">${L("None", "すべて外す")}</button></div>
          <div class="grid3">${F.runic_portals.map((o) => `<label><input type="checkbox" data-rp="${o.id}" ${rpOn(o.id) ? "checked" : ""}> ${esc(o.name)}</label>`).join("")}</div>
          <p class="muted small">${L("Attuned portals in Aht Urhgan Whitegate. Using one still needs assault orders or a permit, as in the game.",
            "アトルガン白門で登録した移送の幻灯です。使うには、ゲームと同じくアサルトの指令か許可証が必要です。")}</p></div>` : ""}
        ${checklist("home_point", "point", c.home_points, s.home_points, L("Home Point warps", "ホームポイントワープ"),
          L("Registered by touching each crystal. This world has the Home Point teleport switched on (a later addition to the game); warping still costs what the crystal asks.",
            "各クリスタルに触れると登録されます。このワールドではホームポイントのテレポート（後のバージョンで追加された機能）が有効です。ワープにはクリスタルが求める費用がかかります。"), "hp")}
        ${checklist("survival_guide", "guide", c.survival_guides, s.survival_guides, L("Survival Guides", "サバイバルガイド"),
          L("Registered by reading each guide. Warping still costs gil or tabs, as in the game.",
            "各ガイドを読むと登録されます。ワープには、ゲームと同じくギルかタブが必要です。"), "sg")}
        ${F.toau ? checklist("attachment", "item", c.attachments, s.attachments, L("Automaton attachments", "オートマトンのアタッチメント"),
          L("Unlocked by trading the attachment as a Puppetmaster (it needs PUP unlocked). The heads and frames are not edited here.",
            `からくり士でアタッチメントをトレードすると解放されます（${jobName("PUP")}の取得が必要）。ヘッドとフレームはここでは編集しません。`), "at") : ""}`;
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
          <span class="grow">${esc(sp.name)} ${sp.quest ? `<span class="tag">${L("quest/fight", "クエスト・戦闘")}</span>` : ""}</span><span class="muted small">${esc(lv)}</span></div>`;
      }).join("");
      const la = queued((r) => r.op === "learn_all" && r.scope === (S.ui.laScope || "all"));
      return `<h2>${L("Spells", "魔法")} <span class="muted small">${L(`${s.spells.length} known`, `習得済み ${s.spells.length}`)}</span></h2>
        <div class="card"><h3>${L("Learn everything the levels allow", "今のレベルで覚えられる魔法をすべて習得")}</h3><div class="row">
          <select id="laScope"><option value="all">${L("every unlocked job", "取得済みの全ジョブ")}</option><option value="main">${L("main job only", "メインジョブのみ")}</option><option value="main_sub">${L("main + support job", "メイン＋サポートジョブ")}</option>
            <optgroup label="${L("one job", "ジョブを指定")}">${c.jobs.map((j) => {
              const lq = queued((r) => r.op === "set_level" && r.job === j.abbr);
              const lvl = lq ? lq.level : s.levels[j.abbr];
              const open = s.unlocked.includes(j.id) || lq || queued((r) => r.op === "unlock_job" && r.job === j.abbr);
              return `<option value="${j.abbr}" ${S.ui.laScope === j.abbr ? "selected" : ""}>${L(`${j.abbr} ${j.name}${open ? ` (level ${lvl || 1})` : " (locked)"}`,
                `${j.name}${open ? `（レベル${lvl || 1}）` : "（未取得）"}`)}</option>`;
            }).join("")}</optgroup></select>
          <label><input type="checkbox" id="laAv"> ${L("include avatars (normally from quests)", "召喚獣も含める（ふつうはクエストで習得）")}</label>
          <button id="laBtn">${la ? QUEUED() : L("Queue", "予定に追加")}</button></div>
          <p class="muted small">${L("Only spells of this world's era, at or below each job's current level. Apply level changes in the same batch first: the preview counts them.",
            "このワールドの時代設定にある魔法のうち、各ジョブの今のレベル以下のものだけです。同じ予定に入れたレベル変更も数に入れてプレビューします。")}</p></div>
        <div class="row"><select id="spJob"><option value="">${L("all jobs", "すべてのジョブ")}</option>${c.jobs.map((j) => `<option value="${j.abbr}" ${j.abbr === job ? "selected" : ""}>${esc(j.short || j.abbr)}</option>`).join("")}</select>
          <input id="spText" type="search" placeholder="${L("search spells", "魔法を検索")}" value="${esc(ui.spellText || "")}">
          <span class="muted small">${L(`${list.length} spells${list.length > shown.length ? ` (first ${shown.length} shown)` : ""}`,
            `${list.length}件${list.length > shown.length ? `（先頭の${shown.length}件を表示）` : ""}`)}</span></div>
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
          <td class="nowrap">${k.cap ? `${k.cap} <span class="muted small">${esc(k.cap_job)}</span>` : `<span class="muted small">${L("no job has it", "どのジョブにもない")}</span>`}</td>
          <td class="nowrap"><input type="number" min="0" value="${q ? q.level : k.level}" data-skill="${k.key}" style="width:70px">
            <button data-skillmax="${k.key}" ${k.cap && k.cap !== k.level ? "" : "disabled"}>${L("Cap", "上限へ")}</button></td>
          <td class="muted small">${esc(Object.entries(jobs).map(([j, r]) => `${jobShort(j)} ${r}`).join(" · "))}</td></tr>`;
      }).join("");
      const craftRows = c.crafts.map((cr) => {
        const now = s.crafts.find((x) => x.id === cr.id), q = pend("set_craft", "craft", cr.id);
        return `<tr><td><b>${esc(cr.name)}</b>${q ? " " + PEND() : ""}</td>
          <td>${now.level} <span class="muted small">${esc(now.rank_name)}</span></td>
          <td class="nowrap"><input type="number" min="0" max="${c.craft_max}" value="${q ? q.level : now.level}" data-craft="${cr.id}" style="width:70px">
            <span class="muted small">${q ? esc(craftRank(q.level)) : ""}</span></td></tr>`;
      }).join("");
      const rk = c.craft_ranks || [];
      return `<h2>${L("Skills", "スキル")}</h2>
        <div class="card"><h3>${L("Raise every skill to its cap", "すべてのスキルを上限まで上げる")}</h3><div class="row">
          <select id="capScope"><option value="all">${L("every unlocked job", "取得済みの全ジョブ")}</option><option value="main">${L("main job only", "メインジョブのみ")}</option>
            <optgroup label="${L("one job", "ジョブを指定")}">${c.jobs.map((j) => `<option value="${j.abbr}" ${scope === j.abbr ? "selected" : ""}>${L(`${j.abbr} ${esc(j.name)} (level ${s.levels[j.abbr] || 0})`,
              `${esc(j.name)}（レベル${s.levels[j.abbr] || 0}）`)}</option>`).join("")}</optgroup></select>
          <button id="capBtn">${capQ ? QUEUED() : L("Queue", "予定に追加")}</button></div>
          <p class="muted small">${L(`A skill goes up to the highest cap among the character's jobs at their levels, as skill gained on one job stays.
            The cap comes from the job's rank in the skill (A+ … G) and its level, from the world's own tables.
            Skills are only raised, never lowered. Levels changed in the same batch count: the preview uses them.`,
            `あるジョブで上げたスキルはそのまま残るので、キャラクターの各ジョブの今のレベルでの上限のうち、いちばん高いところまで上げます。
            上限は、そのジョブのスキル適性（A+〜G）とレベルから、ワールド自身の表で決まります。
            スキルは上げるだけで、下げることはありません。同じ予定に入れたレベル変更も、プレビューに反映されます。`)}</p></div>
        <div class="card"><h3>${L("Combat and magic skills", "戦闘スキル・魔法スキル")}</h3>
          <table><thead><tr><th>${L("Skill", "スキル")}</th><th>${L("Now", "現在")}</th><th>${L("Cap", "上限")}</th><th>${L("Set to", "変更後")}</th><th>${L("Ranks", "適性")}</th></tr></thead><tbody>${rows}</tbody></table>
          <p class="muted small">${L(`The cap shown is for the current levels. In a fight the server uses the cap of the job you are on,
            so a skill above it counts from the moment that job reaches it. The automaton's skills follow its frame and are not edited here.`,
            `表示している上限は今のレベルでのものです。戦闘では今のジョブの上限が使われるので、それを超えたスキルは、そのジョブが上限に追いついた時点から効きます。
            オートマトンのスキルはフレームで決まるため、ここでは編集しません。`)}</p></div>
        <div class="card"><h3>${L("Weapon skills from quests", "クエストで覚えるウェポンスキル")}</h3>
          <div class="grid3">${c.weaponskills.map((w) => { const q = queued((r) => r.op === "weaponskill" && r.ws === w.id);
            const on = q ? q.on : s.weaponskills.includes(w.id);
            return `<label title="${esc(w.quest.log_name)}${L(": ", "：")}${esc(w.quest.name)}"><input type="checkbox" data-ws="${w.id}" ${on ? "checked" : ""}> ${esc(w.name)} <span class="muted small">${esc(w.quest.name)}</span></label>`; }).join("")}</div>
          <p class="muted small">${L(`Each is taught by its quest, so the two stay in step: learning one flags its quest complete, and flagging the quest (Quests tab) teaches it.
            Using it still needs the skill level the game asks for.`,
            `それぞれクエストで覚えるので、両者は連動します。習得するとそのクエストが完了になり、クエストを完了にすると（クエストタブ）習得します。
            使うには、ゲームが求めるスキル値が必要です。`)}</p></div>
        <div class="card"><h3>${L("Crafts", "合成スキル")}</h3>
          <table><thead><tr><th>${L("Craft", "合成")}</th><th>${L("Now", "現在")}</th><th>${L("Set to", "変更後")}</th></tr></thead><tbody>${craftRows}</tbody></table>
          <p class="muted small">${L(`0 to ${c.craft_max}. The guild rank goes with the level (Amateur up to 10, Recruit 11–20 … Veteran 91–100), as the guild's tests
            would have given it. Above ${c.craft_common_cap} the crafts (not fishing) share ${c.craft_specialization} levels in this world.`,
            `0〜${c.craft_max}。ギルドランクは、ギルドの昇級試験を受けた場合と同じようにスキル値で決まります（${esc(rk[0] || "")}は10まで、${esc(rk[1] || "")}は11〜20 … ${esc(rk[9] || "")}は91〜100）。
            このワールドでは、${c.craft_common_cap}を超える分を合成スキル全体（釣りを除く）で${c.craft_specialization}まで分け合います。`)}</p></div>`;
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
        const opts = [`<option value="0" ${done === 0 ? "selected" : ""}>${L("none done", "未着手")}</option>`].concat(ml.missions.map((m, i) =>
          `<option value="${i + 1}" ${i + 1 === done ? "selected" : ""}>${L(`through ${esc(m.number)} ${esc(m.name)}${m.rank ? ` (rank ${m.rank})` : ""}`,
            `${esc(m.number)}「${esc(m.name)}」まで${m.rank ? `（ランク${m.rank}）` : ""}`)}</option>`)).join("");
        return `<div class="card"><h3>${esc(ml.name)}${ml.nation ? L(" (the character's nation)", "（所属国）") : ""}</h3>
          <div class="row"><label>${L("Done", "完了")} <select data-ms="${ml.id}">${opts}</select></label>${q ? PEND() : ""}
            <span class="muted small">${L(`now ${st.done} of ${ml.missions.length} done${st.current ? ` · current: ${esc(st.current)}` : ""}${ml.nation ? ` · rank ${s.ranks[ml.id]}` : ""}`,
              `現在 ${st.done}/${ml.missions.length} 完了${st.current ? ` · 進行中：${esc(st.current)}` : ""}${ml.nation ? ` · ランク ${s.ranks[ml.id]}` : ""}`)}</span></div></div>`;
      }).join("");
      return `<h2>${L("Missions", "ミッション")}</h2>
        <p class="muted small">${L(`Pick how far each story is done: those missions are flagged complete in order and the next one becomes current
          (a nation's next mission is taken from a gate guard). The rank and the titles they give come with them; their key items and gil don't.
          Chains of Promathia keeps its progress in steps inside each mission and isn't edited here. Only the character's own nation's missions can be done.`,
          `各ストーリーをどこまで進めるかを選んでください。そこまでのミッションが順に完了になり、次のミッションが進行中になります
          （国のミッションは、次のものを門番から受けます）。ランクと称号はついてきますが、だいじなものとギルはもらえません。
          プロマシアの呪縛はミッションの中の段階で進行を管理しているため、ここでは編集しません。進められるのは所属国のミッションだけです。`)}</p>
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
        return `<div class="card"><h3>${esc(cat.name)} <span class="muted small">${L(`${used} of ${cat.max}`, `${used} / ${cat.max}`)}</span></h3><div class="grid3">${cat.merits.map((m) => {
          const pend = queued((r) => r.op === "set_merit" && r.merit === m.id);
          return `<label>${esc(m.name)} <select data-merit="${m.id}">${Array.from({ length: m.max + 1 }, (_, i) => `<option ${i === val(m.id) ? "selected" : ""}>${i}</option>`).join("")}</select>${pend ? " " + PEND() : ""}</label>`;
        }).join("")}</div></div>`;
      }).join("");
      return `<h2>${L("Merits", "メリットポイント")}</h2>
        <div class="card"><div class="row"><label>${L("Unspent merit points", "未使用のメリットポイント")} <input type="number" id="mpIn" min="0" max="${c.max_merit_points}" value="${mpQ ? mpQ.points : s.merit_points}"></label>
          <span class="muted small">${L(`0 – ${c.max_merit_points} (map.lua MAX_MERIT_POINTS)`, `0〜${c.max_merit_points}（map.lua の MAX_MERIT_POINTS）`)}</span></div>
          <p class="muted small">${L(`Merit points come from limit points at level ${c.max_level}: raising merits or points needs a job there (bypassable).
            Each merit and each group has the era's limit. The points a merit costs aren't taken. Job merits work only on that job, as in the game.`,
            `メリットポイントはレベル${c.max_level}でリミットポイントからたまります。強化やポイントを増やすには、そのレベルのジョブが必要です（条件は無視できます）。
            各項目とグループには時代設定の上限があります。強化に必要なポイントは引かれません。ジョブ別の項目は、ゲームと同じくそのジョブのときだけ効きます。`)}</p></div>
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
        const sub = [it.en || "", it.level ? `Lv ${it.level}` : "", it.jobs, it.stack > 1 ? L(`stack ${it.stack}`, `スタック ${it.stack}`) : ""].filter(Boolean).join("  ·  ");
        return `<div class="item" data-iid="${it.id}">${iconImg(it.id)}<span class="grow"><span class="${it.blocked ? "muted" : ""}">${esc(it.name)}</span>
          ${it.rare ? '<span class="tag">Rare</span>' : ""}${it.ex ? '<span class="tag">Ex</span>' : ""}
          ${sub ? `<br><span class="muted small">${esc(sub)}</span>` : ""}</span>
          ${it.blocked ? `<span class="muted small">${esc(it.blocked)}</span>` : `<button data-add="${it.id}" data-label="${esc(it.name)}" data-rare="${it.rare ? 1 : 0}">${L("Add", "追加")}</button>`}</div>`;
      }).join("") : "";
      const tree = data ? `<button class="cat ${!f.cat && !f.group ? "active" : ""}" data-ibgroup="">${L("All items", "すべてのアイテム")} <span class="muted">(${num(data.all)})</span></button>` +
        data.tree.map((g) => {
          const open = f.open[g.name];
          return `<button class="cat ${f.group === g.name && !f.cat ? "active" : ""}" data-ibgroup="${esc(g.name)}">${g.cats.length ? (open ? "▾" : "▸") : "&nbsp;"} ${esc(g.label || g.name)} <span class="muted">(${num(g.count)})</span></button>` +
            (open ? g.cats.map((c) => `<button class="cat sub ${f.cat === c.key ? "active" : ""}" data-ibcat="${esc(c.key)}">${esc(c.label)} <span class="muted">(${num(c.count)})</span></button>`).join("") : "");
        }).join("") : "";
      const count = !data ? L("Reading the item list…", "アイテム一覧を読み込み中…")
        : L(`${num(data.total)} item${data.total === 1 ? "" : "s"}${data.total > data.items.length ? ` — the first ${data.items.length} shown; narrow it down with the filters` : ""}`,
          `${num(data.total)}件${data.total > data.items.length ? ` — 先頭の${data.items.length}件を表示中。条件で絞り込んでください` : ""}`);
      return `<h2>${L("Items, Gil &amp; Points", "アイテム・ギル・ポイント")}</h2>
        <div class="card"><div class="row"><label>${L("Gil", "ギル")} <input id="gilIn" type="number" min="0" max="999999999" style="width:150px" value="${gq ? gq.amount : s.gil}"></label>
          <span class="muted small">${L("Gil is carried, not stored: it lives in the inventory only (0 – 999,999,999).",
            "ギルは持ち歩くもので、預けられません。かばんにだけ入ります（0〜999,999,999）。")}</span></div></div>
        <div class="card"><h3>${L("Points", "ポイント")}</h3>
          ${[...new Set(c.points.map((x) => x.group))].map((g) => `<h4>${esc(g)}</h4><div class="grid3">${c.points.filter((x) => x.group === g).map((x) => {
            const q = queued((r) => r.op === "set_points" && r.column === x.column);
            return `<label>${esc(x.name)} <input type="number" min="0" max="${c.points_max}" style="width:110px" data-pt="${x.column}" value="${q ? q.amount : s.points[x.column]}">${q ? " " + PEND() : ""}</label>`; }).join("")}</div>`).join("")}
          <p class="muted small">${L(`Balances the game counts and spends (0 – ${num(c.points_max)}). Spending them still goes through the game's NPCs.`,
            `ゲームでためて使う各種ポイントの残高です（0〜${num(c.points_max)}）。使うときは、これまでどおりゲーム内のNPCを通します。`)}</p></div>
        <div class="card"><h3>${L("Give items", "アイテムを渡す")}</h3><div class="row">
          <input id="itemQ" type="search" placeholder="${L("search by name", "名前で検索")}" value="${esc(f.q)}">
          <label>${L("Qty", "個数")} <input id="itemQty" type="number" min="1" value="${ui.itemQty || 1}"></label>
          <label>${L("to", "送り先")} <select id="itemBag">${s.bags.map((b) => `<option value="${b.id}" ${b.id === (ui.itemBag ?? 0) ? "selected" : ""}>${esc(b.name)}${L(` (${b.size - b.used} free)`, `（空き${b.size - b.used}）`)}</option>`).join("")}
            <option value="delivery" ${ui.itemBag === "delivery" ? "selected" : ""}>${L("Delivery box (as mail)", "ポスト（宅配で送る）")}</option></select></label>
          ${ui.itemBag === "delivery" ? `<label>${L("from", "差出人")} <input id="itemSender" maxlength="15" style="width:120px" value="${esc(ui.sender || "Moogle")}"></label>` : ""}</div>
          <div class="row">
            <label>${L("Job", "ジョブ")} <select id="ibJob"><option value="0">${L("Any", "すべて")}</option>${c.jobs.map((j) => `<option value="${j.id}" ${f.job === j.id ? "selected" : ""}>${esc(j.short || j.abbr)}</option>`).join("")}</select></label>
            <label>${L("Up to level ", "レベル ")}<input id="ibLvl" type="number" min="0" max="99" value="${f.max_level}">${L("", " 以下")}</label>
            <button id="ibMine">${L("My job &amp; level", "今のジョブとレベル")}</button><button id="ibClear" class="ghost">${L("Clear filters", "条件をクリア")}</button></div>
          <div class="row">
            <label><input type="checkbox" id="ibRare" ${f.hide_rare ? "checked" : ""}> ${L("Hide Rare", "Rareを隠す")}</label>
            <label><input type="checkbox" id="ibEx" ${f.hide_ex ? "checked" : ""}> ${L("Hide Ex", "Exを隠す")}</label>
            <label><input type="checkbox" id="ibGive" ${f.giveable ? "checked" : ""}> ${L("Only what can be given", "渡せるものだけ")}</label>
            <span class="muted small">${L("Sort", "並び順")}</span>
            <button data-ibsort="name" class="${f.sort === "name" ? "on" : ""}">${L("Name", "名前")}</button><button data-ibsort="level" class="${f.sort === "level" ? "on" : ""}">${L("Level", "レベル")}</button></div>
          <div class="browser"><div class="cats">${tree}</div>
            <div><p class="muted small" style="margin:0 0 6px">${count}</p>${results ? `<div class="list">${results}</div>` : ""}</div></div>
          <p class="muted small">${L(`Categories are the auction house's; gear it doesn't sell is filed by its weapon skill or slot. Stacks fill up to the item's
            stack size; Rare items only once per character; gear above level ${c.max_level}, currencies and linkshells can't be given.
            Sent to the delivery box, items arrive as mail from the name you give and are taken out in the game, at any Mog House or delivery moogle.`,
            `分類は競売のものです。競売で扱わない装備は、武器の種類か装備部位で分けています。スタックはそのアイテムのスタック数まで重ねます。
            Rareアイテムは1キャラクターに1つだけです。レベル${c.max_level}を超える装備、通貨、リンクシェルは渡せません。
            ポストに送ると、指定した差出人からの宅配として届きます。ゲーム内のモグハウスや宅配のモーグリから受け取ってください。`)}</p></div>
        ${deliveryCard()}
        <p class="muted small">${L("What the bags hold, and removing items: the Bags tab.", "収納の中身とアイテムの削除は「収納」タブで。")}</p>`;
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
          ${q ? PEND() : ""}</td><td class="muted">${L(`${s.fame[a.key].points} points`, `${s.fame[a.key].points} ポイント`)}</td></tr>`;
      }).join("");
      return `<h2>${L("Fame", "名声")}</h2>
        <table><thead><tr><th>${L("Area", "地域")}</th><th>${L("Fame level", "名声レベル")}</th><th>${L("Now", "現在")}</th></tr></thead><tbody>${rows}
        ${Object.entries(s.fame_derived).map(([k, v]) => `<tr><td>${esc(k)}</td><td>${v}</td><td class="muted">${L("follows from the nations", "三国の名声から決まる")}</td></tr>`).join("")}</tbody></table>
        <p class="muted small">${L(`A new level sets the area's points to the start of that level (${c.fame_points.join(", ")}).
          Jeuno is (San d'Oria + Bastok + Windurst) ÷ 2 and Selbina/Rabao (San d'Oria + Bastok) × 2 ÷ 3, as the server works them out.`,
          `レベルを変えると、その地域のポイントはそのレベルの始まりの値になります（${c.fame_points.join("、")}）。
          ジュノは（サンドリア＋バストゥーク＋ウィンダス）÷ 2、セルビナ・ラバオは（サンドリア＋バストゥーク）× 2 ÷ 3 で、サーバーと同じ計算です。`)}</p>`;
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
          : `<span class="tag" title="${L("not scripted on this server", "このサーバーではスクリプトが未実装です")}">${L("not scripted", "未実装")}</span>`}${info}</span>
          <select data-q="${q.id}" class="st-${cur}">${["none", "active", "done"].map((v) => `<option value="${v}" ${v === cur ? "selected" : ""}>${questStatus(v)}</option>`).join("")}</select></div>`;
      }).join("");
      return `<h2>${L("Quests", "クエスト")}</h2>
        <div class="row"><select id="qLog">${c.quest_logs.map((l) => `<option value="${l.id}" ${l.id === log ? "selected" : ""}>${esc(l.name)}</option>`).join("")}</select>
          <select id="qFilter">${[["all", L("all", "すべて")], ["done", questStatus("done")], ["active", questStatus("active")], ["none", questStatus("none")]].map(([v, t]) => `<option value="${v}" ${v === flt ? "selected" : ""}>${t}</option>`).join("")}</select>
          <input id="qText" type="search" placeholder="${L("search quests", "クエストを検索")}" value="${esc(ui.qText || "")}"><span class="muted small">${L(`${list.length} quests`, `${list.length}件`)}</span></div>
        <p class="muted small">${L(`Quests that unlock something keep it in step: a job's unlock quest unlocks or locks the job, Limit Break quests move the level cap,
          the support job quests unlock support jobs, and the Mog House exit quests open the exits. A quest's own progress inside it is cleared when its flag changes.
          Rewards other than those (items, gil, fame) are not given.`,
          `何かを解放するクエストは、その解放と連動します。ジョブ取得のクエストはジョブを取得・未取得にし、限界突破クエストはレベル上限を動かし、
          サポートジョブのクエストはサポートジョブを解放し、モグハウスの出口のクエストは出口を開きます。状態を変えると、そのクエスト内部の進行状況はリセットされます。
          それ以外の報酬（アイテム、ギル、名声）はもらえません。`)}</p>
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
      return `<h2>${L("Key Items", "だいじなもの")} <span class="muted small">${L(`${owned.size} owned`, `所持 ${owned.size}`)}</span></h2>
        <div class="row"><select id="kCat"><option value="">${L(`all categories (${pool.length})`, `すべての分類（${pool.length}）`)}</option>${c.ki_categories.filter((x) => counts[x]).map((x) => `<option ${x === cat ? "selected" : ""} value="${esc(x)}">${esc(x)}${L(` (${counts[x]})`, `（${counts[x]}）`)}</option>`).join("")}</select>
          <input id="kText" type="search" placeholder="${L("search key items", "だいじなものを検索")}" value="${esc(ui.kText || "")}">
          <label><input type="checkbox" id="kOwned" ${only ? "checked" : ""}> ${L("owned only", "所持しているものだけ")}</label>
          <label><input type="checkbox" id="kLater" ${later ? "checked" : ""}> ${L("show later expansions", "後の拡張ディスクのものも表示")}</label>
          <span class="muted small">${list.length}${list.length > shown.length ? L(` (first ${shown.length} shown)`, `（先頭の${shown.length}件を表示）`) : ""}</span></div>
        <p class="muted small">${L(`Key items are given as already seen. Categories come from the scripts that use each one (a mission, a quest, a zone's events) or its kind
          (maps, claim slips…). Ones from expansions this world doesn't have are hidden unless shown; the server ignores what it has no use for.`,
          `だいじなものは「確認済み」の状態で渡します。分類は、それを使うスクリプト（ミッション、クエスト、エリアのイベント）か種類（地図、預かり証など）によるものです。
          このワールドにない拡張ディスクのものは、表示しない限り隠れています。サーバーは使い道のないものを無視します。`)}</p>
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
      return `<h2>${L("Titles", "称号")} <span class="muted small">${L(`${owned.size} earned · showing “${esc(titleName(current) || "none")}”`,
        `獲得 ${owned.size} · 表示中「${esc(titleName(current) || "なし")}」`)}</span></h2>
        <div class="row"><input id="tText" type="search" placeholder="${L("search titles", "称号を検索")}" value="${esc(ui.tText || "")}">
          <label><input type="checkbox" id="tOwned" ${only ? "checked" : ""}> ${L("earned only", "獲得済みだけ")}</label></div>
        <div class="list">${shown.map((t) => {
          const q = queued((r) => r.op === "title" && !r.current && r.title === t.id);
          const has = owned.has(t.id) || !!q || current === t.id;
          return `<div class="item ${q ? "pending" : ""}"><span class="grow">${esc(t.name)}</span>
            ${has ? `<span class="muted small">${L("earned", "獲得済み")}</span>` : `<button data-earn="${t.id}">${L("Earn", "獲得")}</button>`}
            <button data-show="${t.id}" ${current === t.id ? "disabled" : ""}>${L("Show", "表示")}</button></div>`;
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
      return `<h2>${L(`Backups of ${esc(s.name)}`, `${esc(s.name)}のバックアップ`)}</h2>
        <p class="muted small">${L(`Every Apply writes one first, in the launcher's own format (folder: ${esc(S.status.backup_dir)}).
          Restoring puts the whole character back as it was then; it needs the world stopped.`,
          `書き込むたびに、先にランチャーと同じ形式で1つ作ります（フォルダー：${esc(S.status.backup_dir)}）。
          復元すると、キャラクター全体がその時点の状態に戻ります。復元にはワールドの停止が必要です。`)}</p>
        ${s.backups.length ? `<div class="list">${s.backups.map((f) => `<div class="item"><span class="grow">${esc(f)}</span><button data-restore="${esc(f)}" class="danger">${L("Restore", "復元")}</button></div>`).join("")}</div>`
          : `<p class="muted">${L("No backups yet.", "バックアップはまだありません。")}</p>`}
        ${updateCard()}`;
    },
    bind(p) {
      $("#updAuto", p).onchange = async (e) => {
        try { S.update = await api("/api/update", { action: "auto", on: e.target.checked }); S.updateLater = false; drawUpdate(); render(); }
        catch (err) { banner(esc(err.message), "bad"); }
      };
      $("#updCheck", p).onclick = () => { S.updateLater = false; checkUpdate(true); };
      p.querySelectorAll("[data-restore]").forEach((b) => b.onclick = async () => {
        if (!await ask(L(`Put ${S.state.name} back exactly as saved in ${b.dataset.restore}? Everything since then is replaced.`,
          `${S.state.name}を ${b.dataset.restore} に保存された状態にそのまま戻しますか？それ以降の変更はすべて置き換わります。`), L("Restore", "復元"))) return;
        try { await api("/api/restore", { charid: S.charid, file: b.dataset.restore }); banner(L(`Restored from ${esc(b.dataset.restore)}.`, `${esc(b.dataset.restore)} から復元しました。`), "ok"); S.queue = []; await loadChars(); await loadState(); queueChanged(); }
        catch (e) { banner(esc(e.message), "bad"); }
      });
    },
  },
  ingame: {
    html() {
      const g = S.ui.ingame;
      const h2 = `<h2>${L("In-game add-on", "ゲーム内アドオン")}</h2>`;
      if (S.ui.igError) return `${h2}<div class="error">${esc(S.ui.igError)}</div>`;
      if (!g) { loadIngame(); return `${h2}<p class="muted">${L("Looking in the XI Forever Offline folder…", "XI Forever Offline のフォルダーを確認中…")}</p>`; }
      const v = (x) => x ? `v${esc(x)}` : `<span class="muted">${L("not installed", "未インストール")}</span>`;
      const installed = g.installed.server || g.installed.addon;
      const label = !installed ? L("Install the add-on", "アドオンをインストール") : g.current ? L("Install again", "もう一度インストール")
        : L(`Update to v${esc(g.bundled.addon)}`, `v${esc(g.bundled.addon)} に更新`);
      const after = [
        g.map_running ? L("<b>Restart the world</b>: STOP in the launcher, then PLAY. The world loads the server half only when it starts.",
          "<b>ワールドを再起動します</b>：ランチャーで STOP してから PLAY を押してください。サーバー側は、ワールドの起動時にだけ読み込まれます。")
          : L("<b>Start the world</b> with PLAY in the launcher. It loads the server half when it starts.",
            "ランチャーの PLAY で<b>ワールドを起動します</b>。サーバー側は起動時に読み込まれます。"),
        g.autoload ? L("<b>The add-on loads by itself</b> when the game starts, and says so in the chat log. Game already open? Type <code>/addon load xifedit</code> once (<code>/addon reload xifedit</code> after an update).",
          "ゲームを起動すると<b>アドオンが自動で読み込まれ</b>、チャットログにそう表示されます。すでにゲームを開いているときは、<code>/addon load xifedit</code> と1回入力してください（更新後は <code>/addon reload xifedit</code>）。")
          : L("<b>Load the add-on</b>: in the game, type <code>/addon load xifedit</code>. You'll need to do that each time the game starts; tick \"Load it with the game\" and press the button again to have it load by itself.",
            "<b>アドオンを読み込みます</b>：ゲーム内で <code>/addon load xifedit</code> と入力してください。ゲームを起動するたびに必要です。自動で読み込ませるには「ゲームと一緒に読み込む」にチェックを入れて、もう一度ボタンを押してください。"),
        L("<b>Type <code>/xifedit</code></b> in the chat line to open the editor window. The same command closes it.",
          "チャット欄に<b><code>/xifedit</code> と入力</b>すると、エディターのウィンドウが開きます。同じコマンドで閉じます。"),
      ];
      return `${h2}
        <p>${L(`The same editor inside the game: an Ashita window (<code>/xifedit</code>) with its own tabs, that changes your character
          while you play. It talks only to a world running on this PC.`,
          `同じエディターをゲームの中で使えます。Ashita のウィンドウ（<code>/xifedit</code>）に専用のタブがあり、プレイしながらキャラクターを変更できます。
          通信するのは、このPCで動いているワールドだけです。`)}</p>
        ${g.kit_ok ? "" : `<div class="error">${L(`No XI Forever Offline found at ${esc(S.status.kit)}: it needs its Ashita and server folders.`,
          `${esc(S.status.kit)} に XI Forever Offline が見つかりません。Ashita と server のフォルダーが必要です。`)}</div>`}
        <div class="card"><h3>${L("What's installed", "インストール状況")}</h3>
          <div class="kv">
            <span>${L(`Server module <span class="muted small">(the world's half)</span>`, `サーバーモジュール <span class="muted small">（ワールド側）</span>`)}</span><span>${v(g.installed.server)}</span>
            <span>${L(`Ashita add-on <span class="muted small">(the game's half)</span>`, `Ashita アドオン <span class="muted small">（ゲーム側）</span>`)}</span><span>${v(g.installed.addon)}</span>
            <span>${L("Loads with the game", "ゲームと一緒に読み込む")}</span><span>${g.autoload == null ? `<span class="muted">${L("no startup script found", "起動スクリプトが見つかりません")}</span>` : g.autoload ? L("yes", "はい") : L("no", "いいえ")}</span>
            <span>${L("This app carries", "このアプリに同梱")}</span><span>v${esc(g.bundled.addon || "?")}</span>
          </div>
          <div class="row">
            <button id="igInstall" class="primary" ${g.kit_ok ? "" : "disabled"}>${label}</button>
            <label><input type="checkbox" id="igAuto" ${S.ui.igAuto !== false ? "checked" : ""}> ${L("Load it with the game", "ゲームと一緒に読み込む")}</label>
            ${installed ? `<button id="igRemove" class="danger">${L("Remove", "削除")}</button>` : ""}
          </div>
          <p class="muted small">${L(`Puts <code>${esc(g.server_file)}</code> and <code>${esc(g.addon_folder)}</code> in place${g.script ? `, and with
            "Load it with the game" one line, <code>/addon load xifedit</code>, in Ashita's startup script (${esc(g.script)}); the launcher's Addons tab
            shows it as on and can turn it off` : ""}. Nothing else changes.`,
            `<code>${esc(g.server_file)}</code> と <code>${esc(g.addon_folder)}</code> を配置します。${g.script ? `「ゲームと一緒に読み込む」がオンなら、
            Ashita の起動スクリプト（${esc(g.script)}）に <code>/addon load xifedit</code> の1行を加えます。ランチャーの Addons タブではオンと表示され、そこからオフにもできます。` : ""}
            それ以外は何も変えません。`)}</p></div>
        ${installed ? `<div class="card"><h3>${L("Opening it in the game", "ゲーム内での開き方")}</h3><ol class="steps">${after.map((x) => `<li>${x}</li>`).join("")}</ol></div>` : ""}
        <p class="muted small">${L(`By hand instead: copy <code>ingame\\server\\xifedit.lua</code> into <code>server\\modules\\custom\\late\\</code> and the
          <code>ingame\\addon\\xifedit</code> folder into <code>Ashita\\addons\\</code>, restart the world, then <code>/addon load xifedit</code> in the game.`,
          `手作業で入れる場合：<code>ingame\\server\\xifedit.lua</code> を <code>server\\modules\\custom\\late\\</code> に、
          <code>ingame\\addon\\xifedit</code> フォルダーを <code>Ashita\\addons\\</code> にコピーし、ワールドを再起動してから、ゲーム内で <code>/addon load xifedit</code> と入力してください。`)}</p>`;
    },
    bind(p) {
      const run = async (body, done) => {
        try { S.ui.ingame = await api("/api/ingame", body); banner(done, "ok"); }
        catch (e) { banner(esc(e.message), "bad"); }
        render();
      };
      $("#igAuto", p) && ($("#igAuto", p).onchange = (e) => { S.ui.igAuto = e.target.checked; });
      $("#igInstall", p) && ($("#igInstall", p).onclick = () => run({ action: "install", autoload: S.ui.igAuto !== false },
        (S.ui.ingame.map_running ? L("Installed. Restart the world (STOP, then PLAY), then type <b>/xifedit</b> in the game.",
          "インストールしました。ワールドを再起動（STOP してから PLAY）して、ゲーム内で <b>/xifedit</b> と入力してください。")
          : L("Installed. Start the world, then type <b>/xifedit</b> in the game.", "インストールしました。ワールドを起動して、ゲーム内で <b>/xifedit</b> と入力してください。"))
        + L(" The steps are under \"Opening it in the game\".", "手順は「ゲーム内での開き方」にあります。")));
      $("#igRemove", p) && ($("#igRemove", p).onclick = async () => {
        if (!await ask(L("Take the in-game add-on out of the XI Forever Offline folder (both halves and its startup line)?",
          "ゲーム内アドオンを XI Forever Offline のフォルダーから取り除きますか？（サーバー側とゲーム側の両方と、起動スクリプトの1行）"), L("Remove", "削除"))) return;
        run({ action: "uninstall" }, L("Removed. The world drops the server half when it next starts.", "削除しました。サーバー側は、次にワールドを起動したときに外れます。"));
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
document.querySelectorAll("#tabs button").forEach((b) => b.onclick = () => showTab(b.dataset.tab));
document.querySelectorAll("#langPick [data-lang]").forEach((b) => b.onclick = () => setLang(b.dataset.lang));
$("#applyBtn").onclick = apply;
$("#clearBtn").onclick = () => { S.queue = []; S.bypass = []; queueChanged(); };
setInterval(() => loadStatus().then(() => { if (S.queue.length) schedulePlan(); }).catch(() => {}), 15000);
boot().then(checkRestarts);              // (after the status: the bar is written in the page's language)
checkUpdate();
setInterval(checkRestarts, 30000);
