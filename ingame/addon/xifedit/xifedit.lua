--[[
XI Forever Character Editor, in-game (Ashita v4 add-on), by NaturalGhast. Phase 2: gil, levels, the cap, and items (with an item browser), laid out like the desktop app.

ONLY FOR YOUR OWN XI: FOREVER OFFLINE WORLD, PLAYED ON THIS PC. The add-on reads the address the game was started
for (xiloader's --server) and does nothing at all, not even a hello to the server, unless it is this PC
(127.x.x.x, localhost or ::1). The server half (server/modules/custom/late/xifedit.lua) refuses on its own too: on a
server that isn't an XI: Forever Offline world started by its launcher, for a co-op visitor, and while the world is
hosting co-op, it answers nothing but a refusal.

/xifedit opens and closes the window. /xifedit lang ja (or en) shows it in Japanese (or English).
]]
addon.name    = 'xifedit';
addon.author  = 'NaturalGhast';
addon.version = '2.0.10';
addon.desc    = 'XI Forever Character Editor in the game: for your own offline world on this PC only.';
addon.link    = 'https://github.com/NaturalGhast/xif-char-editor';

require('common');
local imgui = require('imgui');
local ffi = require('ffi');

-- this file's own version line on top of upstream's addon.version; it goes up only when this file changes (to the
-- editor's version of that day, xifedit/own.py)
local OWN_VERSION = '0.14.0';
local FULL_VERSION = addon.version .. '+' .. OWN_VERSION;
-- the server half this add-on needs, or a newer one (its OWN_VERSION)
local SERVER_NEEDED = addon.version .. '+0.13.2';

ffi.cdef[[
    const wchar_t* GetCommandLineW(void);
    int WideCharToMultiByte(unsigned int cp, unsigned long flags, const wchar_t* w, int wn, char* s, int sn, const char* d, int* u);
    int MultiByteToWideChar(unsigned int cp, unsigned long flags, const char* s, int sn, wchar_t* w, int wn);
]];

local S = {
    open = { false },
    isLocal = false,      -- the game was started for a server on this PC
    why = '',             -- why not
    status = 'Not asked yet',
    server = nil,         -- the server's hello: { version = '0.5' }
    refused = nil,        -- the server's refusal text
    char = nil,           -- { name, main, mlvl, sub, slvl, gil, cap }
    jobs = {},            -- { WAR = 37, ... }
    rules = nil,          -- { maxLevel, caps = { 50, 55, ... }, gilMax }
    tab = 'jobs',
    edit = { gil = { 0 }, level = { 1 }, skills = {}, crafts = {}, fame = {} },
    nation = nil,         -- { nation, ranks = { [0] = r, r, r }, points, title, fame = { sandoria = { points, level } } }
    q = {},               -- the long lists, as the server last sent them: ['quests:0'], ['missions:0'], kis, titles
    qAsk = nil,           -- the list asked for: { key, build }
    questLog = 0, questFind = { '' }, questShow = 0,
    missionLog = nil,
    openLists = {},
    kiView = 'kis', kiFind = { '' }, kiHeld = { false }, titleFind = { '' }, titleEarned = { false },
    skills = {},          -- { { id, now, cap } } in the server's order
    crafts = {},          -- { [id] = level }; craftRule = { common, points } (levels)
    ws = {},              -- { { name, learned } } of the weapon skills quests teach
    eraTags = nil,        -- the content of the world's era: { TOAU = true, ... }
    spellFind = { '' },
    spellFilter = { group = 0, job = 0, hideKnown = { false }, learnable = { false } },
    find = { '' },        -- the item search box
    qty = { 1 },
    filter = { cat = nil, group = nil, job = 0, maxLvl = { 0 }, hideRare = { false }, hideEx = { false },
               giveable = { true }, sort = 'name' },
    openGroups = {},      -- the item categories opened in the browser
    giveBag = 0,          -- the bag the browser gives to (MAIL: the delivery box)
    sender = { 'Moogle' },  -- who the delivery box says sent it
    openBags = { [0] = true },
    moves = {},           -- items given for another bag, being moved there: { bag, id, slot, qty, since, sentAt }
    queue = {},           -- the pending changes: { key, action, title, auto = { lines }, note, ok, answer }
    applying = false,     -- Apply is sending the queue
    current = nil,        -- the change the server is answering
    applied = nil,        -- what the last Apply did: { { ok, text }, ... }
    result = nil,         -- an answer that belongs to no change
    busy = false,         -- a question is out
    continues = nil,      -- what a "more|" line adds to: 'answer' or 'refused' (the server splits long answers)
    sentAt = nil,         -- when the last question went out (its answer lines are hidden from the chat log)
    typedFallback = nil,  -- when to type the question instead, if the add-on channel gave no answer
    lang = 'en',          -- the window's language: 'en' or 'ja'
    serverLang = 'en',    -- the language the server said it answers in (lang|ja): its lines are decoded then
    langToSend = nil,     -- the language to tell the server, as soon as no question is out
    langWhy = nil,        -- why Japanese can't be picked (no Japanese font), once someone tried
    font = nil,           -- the Japanese font, loaded with the add-on
};

-------------------------------------------------------------------------------- the two languages
-- English or Japanese game names. The window's own words are English either way; in Japanese the game's names
-- change: items, spells, key items, titles, quests, missions and zones come from the game on this PC (below), and stay
-- English when it has no Japanese name, and the fixed game terms (bags, jobs, skills, crafts, nations...) are picked
-- with G(en, ja).
local function G(en, ja)
    if S.lang == 'ja' then return ja; end
    return en;
end

local function isJa()
    return S.lang == 'ja';
end

-- the helpers and word lists of the two languages (one table: a Lua function has room for 200 locals only)
local J = {};

-- a code point as UTF-8 (up to U+FFFF: all this add-on folds)
function J.utf8Char(cp)
    if cp < 0x80 then return string.char(cp); end
    if cp < 0x800 then return string.char(0xC0 + math.floor(cp / 64), 0x80 + cp % 64); end
    return string.char(0xE0 + math.floor(cp / 4096), 0x80 + math.floor(cp / 64) % 64, 0x80 + cp % 64);
end

function J.utf8Valid(s)
    local i, n = 1, #s;
    while i <= n do
        local c = s:byte(i);
        local len = (c < 0x80 and 1) or (c >= 0xC2 and c <= 0xDF and 2) or (c >= 0xE0 and c <= 0xEF and 3)
            or (c >= 0xF0 and c <= 0xF4 and 4) or nil;
        if len == nil or i + len - 1 > n then return false; end
        for k = i + 1, i + len - 1 do
            local d = s:byte(k);
            if d < 0x80 or d > 0xBF then return false; end
        end
        i = i + len;
    end
    return true;
end

-- Text as a search compares it: lower case, full-width letters and digits as half-width, hiragana as katakana (so
-- ぽーしょん finds ポーション), the ideographic space as a space.
function J.fold(s)
    s = tostring(s or '');
    if not s:find('[\128-\255]') then return s:lower(); end
    return (s:gsub('[%z\1-\127\194-\244][\128-\191]*', function(ch)
        if #ch == 3 then
            local a, b, c = ch:byte(1, 3);
            local cp = (a % 16) * 4096 + (b % 64) * 64 + (c % 64);
            if cp >= 0x3041 and cp <= 0x3096 then return J.utf8Char(cp + 0x60); end
            if cp >= 0xFF01 and cp <= 0xFF5E then return string.char(cp - 0xFEE0); end
            if cp == 0x3000 then return ' '; end
        end
        return ch;
    end):lower());
end

-- Converts text between code pages through Windows (932 = Shift JIS, the game's own text; 65001 = UTF-8, what ImGui
-- draws); nil when it can't.
function J.convert(s, from, to)
    local ok, out = pcall(function()
        local n = ffi.C.MultiByteToWideChar(from, 0, s, #s, nil, 0);
        if n <= 0 then return nil; end
        local w = ffi.new('wchar_t[?]', n);
        ffi.C.MultiByteToWideChar(from, 0, s, #s, w, n);
        local m = ffi.C.WideCharToMultiByte(to, 0, w, n, nil, 0, nil, nil);
        if m <= 0 then return nil; end
        local buf = ffi.new('char[?]', m);
        ffi.C.WideCharToMultiByte(to, 0, w, n, buf, m, nil, nil);
        return ffi.string(buf, m);
    end);
    return ok and type(out) == 'string' and out or nil;
end

-- Shift JIS as UTF-8. The tests have no Windows: they stand in a function of their own (XIFEDIT_SJIS).
function J.fromShiftJis(s)
    local stub = rawget(_G, 'XIFEDIT_SJIS');
    if stub then return stub(s); end
    return J.convert(s, 932, 65001);
end

-- A text for the chat log, which shows Shift JIS: plain ASCII as it is, Japanese converted (as it is if it can't be).
function J.toChat(s)
    if not s:find('[\128-\255]') then return s; end
    return J.convert(s, 65001, 932) or s;
end

function J.say(text)
    print(J.toChat(text));
end

-- A text from the game as UTF-8, trimmed: kept as it is when it already is UTF-8, else read as Shift JIS. Cached.
J.textCache = {};
function J.gameText(s)
    if type(s) ~= 'string' or s == '' then return nil; end
    local v = J.textCache[s];
    if v == nil then
        v = s;
        if not J.utf8Valid(s) then v = J.fromShiftJis(s); end
        v = v and v:gsub('\r', ''):match('^%s*(.-)%s*$') or false;
        J.textCache[s] = v;
    end
    return v or nil;
end

-- the names the game keeps for ids it doesn't use
function J.usable(name)
    return type(name) == 'string' and name ~= '' and name ~= '.' and name ~= 'none' and name ~= 'None'
        and name ~= '(Empty)' and name ~= 'unknown' and name:sub(1, 12) ~= 'メリポ名' and name:sub(1, 10) ~= 'MeripoName';
end

function J.resources()
    local ok, rm = pcall(function() return AshitaCore:GetResourceManager(); end);
    return ok and rm or nil;
end

-- A Japanese name from the game, or nil: fetch() returns the game's text. Cached by kind and id.
J.nameCache = {};
function J.cachedName(kind, key, fetch)
    local t = J.nameCache[kind];
    if t == nil then t = {}; J.nameCache[kind] = t; end
    local v = t[key];
    if v == nil then
        local ok, raw = pcall(fetch, J.resources());
        local name = ok and J.gameText(raw) or nil;
        v = J.usable(name) and name or false;
        t[key] = v;
    end
    return v or nil;
end

-- The game's string tables: GetString(table, index, 1) is the Japanese text (2 the English one).
function J.jaString(tbl, id)
    return J.cachedName(tbl, id, function(rm) return rm:GetString(tbl, id, 1); end);
end

-- items, spells and abilities have their names in three slots: Name[2] is the Japanese one
function J.itemJa(id)
    return J.cachedName('items', id, function(rm)
        local it = rm:GetItemById(id);
        return it and it.Name and it.Name[2];
    end);
end

function J.spellJa(id)
    return J.cachedName('spells', id, function(rm)
        local sp = rm:GetSpellById(id);
        local n = sp and sp.Name and sp.Name[2];
        if type(n) == 'string' and n ~= '' then return n; end
        return rm:GetString('spells.names', id, 1);
    end);
end

function J.wsJa(id)
    return J.cachedName('ws', id, function(rm)
        local n = rm:GetString('abilities.names', id, 1);
        if type(n) == 'string' and n ~= '' then return n; end
        local ab = rm:GetAbilityById(id);
        return ab and ab.Name and ab.Name[2];
    end);
end

-------------------------------------------------------------------------------- the game's d_msg files
-- Quest and mission names aren't in Ashita's tables: they are read from the game's own d_msg files (the desktop app's
-- clientnames.dmsg_entries, ported). A 0x40-byte header: b"d_msg", an "encrypted" byte at 0x0A, header size at 0x18,
-- table size at 0x1C, entry size at 0x20, data size at 0x24, entry count at 0x28. With a table, entry i is at
-- (offset, length) = table[i]; without one, at i * entry size. Encrypted files have every byte of table and data
-- inverted. An entry is a field count, then (offset, type) per field: type 0 is text at entry + offset + 0x1C,
-- NUL-terminated, Shift JIS; type 1 is a number at entry + offset.
J.QUEST_FILES_JA = { [0] = 55586, [1] = 55587, [2] = 55588, [3] = 55589, [4] = 55590, [5] = 55591, [6] = 55592,
    [7] = 55602 };                        -- by quest log: San d'Oria .. Crystal War
J.MISSION_FILES_JA = { [0] = 55595, [1] = 55596, [2] = 55597, [3] = 55598, [4] = 55601,       -- .. Aht Urhgan
    [6] = 55599 };                                             -- Chains of Promathia

function J.u32(s, at)
    local a, b, c, d = s:byte(at + 1, at + 4);
    if d == nil then return 0; end
    return a + b * 256 + c * 65536 + d * 16777216;
end

function J.i32(s, at)
    local v = J.u32(s, at);
    if v >= 2147483648 then v = v - 4294967296; end
    return v;
end

J.INVERT = nil;
function J.inverted(s)
    if J.INVERT == nil then
        J.INVERT = {};
        for i = 0, 255 do J.INVERT[string.char(i)] = string.char(255 - i); end
    end
    return (s:gsub('.', J.INVERT));
end

-- each entry of a d_msg file as a list of its fields: a string (Shift JIS) for text, a number, or false
function J.dmsgEntries(data)
    if type(data) ~= 'string' or #data < 0x40 or data:sub(1, 5) ~= 'd_msg' then return {}; end
    local encrypted = data:byte(11) ~= 0;
    local hsize, tsize, esize, dsize, count = J.u32(data, 0x18), J.u32(data, 0x1C), J.u32(data, 0x20), J.i32(data, 0x24),
        J.u32(data, 0x28);
    local body = data:sub(hsize + tsize + 1, hsize + tsize + math.max(0, dsize));
    if encrypted then body = J.inverted(body); end
    local spans = {};
    if tsize > 0 then
        local tab = data:sub(hsize + 1, hsize + tsize);
        if encrypted then tab = J.inverted(tab); end
        for i = 0, math.min(count, math.floor(#tab / 8)) - 1 do spans[#spans + 1] = { J.u32(tab, i * 8), J.u32(tab, i * 8 + 4) }; end
    elseif esize > 0 then
        for i = 0, count - 1 do spans[#spans + 1] = { i * esize, esize }; end
    end
    local out = {};
    for _, sp in ipairs(spans) do
        local rec = body:sub(sp[1] + 1, sp[1] + sp[2]);
        local fields = {};
        local n = #rec >= 4 and J.i32(rec, 0) or 0;
        for j = 0, math.max(0, math.min(n, 64)) - 1 do
            if 4 + 8 * j + 8 > #rec then break; end
            local rel, kind = J.i32(rec, 4 + 8 * j), J.i32(rec, 8 + 8 * j);
            if kind == 0 and rel + 0x1C >= 0 and rel + 0x1C < #rec then
                local stop = rec:find('%z', rel + 0x1C + 1);
                fields[#fields + 1] = rec:sub(rel + 0x1C + 1, (stop or #rec + 1) - 1);
            elseif kind == 1 and rel >= 0 and rel <= #rec - 4 then
                fields[#fields + 1] = J.i32(rec, rel);
            else
                fields[#fields + 1] = false;
            end
        end
        out[#out + 1] = fields;
    end
    return out;
end

-- { id = name } of one d_msg file, by its file id (the game finds the file: GetFilePath). An entry's first text is
-- its name; an entry whose first field is a number carries its own id there (the quest logs list quests in their
-- own order), else the entry number is the id. Read once, when a name is first needed.
J.dmsgCache = {};
function J.dmsgNames(fileId)
    if J.dmsgCache[fileId] then return J.dmsgCache[fileId]; end
    local names = {};
    J.dmsgCache[fileId] = names;
    local okP, path = pcall(function() return J.resources():GetFilePath(fileId); end);
    local f = okP and type(path) == 'string' and path ~= '' and io.open(path, 'rb');
    if not f then return names; end
    local data = f:read('*a');
    f:close();
    for i, fields in ipairs(J.dmsgEntries(data)) do
        local key = type(fields[1]) == 'number' and fields[1] or (i - 1);
        for _, v in ipairs(fields) do
            local text = type(v) == 'string' and J.gameText(v) or nil;
            if text and text ~= '' then
                if J.usable(text) then names[key] = text; end
                break;
            end
        end
    end
    return names;
end

function J.questJa(log, id)
    local file = J.QUEST_FILES_JA[log];
    return file and J.dmsgNames(file)[id] or nil;
end

-- (the editor's mission logs are the game's own log ids: San d'Oria, Bastok, Windurst, Zilart, Aht Urhgan, and 6
-- Chains of Promathia, whose list marks a chapter's missions with "__" and writes its first as 第1章＜...＞)
function J.missionJa(log, id)
    local file = J.MISSION_FILES_JA[log];
    local name = file and J.dmsgNames(file)[id] or nil;
    if name == nil then return nil; end
    name = name:gsub('^_+', '');
    return name:match('^第.-章＜(.+)＞$') or name;
end

-------------------------------------------------------------------------------- this PC only
-- The address the game was started for: xiloader's "--server <address>" (or --server=<address>) on the game's own
-- command line. Only that word is read; the rest of the line (the login) is never kept.
local function startedForServer()
    local ok, text = pcall(function()
        local w = ffi.C.GetCommandLineW();
        local n = ffi.C.WideCharToMultiByte(65001, 0, w, -1, nil, 0, nil, nil);
        if n <= 0 then return nil; end
        local buf = ffi.new('char[?]', n);
        ffi.C.WideCharToMultiByte(65001, 0, w, -1, buf, n, nil, nil);
        return ffi.string(buf);
    end);
    if not ok or type(text) ~= 'string' then return nil; end
    local host = text:match('%-%-server[=%s]+"([^"]+)"') or text:match('%-%-server[=%s]+(%S+)');
    return host;
end

local function isLoopback(host)
    if type(host) ~= 'string' then return false; end
    host = host:lower():gsub('^%[', ''):gsub('%]$', '');
    if host == 'localhost' or host == '::1' then return true; end
    local a, b, c, d = host:match('^(%d+)%.(%d+)%.(%d+)%.(%d+)$');
    return a == '127' and tonumber(b) <= 255 and tonumber(c) <= 255 and tonumber(d) <= 255;
end

local function checkLocal()
    local host = startedForServer();
    if host == nil then
        S.isLocal, S.why = false, 'The game was not started with a --server address, so the add-on cannot tell where it plays. ' ..
            'Start the game from the XI: Forever Offline launcher.';
    elseif not isLoopback(host) then
        S.isLocal, S.why = false, 'This game plays on another computer. The character editor works only on your own ' ..
            'XI: Forever Offline world on this PC, never on a server over the network.';
    else
        S.isLocal, S.why = true, '';
    end
end

-------------------------------------------------------------------------------- talking to the server
-- The add-on channel packet (0x1F0), as XI: Forever Offline's servermenu sends it: [id][size][sync 2][version 1]
-- [reserved 3][text ... NUL][pad to 4]; the server runs a "!" line in it like a typed command.
local CHANNEL_ID, CHANNEL_MAX = 0x1F0, 120;
local function channelSend(text)
    text = tostring(text or ''):gsub('%c', ' ');
    if #text > CHANNEL_MAX then text = text:sub(1, CHANNEL_MAX); end
    local size = math.ceil((8 + #text + 1) / 4) * 4;
    local b = {};
    for i = 1, size do b[i] = 0; end
    b[1], b[2] = CHANNEL_ID % 256, (math.floor(CHANNEL_ID / 256) % 2) + (size / 4) * 2;
    b[5] = 1;
    for i = 1, #text do b[8 + i] = text:byte(i); end
    local okM, pm = pcall(function() return AshitaCore:GetPacketManager(); end);
    if not okM or pm == nil then return false; end
    if pcall(pm.AddOutgoingPacket, pm, CHANNEL_ID, b) then return true; end
    return pcall(pm.AddOutgoingPacket, pm, CHANNEL_ID, #b, b) == true;
end

local function ask(action)
    if not S.isLocal then return; end              -- never a word to a server that is not on this PC
    S.sentAt = os.clock();
    S.lastAction = action;
    if channelSend('!xifedit ' .. action) then
        S.typedFallback = os.clock() + 3;          -- a server without the channel: type it after 3 s
    else
        S.typedFallback = os.clock();
    end
    S.busy = true;
end

local function comma(n)
    local s = tostring(n or 0);
    while true do
        local t, k = s:gsub('^(%d+)(%d%d%d)', '%1,%2');
        s = t;
        if k == 0 then return s; end
    end
end

-------------------------------------------------------------------------------- the bags
local BAG_NAMES = { [0] = 'Inventory', [1] = 'Mog Safe', [2] = 'Storage', [4] = 'Mog Locker', [5] = 'Mog Satchel',
    [6] = 'Mog Sack', [7] = 'Mog Case', [8] = 'Mog Wardrobe', [9] = 'Mog Safe 2' };
for n = 2, 8 do BAG_NAMES[8 + n] = 'Mog Wardrobe ' .. n; end
local BAG_ORDER = { 0, 1, 9, 2, 4, 5, 6, 7, 8, 10, 11, 12, 13, 14, 15, 16 };
local BAG_NOTE = { [1] = 'in your Mog House', [9] = 'in your Mog House', [2] = 'Mog House, furnishings',
    [4] = 'in your Mog House', [8] = 'equipment' };
for n = 10, 16 do BAG_NOTE[n] = 'equipment'; end
local MAIL = 99           -- the browser's "to" choice for the delivery box
BAG_NAMES[MAIL] = 'Delivery box';
-- in the Japanese game's words (i18n.CONTAINERS_JA)
J.BAG_NAMES_JA = { [0] = 'かばん', [1] = 'モグ金庫', [2] = '収納家具', [4] = 'モグロッカー', [5] = 'モグサッチェル',
    [6] = 'モグサック', [7] = 'モグケース', [8] = 'モグワードローブ', [9] = 'モグ金庫2', [MAIL] = 'ポスト' };
for n = 2, 8 do J.BAG_NAMES_JA[8 + n] = 'モグワードローブ' .. n; end

function J.bagName(bag)
    return G(BAG_NAMES[bag], J.BAG_NAMES_JA[bag] or BAG_NAMES[bag]);
end

-- a sender's name as the game takes it: 1-15 letters, digits, spaces, ' or -
local function goodSender(name)
    return #name >= 1 and #name <= 15 and name:match('^%w') ~= nil and name:match("^[%w '%-]+$") ~= nil;
end

local function inventory()
    local ok, inv = pcall(function() return AshitaCore:GetMemoryManager():GetInventory(); end);
    return ok and inv or nil;
end

-- { size, used, items = { { slot, id, count, equipped } } } of a bag the character has, or nil
local function readBag(bag)
    local inv = inventory();
    if inv == nil then return nil; end
    local okM, max = pcall(inv.GetContainerCountMax, inv, bag);
    max = okM and tonumber(max) or 0;
    if max <= 0 then return nil; end
    local out = { size = max, used = 0, items = {} };
    for slot = 1, math.min(max, 80) do
        local ok, it = pcall(inv.GetContainerItem, inv, bag, slot);
        if ok and it ~= nil and (tonumber(it.Id) or 0) > 0 and it.Id ~= 65535 then
            out.used = out.used + 1;
            out.items[#out.items + 1] = { slot = slot, id = it.Id, count = tonumber(it.Count) or 1,
                                          equipped = (tonumber(it.Flags) or 0) == 5 };
        end
    end
    return out;
end

local function itemAt(bag, slot)
    local inv = inventory();
    if inv == nil then return nil; end
    local ok, it = pcall(inv.GetContainerItem, inv, bag, slot);
    if ok and it ~= nil and (tonumber(it.Id) or 0) > 0 then return it; end
    return nil;
end

-- the client's item-move request (0x029), as moving an item in the game's own menu sends it:
-- [quantity 4][from bag][to bag][from slot][to slot: 0x52 = the first free one]
local function sendMove(fromBag, slot, toBag, qty)
    if not S.isLocal then return false; end
    local b = { 0x29, 0x06, 0, 0, qty % 256, math.floor(qty / 256) % 256, math.floor(qty / 65536) % 256, 0,
                fromBag, toBag, slot, 0x52 };
    local okM, pm = pcall(function() return AshitaCore:GetPacketManager(); end);
    if not okM or pm == nil then return false; end
    return pcall(pm.AddOutgoingPacket, pm, 0x29, b);
end

-------------------------------------------------------------------------------- auto drop (own 0.12.0)
-- The desktop app's Bags tab keeps a list of items for each character (xifedit/autodrop.py), in this add-on's settings
-- folder: "<charid> <on|off> <item id> ...". An item on it is thrown away once it is in the inventory, with the request
-- the game's own menu sends (0x028), so the server's rules apply and it goes to the Recycle Bin where the world has one.
-- Nothing is thrown away while it is worn or in the bazaar, on its way to another bag, or during zoning or an event.
local AUTO = { on = false, ids = {}, me = nil, readAt = nil, nextAt = 0, slots = {}, READ = 2, EVERY = 0.5, SETTLE = 1,
               RETRY = 10, TRIES = 3 };

-- the character's id while it can throw things away, else nil
function AUTO.character()
    local ok, id = pcall(function()
        local mm = AshitaCore:GetMemoryManager();
        local zoning = mm:GetPlayer():GetIsZoning();
        if zoning ~= 0 and zoning ~= false then return nil; end
        local party = mm:GetParty();
        if mm:GetEntity():GetStatus(party:GetMemberTargetIndex(0)) == 4 then return nil; end     -- (in an event)
        return tonumber(party:GetMemberServerId(0));
    end);
    return ok and id ~= 0 and id or nil;
end

function AUTO.read(me)
    AUTO.on, AUTO.ids = false, {};
    local ok, base = pcall(function() return AshitaCore:GetInstallPath(); end);
    if not ok or type(base) ~= 'string' or base == '' then return; end
    if not base:match('[/\\]$') then base = base .. '\\'; end
    local f = io.open(base .. 'config\\addons\\xifedit\\autodrop.txt', 'r');
    if not f then return; end
    local text = f:read('*a') or '';
    f:close();
    for row in text:gmatch('[^\r\n]+') do
        local id, state, rest = row:match('^(%d+)%s+(%a+)(.*)$');
        if tonumber(id) == me then
            AUTO.on = state == 'on';
            for n in rest:gmatch('%d+') do
                n = tonumber(n);
                if n > 0 and n < 65535 and not (n >= 513 and n <= 515) then AUTO.ids[n] = true; end   -- (gil, linkshells)
            end
        end
    end
end

-- the client's throw-away request: [quantity 4][bag][slot]
function AUTO.send(slot, qty)
    local b = { 0x28, 0x06, 0, 0, qty % 256, math.floor(qty / 256) % 256, math.floor(qty / 65536) % 256, 0, 0, slot, 0, 0 };
    return pcall(function() AshitaCore:GetPacketManager():AddOutgoingPacket(0x28, b); end);
end

-- Every frame, at work twice a second: at most one item each time. An item must have been in its slot for a second, and
-- one the server keeps is asked for again after 10 s, 3 times in all (until its stack changes or the next zone).
function AUTO.tick()
    local now = os.clock();
    if not S.isLocal or now < AUTO.nextAt then return; end
    AUTO.nextAt = now + AUTO.EVERY;
    local me = AUTO.character();
    if me == nil or me ~= AUTO.me then
        AUTO.me, AUTO.slots, AUTO.readAt = me, {}, nil;
        if me == nil then return; end
    end
    if AUTO.readAt == nil or now - AUTO.readAt >= AUTO.READ then
        AUTO.readAt = now;
        AUTO.read(me);
    end
    if not AUTO.on or next(AUTO.ids) == nil then
        AUTO.slots = {};
        return;
    end
    local moving = {};
    for _, m in ipairs(S.moves) do moving[m.id] = true; end
    local sent = false;
    for slot = 1, 80 do
        local it = itemAt(0, slot);
        if it == nil or not AUTO.ids[it.Id] or (tonumber(it.Flags) or 0) ~= 0 or moving[it.Id] then
            AUTO.slots[slot] = nil;
        else
            local qty = math.max(1, tonumber(it.Count) or 1);
            local at = AUTO.slots[slot];
            if at == nil or at.id ~= it.Id or at.qty ~= qty then
                AUTO.slots[slot] = { id = it.Id, qty = qty, due = now + AUTO.SETTLE, tries = 0 };
            elseif not sent and now >= at.due and at.tries < AUTO.TRIES then
                at.tries, at.due, sent = at.tries + 1, now + AUTO.RETRY, true;
                AUTO.send(slot, qty);
            end
        end
    end
end

-------------------------------------------------------------------------------- stacking (own 0.14.0)
-- The game's own Sort request (0x03A) for one bag: the server merges the part stacks of the same item in it. The Bags
-- tab here has a Stack button; the desktop app's Bags tab asks through stack-<charid>.txt in this add-on's settings
-- folder ("<bag> <bag> ...", xifedit/stacking.py), which is read and deleted twice a second. The server ignores a second
-- Sort of a bag within a second and logs out whoever keeps trying, so a bag is never sent twice within 2 seconds.
local STACK = { queue = {}, last = {}, sizes = {}, nextAt = 0, EVERY = 0.5, GAP = 2 };

-- the request: [bag 4]
function STACK.send(bag)
    if not S.isLocal then return false; end
    local b = { 0x3A, 0x04, 0, 0, bag, 0, 0, 0 };
    local okM, pm = pcall(function() return AshitaCore:GetPacketManager(); end);
    if not okM or pm == nil then return false; end
    return pcall(pm.AddOutgoingPacket, pm, 0x3A, b);
end

-- waiting to be sent, or sent in the last 2 seconds
function STACK.waiting(bag)
    for _, b in ipairs(STACK.queue) do
        if b == bag then return true; end
    end
    return STACK.last[bag] ~= nil and os.clock() - STACK.last[bag] < STACK.GAP;
end

function STACK.ask(bag)
    for _, b in ipairs(STACK.queue) do
        if b == bag then return; end
    end
    STACK.queue[#STACK.queue + 1] = bag;
end

function STACK.size(id)
    if STACK.sizes[id] == nil then
        local ok, n = pcall(function() return AshitaCore:GetResourceManager():GetItemById(id).StackSize; end);
        STACK.sizes[id] = ok and tonumber(n) or 1;
    end
    return STACK.sizes[id];
end

-- the slots Stack would free in a bag (readBag's): n part stacks of an item holding q in all become ceil(q / stack size)
function STACK.frees(b)
    local parts, sum = {}, 0;
    for _, it in ipairs(b.items) do
        local size = STACK.size(it.id);
        if not it.equipped and size > 1 and it.count < size then
            local g = parts[it.id] or { n = 0, q = 0, size = size };
            parts[it.id] = g;
            g.n, g.q = g.n + 1, g.q + it.count;
        end
    end
    for _, g in pairs(parts) do
        sum = sum + g.n - math.ceil(g.q / g.size);
    end
    return sum;
end

-- Every frame, at work twice a second: takes the desktop app's request, then sends at most one bag.
function STACK.tick()
    local now = os.clock();
    if not S.isLocal or now < STACK.nextAt then return; end
    STACK.nextAt = now + STACK.EVERY;
    local me = AUTO.character();
    if me == nil then return; end
    local ok, base = pcall(function() return AshitaCore:GetInstallPath(); end);
    if ok and type(base) == 'string' and base ~= '' then
        if not base:match('[/\\]$') then base = base .. '\\'; end
        local path = base .. 'config\\addons\\xifedit\\stack-' .. me .. '.txt';
        local f = io.open(path, 'r');
        if f then
            local text = f:read('*a') or '';
            f:close();
            os.remove(path);
            for n in text:gmatch('%d+') do
                n = tonumber(n);
                if BAG_NAMES[n] and n ~= MAIL then STACK.ask(n); end
            end
        end
    end
    for i, bag in ipairs(STACK.queue) do
        if STACK.last[bag] == nil or now - STACK.last[bag] >= STACK.GAP then
            table.remove(STACK.queue, i);
            STACK.last[bag] = now;
            STACK.send(bag);
            return;
        end
    end
end

-------------------------------------------------------------------------------- the pending changes
-- As in the desktop app: edits queue up on the right, and Apply sends them one at a time, top to bottom. The server
-- checks each again and answers done or error, then sends the character anew; an error stops the rest.
local function findOp(key)
    for i, op in ipairs(S.queue) do
        if op.key == key then return i; end
    end
    return nil;
end

local function enqueue(op)
    if S.applying then return; end
    local at = findOp(op.key);
    if at then S.queue[at] = op; else S.queue[#S.queue + 1] = op; end
end

local function unqueue(key)
    if S.applying then return; end
    local at = findOp(key);
    if at then table.remove(S.queue, at); end
end

local function queued(key)
    local at = findOp(key);
    return at and S.queue[at] or nil;
end

local function sendNext()
    local op = S.queue[1];
    if op == nil then
        S.applying = false;
        return;
    end
    S.current = op;
    ask(op.action);
end

local function apply()
    if S.applying or #S.queue == 0 or S.busy then return; end
    S.applying, S.applied = true, {};
    sendNext();
end

-- the server's answer to the change being applied
local function opAnswered(ok, text, canBypass)
    local op = S.current;
    if op == nil then
        S.result = { ok = ok, text = text };
        return;
    end
    op.ok, op.answer, op.bypass = ok, text, canBypass or nil;
end

-- a change refused for a requirement the game checks (a job at level 30, a Rare item already held): sent again with
-- "force", the server skips that requirement and nothing else
local function bypass(op)
    if S.applying or op.forced then return; end
    op.action, op.forced = op.action .. ' force', true;
    op.ok, op.answer, op.bypass = nil, nil, nil;
    op.title = op.title .. ' (requirement bypassed)';
end

-- the character arrived after an answer: the next change, or stop
local function opFinished()
    local op = S.current;
    S.current = nil;
    if op == nil then return; end
    if op.ok then
        table.remove(S.queue, 1);
        S.applied[#S.applied + 1] = { ok = true, text = op.answer or op.title };
        if S.applying then sendNext(); end
    else
        S.applied[#S.applied + 1] = { ok = false, text = op.title .. ': ' .. (op.answer or 'no answer') };
        S.applying = false;             -- the rest waits: fix it or take it off, then Apply again
    end
end

-- The server's answers in Japanese (once it said lang|ja): every byte >= 0x80 and every % comes as %XX, so chat lines
-- stay ASCII, and game names come as {kind:args|English name}, filled in here with the game's Japanese name.
function J.unescape(s)
    return (s:gsub('%%(%x%x)', function(h) return string.char(tonumber(h, 16)); end));
end

function J.byNumber(fn)
    return function(args)
        local n = tonumber(args);
        return n and fn(n) or nil;
    end;
end

function J.byLog(fn)
    return function(args)
        local log, id = args:match('^(%d+):(%d+)$');
        return log and fn(tonumber(log), tonumber(id)) or nil;
    end;
end

J.TOKENS = {
    it = J.byNumber(J.itemJa), sp = J.byNumber(J.spellJa), ws = J.byNumber(J.wsJa),
    ki = J.byNumber(function(id) return J.jaString('keyitems.names', id); end),
    ti = J.byNumber(function(id) return J.jaString('titles', id); end),
    zone = J.byNumber(function(id) return J.jaString('zones.names', id); end),
    merit = J.byNumber(function(id) return J.jaString('merits', id); end),
    q = J.byLog(J.questJa), m = J.byLog(J.missionJa),
};

function J.expand(s, escaped)
    if S.serverLang ~= 'ja' and not escaped then return s; end
    return (s:gsub('{(%a+):([^|{}]*)|([^{}]*)}', function(kind, args, fallback)
        local fn = isJa() and J.TOKENS[kind] or nil;
        return fn and fn(args) or fallback;
    end));
end

local function onLine(payload)
    S.typedFallback = nil;
    if S.serverLang == 'ja' then payload = J.unescape(payload); end
    local kind, rest = payload:match('^(%a+)|?(.*)$');
    if kind == 'more' then
        -- in Japanese the server cuts anywhere and drops nothing (a space it cut at starts the next line): joined as
        -- they come; in English the cut was at a space, put back here
        local gap = ' ';
        if S.tight then
            gap = '';
            if S.serverLang ~= 'ja' then rest = J.unescape(rest); end
        end
        rest = J.expand(rest, S.tight);
        if S.continues == 'answer' and S.current then S.current.answer = (S.current.answer or '') .. gap .. rest;
        elseif S.continues == 'answer' and S.result then S.result.text = S.result.text .. gap .. rest;
        elseif S.continues == 'refused' and S.refused then S.refused = S.refused .. gap .. rest; end
        return;
    end
    S.continues, S.tight = nil, nil;
    if kind == 'hello' then
        local version, private = rest:match('^([^|]*)|(%a+)$');
        S.server, S.refused = { version = version }, nil;
        S.status = 'Connected';
        S.serverLang = 'en';            -- a world just started answers in English: tell it again
        if S.lang == 'ja' then S.langToSend = 'ja'; end
        if private == 'private' then ask('state'); end
    elseif kind == 'lang' then
        S.serverLang = rest == 'ja' and 'ja' or 'en';
    elseif kind == 'end' and rest == 'lang' then
        S.status, S.busy = 'Connected', false;     -- (nothing changed but the language: the lists stay)
    elseif kind == 'unknown' and rest == 'lang' then
        -- an older server module: it answers in English, and the window is in Japanese all the same
        S.status, S.busy, S.serverLang = 'Connected', false, 'en';
    elseif kind == 'refused' then
        local _, why = rest:match('^([^|]*)|(.*)$');
        why = why or rest;
        -- (the server may refuse in Japanese before this window told it the language: a player who chose it earlier
        -- in the world's run. English refusals have no %.)
        local escaped = S.serverLang == 'ja' or why:find('%%%x%x') ~= nil;
        if S.serverLang ~= 'ja' and escaped then why = J.unescape(why); end
        S.refused, S.server, S.char = J.expand(why, escaped), nil, nil;
        S.continues, S.tight = 'refused', escaped or nil;
        S.status, S.busy, S.applying, S.current = 'Refused', false, false, nil;
    elseif kind == 'skills' then
        for id, now, cap in rest:gmatch('(%d+)=(%d+)/(%d+)') do
            S.skills[#S.skills + 1] = { id = tonumber(id), now = tonumber(now), cap = tonumber(cap) };
        end
    elseif kind == 'crafts' then
        local common, points = rest:match('^(%d+)/(%d+)');
        if common then S.craftRule = { common = tonumber(common), points = tonumber(points) }; end
        for id, level in rest:gmatch('(%d+)=(%d+)') do S.crafts[tonumber(id)] = tonumber(level); end
    elseif kind == 'ws' then
        for name, on in rest:gmatch('([%u_]+)=(%d)') do S.ws[#S.ws + 1] = { name = name, learned = on == '1' }; end
    elseif kind == 'nation' then
        local n, ranks, points, title, fame = rest:match('^(%d+)|([%d,]+)|(%d+)|(%d+)|(.*)$');
        if n then
            local list = {};
            for v in ranks:gmatch('%d+') do list[#list + 1] = tonumber(v); end
            S.nation = { nation = tonumber(n), ranks = { [0] = list[1], [1] = list[2], [2] = list[3] },
                         points = tonumber(points), title = tonumber(title), fame = {} };
            for key, pts, level in fame:gmatch('(%a+)=(%d+)/(%d+)') do
                S.nation.fame[key] = { points = tonumber(pts), level = tonumber(level) };
            end
        end
    elseif (kind == 'pt' or kind == 'ft' or kind == 'hp' or kind == 'sg' or kind == 'at' or kind == 'as') and S.qAsk then
        local b = S.qAsk.build;
        b[kind] = b[kind] or {};
        for part in rest:gmatch('[^,]+') do
            local k, v = part:match('^([%w_:]+)=(%-?%d+)$');
            if k then b[kind][k] = tonumber(v); else b[kind][part] = true; end
        end
    elseif (kind == 'qs' or kind == 'ms' or kind == 'kis' or kind == 'ti') and S.qAsk then
        local b = S.qAsk.build;
        for part in rest:gmatch('[^,]+') do
            if kind == 'qs' then
                local id, st = part:match('^(%d+)=(%d)$');
                if id then b[tonumber(id)] = tonumber(st); end
            elseif kind == 'ms' then
                local i, done, number, name = part:match('^(%d+):(%d):([^:]*):(.*)$');
                if i then b[tonumber(i)] = { number = number, name = J.expand(name), done = done == '1' }; end
            elseif kind == 'kis' then
                if tonumber(part) then b[tonumber(part)] = true; end
            else
                local cur = part:match('^cur=(%d+)$');
                if cur then b.cur = tonumber(cur); elseif tonumber(part) then b[tonumber(part)] = true; end
            end
        end
    elseif kind == 'eras' then
        S.eraTags = {};
        for tag in rest:gmatch('%u+') do S.eraTags[tag] = true; end
    elseif kind == 'char' then
        S.skills, S.crafts, S.ws = {}, {}, {};
        local name, main, mlvl, sub, slvl, gil, cap = rest:match('^([^|]+)|([^|]+)|(%d+)|([^|]+)|(%d+)|(%d+)|(%d+)$');
        if name then
            S.char = { name = name, main = main, mlvl = tonumber(mlvl), sub = sub, slvl = tonumber(slvl), gil = tonumber(gil), cap = tonumber(cap) };
        end
    elseif kind == 'jobs' then
        S.jobs = {};
        for abbr, level in rest:gmatch('(%u+)=(%d+)') do S.jobs[abbr] = tonumber(level); end
    elseif kind == 'rules' then
        local maxLevel, caps, gilMax = rest:match('^(%d+)|([%d,]+)|(%d+)$');
        if maxLevel then
            local list = {};
            for c in caps:gmatch('%d+') do list[#list + 1] = tonumber(c); end
            S.rules = { maxLevel = tonumber(maxLevel), caps = list, gilMax = tonumber(gilMax) };
        end
    elseif kind == 'move' then
        local bag, id, list = rest:match('^(%d+)|(%d+)|(.*)$');
        for slot, qty in (list or ''):gmatch('(%d+):(%d+)') do
            S.moves[#S.moves + 1] = { bag = tonumber(bag), id = tonumber(id), slot = tonumber(slot), qty = tonumber(qty),
                                      since = os.clock() };
        end
    elseif kind == 'unlocked' then
        local list, sub, era = rest:match('^([^|]*)|(%d)|(.*)$');
        if list then
            S.unlocked, S.era = {}, {};
            for a in list:gmatch('%u+') do S.unlocked[a] = true; end
            for a in era:gmatch('%u+') do S.era[a] = true; end
            S.subjobOn = sub == '1';
        end
    elseif kind == 'done' or kind == 'error' or kind == 'need' then
        opAnswered(kind == 'done', J.expand(rest), kind == 'need');
        S.continues, S.tight = 'answer', S.serverLang == 'ja' or nil;
    elseif kind == 'end' and rest == 'query' then
        S.status, S.busy = 'Connected', false;
        if S.qAsk then S.q[S.qAsk.key] = S.qAsk.build; end
        S.qAsk = nil;
    elseif kind == 'end' then
        S.status, S.busy = 'Connected', false;
        S.q = {};                       -- the lists may have changed: the tab on screen asks again
        -- the boxes show what the server has, or the change waiting for it
        if S.char then
            local g, l = queued('gil'), queued('level');
            S.edit.gil[1] = g and g.value or S.char.gil;
            S.edit.level[1] = l and l.value or S.char.mlvl;
            for _, sk in ipairs(S.skills) do
                local q = queued('skill:' .. sk.id);
                S.edit.skills[sk.id] = { q and q.value or sk.now };
            end
            for id, level in pairs(S.crafts) do
                local q = queued('craft:' .. id);
                S.edit.crafts[id] = { q and q.value or level };
            end
            for key, f in pairs(S.nation and S.nation.fame or {}) do
                local q = queued('fame:' .. key);
                S.edit.fame[key] = { q and q.value or f.level };
            end
        end
        opFinished();
    elseif kind == 'unknown' then
        S.status, S.busy, S.applying, S.current = 'Server module too old', false, false, nil;
        S.refused = 'The server module in your world is older than this add-on. Copy the new server/xifedit.lua into ' ..
            'server/modules/custom/late, then stop the world and PLAY again.';
    end
end

-------------------------------------------------------------------------------- the item catalog
-- Two sources, both on this PC, read once, a slice per frame:
--   * the game's own item data (Ashita's resource manager): name, level, jobs, equipment slots, weapon skill, stack
--     size, Rare / Ex, description;
--   * the world's item list (server/sql/item_basic.sql, next to this Ashita): the auction house category of each
--     item, with the category names from the file's own SET lines (Weapons->Sword, Food->Meals->Sweets, ...).
-- An item the auction house doesn't sell (no category) is placed by what it is: gear by slot, weapons by skill.
-- The server checks again from its own item list before it gives anything.
local FLAG_EX, FLAG_RARE = 0x4000, 0x8000;
local MAX_ID = 65534;

local catalog = {
    items = {}, byId = {},        -- { id, name, lower, stack, rare, ex, level, jobs, slots, skill, ah, serverType, cat }
    nextId = 1, clientDone = false,
    ahNames = {}, ah = {}, sType = {}, serverDone = false, serverFound = false, lines = nil,
    tree = nil,                   -- { { name = 'Weapons', cats = { { key, label, count } }, count }, ... }
    ready = false,
};

-- where the weapon skills and equipment slots go when the auction house has no category for an item
local SKILL_CAT = { [1] = 1, [2] = 2, [3] = 3, [4] = 4, [5] = 5, [6] = 6, [7] = 7, [8] = 8, [9] = 9, [10] = 10,
                    [11] = 11, [12] = 12, [25] = 13, [26] = 13, [27] = 15, [41] = 14, [42] = 14, [45] = 14, [48] = 47 };
local SLOT_CAT = { { 0x0010, 17 }, { 0x0020, 18 }, { 0x0040, 19 }, { 0x0080, 20 }, { 0x0100, 21 }, { 0x0200, 22 },
                   { 0x0400, 23 }, { 0x1800, 24 }, { 0x6000, 25 }, { 0x8000, 26 }, { 0x0008, 15 } };
local OTHER_CAT = 'Others->Not sold at auction';
local GROUP_ORDER = { 'Weapons', 'Armor', 'Scrolls', 'Medicines', 'Furnishing', 'Materials', 'Food', 'Crystals', 'Others' };

local function serverItemFile()
    local ok, base = pcall(function() return AshitaCore:GetInstallPath(); end);
    if not ok or type(base) ~= 'string' or base == '' then return nil; end
    if not base:match('[/\\]$') then base = base .. '\\'; end
    return base .. '..\\server\\sql\\item_basic.sql';
end

local function readClient(n)
    local okR, rm = pcall(function() return AshitaCore:GetResourceManager(); end);
    if not okR or rm == nil then catalog.clientDone = true; return; end
    local last = math.min(catalog.nextId + n - 1, MAX_ID);
    for id = catalog.nextId, last do
        local ok, it = pcall(rm.GetItemById, rm, id);
        if ok and it ~= nil then
            local name = it.Name and it.Name[1];
            if type(name) == 'string' and #name > 1 and name ~= '.' then
                local flags = tonumber(it.Flags) or 0;
                local item = { id = id, name = name, lower = name:lower(), stack = math.max(1, tonumber(it.StackSize) or 1),
                    rare = bit.band(flags, FLAG_RARE) ~= 0, ex = bit.band(flags, FLAG_EX) ~= 0,
                    level = tonumber(it.Level) or 0, jobs = tonumber(it.Jobs) or 0, slots = tonumber(it.Slots) or 0,
                    skill = tonumber(it.Skill) or 0, shield = tonumber(it.ShieldSize) or 0,
                    jaRaw = it.Name[2] };       -- the Japanese name, as the game keeps it (read when shown)
                catalog.items[#catalog.items + 1] = item;
                catalog.byId[id] = item;
            end
        end
    end
    catalog.nextId = last + 1;
    catalog.clientDone = catalog.nextId > MAX_ID;
end

local function readServer(n)
    if catalog.lines == nil then
        local path = serverItemFile();
        local f = path and io.open(path, 'r');
        if not f then catalog.serverDone = true; return; end
        f:close();
        catalog.serverFound, catalog.inAh, catalog.ahIds = true, true, {};
        catalog.lines = io.lines(path);
    end
    for _ = 1, n do
        local row = catalog.lines();
        if row == nil then catalog.serverDone = true; return; end
        -- the auction house categories: the SET lines before @GENERAL_TYPE, named in their comments
        local key, value, label = row:match('^SET @([%w_]+)%s*=%s*(%d+);%s*%-%-%s*(.-)%s*$');
        if key == nil then key, value = row:match('^SET @([%w_]+)%s*=%s*(%d+);'); end
        if key == 'GENERAL_TYPE' then catalog.inAh = false; end
        value = tonumber(value);
        if catalog.inAh and key and label and value and value > 0 and value < 255 and label ~= '(Unused)' then
            catalog.ahNames[value] = label;
            catalog.ahIds[key] = value;
        end
        local id, stype, ah = row:match("^INSERT INTO `item_basic` VALUES %((%d+),%d+,'[^']*','[^']*','[^']*',@([%w_]+),.*,@([%w_]+),%d+%);");
        if id then
            catalog.ah[tonumber(id)], catalog.sType[tonumber(id)] = ah, stype;
        end
    end
end

-- the category of an item: the auction house's, or one from what it is
local function categorize(it, ahIds)
    local ahKey = catalog.ah[it.id];
    local cat = ahKey and ahIds[ahKey];
    if cat and catalog.ahNames[cat] then return catalog.ahNames[cat]; end
    if it.slots ~= 0 then
        if bit.band(it.slots, 0x0007) ~= 0 then
            if bit.band(it.slots, 0x0003) == 0x0002 and it.shield > 0 then return catalog.ahNames[16] or 'Armor->Shield'; end
            if bit.band(it.slots, 0x0003) == 0x0002 and it.skill == 0 then return catalog.ahNames[62] or 'Weapons->Ammo&Misc->Grips'; end
            local c = SKILL_CAT[it.skill];
            if c and catalog.ahNames[c] then return catalog.ahNames[c]; end
        end
        for _, sc in ipairs(SLOT_CAT) do
            if bit.band(it.slots, sc[1]) ~= 0 and catalog.ahNames[sc[2]] then return catalog.ahNames[sc[2]]; end
        end
    end
    return OTHER_CAT;
end

local function finish()
    local ahIds = catalog.ahIds or {};
    if not catalog.serverFound then          -- no server file: gear by slot and skill still works, with these names
        local names = { [1] = 'Weapons->H2H', [2] = 'Weapons->Dagger', [3] = 'Weapons->Sword', [4] = 'Weapons->Greatsword',
            [5] = 'Weapons->Axe', [6] = 'Weapons->Greataxe', [7] = 'Weapons->Scythe', [8] = 'Weapons->Polearm',
            [9] = 'Weapons->Katana', [10] = 'Weapons->Greatkatana', [11] = 'Weapons->Club', [12] = 'Weapons->Staff',
            [13] = 'Weapons->Bow', [14] = 'Weapons->Instruments', [15] = 'Weapons->Ammo&Misc->Ammunition',
            [16] = 'Armor->Shield', [17] = 'Armor->Head', [18] = 'Armor->Body', [19] = 'Armor->Hands', [20] = 'Armor->Legs',
            [21] = 'Armor->Feet', [22] = 'Armor->Neck', [23] = 'Armor->Waist', [24] = 'Armor->Earrings',
            [25] = 'Armor->Rings', [26] = 'Armor->Back', [47] = 'Weapons->Ammo&Misc->Fishing Gear',
            [62] = 'Weapons->Ammo&Misc->Grips' };
        for k, v in pairs(names) do catalog.ahNames[k] = v; end
    end

    local groups, byName = {}, {};
    for _, it in ipairs(catalog.items) do
        it.cat = categorize(it, ahIds);
        it.serverType = catalog.sType[it.id];
        local top, rest = it.cat:match('^([^-]+)%->(.+)$');
        top = top or it.cat;
        local g = byName[top];
        if g == nil then
            g = { name = top, cats = {}, byKey = {}, count = 0 };
            byName[top] = g;
            groups[#groups + 1] = g;
        end
        g.count = g.count + 1;
        if rest then
            local c = g.byKey[it.cat];
            if c == nil then
                c = { key = it.cat, label = rest:gsub('%->', ': '):gsub('&', ' & '), count = 0 };
                g.byKey[it.cat] = c;
                g.cats[#g.cats + 1] = c;
            end
            c.count = c.count + 1;
        end
    end
    local rank = {};
    for i, name in ipairs(GROUP_ORDER) do rank[name] = i; end
    table.sort(groups, function(a, b) return (rank[a.name] or 99) < (rank[b.name] or 99) or
        ((rank[a.name] or 99) == (rank[b.name] or 99) and a.name < b.name); end);
    for _, g in ipairs(groups) do
        table.sort(g.cats, function(a, b) return a.label < b.label; end);
    end
    catalog.tree = groups;
    catalog.ready = true;
end

-- a slice of the work per frame; returns how far along it is (0..100)
local function buildCatalog()
    if catalog.ready then return 100; end
    if not catalog.clientDone then readClient(3000); end
    if not catalog.serverDone then readServer(2500); end
    if catalog.clientDone and catalog.serverDone then finish(); return 100; end
    return math.floor(math.min(catalog.nextId / MAX_ID, 1) * 90);
end

-- why an item can't be given (nil = it can); as the server checks it
local function blocked(it, maxLevel)
    if it.id == 65535 or it.serverType == 'CURRENCY_TYPE' then return 'currency'; end
    if it.serverType == 'LINKSHELL_TYPE' or (it.id >= 513 and it.id <= 515) then return 'made in the game'; end
    if maxLevel and it.level > maxLevel then return 'above level ' .. maxLevel; end
    if catalog.serverFound and catalog.sType[it.id] == nil then return 'not in this world'; end
    return nil;
end

-- a catalog item's Japanese name (nil when the game has none)
function J.catalogJa(it)
    if it.ja == nil then
        local name = J.gameText(it.jaRaw);
        it.ja = J.usable(name) and name or false;
    end
    return it.ja or nil;
end

-- the name an item is shown by: the game's Japanese one in Japanese, else its English one
function J.itemShown(it)
    return isJa() and J.catalogJa(it) or it.name;
end

-- the auction house's category names (item_basic.sql's "Weapons->Sword"), each part in the Japanese menu's words
J.AH_JA = {
    ['Weapons'] = '武器', ['H2h'] = '格闘', ['H2H'] = '格闘', ['Dagger'] = '短剣', ['Sword'] = '片手剣',
    ['Greatsword'] = '両手剣', ['Axe'] = '片手斧', ['Greataxe'] = '両手斧', ['Scythe'] = '両手鎌', ['Polearm'] = '両手槍',
    ['Katana'] = '片手刀', ['Greatkatana'] = '両手刀', ['Club'] = '片手棍', ['Staff'] = '両手棍', ['Bow'] = '弓術・射撃',
    ['Instruments'] = '楽器', ['Ammo&Misc'] = '矢弾・その他', ['Ammunition'] = '矢・弾', ['Fishing Gear'] = '釣り具',
    ['Pet Items'] = '獣の餌', ['Grips'] = 'グリップ', ['Armor'] = '防具', ['Shield'] = '盾', ['Head'] = '頭', ['Body'] = '胴',
    ['Hands'] = '両手', ['Legs'] = '両脚', ['Feet'] = '両足', ['Neck'] = '首', ['Waist'] = '腰', ['Earrings'] = '耳',
    ['Rings'] = '指', ['Back'] = '背', ['Scrolls'] = '魔法スクロール', ['White Magic'] = '白魔法', ['Black Magic'] = '黒魔法',
    ['Summoning'] = '召喚魔法', ['Ninjutsu'] = '忍術', ['Songs'] = '歌', ['Geomancy'] = '風水魔法', ['Dice'] = 'ダイス',
    ['Medicines'] = '薬品', ['Furnishing'] = '調度品', ['Crystals'] = 'クリスタル', ['Materials'] = '素材',
    ['Smithing'] = '金属材', ['Goldsmithing'] = '貴金属材', ['Clothcraft'] = '布材', ['Leathercraft'] = '皮革材',
    ['Bonecraft'] = '骨材', ['Woodworking'] = '木材', ['Alchemy'] = '錬金術材', ['Alchemy 2'] = '錬金術材2', ['Food'] = '食品',
    ['Fish'] = '水産物', ['Meals'] = '料理', ['Meat&Eggs'] = '肉・卵料理', ['Seafood'] = '魚介料理', ['Vegetables'] = '野菜料理',
    ['Soups'] = 'スープ類', ['Breads&Rice'] = '穀物料理', ['Sweets'] = 'スィーツ', ['Drinks'] = 'ドリンク',
    ['Ingredients'] = '食材', ['Others'] = 'その他', ['Cards'] = 'カード', ['Cursed Items'] = '呪物', ['Misc.'] = '雑貨',
    ['Misc.2'] = '雑貨2', ['Misc.3'] = '雑貨3', ['Ninja Tools'] = '忍具', ['Beast-made'] = '獣人製品',
    ['Automaton'] = 'からくり部品', ['Not sold at auction'] = '競売に出ない品',
};

-- a category's label: "Ammo & Misc: Fishing Gear" / "矢弾・その他：釣り具" (key: the English "Weapons->Ammo&Misc->...")
function J.ahLabel(key, english)
    if not isJa() then return english; end
    local parts = {};
    for part in key:gmatch('[^>]+') do
        part = part:gsub('%-$', '');
        parts[#parts + 1] = J.AH_JA[part] or part;
    end
    table.remove(parts, 1);              -- (the group the category is in)
    return table.concat(parts, '：');
end

function J.ahGroup(name)
    return G(name, J.AH_JA[name] or name);
end

local JOB_ORDER = { 'WAR', 'MNK', 'WHM', 'BLM', 'RDM', 'THF', 'PLD', 'DRK', 'BST', 'BRD', 'RNG', 'SAM', 'NIN', 'DRG',
                    'SMN', 'BLU', 'COR', 'PUP', 'DNC', 'SCH', 'GEO', 'RUN' };
local ALL_JOBS = 0;
for i = 1, #JOB_ORDER do ALL_JOBS = bit.bor(ALL_JOBS, bit.lshift(1, i)); end
-- the jobs in Japanese (i18n.JOB_NAMES_JA / JOB_SHORT_JA): 戦士, and the one-character form players write (戦)
J.JOB_NAMES_JA = { '戦士', 'モンク', '白魔道士', '黒魔道士', '赤魔道士', 'シーフ', 'ナイト', '暗黒騎士', '獣使い',
    '吟遊詩人', '狩人', '侍', '忍者', '竜騎士', '召喚士', '青魔道士', 'コルセア', 'からくり士', '踊り子', '学者', '風水士',
    '魔導剣士' };
J.JOB_SHORT_JA = { '戦', 'モ', '白', '黒', '赤', 'シ', 'ナ', '暗', '獣', '詩', '狩', '侍', '忍', '竜', '召', '青', 'コ',
    'か', '踊', '学', '風', '剣' };
J.JOB_INDEX = {};
for i, abbr in ipairs(JOB_ORDER) do J.JOB_INDEX[abbr] = i; end

-- a job by its abbreviation: BLM in English, 黒 in Japanese
function J.jobShort(abbr)
    local i = J.JOB_INDEX[abbr];
    return G(abbr, i and J.JOB_SHORT_JA[i] or abbr);
end

-- a job's full name in Japanese (黒魔道士), its abbreviation in English
function J.jobLong(abbr)
    local i = J.JOB_INDEX[abbr];
    return G(abbr, i and J.JOB_NAMES_JA[i] or abbr);
end

local function jobsText(mask)
    if mask == 0 then return ''; end
    if bit.band(mask, ALL_JOBS) == ALL_JOBS then return 'All jobs'; end
    local t = {};
    for i, abbr in ipairs(JOB_ORDER) do
        if bit.band(mask, bit.lshift(1, i)) ~= 0 then t[#t + 1] = G(abbr, J.JOB_SHORT_JA[i]); end
    end
    if #t > 6 then return #t .. ' jobs'; end
    return table.concat(t, ' ');
end

-- the items that pass the filters, sorted; cached until a filter changes
local filtered = { key = nil, list = {} };

local function filterItems(f, maxLevel)
    local key = table.concat({ f.cat or '', f.group or '', f.text, f.job, f.maxLvl, tostring(f.hideRare), tostring(f.hideEx),
                               tostring(f.giveable), f.sort, S.lang }, '|');
    if filtered.key == key then return filtered.list; end
    local ja = isJa();
    local words = {};
    for w in (ja and J.fold(f.text) or f.text:lower()):gmatch('%S+') do words[#words + 1] = w; end
    local jobBit = f.job > 0 and bit.lshift(1, f.job) or 0;
    local list = {};
    for _, it in ipairs(catalog.items) do
        local ok = true;
        if f.cat and it.cat ~= f.cat then ok = false;
        elseif f.group and not (it.cat == f.group or it.cat:sub(1, #f.group + 2) == f.group .. '->') then ok = false; end
        if ok and jobBit ~= 0 and it.jobs ~= 0 and bit.band(it.jobs, jobBit) == 0 then ok = false; end  -- (gear only)
        if ok and f.maxLvl > 0 and it.level > f.maxLvl then ok = false; end
        if ok and f.hideRare and it.rare then ok = false; end
        if ok and f.hideEx and it.ex then ok = false; end
        if ok and f.giveable and blocked(it, maxLevel) then ok = false; end
        if ok then
            -- (in Japanese a word may match the Japanese name or the English one)
            if ja and #words > 0 and it.foldJa == nil then it.foldJa = J.fold(J.catalogJa(it) or ''); end
            local jaName = ja and it.foldJa or nil;
            for _, w in ipairs(words) do
                if not it.lower:find(w, 1, true) and not (jaName and jaName:find(w, 1, true)) then ok = false; break; end
            end
        end
        if ok then list[#list + 1] = it; end
    end
    -- sorted by the name shown
    local function shown(it)
        if not ja then return it.lower; end
        if it.sortJa == nil then it.sortJa = J.fold(J.itemShown(it)); end
        return it.sortJa;
    end
    if f.sort == 'level' then
        table.sort(list, function(a, b) return a.level < b.level or (a.level == b.level and shown(a) < shown(b)); end);
    else
        table.sort(list, function(a, b) return shown(a) < shown(b); end);
    end
    filtered.key, filtered.list = key, list;
    return list;
end

-- an item's name: from the catalog once it is built, else straight from the game's item data
local function itemName(id)
    if isJa() then
        local ja = catalog.byId[id] and J.catalogJa(catalog.byId[id]) or J.itemJa(id);
        if ja then return ja; end
    end
    if catalog.byId[id] then return catalog.byId[id].name; end
    local ok, name = pcall(function()
        local it = AshitaCore:GetResourceManager():GetItemById(id);
        return it and it.Name and it.Name[1];
    end);
    return ok and type(name) == 'string' and name ~= '' and name or ('item ' .. id);
end

local function itemDescription(id)
    if isJa() then
        local okJ, ja = pcall(function()
            local it = AshitaCore:GetResourceManager():GetItemById(id);
            return it and it.Description and it.Description[2];
        end);
        ja = okJ and J.gameText(ja) or nil;
        if ja and ja ~= '' then return ja; end
    end
    local ok, text = pcall(function()
        local it = AshitaCore:GetResourceManager():GetItemById(id);
        return it and it.Description and it.Description[1];
    end);
    return ok and type(text) == 'string' and text or nil;
end

-------------------------------------------------------------------------------- the look: the desktop app's
local function hex(h, a)
    return { tonumber(h:sub(2, 3), 16) / 255, tonumber(h:sub(4, 5), 16) / 255, tonumber(h:sub(6, 7), 16) / 255, a or 1.0 };
end

local C = {
    bg = hex('#12151c'), panel = hex('#1a1f29'), panel2 = hex('#222836'), line = hex('#2e3547'), text = hex('#e6e8ee'),
    muted = hex('#8d95a8'), accent = hex('#d6b45c'), accent2 = hex('#6fa8dc'), ok = hex('#6cc08b'), warn = hex('#e2a74e'),
    bad = hex('#e06666'), auto = hex('#9b8cf0'), hover = hex('#2b3346'), none = { 0, 0, 0, 0 },
    primary = hex('#5a4a1e'), primaryText = hex('#fff3cf'), dangerText = hex('#ffb3b3'), dangerLine = hex('#6b3036'),
    okLine = hex('#2f6b47'), badLine = hex('#7a3434'), tagBg = hex('#2b3346'), mainBg = hex('#4a3d16'),
    subBg = hex('#1f3550'), pendBg = hex('#3a2f5c'), pendText = hex('#cfc4ff'), rowPend = hex('#241f36'),
};

local WINDOW_COLORS = {
    { 'ImGuiCol_WindowBg', C.bg }, { 'ImGuiCol_ChildBg', C.none }, { 'ImGuiCol_PopupBg', C.panel },
    { 'ImGuiCol_Border', C.line }, { 'ImGuiCol_Text', C.text }, { 'ImGuiCol_TextDisabled', C.muted },
    { 'ImGuiCol_TitleBg', C.panel }, { 'ImGuiCol_TitleBgActive', C.panel }, { 'ImGuiCol_TitleBgCollapsed', C.panel },
    { 'ImGuiCol_FrameBg', C.panel2 }, { 'ImGuiCol_FrameBgHovered', C.hover }, { 'ImGuiCol_FrameBgActive', C.hover },
    { 'ImGuiCol_Button', C.panel2 }, { 'ImGuiCol_ButtonHovered', C.hover }, { 'ImGuiCol_ButtonActive', C.line },
    { 'ImGuiCol_Header', C.panel2 }, { 'ImGuiCol_HeaderHovered', C.hover }, { 'ImGuiCol_HeaderActive', C.line },
    { 'ImGuiCol_Separator', C.line }, { 'ImGuiCol_CheckMark', C.accent }, { 'ImGuiCol_SliderGrab', C.accent },
    { 'ImGuiCol_ScrollbarBg', C.none }, { 'ImGuiCol_ScrollbarGrab', C.line }, { 'ImGuiCol_ScrollbarGrabHovered', C.muted },
    { 'ImGuiCol_ResizeGrip', C.line }, { 'ImGuiCol_ResizeGripHovered', C.accent2 }, { 'ImGuiCol_ResizeGripActive', C.accent2 },
    { 'ImGuiCol_TableHeaderBg', C.none }, { 'ImGuiCol_TableBorderStrong', C.line }, { 'ImGuiCol_TableBorderLight', C.line },
    { 'ImGuiCol_TableRowBg', C.none }, { 'ImGuiCol_TableRowBgAlt', C.none },
};
local WINDOW_VARS = {
    { 'ImGuiStyleVar_WindowRounding', 10 }, { 'ImGuiStyleVar_ChildRounding', 10 }, { 'ImGuiStyleVar_FrameRounding', 6 },
    { 'ImGuiStyleVar_WindowPadding', { 14, 12 } }, { 'ImGuiStyleVar_FramePadding', { 9, 5 } },
    { 'ImGuiStyleVar_ItemSpacing', { 8, 7 } }, { 'ImGuiStyleVar_FrameBorderSize', 1 }, { 'ImGuiStyleVar_ChildBorderSize', 1 },
    { 'ImGuiStyleVar_WindowBorderSize', 1 }, { 'ImGuiStyleVar_CellPadding', { 8, 6 } },
    { 'ImGuiStyleVar_ScrollbarRounding', 6 }, { 'ImGuiStyleVar_GrabRounding', 6 },
};

-- Pushes what this ImGui has (a constant it lacks is skipped) and returns what to pop.
local function push(colors, vars)
    local n = { c = 0, v = 0 };
    for _, item in ipairs(colors or {}) do
        local id = rawget(_G, item[1]);
        if id ~= nil and pcall(imgui.PushStyleColor, id, item[2]) then n.c = n.c + 1; end
    end
    for _, item in ipairs(vars or {}) do
        local id = rawget(_G, item[1]);
        if id ~= nil and pcall(imgui.PushStyleVar, id, item[2]) then n.v = n.v + 1; end
    end
    return n;
end

local function pop(n)
    if n.v > 0 then imgui.PopStyleVar(n.v); end
    if n.c > 0 then imgui.PopStyleColor(n.c); end
end

-- Runs fn with colours and spacing pushed; they are popped again even if fn fails (ImGui's stacks must stay
-- balanced, or Ashita unloads the add-on), and the error goes on up.
local function styled(colors, vars, fn, ...)
    local n = push(colors, vars);
    local ok, err = pcall(fn, ...);
    pop(n);
    if not ok then error(err, 0); end
    return err;
end

-- Text that is shown as it is (Ashita reads the text of Text as a format: a % would be one)
local function txt(s, color)
    s = tostring(s or ''):gsub('%%', '%%%%');
    if color then imgui.TextColored(color, s); else imgui.Text(s); end
end

local function wrapped(s, color)
    s = tostring(s or ''):gsub('%%', '%%%%');
    styled(color and { { 'ImGuiCol_Text', color } } or {}, {}, function() imgui.TextWrapped(s); end);
end

local function same(x)
    if x == 0 then imgui.SameLine(0, 0); elseif x then imgui.SameLine(x); else imgui.SameLine(); end
end

local function fontScale(f)
    pcall(imgui.SetWindowFontScale, f);
end

local function avail()
    local a, b = imgui.GetContentRegionAvail();
    if type(a) == 'table' then return tonumber(a[1] or a.x) or 400, tonumber(a[2] or a.y) or 300; end
    return tonumber(a) or 400, tonumber(b) or 300;
end

local CHILD_BORDERS = rawget(_G, 'ImGuiChildFlags_Borders') or rawget(_G, 'ImGuiChildFlags_Border') or 1;
local CHILD_FIT = rawget(_G, 'ImGuiChildFlags_AutoResizeY');    -- a child as tall as what is in it (newer ImGui)

-- Sizes from the font the game draws with (it is bigger than ImGui's own, and the player may scale it):
-- nothing below is a fixed pixel width that text has to fit into.
local PAD_X, GAP = 9, 8                                          -- FramePadding x and ItemSpacing x, as pushed

local function textW(s)
    s = tostring(s or ''):gsub('##.*$', '');
    local ok, a = pcall(imgui.CalcTextSize, s);
    if ok then
        if type(a) == 'table' then a = a[1] or a.x; end
        if tonumber(a) then return tonumber(a); end
    end
    return #s * 8;
end

local function frameH()
    local ok, h = pcall(imgui.GetFrameHeight);
    return ok and tonumber(h) or 26;
end

local function buttonW(label)
    return textW(label) + 2 * PAD_X;
end

local function checkboxW(label)
    return frameH() + 4 + textW(label);
end

local function cursorX()
    local ok, x = pcall(imgui.GetCursorPosX);
    return ok and tonumber(x) or 0;
end

-- Puts the next thing on this line if it fits, else on the next: call it with the thing's width before drawing it.
local row = { w = 0, used = 0 };
local function flowStart()
    row.w, row.used = avail(), 0;
end

local function flow(width)
    if row.used > 0 and row.used + GAP + width <= row.w then
        imgui.SameLine();
        row.used = row.used + GAP + width;
    else
        row.used = width;
    end
end

-- the next thing at the right edge of the line (width: its width), on the same line
local function atRight(x0, w, width)
    imgui.SameLine(math.max(cursorX(), x0 + w - width));
end

-- a child region; EndChild always runs. h = 0 with fit: as tall as its contents.
local function region(id, w, h, border, fn, fit)
    local flags = border and CHILD_BORDERS or 0;
    if fit and CHILD_FIT then flags = bit.bor(flags, CHILD_FIT); h = 0; end
    local shown = imgui.BeginChild(id, { w, h }, flags);
    local ok, err = true, nil;
    if shown then ok, err = pcall(fn); end
    imgui.EndChild();
    if not ok then error(err, 0); end
end

local uid = 0;
local function nextId()
    uid = uid + 1;
    return uid;
end

-- a pill or tag: a little framed label (a button that does nothing)
local function chip(label, bg, fg, border, round)
    styled({ { 'ImGuiCol_Button', bg }, { 'ImGuiCol_ButtonHovered', bg }, { 'ImGuiCol_ButtonActive', bg },
             { 'ImGuiCol_Text', fg }, { 'ImGuiCol_Border', border or bg } },
           { { 'ImGuiStyleVar_FrameRounding', round or 4 }, { 'ImGuiStyleVar_FramePadding', { 7, 2 } } }, function()
        imgui.SmallButton(label .. '##chip' .. nextId());
    end);
end

local function pill(label, kind)
    local fg = ({ ok = C.ok, bad = C.bad, warn = C.warn })[kind] or C.text;
    local line = ({ ok = C.okLine, bad = C.badLine, warn = hex('#7a5a2a') })[kind] or C.line;
    chip(label, C.panel2, fg, line, 10);
end

local function tag(label, kind)
    local bg, fg = C.tagBg, C.muted;
    if kind == 'main' then bg, fg = C.mainBg, C.accent;
    elseif kind == 'sub' then bg, fg = C.subBg, C.accent2;
    elseif kind == 'pend' then bg, fg = C.pendBg, C.pendText; end
    chip(label, bg, fg, bg, 4);
end

local function button(label, kind, size)
    local colors = {};
    if kind == 'primary' then
        colors = { { 'ImGuiCol_Button', C.primary }, { 'ImGuiCol_ButtonHovered', hex('#6b5a26') },
                   { 'ImGuiCol_ButtonActive', hex('#7a6830') }, { 'ImGuiCol_Border', C.accent }, { 'ImGuiCol_Text', C.primaryText } };
    elseif kind == 'danger' then
        colors = { { 'ImGuiCol_Border', C.dangerLine }, { 'ImGuiCol_Text', C.dangerText } };
    elseif kind == 'ghost' then
        colors = { { 'ImGuiCol_Button', C.none } };
    elseif kind == 'on' then
        colors = { { 'ImGuiCol_Button', C.mainBg }, { 'ImGuiCol_Border', C.accent }, { 'ImGuiCol_Text', C.accent } };
    elseif kind == 'pend' then
        colors = { { 'ImGuiCol_Button', C.pendBg }, { 'ImGuiCol_Border', C.auto }, { 'ImGuiCol_Text', C.pendText } };
    end
    return styled(colors, {}, function()
        if size then return imgui.Button(label, size); end
        return imgui.Button(label);
    end);
end

local function disabledButton(label, size)
    styled({ { 'ImGuiCol_Button', C.panel2 }, { 'ImGuiCol_ButtonHovered', C.panel2 }, { 'ImGuiCol_ButtonActive', C.panel2 },
             { 'ImGuiCol_Text', C.muted } }, {}, function()
        if size then imgui.Button(label, size); else imgui.Button(label); end
    end);
end

local function heading(s)        -- the app's h2
    fontScale(1.15);
    txt(s);
    fontScale(1.0);
end

local function subheading(s)     -- the app's h3: small capitals, muted
    txt(s:upper(), C.muted);
end

-- a card: the app's .card, a framed box a shade lighter than the panel, as tall as what is in it
-- (lines: how many lines of controls to make room for where this ImGui can't size it by itself)
local function card(id, lines, fn)
    styled({ { 'ImGuiCol_ChildBg', C.panel2 } }, {}, function()
        region(id, 0, lines * (frameH() + 7) + 24, true, fn, true);
    end);
end

-------------------------------------------------------------------------------- the tabs
local JOB_NAMES = {
    { 'WAR', 'Warrior' }, { 'MNK', 'Monk' }, { 'WHM', 'White Mage' }, { 'BLM', 'Black Mage' }, { 'RDM', 'Red Mage' },
    { 'THF', 'Thief' }, { 'PLD', 'Paladin' }, { 'DRK', 'Dark Knight' }, { 'BST', 'Beastmaster' }, { 'BRD', 'Bard' },
    { 'RNG', 'Ranger' }, { 'SAM', 'Samurai' }, { 'NIN', 'Ninja' }, { 'DRG', 'Dragoon' }, { 'SMN', 'Summoner' },
    { 'BLU', 'Blue Mage' }, { 'COR', 'Corsair' }, { 'PUP', 'Puppetmaster' }, { 'DNC', 'Dancer' }, { 'SCH', 'Scholar' },
    { 'GEO', 'Geomancer' }, { 'RUN', 'Rune Fencer' },
};

-- unlocked jobs and the era's jobs, as the server sent them (an older server sends neither: levels stand in)
local function hasJob(abbr)
    if S.unlocked then return S.unlocked[abbr] == true; end
    return (S.jobs[abbr] or 0) > 0;
end

local function inEra(abbr)
    return S.era == nil or S.era[abbr] == true;
end

local function capFor(level)
    for _, step in ipairs(S.rules.caps) do
        if step >= level then return step; end
    end
    return S.rules.maxLevel;
end

local function jobsTab()
    local c, r = S.char, S.rules;
    heading('Jobs');
    local capOp = queued('cap');
    card('##xifedit_capcard', 4, function()
        flowStart();
        flow(textW('Level cap ' .. c.cap) + GAP);
        txt('Level cap');
        same();
        txt(tostring(c.cap), C.accent);
        for _, step in ipairs(r.caps) do
            flow(buttonW(tostring(step)));
            local kind = (capOp and capOp.value == step) and 'pend' or (step == c.cap and 'on' or nil);
            if button(tostring(step) .. '##xifedit_cap' .. step, kind) then
                if step == c.cap then
                    unqueue('cap');
                else
                    local lines = {};
                    if step > c.cap then
                        lines[1] = 'Limit Break quests up to ' .. step .. ' flagged complete.';
                    else
                        lines[1] = 'Limit Break quests above ' .. step .. ' taken back.';
                        if c.mlvl > step then
                            lines[2] = J.jobLong(c.main) .. ' lowered ' .. c.mlvl .. ' -> ' .. step .. '.';
                        end
                    end
                    enqueue({ key = 'cap', value = step, action = 'cap ' .. step,
                              title = 'Level cap ' .. c.cap .. ' -> ' .. step,
                              auto = lines });
                end
            end
        end
        wrapped('Raising a level past the cap does the Limit Break quests for you. Raising the cap itself needs a job ' ..
            'at the old cap first, as in the game. Experience inside the level resets to 0 when a level changes. Only ' ..
            "the main job's level changes here: make another job the main job (below) to edit its level.", C.muted);
    end);

    local subOp = queued('subjob');
    card('##xifedit_subcard', 2, function()
        local x0, w = cursorX(), avail();
        txt('Support jobs');
        same();
        if S.subjobOn then
            tag('unlocked', 'sub');
        else
            txt('locked', C.muted);
            if subOp then same(); tag('pending', 'pend'); end
            local unlock = 'Unlock';
            atRight(x0, w, buttonW(unlock));
            if button(unlock .. '##xifedit_subjob', subOp and 'pend' or nil) then
                if subOp then
                    unqueue('subjob');
                else
                    enqueue({ key = 'subjob', action = 'subjob', title = 'Unlock support jobs',
                              auto = { 'The support job quest of your nation flagged complete.' },
                              note = 'Needs a job at level 18 first, as in the game.' });
                end
            end
        end
    end);

    local flags = bit.bor(rawget(_G, 'ImGuiTableFlags_RowBg') or 0, rawget(_G, 'ImGuiTableFlags_BordersInnerH') or 0,
                          rawget(_G, 'ImGuiTableFlags_SizingStretchProp') or 0);
    local mainL, supL, eraL = 'Main', 'Support', 'not in this era';
    local actW = math.max(buttonW(mainL) + GAP + buttonW(supL), textW(eraL));
    if imgui.BeginTable('##xifedit_jobs', 3, flags) then
        local ok, err = pcall(function()
            imgui.TableSetupColumn('JOB', rawget(_G, 'ImGuiTableColumnFlags_WidthStretch') or 0);
            imgui.TableSetupColumn('LEVEL', rawget(_G, 'ImGuiTableColumnFlags_WidthFixed') or 0, 160);
            imgui.TableSetupColumn('SET', rawget(_G, 'ImGuiTableColumnFlags_WidthFixed') or 0, actW);
            imgui.TableNextRow();
            imgui.TableNextColumn(); subheading('Job');
            imgui.TableNextColumn(); subheading('Level');
            imgui.TableNextColumn(); subheading('Set as');
            local levelOp, mainOp, supOp = queued('level'), queued('main'), queued('sub');
            for ji, j in ipairs(JOB_NAMES) do
                local abbr, name = j[1], G(j[2], J.JOB_NAMES_JA[ji]);
                local level = S.jobs[abbr] or 0;
                local isMain, isSub = abbr == c.main, abbr == c.sub;
                local has, era = hasJob(abbr), inEra(abbr);
                local unlockOp = queued('unlock:' .. abbr);
                imgui.TableNextRow();
                imgui.TableNextColumn();
                local dim = not has and not isMain;
                txt(G(abbr, name), dim and C.muted or C.text); same(); txt(G(name, abbr), C.muted);
                if isMain then same(); tag('main', 'main'); end
                if isSub then same(); tag('support', 'sub'); end
                if (isMain and levelOp) or unlockOp or (mainOp and mainOp.value == abbr)
                    or (supOp and (supOp.value == abbr or (isSub and supOp.value == 'none'))) then
                    same(); tag('pending', 'pend');
                end
                imgui.TableNextColumn();
                if isMain then
                    imgui.PushItemWidth(150);
                    if imgui.InputInt('##xifedit_level', S.edit.level, 1, 5) then
                        local l = math.max(1, math.min(r.maxLevel, S.edit.level[1]));
                        S.edit.level[1] = l;
                        if l == c.mlvl then
                            unqueue('level');
                        else
                            local lines = {};
                            if l > c.cap then
                                lines[1] = 'Limit Break quests flagged complete (level cap ' .. c.cap .. ' -> ' .. capFor(l) .. ').';
                            end
                            enqueue({ key = 'level', value = l, action = 'level ' .. l,
                                      title = J.jobLong(c.main) .. ' -> level ' .. l,
                                      auto = lines,
                                      note = 'Experience in the level resets to 0.' });
                        end
                    end
                    imgui.PopItemWidth();
                else
                    txt(level > 0 and tostring(level) or '-', C.muted);
                end

                imgui.TableNextColumn();
                if not era then
                    txt(eraL, C.muted);
                elseif not has then
                    if button('Unlock##xifedit_unl' .. abbr, unlockOp and 'pend' or nil) then
                        if unlockOp then
                            unqueue('unlock:' .. abbr);
                        else
                            enqueue({ key = 'unlock:' .. abbr, action = 'unlock ' .. abbr,
                                      title = 'Unlock ' .. abbr .. ' (' .. name .. ')',
                                      auto = { 'Its quest flagged complete; its gesture key item and title given.' },
                                      note = 'An advanced job needs another job at level 30 first, as in the game.' });
                        end
                    end
                else
                    local mainPend = mainOp and mainOp.value == abbr;
                    if button(mainL .. '##xifedit_main' .. abbr, isMain and 'on' or (mainPend and 'pend' or nil)) then
                        if isMain or mainPend then
                            unqueue('main');
                        else
                            enqueue({ key = 'main', value = abbr, action = 'main ' .. abbr,
                                      title = 'Main job ' .. J.jobLong(c.main) .. ' -> ' .. J.jobLong(abbr),
                                      auto = isSub and { 'Support job cleared: ' .. J.jobLong(abbr) .. ' was it.' } or nil });
                        end
                    end
                    same();
                    local subPend = supOp and supOp.value == abbr;
                    local offPend = isSub and supOp and supOp.value == 'none';
                    if isMain then
                        disabledButton(supL .. '##xifedit_sup' .. abbr);
                    elseif button(supL .. '##xifedit_sup' .. abbr,
                            (subPend or offPend) and 'pend' or (isSub and 'on' or nil)) then
                        if subPend or offPend then
                            unqueue('sub');
                        elseif isSub then
                            enqueue({ key = 'sub', value = 'none', action = 'sub none',
                                      title = 'Remove the support job ' .. J.jobLong(abbr) });
                        else
                            enqueue({ key = 'sub', value = abbr, action = 'sub ' .. abbr,
                                      title = 'Support job ' .. J.jobLong(c.sub) .. ' -> ' .. J.jobLong(abbr),
                                      auto = (not S.subjobOn) and { 'Support jobs unlocked first.' } or nil });
                        end
                    end
                end
            end
        end);
        imgui.EndTable();
        if not ok then error(err, 0); end
    end
    imgui.Spacing();
    wrapped('Main and Support change jobs right where you stand, as a Mog House would; a job not unlocked yet is ' ..
        'unlocked first. Locking a job again, and the levels of jobs other than the main one, change only with the world ' ..
        'stopped: use the desktop app for those.', C.muted);
end

local SHOW_MOST = 250;

local function categoriesPane()
    local f = S.filter;
    local all = f.cat == nil and f.group == nil;
    if imgui.Selectable(string.format('All items  (%s)##xifedit_all',
            comma(#catalog.items)), all) then
        f.cat, f.group = nil, nil;
    end
    for _, g in ipairs(catalog.tree) do
        local open = S.openGroups[g.name];
        local label = string.format('%s %s  (%s)##xifedit_grp_%s', (#g.cats > 0) and (open and 'v' or '>') or ' ',
            J.ahGroup(g.name), comma(g.count), g.name);
        if imgui.Selectable(label, f.group == g.name and f.cat == nil) then
            f.group, f.cat = g.name, nil;
            S.openGroups[g.name] = not open;
        end
        if open and #g.cats > 0 then
            for _, cat in ipairs(g.cats) do
                if imgui.Selectable(string.format('      %s  (%s)##xifedit_cat_%s', J.ahLabel(cat.key, cat.label),
                        comma(cat.count), cat.key), f.cat == cat.key) then
                    f.cat, f.group = cat.key, nil;
                end
            end
        end
    end
end

local function resultsPane(list, maxLevel)
    local shown = math.min(#list, SHOW_MOST);
    wrapped(string.format('%s item%s%s', comma(#list), #list == 1 and '' or 's', #list > SHOW_MOST and
        string.format(' - the first %d shown; narrow it down with the filters', SHOW_MOST) or ''), C.muted);
    if #list == 0 then
        wrapped('Nothing matches. Try another category, or clear a filter.', C.muted);
        return;
    end
    imgui.Separator();
    local addL = 'Add';
    for i = 1, shown do
        local it = list[i];
        local why = blocked(it, maxLevel);
        local x0, w = cursorX(), avail();
        local right = why and textW(why) or buttonW(addL);
        local name = J.itemShown(it);
        -- line 1: the name and its tags, and Add at the right
        txt(name, why and C.muted or C.text);
        if imgui.IsItemHovered() then
            local d = itemDescription(it.id);
            if d and d ~= '' then imgui.SetTooltip((name .. '\n\n' .. d):gsub('%%', '%%%%')); end
        end
        if it.rare then same(); tag('Rare'); end
        if it.ex then same(); tag('Ex'); end
        atRight(x0, w, right);
        if why then
            txt(why, C.muted);
        elseif button(addL .. '##xifedit_add' .. it.id) then
            local q = it.rare and 1 or S.qty[1];
            local op = { key = 'give:' .. it.id .. ':' .. nextId(), action = string.format('give %d %d %d', it.id, q, S.giveBag),
                         title = string.format('Give %d x %s -> %s', q, name, J.bagName(S.giveBag)) };
            if S.giveBag == MAIL then
                local from = S.sender[1]:match('^%s*(.-)%s*$');
                if from == '' then from = 'Moogle'; end
                op.action = string.format('deliver %d %d from:%s', it.id, q, from:gsub(' ', '_'));
                op.title = string.format('Mail %d x %s to the delivery box, from %s', q, name, from);
            elseif S.giveBag ~= 0 then
                op.auto = { 'Through the inventory, then moved to the ' .. J.bagName(S.giveBag) .. '.' };
            end
            if it.rare and S.qty[1] > 1 then op.note = 'Rare: one at most, so 1.'; end
            if it.ex then op.note = "Ex: it can't be traded away again."; end
            if q > it.stack then
                op.note = string.format('%d stacks of %d.', math.ceil(q / it.stack), it.stack);
            end
            enqueue(op);
        end
        -- line 2: level, jobs, stack (and the English name, in Japanese)
        local parts = {};
        if isJa() and name ~= it.name then parts[#parts + 1] = it.name; end
        if it.level > 0 then parts[#parts + 1] = 'Lv ' .. it.level; end
        local jobs = jobsText(it.jobs);
        if jobs ~= '' then parts[#parts + 1] = jobs; end
        if it.stack > 1 then parts[#parts + 1] = 'stack ' .. it.stack; end
        if #parts > 0 then wrapped(table.concat(parts, '  -  '), C.muted); end
        imgui.Separator();
    end
end

local function itemsTab()
    local c, r = S.char, S.rules;
    heading('Items & Gil');
    card('##xifedit_gilcard', 1, function()
        flowStart();
        local gilL = 'Gil';
        flow(textW(gilL) + GAP + 190);
        txt(gilL); same();
        imgui.PushItemWidth(190);
        if imgui.InputInt('##xifedit_gil', S.edit.gil, 1000, 100000) then
            local g = math.max(0, math.min(r.gilMax, S.edit.gil[1]));
            S.edit.gil[1] = g;
            if g == c.gil then unqueue('gil');
            else enqueue({ key = 'gil', value = g, action = 'gil ' .. g, title = 'Gil -> ' .. comma(g) }); end
        end
        imgui.PopItemWidth();
        local range = '0 - ' .. comma(r.gilMax);
        flow(textW(range));
        txt(range, C.muted);
    end);

    imgui.Spacing();
    subheading('Give items');
    local pct = buildCatalog();
    if pct < 100 then
        txt(string.format('Reading the item list... %d%%', pct), C.muted);
        return;
    end

    local f = S.filter;
    -- the filters: each control goes on the line if it fits, else on the next
    flowStart();
    local findW = math.min(320, math.max(180, row.w * 0.45));
    flow(findW);
    imgui.PushItemWidth(findW);
    imgui.InputText('##xifedit_find', S.find, 48);
    imgui.PopItemWidth();
    local qtyL = 'Qty';
    flow(textW(qtyL) + GAP + 120);
    txt(qtyL); same();
    imgui.PushItemWidth(120);
    imgui.InputInt('##xifedit_qty', S.qty, 1, 12);
    imgui.PopItemWidth();
    if S.qty[1] < 1 then S.qty[1] = 1; end
    local bagW = textW('Mog Wardrobe 8  (80 free)') + frameH() + 2 * PAD_X;
    local toL = 'to';
    flow(textW(toL) + GAP + bagW);
    txt(toL); same();
    imgui.PushItemWidth(bagW);
    local function bagLabel(bag)
        if bag == MAIL then return 'Delivery box (as mail)'; end
        local b = readBag(bag);
        return string.format('%s  (%d free)', J.bagName(bag), b and (b.size - b.used) or 0);
    end
    if S.giveBag ~= MAIL and readBag(S.giveBag) == nil then S.giveBag = 0; end
    if imgui.BeginCombo('##xifedit_bag', bagLabel(S.giveBag)) then
        local ok, err = pcall(function()
            for _, bag in ipairs(BAG_ORDER) do
                if bag ~= 3 and readBag(bag) then
                    local note = BAG_NOTE[bag];
                    local label = bagLabel(bag) .. (note and ('  - ' .. note) or '');
                    if imgui.Selectable(label .. '##xifedit_bag' .. bag, S.giveBag == bag) then S.giveBag = bag; end
                end
            end
            if imgui.Selectable(bagLabel(MAIL) .. '  - collect it at a moogle' ..
                    '##xifedit_bag' .. MAIL, S.giveBag == MAIL) then
                S.giveBag = MAIL;
            end
        end);
        imgui.EndCombo();
        if not ok then error(err, 0); end
    end
    imgui.PopItemWidth();
    if S.giveBag == MAIL then
        local fromL = 'from';
        flow(textW(fromL) + GAP + 170);
        txt(fromL); same();
        imgui.PushItemWidth(170);
        imgui.InputText('##xifedit_sender', S.sender, 16);
        imgui.PopItemWidth();
        local from = S.sender[1]:match('^%s*(.-)%s*$');
        if from ~= '' and not goodSender(from) then
            local rule = "1-15 letters, digits, spaces, ' or -";
            flow(textW(rule));
            txt(rule, C.dangerText);
        end
    end

    flowStart();
    local anyL = 'Any';
    local comboW = textW('WAR') + frameH() + 2 * PAD_X + 10;
    local jobL = 'Job';
    flow(textW(jobL) + GAP + comboW);
    txt(jobL); same();
    imgui.PushItemWidth(comboW);
    if imgui.BeginCombo('##xifedit_job', f.job == 0 and anyL or J.jobShort(JOB_ORDER[f.job])) then
        local ok, err = pcall(function()
            if imgui.Selectable(anyL .. '##xifedit_job0', f.job == 0) then f.job = 0; end
            for i, abbr in ipairs(JOB_ORDER) do
                if imgui.Selectable(J.jobShort(abbr) .. '##xifedit_job' .. i, f.job == i) then f.job = i; end
            end
        end);
        imgui.EndCombo();
        if not ok then error(err, 0); end
    end
    imgui.PopItemWidth();
    local lvlW = textW('99') + 2 * frameH() + 2 * PAD_X + 16;
    local upL = 'Up to level';
    flow(textW(upL) + GAP + lvlW);
    txt(upL); same();
    imgui.PushItemWidth(lvlW);
    imgui.InputInt('##xifedit_maxlvl', f.maxLvl, 1, 10);
    imgui.PopItemWidth();
    f.maxLvl[1] = math.max(0, math.min(99, f.maxLvl[1]));
    local mineL = 'My job & level';
    flow(buttonW(mineL));
    if button(mineL) then
        for i, abbr in ipairs(JOB_ORDER) do
            if abbr == c.main then f.job = i; end
        end
        f.maxLvl[1] = c.mlvl;
    end
    local clearL = 'Clear filters';
    flow(buttonW(clearL));
    if button(clearL) then
        f.job, f.maxLvl[1], f.hideRare[1], f.hideEx[1], f.giveable[1] = 0, 0, false, false, true;
        S.find[1] = '';
    end

    flowStart();
    local rareL, exL, giveL = 'Hide Rare', 'Hide Ex', 'Only what can be given';
    flow(checkboxW(rareL)); imgui.Checkbox(rareL .. '##xifedit_hr', f.hideRare);
    flow(checkboxW(exL)); imgui.Checkbox(exL .. '##xifedit_hx', f.hideEx);
    flow(checkboxW(giveL)); imgui.Checkbox(giveL .. '##xifedit_give', f.giveable);
    local sortL, nameL, levelL = 'Sort', 'Name', 'Level';
    flow(textW(sortL) + 2 * GAP + buttonW(nameL) + buttonW(levelL));
    txt(sortL); same();
    if button(nameL .. '##xifedit_sortn', f.sort == 'name' and 'on' or nil) then f.sort = 'name'; end
    same();
    if button(levelL .. '##xifedit_sortl', f.sort == 'level' and 'on' or nil) then f.sort = 'level'; end

    local list = filterItems({ cat = f.cat, group = f.group, text = S.find[1], job = f.job, maxLvl = f.maxLvl[1],
        hideRare = f.hideRare[1], hideEx = f.hideEx[1], giveable = f.giveable[1], sort = f.sort }, r.maxLevel);

    local w, h = avail();
    h = math.max(160, h);
    local catW = math.min(math.max(textW('    Ammo & Misc: Fishing Gear  (999)') + 30, 200), w * 0.42);
    region('##xifedit_cats', catW, h, true, categoriesPane);
    same();
    region('##xifedit_results', 0, h, true, function() resultsPane(list, r.maxLevel); end);
end

local function bagsTab()
    heading('Bags');
    wrapped('What the game on this PC shows in each of your bags. Remove takes an item away for good (equipped items ' ..
        'have to come off first). Stack merges part stacks of the same item, as the game\'s Sort does. The Mog Safe, ' ..
        'Storage and Mog Locker change only in your Mog House.', C.muted);
    imgui.Spacing();
    card('##xifedit_mailcard', 3, function()
        flowStart();
        local boxL = 'Delivery box';
        flow(textW(boxL) + GAP);
        txt(boxL);
        local pend = queued('collect');
        local label = pend and 'Collect all (queued)' or 'Collect all';
        flow(buttonW(label));
        if pend then
            disabledButton(label);
        elseif button('Collect all##xifedit_collect') then
            enqueue({ key = 'collect', action = 'collect',
                      title = 'Collect everything in the delivery box',
                      note = 'Into the inventory, until it is full.' });
        end
        wrapped('Takes everything waiting in your delivery box into the inventory (gil into your gil). Close the ' ..
            "delivery box window first. To mail yourself an item, pick Delivery box under Items & Gil. Taking out or " ..
            'deleting one delivery, and mailing gil, are done in the desktop app.', C.muted);
    end);
    for _, bag in ipairs(BAG_ORDER) do
        local b = readBag(bag);
        if b then
            local open = S.openBags[bag];
            imgui.Spacing();
            if imgui.Selectable(string.format('%s %s  %d/%d##xifedit_bagh%d', open and 'v' or '>', J.bagName(bag),
                    b.used, b.size, bag), false) then
                S.openBags[bag] = not open;
            end
            if open then
                if #b.items == 0 then txt('   empty', C.muted); end
                local frees = STACK.frees(b);
                if frees > 0 or STACK.waiting(bag) then
                    local id = '##xifedit_stack' .. bag;
                    if STACK.waiting(bag) then
                        disabledButton('Stacking...' .. id);
                    elseif button(string.format('Stack (frees %d)', frees) .. id) then
                        STACK.ask(bag);
                    end
                    same();
                    txt("merges part stacks of the same item, as the game's Sort does", C.muted);
                end
                local removeL = 'Remove';
                for _, it in ipairs(b.items) do
                    local x0, w = cursorX(), avail();
                    local name = itemName(it.id);
                    local key = 'rm:' .. bag .. ':' .. it.slot;
                    local pend = queued(key);
                    txt('   ' .. name .. (it.count > 1 and (' x ' .. it.count) or ''));
                    if it.equipped then same(); tag('equipped', 'main'); end
                    if pend then same(); tag('to remove', 'pend'); end
                    if not it.equipped and not pend then
                        atRight(x0, w, buttonW(removeL));
                        if button(removeL .. '##xifedit_rm' .. bag .. '_' .. it.slot, 'danger') then
                            local count = it.count > 1 and (' x ' .. it.count) or '';
                            enqueue({ key = key, action = string.format('remove %d %d %d', bag, it.slot, it.id),
                                      title = string.format('Remove %s%s from the %s', name, count, J.bagName(bag)) });
                        end
                    end
                end
            end
        end
    end
end

-------------------------------------------------------------------------------- spells
-- Every spell of the world's era, from the world's own spell list (next to this Ashita: server/data/spells.yaml with the
-- modules' patches over it, or server/sql/spell_list.sql on a server from before that file), named as the game names
-- them. What the character knows comes from the game on this PC.
local SPELL_GROUPS = { { 6, 'White Magic', '白魔法' }, { 2, 'Black Magic', '黒魔法' }, { 5, 'Summoning', '召喚魔法' },
    { 4, 'Ninjutsu', '忍術' }, { 1, 'Songs', '歌' }, { 3, 'Blue Magic', '青魔法' }, { 7, 'Geomancy', '風水魔法' },
    { 8, 'Trusts', 'フェイス' } };
local GROUP_IDS = { song = 1, black = 2, blue = 3, ninjutsu = 4, summoning = 5, white = 6, geomancy = 7, trust = 8 };
local spellCat = { list = nil, tried = false, view = nil, viewKey = nil, viewAt = 0 };

local function prettyName(name)
    local words = {};
    for w in tostring(name):gsub('_', ' '):gmatch('%S+') do
        words[#words + 1] = w:match('^[ivx]+$') and w:upper() or (w:sub(1, 1):upper() .. w:sub(2));
    end
    return table.concat(words, ' ');
end

-- a file of the server folder, by its path in there ('data/spells.yaml')
local function serverFile(path)
    local items = serverItemFile();
    return items and (items:gsub('sql[/\\]item_basic%.sql$', '') .. path) or nil;
end

-- One spells.yaml into t (name -> { id, levels, group, tag }). A spell is "  name:" with a field a line below it, or
-- "  name: { field: value, ... }" in a module's patch, which changes only what it names.
local function readSpellYaml(path, t)
    local f = io.open(path, 'r');
    if not f then
        return;
    end

    local inside, cur = false, nil;
    for raw in f:lines() do
        local line = raw:gsub('\r$', ''):gsub('^%s*#.*$', ''):gsub('%s+#.*$', '');
        if line:match('^%S') then
            inside, cur = line:match('^spells:%s*$') ~= nil, nil;
        elseif inside and line ~= '' then
            local name, rest = line:match('^  ([%w_]+):%s*(.*)$');
            if name then
                t[name] = t[name] or { name = name, levels = {}, group = 0 };
                cur, line = t[name], rest;
            end

            -- (upstream 84ba1de) a spell whose id is marked "# Capture needed" was commented out of spell_list.sql
            if cur and raw:match('^%s+id:%s*%d+%s*#%s*Capture needed') then
                cur.uncaptured = true;
            end

            if cur then
                for job, level in (line:match('jobs:%s*(%b{})') or ''):gmatch('(%a+):%s*(%w+)') do
                    for id, abbr in ipairs(JOB_NAMES) do
                        if abbr[1]:lower() == job then
                            level = tonumber(level) or 0;
                            cur.levels[id] = level > 0 and level or nil;
                        end
                    end
                end

                for key, value in (',' .. line):gmatch('[{,]%s*(%a+):%s*([%w_]+)') do
                    if key == 'id' then
                        cur.id = tonumber(value);
                    elseif key == 'group' then
                        cur.group = GROUP_IDS[value] or 0;
                    elseif key == 'content' then
                        cur.tag = value ~= 'null' and value ~= 'none' and value:upper() or nil;
                    end
                end
            end
        end
    end

    f:close();
end

-- { id, name, levels, group, tag } of every spell, from whichever list this server has; nil when it has none here
local function spellRows()
    if not serverFile('') then return nil; end
    local byName, rows = {}, {};
    readSpellYaml(serverFile('data/spells.yaml'), byName);
    if next(byName) ~= nil then
        local f = io.open(serverFile('modules/init.txt'), 'r');
        if f then
            for raw in f:lines() do
                local entry = raw:gsub('#.*$', ''):gsub('%s+$', ''):gsub('^%s+', ''):gsub('/$', '');
                if entry:find('/data', 1, true) then
                    readSpellYaml(serverFile('modules/' .. entry .. '/spells.yaml'), byName);
                elseif entry ~= '' and not entry:find('%.%a+$') then
                    readSpellYaml(serverFile('modules/' .. entry .. '/data/spells.yaml'), byName);
                end
            end
            f:close();
        end
        for _, s in pairs(byName) do
            if s.id and not s.uncaptured then rows[#rows + 1] = s; end
        end
        return rows;
    end
    local f = io.open(serverFile('sql/spell_list.sql'), 'r');
    if not f then return nil; end
    for row in f:lines() do
        local id, name, hex, group = row:match("^INSERT INTO `spell_list` VALUES %((%d+),'([^']*)',0x(%x+),(%d+),");
        if id then
            local levels = {};
            for job = 1, #JOB_NAMES do
                local level = tonumber(hex:sub(2 * job - 1, 2 * job), 16) or 0;
                if level > 0 then levels[job] = level; end
            end
            rows[#rows + 1] = { id = tonumber(id), name = name, levels = levels, group = tonumber(group),
                                tag = row:match(",'(%u+)',[^,]+,[^,]+%);%s*$") };
        end
    end
    f:close();
    return rows;
end

local function readSpells()
    if spellCat.tried then return spellCat.list; end
    spellCat.tried = true;
    local rows = spellRows();
    if not rows then return nil; end
    local okR, rm = pcall(function() return AshitaCore:GetResourceManager(); end);
    local list = {};
    for _, s in ipairs(rows) do
        local shown = prettyName(s.name);
        if okR and rm ~= nil then
            local ok, sp = pcall(rm.GetSpellById, rm, s.id);
            local n = ok and sp ~= nil and sp.Name and sp.Name[1];
            if type(n) == 'string' and #n > 1 then shown = n; end
        end
        list[#list + 1] = { id = s.id, name = shown, lower = shown:lower(), raw = s.name, levels = s.levels,
                            group = s.group, tag = s.tag };
    end
    table.sort(list, function(a, b) return a.name < b.name; end);
    spellCat.list = list;
    return list;
end

local function spellInEra(sp)
    if sp.tag and not (S.eraTags and S.eraTags[sp.tag]) then return false; end
    if sp.group == 8 and not (S.eraTags and S.eraTags.SOA) then return false; end
    for job in pairs(sp.levels) do
        if inEra(JOB_NAMES[job][1]) then return true; end
    end
    return false;
end

local function knowsSpell(id)
    local ok, has = pcall(function() return AshitaCore:GetMemoryManager():GetPlayer():HasSpell(id); end);
    if ok and type(has) == 'boolean' then return has; end
    return nil;
end

-- a job of the character at the spell's level
local function canLearn(sp)
    for job, need in pairs(sp.levels) do
        local abbr = JOB_NAMES[job][1];
        if inEra(abbr) and hasJob(abbr) and (S.jobs[abbr] or 0) >= need then return true; end
    end
    return false;
end

local function spellLevels(sp, only)
    local parts = {};
    for job = 1, #JOB_NAMES do
        if sp.levels[job] and inEra(JOB_NAMES[job][1]) and (only == 0 or only == job) then
            parts[#parts + 1] = G(JOB_NAMES[job][1] .. ' ', J.JOB_SHORT_JA[job]) .. sp.levels[job];
        end
    end
    return table.concat(parts, '  ');
end

-- a spell's name as shown: the game's Japanese one in Japanese
function J.spellShown(sp)
    if not isJa() then return sp.name; end
    if sp.ja == nil then sp.ja = J.spellJa(sp.id) or false; end
    return sp.ja or sp.name;
end

-- the Japanese name folded for search and sorting, kept with the entry (e.jaFold)
function J.jaFold(e, name)
    if e.jaFold == nil then e.jaFold = J.fold(name); end
    return e.jaFold;
end

-- a search text matches an entry (lower: its English name, lower case) or, in Japanese, its folded Japanese name
function J.matches(text, lower, folded)
    if text == '' or lower:find(text, 1, true) then return true; end
    return folded ~= nil and folded:find(text, 1, true) ~= nil;
end

-- the search box's text as it is compared
function J.searchText(buf)
    return isJa() and J.fold(buf[1]):match('^%s*(.-)%s*$') or buf[1]:lower();
end

-- the spells the filters let through (worked out again when a filter changes, and twice a second for "known")
local function spellView()
    local f = S.spellFilter;
    local text = J.searchText(S.spellFind);
    local key = table.concat({ text, f.group, f.job, tostring(f.hideKnown[1]), tostring(f.learnable[1]), S.lang }, '|');
    if spellCat.view and spellCat.viewKey == key and os.clock() - spellCat.viewAt < 0.5 then return spellCat.view; end
    local ja = isJa();
    local out = {};
    for _, sp in ipairs(spellCat.list or {}) do
        local ok = spellInEra(sp);
        if ok and f.group ~= 0 and sp.group ~= f.group then ok = false; end
        if ok and f.job ~= 0 and sp.levels[f.job] == nil then ok = false; end
        if ok and text ~= '' and not J.matches(text, sp.lower, ja and J.jaFold(sp, J.spellShown(sp)) or nil) then ok = false; end
        if ok then
            sp.known = knowsSpell(sp.id);
            if f.hideKnown[1] and sp.known then ok = false; end
        end
        if ok and f.learnable[1] and not canLearn(sp) then ok = false; end
        if ok then out[#out + 1] = sp; end
    end
    if f.job ~= 0 then
        table.sort(out, function(a, b)
            if a.levels[f.job] ~= b.levels[f.job] then return a.levels[f.job] < b.levels[f.job]; end
            if ja then return J.jaFold(a, J.spellShown(a)) < J.jaFold(b, J.spellShown(b)); end
            return a.name < b.name;
        end);
    elseif ja then                          -- (the list is in English order: by the Japanese name instead)
        table.sort(out, function(a, b) return J.jaFold(a, J.spellShown(a)) < J.jaFold(b, J.spellShown(b)); end);
    end
    spellCat.view, spellCat.viewKey, spellCat.viewAt = out, key, os.clock();
    return out;
end

local function scopeButtons(label, key, action, titles, note)
    flowStart();
    flow(textW(label));
    txt(label);
    local op = queued(key);
    for _, sc in ipairs({ { 'main', 'Main job' }, { 'all', 'Every job' } }) do
        flow(buttonW(sc[2]));
        local mine = op and op.value == sc[1];
        if button(sc[2] .. '##xifedit_' .. key .. sc[1], mine and 'pend' or nil) then
            if mine then
                unqueue(key);
            else
                enqueue({ key = key, value = sc[1], action = action .. ' ' .. sc[1], title = titles[sc[1]], note = note });
            end
        end
    end
end

-- what the window says when the world's server module is older than this add-on
-- is version a ("2.0.8+0.11.2") older than b? One without an own part is from before the own version line: older.
function J.older(a, b)
    local function parts(v)
        local n = { tostring(v or ''):match('^(%d+)%.(%d+)%.(%d+)%+(%d+)%.(%d+)%.(%d+)$') };
        for i = 1, 6 do n[i] = tonumber(n[i]) or -1; end
        return n;
    end
    local x, y = parts(a), parts(b);
    for i = 1, 6 do
        if x[i] ~= y[i] then return x[i] < y[i]; end
    end
    return false;
end

function J.tooOld()
    return 'The server module in your world is older than this add-on: copy the new one, then stop the world ' ..
        'and PLAY again.';
end

local function spellsTab()
    heading('Spells');
    card('##xifedit_spellall', 2, function()
        scopeButtons('Learn every spell the levels allow:', 'spells', 'spells',
            { main = 'Learn every spell the main job can at its level',
              all = 'Learn every spell your jobs can at their levels' },
            'Avatars and the other spells that come from a quest or a fight are left out.');
        wrapped('As in the desktop app, a spell can be learned once one of your jobs is at its level. The game ' ..
            'shows what you know.', C.muted);
    end);

    local list = readSpells();
    if list == nil then
        wrapped("The world's spells (server/data/spells.yaml or server/sql/spell_list.sql, next to this Ashita) can't be read here.", C.bad);
        return;
    end
    if S.eraTags == nil then
        wrapped(J.tooOld(), C.bad);
        return;
    end

    local f = S.spellFilter;
    flowStart();
    local findW = math.min(320, math.max(180, row.w * 0.45));
    flow(findW);
    imgui.PushItemWidth(findW);
    imgui.InputText('##xifedit_spellfind', S.spellFind, 48);
    imgui.PopItemWidth();
    local anyL = 'Any';
    local typeW = textW('White Magic') + frameH() + 2 * PAD_X + 10;
    local typeL = 'Type';
    flow(textW(typeL) + GAP + typeW);
    txt(typeL); same();
    imgui.PushItemWidth(typeW);
    local typeName = anyL;
    for _, g in ipairs(SPELL_GROUPS) do if g[1] == f.group then typeName = G(g[2], g[3]); end end
    if imgui.BeginCombo('##xifedit_spelltype', typeName) then
        local ok, err = pcall(function()
            if imgui.Selectable(anyL .. '##xifedit_st0', f.group == 0) then f.group = 0; end
            for _, g in ipairs(SPELL_GROUPS) do
                if imgui.Selectable(G(g[2], g[3]) .. '##xifedit_st' .. g[1], f.group == g[1]) then f.group = g[1]; end
            end
        end);
        imgui.EndCombo();
        if not ok then error(err, 0); end
    end
    imgui.PopItemWidth();
    local comboW = textW('WAR') + frameH() + 2 * PAD_X + 10;
    local jobL = 'Job';
    flow(textW(jobL) + GAP + comboW);
    txt(jobL); same();
    imgui.PushItemWidth(comboW);
    if imgui.BeginCombo('##xifedit_spelljob', f.job == 0 and anyL or J.jobShort(JOB_NAMES[f.job][1])) then
        local ok, err = pcall(function()
            if imgui.Selectable(anyL .. '##xifedit_sj0', f.job == 0) then f.job = 0; end
            for i, j in ipairs(JOB_NAMES) do
                if inEra(j[1]) and imgui.Selectable(J.jobShort(j[1]) .. '##xifedit_sj' .. i, f.job == i) then f.job = i; end
            end
        end);
        imgui.EndCombo();
        if not ok then error(err, 0); end
    end
    imgui.PopItemWidth();
    local knownL, mineL = 'Hide known', 'At my levels';
    flow(checkboxW(knownL)); imgui.Checkbox(knownL .. '##xifedit_hk', f.hideKnown);
    flow(checkboxW(mineL)); imgui.Checkbox(mineL .. '##xifedit_lm', f.learnable);

    local view = spellView();
    local shown = math.min(#view, SHOW_MOST);
    wrapped(string.format('%s spell%s%s', comma(#view), #view == 1 and '' or 's', #view > SHOW_MOST and
        string.format(' - the first %d shown; narrow it down with the filters', SHOW_MOST) or ''), C.muted);
    imgui.Separator();
    for i = 1, shown do
        local sp = view[i];
        local x0, w = cursorX(), avail();
        local key = 'spell:' .. sp.id;
        local op = queued(key);
        local able = canLearn(sp);
        local label = sp.known and 'Forget' or 'Learn';
        local name = J.spellShown(sp);
        txt(name, (sp.known or able) and C.text or C.muted);
        if sp.known then same(); tag('known', 'sub'); end
        if op then same(); tag('pending', 'pend'); end
        atRight(x0, w, buttonW(label));
        if button(label .. '##xifedit_sp' .. sp.id, op and 'pend' or (sp.known and 'ghost' or nil)) then
            if op then
                unqueue(key);
            elseif sp.known then
                enqueue({ key = key, action = 'forget ' .. sp.id, title = 'Forget ' .. name });
            else
                enqueue({ key = key, action = 'spell ' .. sp.id, title = 'Learn ' .. name,
                          note = (not able) and ('No job of yours is at its level yet (' .. spellLevels(sp, 0) .. ').') or nil });
            end
        end
        wrapped(spellLevels(sp, 0) .. ((isJa() and name ~= sp.name) and ('  ・  ' .. sp.name) or ''), C.muted);
        imgui.Separator();
    end
end

-------------------------------------------------------------------------------- skills, crafts, weapon skills
local SKILL_NAMES = { [1] = 'Hand-to-Hand', [2] = 'Dagger', [3] = 'Sword', [4] = 'Great Sword', [5] = 'Axe',
    [6] = 'Great Axe', [7] = 'Scythe', [8] = 'Polearm', [9] = 'Katana', [10] = 'Great Katana', [11] = 'Club',
    [12] = 'Staff', [22] = 'Automaton Melee', [23] = 'Automaton Archery', [24] = 'Automaton Magic', [25] = 'Archery', [26] = 'Marksmanship', [27] = 'Throwing', [28] = 'Guard', [29] = 'Evasion',
    [30] = 'Shield', [31] = 'Parry', [32] = 'Divine Magic', [33] = 'Healing Magic', [34] = 'Enhancing Magic',
    [35] = 'Enfeebling Magic', [36] = 'Elemental Magic', [37] = 'Dark Magic', [38] = 'Summoning Magic',
    [39] = 'Ninjutsu', [40] = 'Singing', [41] = 'String Instrument', [42] = 'Wind Instrument', [43] = 'Blue Magic',
    [44] = 'Geomancy', [45] = 'Handbell' };
local CRAFT_NAMES = { { 48, 'Fishing' }, { 49, 'Woodworking' }, { 50, 'Smithing' }, { 51, 'Goldsmithing' },
    { 52, 'Clothcraft' }, { 53, 'Leathercraft' }, { 54, 'Bonecraft' }, { 55, 'Alchemy' }, { 56, 'Cooking' } };
local CRAFT_RANKS = { [0] = 'Amateur', 'Recruit', 'Initiate', 'Novice', 'Apprentice', 'Journeyman', 'Craftsman',
    'Artisan', 'Adept', 'Veteran' };
-- in the Japanese game's words (i18n.SKILLS_JA, CRAFTS_JA, CRAFT_RANKS_JA)
J.SKILL_NAMES_JA = { [1] = '格闘', [2] = '短剣', [3] = '片手剣', [4] = '両手剣', [5] = '片手斧', [6] = '両手斧',
    [7] = '両手鎌', [8] = '両手槍', [9] = '片手刀', [10] = '両手刀', [11] = '片手棍', [12] = '両手棍',
    [22] = '白兵戦', [23] = '射撃戦', [24] = '魔法戦', [25] = '弓術',
    [26] = '射撃', [27] = '投てき', [28] = 'ガード', [29] = '回避', [30] = '盾', [31] = '受け流し', [32] = '神聖魔法',
    [33] = '回復魔法', [34] = '強化魔法', [35] = '弱体魔法', [36] = '精霊魔法', [37] = '暗黒魔法', [38] = '召喚魔法',
    [39] = '忍術', [40] = '歌唱', [41] = '弦楽器', [42] = '管楽器', [43] = '青魔法', [44] = '風水魔法', [45] = '風水鈴' };
J.CRAFT_NAMES_JA = { [48] = '釣り', [49] = '木工', [50] = '鍛冶', [51] = '彫金', [52] = '裁縫', [53] = '革細工',
    [54] = '骨細工', [55] = '錬金術', [56] = '調理' };
J.CRAFT_RANKS_JA = { [0] = '素人', '見習', '徒弟', '下級職人', '名取', '目録', '印可', '高弟', '皆伝', '師範' };

function J.craftRank(i)
    return G(CRAFT_RANKS[i], J.CRAFT_RANKS_JA[i]);
end

local function table4(id, heads, widths, rows)
    local flags = bit.bor(rawget(_G, 'ImGuiTableFlags_RowBg') or 0, rawget(_G, 'ImGuiTableFlags_BordersInnerH') or 0,
                          rawget(_G, 'ImGuiTableFlags_SizingStretchProp') or 0);
    if imgui.BeginTable(id, #heads, flags) then
        local ok, err = pcall(function()
            for i, h in ipairs(heads) do
                if widths[i] then
                    imgui.TableSetupColumn(h, rawget(_G, 'ImGuiTableColumnFlags_WidthFixed') or 0, widths[i]);
                else
                    imgui.TableSetupColumn(h, rawget(_G, 'ImGuiTableColumnFlags_WidthStretch') or 0);
                end
            end
            imgui.TableNextRow();
            for _, h in ipairs(heads) do imgui.TableNextColumn(); subheading(h); end
            rows();
        end);
        imgui.EndTable();
        if not ok then error(err, 0); end
    end
end


local function skillsTab()
    heading('Skills');
    card('##xifedit_skillall', 2, function()
        scopeButtons('Raise every skill to the cap of:', 'skills', 'skills',
            { main = 'Every skill to the cap of the main job',
              all = 'Every skill to the cap of your jobs' },
            'Never lowers a skill.');
        wrapped('A skill goes up to the best cap of your jobs at their levels: skill gained on one job stays.', C.muted);
    end);

    imgui.Spacing();
    subheading('Combat and magic');
    if #S.skills == 0 then wrapped('None of your jobs has a skill yet.', C.muted); end
    local numW = textW('9999') + 2 * frameH() + 2 * PAD_X + 16;
    local nowL, capL = 'Now', 'Cap';
    table4('##xifedit_skills', { 'Skill', nowL, capL, 'Set' },
        { nil, textW(nowL .. '  '), textW(capL .. '  '), numW }, function()
        for _, sk in ipairs(S.skills) do
            local name = G(SKILL_NAMES[sk.id] or ('Skill ' .. sk.id), J.SKILL_NAMES_JA[sk.id] or ('Skill ' .. sk.id));
            local key = 'skill:' .. sk.id;
            imgui.TableNextRow();
            imgui.TableNextColumn();
            txt(name);
            if queued(key) then same(); tag('pending', 'pend'); end
            imgui.TableNextColumn(); txt(tostring(sk.now), sk.now >= sk.cap and sk.cap > 0 and C.ok or C.text);
            imgui.TableNextColumn(); txt(tostring(sk.cap), C.muted);
            imgui.TableNextColumn();
            S.edit.skills[sk.id] = S.edit.skills[sk.id] or { sk.now };
            local buf = S.edit.skills[sk.id];
            imgui.PushItemWidth(numW);
            if imgui.InputInt('##xifedit_sk' .. sk.id, buf, 1, 10) then
                buf[1] = math.max(0, math.min(math.max(sk.cap, sk.now), buf[1]));
                if buf[1] == sk.now then
                    unqueue(key);
                else
                    enqueue({ key = key, value = buf[1], action = 'skill ' .. sk.id .. ' ' .. buf[1],
                              title = name .. ' ' .. sk.now .. ' -> ' .. buf[1] });
                end
            end
            imgui.PopItemWidth();
        end
    end);

    imgui.Spacing();
    subheading('Crafts');
    local rule = S.craftRule;
    if rule then
        local used = 0;
        for id, level in pairs(S.crafts) do
            if id ~= 48 then used = used + math.max(0, level - rule.common); end
        end
        wrapped(string.format('Levels above %d are shared by the crafts other than fishing: %d in this world, %d used. ' ..
            'The guild rank follows the level.', rule.common, rule.points, used), C.muted);
    end
    local levelL = 'Level';
    table4('##xifedit_crafts', { 'Craft', levelL, 'Rank', 'Set' },
        { nil, textW(levelL .. '  '), textW('Journeyman  '), numW }, function()
        for _, cr in ipairs(CRAFT_NAMES) do
            local id, name = cr[1], G(cr[2], J.CRAFT_NAMES_JA[cr[1]]);
            local level = S.crafts[id] or 0;
            local key = 'craft:' .. id;
            imgui.TableNextRow();
            imgui.TableNextColumn();
            txt(name);
            if queued(key) then same(); tag('pending', 'pend'); end
            imgui.TableNextColumn(); txt(tostring(level));
            imgui.TableNextColumn(); txt(J.craftRank(math.max(0, math.ceil(level / 10) - 1)) or '', C.muted);
            imgui.TableNextColumn();
            S.edit.crafts[id] = S.edit.crafts[id] or { level };
            local buf = S.edit.crafts[id];
            imgui.PushItemWidth(numW);
            if imgui.InputInt('##xifedit_cr' .. id, buf, 1, 10) then
                buf[1] = math.max(0, math.min(100, buf[1]));
                if buf[1] == level then
                    unqueue(key);
                else
                    local rank = J.craftRank(math.max(0, math.ceil(buf[1] / 10) - 1));
                    enqueue({ key = key, value = buf[1], action = 'craft ' .. id .. ' ' .. buf[1],
                              title = name .. ' ' .. level .. ' -> ' .. buf[1],
                              auto = { 'Guild rank ' .. rank .. '.' } });
                end
            end
            imgui.PopItemWidth();
        end
    end);

    imgui.Spacing();
    subheading('Weapon skills from quests');
    wrapped('Learning one flags the quest that teaches it complete; forgetting it takes the quest back.', C.muted);
    for _, w in ipairs(S.ws) do
        local x0, wd = cursorX(), avail();
        local name = J.wsShown(w.name);
        local key = 'ws:' .. w.name;
        local op = queued(key);
        local label = w.learned and 'Forget' or 'Learn';
        txt(name, w.learned and C.text or C.muted);
        if w.learned then same(); tag('learned', 'sub'); end
        if op then same(); tag('pending', 'pend'); end
        atRight(x0, wd, buttonW(label));
        if button(label .. '##xifedit_ws' .. w.name, op and 'pend' or (w.learned and 'ghost' or nil)) then
            if op then
                unqueue(key);
            else
                enqueue({ key = key, action = 'ws ' .. w.name .. (w.learned and ' off' or ' on'),
                          title = (w.learned and 'Forget ' or 'Learn ') .. name,
                          auto = { 'Its quest flagged ' .. (w.learned and 'not started.' or 'complete.') } });
            end
        end
    end
end

-------------------------------------------------------------------------------- the long lists
-- Quest statuses, mission steps, the key items and titles held: asked for when a tab shows them, and again after a
-- change. Their names come from the world's own scripts, next to this Ashita.
local function serverPath(rel)
    local items = serverItemFile();
    return items and (items:gsub('sql\\item_basic%.sql$', rel)) or nil;
end

local function want(key, action)
    if S.q[key] ~= nil or S.qAsk or S.busy or S.applying then return; end
    S.qAsk = { key = key, build = {} };
    ask('query ' .. action);
end

local enumCache = {};
-- { list = { { id, name, lower, raw } } by name, byId, byRaw } from the "NAME = id," lines of a file of the world's
-- scripts (raw: the NAME as written)
local function readEnum(rel)
    if enumCache[rel] ~= nil then return enumCache[rel] or nil; end
    enumCache[rel] = false;
    local path = serverPath(rel);
    local f = path and io.open(path, 'r');
    if not f then return nil; end
    local list, byId, byRaw = {}, {}, {};
    for row in f:lines() do
        local name, id = row:match('^%s+([%u%d_]+)%s*=%s*(%d+)');
        id = tonumber(id);
        if name and id and byRaw[name] == nil then byRaw[name] = id; end
        if name and id and id > 0 and byId[id] == nil then
            local e = { id = id, name = prettyName(name:lower()), raw = name };
            e.lower = e.name:lower();
            list[#list + 1] = e;
            byId[id] = e;
        end
    end
    f:close();
    table.sort(list, function(a, b) return a.name < b.name; end);
    enumCache[rel] = { list = list, byId = byId, byRaw = byRaw };
    return enumCache[rel];
end

-- a weapon skill by its enum name (SAVAGE_BLADE): the game's Japanese name, through the world's xi.weaponskill ids
J.wsShown = function(enumName)
    local en = prettyName(enumName:lower());
    if not isJa() then return en; end
    local ws = readEnum('scripts\\enum\\weaponskill.codegen.lua');
    local id = ws and ws.byRaw[enumName];
    return id and J.wsJa(id) or en;
end

-- Places given by their English name (Home Points, Survival Guides, outposts, runic portals) are found in the game's
-- zone and region tables by that name (letters and digits only, so "Southern San d'Oria [S]" is "Southern [s]an
-- Doria [s]"), else in the world's zone enum (SOUTHERN_SAN_DORIA_S); their Japanese name is the same entry's.
function J.placeKey(s)
    return (tostring(s or ''):lower():gsub('[^%w]', ''));
end

J.placeIds = {};
function J.placeId(tbl, english, enumFile)
    local ids = J.placeIds[tbl];
    if ids == nil then
        ids = {};
        J.placeIds[tbl] = ids;
        local rm = J.resources();
        for id = 0, 511 do
            local ok, en = false, nil;
            if rm then ok, en = pcall(rm.GetString, rm, tbl, id, 2); end
            if ok and type(en) == 'string' and en ~= '' then
                local k = J.placeKey(J.gameText(en));
                if k ~= '' and ids[k] == nil then ids[k] = id; end
            end
        end
        local enum = enumFile and readEnum(enumFile);
        for raw, id in pairs(enum and enum.byRaw or {}) do
            local k = J.placeKey(raw);
            if ids[k] == nil then ids[k] = id; end
        end
    end
    return ids[J.placeKey(english)];
end

-- the places the game's tables don't have (i18n.PLACES_JA)
J.PLACES_JA = { ['Azouph Isle'] = 'アズーフ島', ['Dvucca Isle'] = 'ドゥブッカ島' };

-- a zone given in English: the game's Japanese name in Japanese, else the English one
function J.zoneName(english)
    if not isJa() then return english; end
    local zone = J.placeId('zones.names', english, 'scripts\\enum\\zone.codegen.lua');
    return zone and J.jaString('zones.names', zone) or english;
end

-- a region or place given in English (outposts, runic portals): the region's Japanese name, else the zone's
function J.placeName(english)
    if not isJa() then return english; end
    if J.PLACES_JA[english] then return J.PLACES_JA[english]; end
    local region = J.placeId('regions', english);
    return region and J.jaString('regions', region) or J.zoneName(english);
end

-- a Home Point, "Southern San d'Oria #1": its zone's Japanese name and the same number
function J.homePointName(english)
    if not isJa() then return english; end
    local place, n = english:match('^(.-)%s*#(%d+)$');
    local zone = J.placeId('zones.names', place or english, 'scripts\\enum\\zone.codegen.lua');
    local ja = zone and J.jaString('zones.names', zone);
    if not ja then return english; end
    return n and (ja .. ' #' .. n) or ja;
end

-- a filtered list, worked out again when its filter or its data changes. In Japanese, jaName(e) gives an entry's
-- Japanese name: the search matches it too, and with sortShown the list is sorted by the name shown.
local views = {};
local function view(key, list, text, pass, version, jaName, sortShown)
    local v = views[key];
    local sig = text .. '|' .. tostring(version) .. '|' .. S.lang;
    if v and v.sig == sig and v.list == list then return v.out; end
    local ja = isJa() and jaName ~= nil;
    local function folded(e) return J.jaFold(e, jaName(e) or e.name); end
    local out = {};
    for _, e in ipairs(list) do
        if J.matches(text, e.lower, ja and folded(e) or nil) and pass(e) then out[#out + 1] = e; end
    end
    if ja and sortShown then table.sort(out, function(a, b) return folded(a) < folded(b); end); end
    views[key] = { sig = sig, list = list, out = out };
    return out;
end

local function shownCount(n)
    wrapped(string.format('%s shown%s', comma(math.min(n, SHOW_MOST)), n > SHOW_MOST and
        string.format(' of %s - narrow it down with the search', comma(n)) or ''), C.muted);
end

local function searchBox(id, buf)
    local findW = math.min(320, math.max(180, row.w * 0.45));
    flow(findW);
    imgui.PushItemWidth(findW);
    imgui.InputText(id, buf, 48);
    imgui.PopItemWidth();
end

-------------------------------------------------------------------------------- quests
local QUEST_LOGS = { { 0, "San d'Oria", 'SANDORIA' }, { 1, 'Bastok', 'BASTOK' }, { 2, 'Windurst', 'WINDURST' },
    { 3, 'Jeuno', 'JEUNO' }, { 4, 'Other Areas', 'OTHER_AREAS' }, { 5, 'Outlands', 'OUTLANDS' },
    { 6, 'Aht Urhgan', 'AHT_URHGAN', 'TOAU' }, { 7, 'Crystal War', 'CRYSTAL_WAR', 'WOTG' },
    { 8, 'Abyssea', 'ABYSSEA', 'ABYSSEA' }, { 9, 'Adoulin', 'ADOULIN', 'SOA' }, { 10, 'Coalition', 'COALITION', 'SOA' } };
local QUEST_STATES = { { 'none', 'Not started', 0 }, { 'active', 'In progress', 1 }, { 'done', 'Complete', 2 } };
-- as the game's quest menu names its lists (i18n.QUEST_LOGS_JA)
J.QUEST_LOGS_JA = { [0] = 'サンドリア', 'バストゥーク', 'ウィンダス', 'ジュノ', 'その他', '辺境', 'アトルガン', '過去世界',
    'アビセア', 'アドゥリン', 'ワークス' };
local questCat = nil;

local function readQuests()
    if questCat ~= nil then return questCat or nil; end
    questCat = false;
    local path = serverPath('scripts\\globals\\quests.lua');
    local f = path and io.open(path, 'r');
    if not f then return nil; end
    local byKey, out, log = {}, {}, nil;
    for _, l in ipairs(QUEST_LOGS) do byKey[l[3]] = l[1]; end
    for row in f:lines() do
        local head = row:match('%[xi%.quest%.area%[xi%.questLog%.([%u_]+)%]%]%s*=');
        if head then
            log = byKey[head];
            if log then out[log] = out[log] or {}; end
        elseif log then
            local name, id = row:match('^%s*(%u[%u%d_]*)%s*=%s*(%d+)');
            if name then
                local e = { id = tonumber(id), name = prettyName(name:lower()) };
                e.lower = e.name:lower();
                table.insert(out[log], e);
            end
        end
    end
    f:close();
    for _, list in pairs(out) do table.sort(list, function(a, b) return a.id < b.id; end); end
    questCat = out;
    return out;
end

local function logInEra(l)
    return l[4] == nil or (S.eraTags ~= nil and S.eraTags[l[4]] == true);
end

local function questsTab()
    heading('Quests');
    wrapped("A job's quest unlocks the job, a Limit Break quest moves the level cap and a weapon skill quest teaches " ..
        'it, as in the desktop app; a quest set back to not started has its progress cleared. Taking back the ' ..
        'quest that unlocked a job needs the desktop app.', C.muted);
    local cat = readQuests();
    if cat == nil then
        wrapped("The world's quest list (server/scripts/globals/quests.lua, next to this Ashita) can't be read here.", C.bad);
        return;
    end
    flowStart();
    for _, l in ipairs(QUEST_LOGS) do
        if logInEra(l) and cat[l[1]] then
            local name = G(l[2], J.QUEST_LOGS_JA[l[1]]);
            flow(buttonW(name));
            if button(name .. '##xifedit_ql' .. l[1], S.questLog == l[1] and 'on' or nil) then S.questLog = l[1]; end
        end
    end
    local log = S.questLog;
    local key = 'quests:' .. log;
    want(key, 'quests ' .. log);
    flowStart();
    searchBox('##xifedit_questfind', S.questFind);
    for i, st in ipairs({ { -1, 'Any' }, { 0, 'Not started' }, { 1, 'In progress' },
                          { 2, 'Complete' } }) do
        flow(buttonW(st[2]));
        if button(st[2] .. '##xifedit_qshow' .. i, S.questShow == st[1] + 1 and 'on' or nil) then S.questShow = st[1] + 1; end
    end
    local statuses = S.q[key];
    if statuses == nil then txt('Asking the server...', C.muted); return; end
    local function questShown(e) return isJa() and J.questJa(log, e.id) or e.name; end
    local list = view('quests' .. log, cat[log] or {}, J.searchText(S.questFind), function(e)
        return S.questShow == 0 or (statuses[e.id] or 0) == S.questShow - 1;
    end, tostring(statuses) .. S.questShow, function(e) return J.questJa(log, e.id); end);
    shownCount(#list);
    imgui.Separator();
    for i = 1, math.min(#list, SHOW_MOST) do
        local e = list[i];
        local now = statuses[e.id] or 0;
        local qk = 'quest:' .. log .. ':' .. e.id;
        local op = queued(qk);
        local name = questShown(e);
        txt(name, now == 2 and C.text or (now == 1 and C.accent or C.muted));
        if op then same(); tag('pending', 'pend'); end
        flowStart();
        for _, st in ipairs(QUEST_STATES) do
            local label = st[2];
            flow(buttonW(label));
            local kind = (op and op.value == st[1]) and 'pend' or (now == st[3] and 'on' or 'ghost');
            if button(label .. '##xifedit_q' .. log .. '_' .. e.id .. st[1], kind) then
                if (op and op.value == st[1]) or now == st[3] then
                    unqueue(qk);
                else
                    enqueue({ key = qk, value = st[1], action = string.format('quest %d %d %s', log, e.id, st[1]),
                              title = "Quest '" .. name .. "' -> " .. st[2]:lower() });
                end
            end
        end
        imgui.Separator();
    end
end

-------------------------------------------------------------------------------- nation, fame, missions
local NATION_NAMES = { [0] = "San d'Oria", [1] = 'Bastok', [2] = 'Windurst' };
local FAME_AREAS = { { 'sandoria', "San d'Oria" }, { 'bastok', 'Bastok' }, { 'windurst', 'Windurst' }, { 'norg', 'Norg' } };
local MISSION_LOGS = { { 0, "San d'Oria" }, { 1, 'Bastok' }, { 2, 'Windurst' }, { 3, 'Rise of the Zilart', 'ROTZ' },
    { 4, 'Treasures of Aht Urhgan', 'TOAU' }, { 6, 'Chains of Promathia', 'COP' } };
-- in the Japanese game's words (i18n.NATIONS_JA, FAME_AREAS_JA, MISSION_LOGS_JA)
J.NATION_NAMES_JA = { [0] = 'サンドリア', [1] = 'バストゥーク', [2] = 'ウィンダス' };
J.FAME_AREAS_JA = { sandoria = 'サンドリア', bastok = 'バストゥーク', windurst = 'ウィンダス', norg = 'ノーグ' };
J.MISSION_LOGS_JA = { [0] = 'サンドリア', [1] = 'バストゥーク', [2] = 'ウィンダス', [3] = 'ジラートの幻影',
    [4] = 'アトルガンの秘宝', [6] = 'プロマシアの呪縛' };

-- The mission ids of the world (scripts/globals/missions.lua): the server lists a log's missions by their English
-- names, and the game's Japanese names go by id. { [log] = { [name, letters and digits only] = id } }
J.missionIds = nil;
function J.missionShown(log, st)
    if not isJa() then return st.name; end
    if J.missionIds == nil then
        J.missionIds = {};
        local logs = { SANDORIA = 0, BASTOK = 1, WINDURST = 2, ZILART = 3, TOAU = 4, COP = 6 };
        local path = serverPath('scripts\\globals\\missions.lua');
        local f = path and io.open(path, 'r');
        local at = nil;
        for row in (f and f:lines() or function() return nil; end) do
            local head = row:match('%[xi%.mission%.area%[xi%.mission%.log_id%.([%u_]+)%]%]%s*=');
            if head then
                at = logs[head];
                if at then J.missionIds[at] = J.missionIds[at] or {}; end
            elseif at then
                local name, id = row:match('^%s*(%u[%u%d_]*)%s*=%s*(%d+)');
                if name then J.missionIds[at][J.placeKey(name)] = tonumber(id); end
            end
        end
        if f then f:close(); end
    end
    local id = (J.missionIds[log] or {})[J.placeKey(st.name)];
    return id and J.missionJa(log, id) or st.name;
end

function J.missionLogName(log)
    for _, l in ipairs(MISSION_LOGS) do
        if l[1] == log then return G(l[2], J.MISSION_LOGS_JA[log]); end
    end
    return 'Mission log ' .. tostring(log);
end

function J.nationName(i)
    return G(NATION_NAMES[i], J.NATION_NAMES_JA[i]);
end

local function missionsTab()
    local n = S.nation;
    heading('Nation & missions');
    if n == nil then
        wrapped(J.tooOld(), C.bad);
        return;
    end
    local natOp = queued('nation');
    card('##xifedit_nationcard', 3, function()
        flowStart();
        local allegL = 'Allegiance';
        flow(textW(allegL));
        txt(allegL);
        for i = 0, 2 do
            local mine = natOp and natOp.value == i;
            flow(buttonW(J.nationName(i)));
            if button(J.nationName(i) .. '##xifedit_nat' .. i, mine and 'pend' or (n.nation == i and 'on' or nil)) then
                if mine or n.nation == i then
                    unqueue('nation');
                else
                    enqueue({ key = 'nation', value = i, action = 'nation ' .. i,
                              title = 'Allegiance ' .. (J.nationName(n.nation) or '?') .. ' -> ' .. J.nationName(i),
                              auto = { 'Rank points reset to 0; expeditionary force insignias taken away.' },
                              note = 'Only between missions, as in the game. The gil the game charges is not charged.' });
                end
            end
        end
        wrapped(string.format('Ranks: %s %d, %s %d, %s %d. Rank points %s.', J.nationName(0), n.ranks[0] or 1,
            J.nationName(1), n.ranks[1] or 1, J.nationName(2), n.ranks[2] or 1, comma(n.points or 0)), C.muted);
    end);

    imgui.Spacing();
    subheading('Fame');
    local lvlW = textW('9') + 2 * frameH() + 2 * PAD_X + 16;
    flowStart();
    for _, a in ipairs(FAME_AREAS) do
        local f = n.fame[a[1]] or { points = 0, level = 1 };
        local key = 'fame:' .. a[1];
        local area = G(a[2], J.FAME_AREAS_JA[a[1]]);
        S.edit.fame[a[1]] = S.edit.fame[a[1]] or { f.level };
        local buf = S.edit.fame[a[1]];
        flow(textW(area) + GAP + lvlW);
        txt(area, queued(key) and C.pendText or C.text);
        same();
        imgui.PushItemWidth(lvlW);
        if imgui.InputInt('##xifedit_fame' .. a[1], buf, 1, 1) then
            buf[1] = math.max(1, math.min(9, buf[1]));
            if buf[1] == f.level then
                unqueue(key);
            else
                enqueue({ key = key, value = buf[1], action = 'fame ' .. a[1] .. ' ' .. buf[1],
                          title = area .. ' fame level ' .. f.level .. ' -> ' .. buf[1] });
            end
        end
        imgui.PopItemWidth();
    end
    wrapped('Levels 1 to 9. Jeuno and Selbina / Rabao follow the three nations.', C.muted);

    imgui.Spacing();
    subheading('Missions');
    if S.missionLog == nil then S.missionLog = n.nation; end
    flowStart();
    for _, l in ipairs(MISSION_LOGS) do
        if logInEra(l) then
            local name = G(l[2], J.MISSION_LOGS_JA[l[1]]);
            flow(buttonW(name));
            if button(name .. '##xifedit_ml' .. l[1], S.missionLog == l[1] and 'on' or nil) then S.missionLog = l[1]; end
        end
    end
    local log = S.missionLog;
    local logName = J.missionLogName(log);
    local key = 'missions:' .. log;
    want(key, 'missions ' .. log);
    if log <= 2 and log ~= n.nation then
        wrapped('You serve ' .. (J.nationName(n.nation) or 'no nation') .. ": only its own nation's missions can be " ..
            'done. Change allegiance above first (it can go in the same Apply).', C.muted);
    end
    wrapped('"Done through" flags the missions before it done and the ones after it not done, as in the desktop app; ' ..
        "a nation's rank, the titles and the key items the missions hand out come with them (not the ones a done " ..
        'mission uses up). Missions marked not done keep their key items. Chains of Promathia counts every mission ' ..
        'before the current one as done, so only its current mission moves.', C.muted);
    local steps = S.q[key];
    if steps == nil then txt('Asking the server...', C.muted); return; end
    local mk = 'missions:' .. log;
    local op = queued(mk);
    local throughL = 'Done through here';
    local x0, w = cursorX(), avail();
    txt('None done', C.muted);
    atRight(x0, w, buttonW(throughL));
    if button(throughL .. '##xifedit_m' .. log .. '_0', (op and op.value == 0) and 'pend' or 'ghost') then
        if op and op.value == 0 then unqueue(mk); else
            enqueue({ key = mk, value = 0, action = 'missions ' .. log .. ' 0',
                      title = 'No ' .. logName .. ' missions done' });
        end
    end
    imgui.Separator();
    for i = 1, #steps do
        local st = steps[i];
        x0, w = cursorX(), avail();
        local name = J.missionShown(log, st);
        txt(st.number .. '  ' .. name, st.done and C.text or C.muted);
        if st.done then same(); tag('done', 'sub'); end
        if op and op.value == i then same(); tag('pending', 'pend'); end
        atRight(x0, w, buttonW(throughL));
        if button(throughL .. '##xifedit_m' .. log .. '_' .. i, (op and op.value == i) and 'pend' or 'ghost') then
            if op and op.value == i then unqueue(mk); else
                enqueue({ key = mk, value = i, action = 'missions ' .. log .. ' ' .. i,
                          title = logName .. ' missions done through ' .. st.number .. ' ' .. name });
            end
        end
        imgui.Separator();
    end
end

-------------------------------------------------------------------------------- key items and titles
function J.kiJa(id) return J.jaString('keyitems.names', id); end
function J.titleJa(id) return J.jaString('titles', id); end

local function kisTab()
    heading('Key items & titles');
    flowStart();
    for _, v in ipairs({ { 'kis', 'Key items' }, { 'titles', 'Titles' } }) do
        flow(buttonW(v[2]));
        if button(v[2] .. '##xifedit_kv' .. v[1], S.kiView == v[1] and 'on' or nil) then S.kiView = v[1]; end
    end
    imgui.Spacing();
    if S.kiView == 'kis' then
        local cat = readEnum('scripts\\enum\\key_item.codegen.lua');
        if cat == nil then
            wrapped("The world's key item list (server/scripts/enum/key_item.codegen.lua) can't be read here.", C.bad);
            return;
        end
        want('kis', 'kis');
        flowStart();
        searchBox('##xifedit_kifind', S.kiFind);
        local heldL = 'Held only';
        flow(checkboxW(heldL)); imgui.Checkbox(heldL .. '##xifedit_kih', S.kiHeld);
        local held = S.q.kis;
        if held == nil then txt('Asking the server...', C.muted); return; end
        local list = view('kis', cat.list, J.searchText(S.kiFind), function(e)
            return not S.kiHeld[1] or held[e.id] == true;
        end, tostring(held) .. tostring(S.kiHeld[1]), function(e) return J.kiJa(e.id); end, true);
        shownCount(#list);
        imgui.Separator();
        for i = 1, math.min(#list, SHOW_MOST) do
            local e = list[i];
            local has = held[e.id] == true;
            local key = 'ki:' .. e.id;
            local op = queued(key);
            local label = has and 'Take away' or 'Give';
            local name = isJa() and J.kiJa(e.id) or e.name;
            local x0, w = cursorX(), avail();
            txt(name, has and C.text or C.muted);
            if has then same(); tag('held', 'sub'); end
            if op then same(); tag('pending', 'pend'); end
            atRight(x0, w, buttonW(label));
            if button(label .. '##xifedit_ki' .. e.id, op and 'pend' or (has and 'ghost' or nil)) then
                if op then unqueue(key); else
                    enqueue({ key = key, action = 'ki ' .. e.id .. (has and ' off' or ' on'),
                              title = (has and 'Take away ' or 'Give ') .. name });
                end
            end
        end
        return;
    end

    local cat = readEnum('scripts\\enum\\title.codegen.lua');
    if cat == nil then
        wrapped("The world's title list (server/scripts/enum/title.codegen.lua) can't be read here.", C.bad);
        return;
    end
    want('titles', 'titles');
    local got = S.q.titles;
    local function titleShown(e) return isJa() and J.titleJa(e.id) or e.name; end
    if got and got.cur and cat.byId[got.cur] then
        txt('Shown title'); same(); txt(titleShown(cat.byId[got.cur]), C.accent);
    end
    flowStart();
    searchBox('##xifedit_titlefind', S.titleFind);
    local earnedL = 'Earned only';
    flow(checkboxW(earnedL)); imgui.Checkbox(earnedL .. '##xifedit_te', S.titleEarned);
    if got == nil then txt('Asking the server...', C.muted); return; end
    local list = view('titles', cat.list, J.searchText(S.titleFind), function(e)
        return not S.titleEarned[1] or got[e.id] == true;
    end, tostring(got) .. tostring(S.titleEarned[1]), function(e) return J.titleJa(e.id); end, true);
    shownCount(#list);
    imgui.Separator();
    local earnL, showL = 'Earn', 'Show';
    for i = 1, math.min(#list, SHOW_MOST) do
        local e = list[i];
        local earned, shown = got[e.id] == true, got.cur == e.id;
        local key = 'title:' .. e.id;
        local op = queued(key);
        local name = titleShown(e);
        local x0, w = cursorX(), avail();
        txt(name, earned and C.text or C.muted);
        if shown then same(); tag('shown', 'main'); elseif earned then same(); tag('earned', 'sub'); end
        if op then same(); tag('pending', 'pend'); end
        local bw = (earned and 0 or (buttonW(earnL) + GAP)) + buttonW(showL);
        atRight(x0, w, bw);
        if not earned then
            if button(earnL .. '##xifedit_te' .. e.id, (op and op.value == 'earn') and 'pend' or 'ghost') then
                if op then unqueue(key); else
                    enqueue({ key = key, value = 'earn', action = 'title ' .. e.id .. ' earn',
                              title = 'Earn the title ' .. name });
                end
            end
            same();
        end
        if shown then
            disabledButton(showL .. '##xifedit_ts' .. e.id);
        elseif button(showL .. '##xifedit_ts' .. e.id, (op and op.value == 'show') and 'pend' or 'ghost') then
            if op and op.value == 'show' then unqueue(key); else
                enqueue({ key = key, value = 'show', action = 'title ' .. e.id .. ' show',
                          title = 'Show the title ' .. name,
                          auto = (not earned) and { 'Earned first.' } or nil });
            end
        end
    end
end

-------------------------------------------------------------------------------- points and unlocks
-- Home Points: { index, name, era } (globals/homepoint.lua)
local HOME_POINTS = {
    { 0, "Southern San d'Oria #1", "BASE" }, { 1, "Southern San d'Oria #2", "BASE" }, { 2, "Southern San d'Oria #3", "BASE" },
    { 3, "Northern San d'Oria #1", "BASE" }, { 4, "Northern San d'Oria #2", "BASE" }, { 5, "Northern San d'Oria #3", "BASE" },
    { 6, "Port San d'Oria #1", "BASE" }, { 7, "Port San d'Oria #2", "BASE" }, { 8, "Port San d'Oria #3", "BASE" },
    { 9, "Bastok Mines #1", "BASE" }, { 10, "Bastok Mines #2", "BASE" }, { 11, "Bastok Markets #1", "BASE" },
    { 12, "Bastok Markets #2", "BASE" }, { 13, "Bastok Markets #3", "BASE" }, { 14, "Port Bastok #1", "BASE" },
    { 15, "Port Bastok #2", "BASE" }, { 16, "Metalworks #1", "BASE" }, { 17, "Windurst Waters #1", "BASE" },
    { 18, "Windurst Waters #2", "BASE" }, { 19, "Windurst Walls #1", "BASE" }, { 20, "Windurst Walls #2", "BASE" },
    { 21, "Windurst Walls #3", "BASE" }, { 22, "Port Windurst #1", "BASE" }, { 23, "Port Windurst #2", "BASE" },
    { 24, "Port Windurst #3", "BASE" }, { 25, "Windurst Woods #1", "BASE" }, { 26, "Windurst Woods #2", "BASE" },
    { 27, "Windurst Woods #3", "BASE" }, { 28, "Windurst Woods #4", "BASE" }, { 29, "Ru'Lude Gardens #1", "BASE" },
    { 30, "Ru'Lude Gardens #2", "BASE" }, { 31, "Ru'Lude Gardens #3", "BASE" }, { 32, "Upper Jeuno #1", "BASE" },
    { 33, "Upper Jeuno #2", "BASE" }, { 34, "Upper Jeuno #3", "BASE" }, { 35, "Lower Jeuno #1", "BASE" },
    { 36, "Lower Jeuno #2", "BASE" }, { 37, "Port Jeuno #1", "BASE" }, { 38, "Port Jeuno #2", "BASE" },
    { 39, "Kazham #1", "BASE" }, { 40, "Mhaura #1", "BASE" }, { 41, "Norg #1", "BASE" },
    { 42, "Rabao #1", "BASE" }, { 43, "Selbina #1", "BASE" }, { 44, "Western Adoulin #1", "SOA" },
    { 45, "Eastern Adoulin #1", "SOA" }, { 46, "Ceizak Battlegrounds #1", "SOA" }, { 47, "Foret de Hennetiel #1", "SOA" },
    { 48, "Morimar Basalt Fields #1", "SOA" }, { 49, "Yorcia Weald #1", "SOA" }, { 50, "Marjami Ravine #1", "SOA" },
    { 51, "Kamihr Drifts #1", "SOA" }, { 52, "Yughott Grotto #1", "BASE" }, { 53, "Palborough Mines #1", "BASE" },
    { 54, "Giddeus #1", "BASE" }, { 55, "Fei'Yin #1", "BASE" }, { 56, "Quicksand Caves #1", "BASE" },
    { 57, "Den of Rancor #1", "BASE" }, { 58, "Castle Zvahl Keep #1", "BASE" }, { 59, "Ru'Aun Gardens #1", "BASE" },
    { 60, "Ru'Aun Gardens #3", "BASE" }, { 61, "Ru'Aun Gardens #2", "BASE" }, { 62, "Ru'Aun Gardens #4", "BASE" },
    { 63, "Ru'Aun Gardens #5", "BASE" }, { 64, "Tavnazian Safehold #1", "BASE" }, { 65, "Aht Urhgan Whitegate #1", "BASE" },
    { 66, "Nashmau #1", "BASE" }, { 67, "Al Zahbi #1", "BASE" }, { 68, "Southern San d'Oria [ S] #1", "WOTG" },
    { 69, "Bastok Markets [S] #1", "WOTG" }, { 70, "Windurst Waters [S] #1", "WOTG" }, { 71, "Upper Delkfutt's Tower #1", "BASE" },
    { 72, "The Shrine of Ru'Avitau #1", "BASE" }, { 73, "Riverne - Site #B01 #1", "BASE" }, { 74, "Bhaflau Thickets #1", "BASE" },
    { 75, "Caedarva Mire #1", "BASE" }, { 76, "Uleguerand Range #1", "BASE" }, { 77, "Uleguerand Range #2", "BASE" },
    { 78, "Uleguerand Range #3", "BASE" }, { 79, "Uleguerand Range #4", "BASE" }, { 80, "Uleguerand Range #5", "BASE" },
    { 81, "Attohwa Chasm #1", "BASE" }, { 82, "Pso'Xja #1", "BASE" }, { 83, "Newton Movalpolos #1", "BASE" },
    { 84, "Riveren - Site #A01 #1", "BASE" }, { 85, "Al'Taieu #1", "BASE" }, { 86, "Al'Taieu #2", "BASE" },
    { 87, "Al'Taieu #3", "BASE" }, { 88, "Grand Palace of Hu'Xzoi #1", "BASE" }, { 89, "The Garden of Ru'Hmet #1", "BASE" },
    { 90, "Mount Zhayolm #1", "BASE" }, { 91, "Cape Teriggan #1", "BASE" }, { 92, "The Boyahda Tree #1", "BASE" },
    { 93, "Den of Rancor #2", "BASE" }, { 94, "Fei'Yin #2", "BASE" }, { 95, "Ifrit's Cauldron #1", "BASE" },
    { 96, "Quicksand Caves #2", "BASE" }, { 97, "Southern San d'Oria #4", "BASE" }, { 98, "Northern San d'Oria #4", "BASE" },
    { 99, "Bastok Mines #3", "BASE" }, { 100, "Bastok Markets #4", "BASE" }, { 101, "Port Bastok #3", "BASE" },
    { 102, "Metalworks #2", "BASE" }, { 103, "Windurst Waters #3", "BASE" }, { 104, "Norg #2", "BASE" },
    { 105, "Rabao #2", "BASE" }, { 106, "Aht Urhgan Whitegate #2", "BASE" }, { 107, "Aht Urhgan Whitegate #3", "BASE" },
    { 108, "Aht Urhgan Whitegate #4", "BASE" }, { 109, "Western Adoulin #2", "SOA" }, { 110, "Eastern Adoulin #2", "SOA" },
    { 111, "Xarcabard [S] #1", "WOTG" }, { 112, "Leafallia #1", "SOA" }, { 113, "Castle Zvahl Keep [S] #1", "WOTG" },
    { 114, "Qufim Island #1", "BASE" }, { 115, "Toraimorai Canal #1", "BASE" }, { 116, "Ra'Kaznar Inner Court #1", "SOA" },
    { 117, "Misareaux Coast #1", "BASE" }, { 118, "Windurst Waters #4", "BASE" }, { 119, "Windurst Woods #5", "BASE" },
    { 120, "Tavnazian Safehold #2", "BASE" }, { 121, "Tavnazian Safehold #3", "BASE" },
}
-- Survival Guides: { set, bit, name, era } (globals/teleports/survival_guide_map.lua)
local SURVIVAL_GUIDES = {
    { 0, 0, "West Ronfaure", "BASE" }, { 0, 1, "Valkurm Dunes", "BASE" }, { 0, 2, "Jugner Forest", "BASE" },
    { 0, 3, "North Gustaberg", "BASE" }, { 0, 4, "Pashhow Marshlands", "BASE" }, { 0, 5, "West Sarutabaruta", "BASE" },
    { 0, 6, "Buburimu Peninsula", "BASE" }, { 0, 7, "Beaucedine Glacier", "BASE" }, { 0, 8, "Xarcabard", "BASE" },
    { 0, 9, "Qufim Island", "BASE" }, { 0, 10, "Meriphataud Mountains", "BASE" }, { 0, 11, "The Sanctuary of Zitah", "BASE" },
    { 0, 12, "Eastern Altepa Desert", "BASE" }, { 0, 13, "Cape Teriggan", "BASE" }, { 0, 14, "Yuhtunga Jungle", "BASE" },
    { 0, 15, "Yhoator Jungle", "BASE" }, { 0, 16, "Lufaise Meadows", "BASE" }, { 0, 17, "Ruaun Gardens", "BASE" },
    { 0, 18, "Oldton Movalpolos", "BASE" }, { 0, 19, "Bostaunieux Oubliette", "BASE" }, { 0, 20, "Toraimarai Canal", "BASE" },
    { 0, 21, "The Eldieme Necropolis", "BASE" }, { 0, 22, "Crawlers Nest", "BASE" }, { 0, 23, "Garlaige Citadel", "BASE" },
    { 0, 24, "Northern San d'Oria", "BASE" }, { 0, 25, "Bastok Mines", "BASE" }, { 0, 26, "Port Windurst", "BASE" },
    { 0, 27, "Rulude Gardens", "BASE" }, { 0, 28, "La Theine Plateau", "BASE" }, { 0, 29, "Batallia Downs", "BASE" },
    { 0, 30, "Konschtat Highlands", "BASE" }, { 0, 31, "Rolanberry Fields", "BASE" }, { 1, 0, "Tahrongi Canyon", "BASE" },
    { 1, 1, "Sauromugue Champaign", "BASE" }, { 1, 2, "Fort Ghelsba", "BASE" }, { 1, 3, "Beadeaux", "BASE" },
    { 1, 4, "Davoi", "BASE" }, { 1, 5, "Castle Oztroja", "BASE" }, { 1, 6, "Castle Zvahl Baileys", "BASE" },
    { 1, 7, "Ranguemont Pass", "BASE" }, { 1, 8, "Lower Delkfutt's Tower", "BASE" }, { 1, 9, "King Ranperres Tomb", "BASE" },
    { 1, 10, "Dangruf Wadi", "BASE" }, { 1, 11, "Inner Horutoto Ruins", "BASE" }, { 1, 12, "Ordelles Caves", "BASE" },
    { 1, 13, "Gusgen Mines", "BASE" }, { 1, 14, "Maze of Shakhrami", "BASE" }, { 1, 15, "Romaeve", "BASE" },
    { 1, 16, "Western Altepa Desert", "BASE" }, { 1, 17, "Temple of Uggalepih", "BASE" }, { 1, 18, "Korroloka Tunnel", "BASE" },
    { 1, 19, "Kuftal Tunnel", "BASE" }, { 1, 20, "Sea Serpent Grotto", "BASE" }, { 1, 21, "Gustav Tunnel", "BASE" },
    { 1, 22, "Labyrinth of Onzozo", "BASE" }, { 1, 23, "Carpenters Landing", "BASE" }, { 1, 24, "Bibiki Bay", "BASE" },
    { 1, 25, "Misareaux Coast", "BASE" }, { 1, 26, "Phomiuna Aqueducts", "BASE" }, { 1, 27, "Sacrarium", "BASE" },
    { 1, 28, "Wajaom Woodlands", "BASE" }, { 1, 29, "Mamook", "BASE" }, { 1, 30, "Aydeewa Subterrane", "BASE" },
    { 1, 31, "East Ronfaure [s]", "WOTG" }, { 2, 0, "Jugner Forest [s]", "WOTG" }, { 2, 1, "Vunkerl Inlet [s]", "WOTG" },
    { 2, 2, "Batallia Downs [s]", "WOTG" }, { 2, 3, "North Gustaberg [s]", "WOTG" }, { 2, 4, "Grauberg [s]", "WOTG" },
    { 2, 5, "Pashhow Marshlands [s]", "WOTG" }, { 2, 6, "Rolanberry Fields [s]", "WOTG" }, { 2, 7, "West [s]arutabaruta [s]", "WOTG" },
    { 2, 8, "Fort Karugo Narugo [s]", "WOTG" }, { 2, 9, "Meriphataud Mountains [s]", "WOTG" }, { 2, 10, "Sauromugue Champaign [s]", "WOTG" },
    { 2, 11, "Beaucedine Glacier [s]", "WOTG" }, { 2, 12, "Castle Zvahl Baileys [s]", "WOTG" }, { 2, 13, "Garlaige Citadel [s]", "WOTG" },
    { 2, 14, "Crawlers Nest [s]", "WOTG" }, { 2, 15, "The Eldieme Necropolis [s]", "WOTG" }, { 2, 16, "Kazham", "BASE" },
    { 2, 17, "Norg", "BASE" }, { 2, 18, "Rabao", "BASE" }, { 2, 19, "Tavnazian Safehold", "BASE" },
    { 2, 20, "Aht Urhgan Whitegate", "BASE" }, { 2, 21, "Nashmau", "BASE" }, { 2, 22, "Southern [s]an Doria [s]", "WOTG" },
    { 2, 23, "Bastok Markets [s]", "WOTG" }, { 2, 24, "Windurst Waters [s]", "WOTG" }, { 2, 25, "Caedarva Mire", "BASE" },
    { 2, 26, "Arrapago Reef", "BASE" }, { 2, 27, "Halvung", "BASE" }, { 2, 28, "Behemoths Dominion", "BASE" },
    { 2, 29, "Dragons Aery", "BASE" }, { 2, 30, "Valley of Sorrows", "BASE" }, { 2, 31, "Ifrit's Cauldron", "BASE" },
    { 3, 0, "Zeruhn Mines", "BASE" }, { 3, 1, "Eastern Adoulin", "SOA" },
}
-- Assault missions by id (xi.assault.mission), ten an area, then Nyzul Isle; { first id, area }
local ASSAULTS = {
    'Leujaoam Cleansing', 'Orichalcum Survey', 'Escort Professor Chanoix', 'Shanarha Grass Conservation', 'Counting Sheep',
    'Supplies Recovery', 'Azure Experiments', 'Imperial Code', 'Red Versus Blue', 'Bloody Rondo',
    'Imperial Agent Rescue', 'Preemptive Strike', 'Sagelord Elimination', 'Breaking Morale', 'The Double Agent',
    'Imperial Treasure Retrieval', 'Blitzkrieg', 'Marids in the Mist', 'Azure Ailments', 'The Susanoo Shuffle',
    'Excavation Duty', 'Lebros Supplies', 'Troll Fugitives', 'Evade and Escape', 'Siegemaster Assassination',
    'Apkallu Breeding', 'Wamoura Farm Raid', 'Egg Conservation', 'Operation: Black Pearl', 'Better Than One',
    'Seagull Grounded', 'Requiem', 'Saving Private Ryaaf', 'Shooting Down the Baron', 'Building Bridges',
    'Stop the Bloodshed', 'Defuse the Threat', 'Operation: Snake Eyes', 'Wake the Puppet', 'The Price is Right',
    'Golden Salvage', 'Lamia No. 13', 'Extermination', 'Demolition Duty', 'Searat Salvation',
    'Apkallu Seizure', 'Lost and Found', 'Deserter', 'Desperately Seeking Cephalopods', "Bellerophon's Bliss",
    'Nyzul Isle Investigation', 'Nyzul Isle Uncharted Area Survey',
};
local ASSAULT_AREAS = { { 1, 'Leujaoam' }, { 11, 'Mamool Ja' }, { 21, 'Lebros' }, { 31, 'Periqia' }, { 41, 'Ilrusi' }, { 51, 'Nyzul Isle' } };
-- Automaton attachments: { item id, name, later (came after the 75 era) }
local ATTACHMENTS = {
    { 8449, "strobe" }, { 8450, "tension_spring" }, { 8451, "inhibitor" },
    { 8452, "tension_spring_ii" }, { 8453, "attuner" }, { 8454, "reactive_shield" },
    { 8455, "flame_holder" }, { 8456, "heat_capacitor", true }, { 8457, "strobe_ii", true },
    { 8458, "tension_spring_iii", true }, { 8459, "inhibitor_ii", true }, { 8460, "tension_spring_iv", true },
    { 8461, "heat_capacitor_ii", true }, { 8462, "speedloader", true }, { 8463, "speedloader_ii", true },
    { 8464, "ten._spring_v", true }, { 8465, "magniplug", true }, { 8466, "magniplug_ii", true },
    { 8481, "mana_booster" }, { 8482, "loudspeaker" }, { 8483, "scanner" },
    { 8484, "loudspeaker_ii" }, { 8485, "tactical_processor" }, { 8486, "tranquilizer" },
    { 8487, "ice_maker" }, { 8488, "power_cooler", true }, { 8489, "loudspeaker_iii", true },
    { 8490, "tranquilizer_ii", true }, { 8491, "amplifier", true }, { 8492, "loudspeaker_iv", true },
    { 8493, "tranquilizer_iii", true }, { 8494, "amplifier_ii", true }, { 8495, "loudspeaker_v", true },
    { 8496, "tranquilizer_iv", true }, { 8497, "arcanoclutch", true }, { 8498, "arcanoclutch_ii", true },
    { 8513, "accelerator" }, { 8514, "scope" }, { 8515, "pattern_reader" },
    { 8516, "accelerator_ii" }, { 8517, "drum_magazine" }, { 8518, "turbo_charger" },
    { 8519, "replicator" }, { 8520, "barrage_turbine", true }, { 8521, "turbo_charger_ii", true },
    { 8522, "accelerator_iii", true }, { 8523, "scope_ii", true }, { 8524, "repeater", true },
    { 8525, "accelerator_iv", true }, { 8526, "scope_iii", true }, { 8527, "scope_iv", true },
    { 8528, "truesights", true }, { 8545, "shock_absorber" }, { 8546, "armor_plate" },
    { 8547, "analyzer" }, { 8548, "armor_plate_ii" }, { 8549, "equalizer" },
    { 8550, "schurzen" }, { 8551, "hammermill" }, { 8552, "barrier_module_ii", true },
    { 8553, "shock_absorber_ii", true }, { 8554, "armor_plate_iii", true }, { 8555, "barrier_module", true },
    { 8556, "armor_plate_iv", true }, { 8557, "shock_absorber_iii", true }, { 8577, "stabilizer" },
    { 8578, "volt_gun" }, { 8579, "heat_seeker" }, { 8580, "stabilizer_ii" },
    { 8581, "target_marker" }, { 8582, "dynamo" }, { 8583, "coiler", true },
    { 8584, "galvanizer", true }, { 8585, "stabilizer_iii", true }, { 8586, "coiler_ii", true },
    { 8587, "dynamo_ii", true }, { 8588, "stabilizer_iv", true }, { 8589, "dynamo_iii", true },
    { 8590, "stabilizer_v", true }, { 8609, "mana_jammer" }, { 8610, "heatsink" },
    { 8611, "stealth_screen" }, { 8612, "mana_jammer_ii" }, { 8613, "mana_channeler" },
    { 8614, "condenser" }, { 8615, "steam_jacket", true }, { 8616, "percolator", true },
    { 8617, "mana_jammer_iii", true }, { 8618, "stealth_screen_ii", true }, { 8619, "resister", true },
    { 8620, "resister_ii", true }, { 8621, "mana_jammer_iv", true }, { 8622, "mana_channeler_ii", true },
    { 8641, "auto-repair_kit" }, { 8642, "flashbulb" }, { 8643, "damage_gauge" },
    { 8644, "auto-repair_kit_ii" }, { 8645, "eraser" }, { 8646, "optic_fiber" },
    { 8648, "vivi-valve", true }, { 8649, "vivi-valve_ii", true }, { 8650, "auto-repair_kit_iii", true },
    { 8651, "arcanic_cell", true }, { 8652, "arcanic_cell_ii", true }, { 8653, "auto-repair_kit_iv", true },
    { 8654, "optic_fiber_ii", true }, { 8655, "damage_gauge_ii", true }, { 8673, "mana_tank" },
    { 8674, "mana_converter" }, { 8675, "mana_conserver" }, { 8676, "mana_tank_ii" },
    { 8677, "smoke_screen" }, { 8678, "economizer" }, { 8680, "disruptor", true },
    { 8681, "mana_tank_iii", true }, { 8682, "regulator", true }, { 8683, "mana_tank_iv", true },
}

local POINTS = {
    { 'sandoria_cp', "San d'Oria conquest points", 'BASE' }, { 'bastok_cp', 'Bastok conquest points', 'BASE' },
    { 'windurst_cp', 'Windurst conquest points', 'BASE' }, { 'imperial_standing', 'Imperial Standing', 'TOAU' },
    { 'leujaoam_assault_point', 'Leujaoam assault points', 'TOAU' },
    { 'mamool_assault_point', 'Mamool Ja assault points', 'TOAU' },
    { 'lebros_assault_point', 'Lebros assault points', 'TOAU' },
    { 'periqia_assault_point', 'Periqia assault points', 'TOAU' },
    { 'ilrusi_assault_point', 'Ilrusi assault points', 'TOAU' },
    { 'nyzul_isle_assault_point', 'Nyzul Isle assault points', 'TOAU' }, { 'zeni_point', 'Zeni', 'TOAU' },
    { 'therion_ichor', 'Therion Ichor', 'TOAU' },
    { 'guild_fishing', 'Fishing guild points', 'BASE' }, { 'guild_woodworking', 'Woodworking guild points', 'BASE' },
    { 'guild_smithing', 'Smithing guild points', 'BASE' }, { 'guild_goldsmithing', 'Goldsmithing guild points', 'BASE' },
    { 'guild_weaving', 'Clothcraft guild points', 'BASE' }, { 'guild_leathercraft', 'Leathercraft guild points', 'BASE' },
    { 'guild_bonecraft', 'Bonecraft guild points', 'BASE' }, { 'guild_alchemy', 'Alchemy guild points', 'BASE' },
    { 'guild_cooking', 'Cooking guild points', 'BASE' },
};
-- (i18n.POINTS_JA)
J.POINTS_JA = {
    sandoria_cp = 'サンドリアのコンクェストポイント', bastok_cp = 'バストゥークのコンクェストポイント',
    windurst_cp = 'ウィンダスのコンクェストポイント', imperial_standing = '皇国軍戦績',
    leujaoam_assault_point = 'ルジャワン霊窟のアサルト戦績', mamool_assault_point = 'マムージャ兵訓練所のアサルト戦績',
    lebros_assault_point = 'レベロス風穴のアサルト戦績', periqia_assault_point = 'ペリキアのアサルト戦績',
    ilrusi_assault_point = 'イルルシ環礁のアサルト戦績', nyzul_isle_assault_point = 'ナイズル島のアサルト戦績',
    zeni_point = 'ゼニ', therion_ichor = 'Therion Ichor', guild_fishing = '釣りギルドポイント', guild_woodworking = '木工ギルドポイント',
    guild_smithing = '鍛冶ギルドポイント', guild_goldsmithing = '彫金ギルドポイント', guild_weaving = '裁縫ギルドポイント',
    guild_leathercraft = '革細工ギルドポイント', guild_bonecraft = '骨細工ギルドポイント', guild_alchemy = '錬金術ギルドポイント',
    guild_cooking = '調理ギルドポイント',
};
local OUTPOSTS = { 'Ronfaure', 'Zulkheim', 'Norvallen', 'Gustaberg', 'Derfland', 'Sarutabaruta', 'Kolshushu', 'Aragoneu',
    'Fauregandi', 'Valdeaunia', 'Qufim Island', "Li'Telor", 'Kuzotz', 'Vollbow', 'Elshimo Lowlands', 'Elshimo Uplands',
    "Tu'Lia", 'Movalpolos', 'Tavnazian Archipelago' };
local OUTPOST_ERA = { [17] = 'COP', [18] = 'COP' };
local RUNIC_PORTALS = { 'Azouph Isle', 'Dvucca Isle', 'Mamool Ja Training Grounds', 'Halvung', 'Ilrusi Atoll', 'Nyzul Isle' };

local function eraOn(tag)
    return tag == nil or tag == 'BASE' or (S.eraTags ~= nil and S.eraTags[tag] == true);
end

-- a number box that queues its change: key, the server's value, limits, and what to queue
local function numberBox(id, key, now, lo, hi, step, width, make)
    S.edit[id] = S.edit[id] or {};
    local slot = S.edit[id];
    if slot.from ~= now or slot.buf == nil then
        local q = queued(key);
        slot.buf, slot.from = { q and q.value or now }, now;
    end
    imgui.PushItemWidth(width);
    if imgui.InputInt('##xifedit_' .. id, slot.buf, step, step * 10) then
        local v = math.max(lo, math.min(hi, slot.buf[1]));
        slot.buf[1] = v;
        if v == now then unqueue(key); else enqueue(make(v)); end
    end
    imgui.PopItemWidth();
end

-- a list of things to open (warps, attachments): each with Open, and Open all (allWhich: what "all" sends, 'all' by
-- default). jaTitle: the game's Japanese name of the list (what Japanese players call these warps)
local function openList(title, id, entries, verb, action, allWhich, jaTitle)
    local open = S.openLists[id];
    local got = 0;
    for _, e in ipairs(entries) do if e.on then got = got + 1; end end
    local x0, w = cursorX(), avail();
    if imgui.Selectable(string.format('%s %s  %d/%d##xifedit_ol%s', open and 'v' or '>', G(title, jaTitle), got, #entries, id),
            false) then
        S.openLists[id] = not open;
    end
    if got < #entries then
        local key = id .. ':all';
        local op = queued(key);
        local allL = verb .. ' all';
        same();
        atRight(x0, w, buttonW(allL));
        if button(allL .. '##xifedit_all' .. id, op and 'pend' or 'ghost') then
            if op then unqueue(key); else
                enqueue({ key = key, action = action .. ' ' .. (allWhich or 'all') .. ' on',
                          title = verb .. ' all ' .. G(title:lower(), jaTitle) });
            end
        end
    end
    if not open then return; end
    for _, e in ipairs(entries) do
        local key = id .. ':' .. e.key;
        local op = queued(key);
        local ex, ew = cursorX(), avail();
        txt('   ' .. e.name, e.on and C.text or C.muted);
        if e.on then same(); tag(({ unlock = 'unlocked', clear = 'cleared' })[verb:lower()] or 'open', 'sub'); end
        if op then same(); tag('pending', 'pend'); end
        if not e.on then
            atRight(ex, ew, buttonW(verb));
            if button(verb .. '##xifedit_o' .. id .. e.key, op and 'pend' or nil) then
                if op then unqueue(key); else
                    enqueue({ key = key, action = action .. ' ' .. e.key .. ' on',
                              title = verb .. ' ' .. e.name });
                end
            end
        end
    end
end

local function unlocksTab()
    heading('Points & unlocks');
    want('unlocks', 'unlocks');
    local u = S.q.unlocks;
    if u == nil then txt('Asking the server...', C.muted); return; end
    local ft, pt = u.ft or {}, u.pt or {};
    local numW = textW('9999999') + 2 * frameH() + 2 * PAD_X + 16;

    subheading('Points');
    for _, p in ipairs(POINTS) do
        if eraOn(p[3]) and pt[p[1]] ~= nil then
            local x0, w = cursorX(), avail();
            local name = G(p[2], J.POINTS_JA[p[1]]);
            txt(name, queued('pt:' .. p[1]) and C.pendText or C.text);
            atRight(x0, w, numW);
            numberBox('pt_' .. p[1], 'pt:' .. p[1], pt[p[1]], 0, 9999999, 100, numW, function(v)
                return { key = 'pt:' .. p[1], value = v, action = 'points ' .. p[1] .. ' ' .. v,
                         title = name .. ' ' .. comma(pt[p[1]]) .. ' -> ' .. comma(v) };
            end);
        end
    end
    do
        local x0, w = cursorX(), avail();
        local meritL = 'Unspent merit points';
        txt(meritL, queued('merits') and C.pendText or C.text);
        atRight(x0, w, numW);
        numberBox('merits', 'merits', ft.merits or 0, 0, ft.meritmax or 30, 1, numW, function(v)
            return { key = 'merits', value = v, action = 'merits ' .. v, title = meritL .. ' -> ' .. v,
                     note = 'Merit points are earned at the level cap; spend them in the game.' };
        end);
    end

    imgui.Spacing();
    subheading('Bags');
    do
        local x0, w = cursorX(), avail();
        txt(string.format('Gobbiebag parts (inventory %d slots)', ft.inv or 0), queued('gobbie') and C.pendText or C.text);
        atRight(x0, w, numW);
        numberBox('gobbie', 'gobbie', ft.gobbie or 0, 0, 10, 1, numW, function(v)
            return { key = 'gobbie', value = v, action = 'gobbiebag ' .. v,
                     title = 'Gobbiebag: ' .. (v > 0 and ('Parts 1-' .. v .. ' complete') or 'no part done'),
                     auto = { 'The inventory (and the Mog Satchel) grow to match.' } };
        end);
        if (ft.start or 0) >= 80 then
            wrapped('This world starts every bag at ' .. ft.start .. ' slots, so the parts change only the quest log.', C.muted);
        end
        x0, w = cursorX(), avail();
        txt(string.format('Mog Sack slots (%s)', (ft.sack or 0) > 0 and 'bought' or 'not bought'),
            queued('sack') and C.pendText or C.text);
        atRight(x0, w, numW);
        numberBox('sack', 'sack', ft.sack or 0, 0, 80, 5, numW, function(v)
            if v > 0 and v < 30 then v = 30; end
            v = v - v % 5;
            return { key = 'sack', value = v, action = 'sack ' .. v,
                     title = v > 0 and ('Mog Sack -> ' .. v .. ' slots')
                         or 'Close the Mog Sack' };
        end);
    end
    if eraOn('TOAU') then
        local exp, now = ft.lexp or 0, ft.lnow or 0;
        local text = exp == 0 and 'never opened' or ((exp == -1 or exp < now) and 'lease run out' or
            (exp >= 2147483647 and 'leased for good' or
             (math.floor((exp - now) / 86400) .. ' days left')));
        local lockerL = 'Mog Locker: ';
        flowStart();
        flow(textW(lockerL .. text));
        txt(lockerL .. text, queued('locker') and C.pendText or C.text);
        local op = queued('locker');
        for _, st in ipairs({ { 'lease max', 'Lease for good' }, { 'lease 30', 'Lease 30 days' },
                              { 'expired', 'Run out' }, { 'closed', 'Close' } }) do
            local label = st[2];
            flow(buttonW(label));
            if button(label .. '##xifedit_lk' .. st[1], (op and op.value == st[1]) and 'pend' or 'ghost') then
                if op and op.value == st[1] then unqueue('locker'); else
                    enqueue({ key = 'locker', value = st[1], action = 'locker ' .. st[1],
                              title = 'Mog Locker: ' .. st[2]:lower() });
                end
            end
        end
        if exp ~= 0 then
            local aop = queued('lockacc');
            for i, a in ipairs({ { 'Al Zahbi only', 'アルザビのみ' }, { 'All areas', '全エリア' } }) do
                local label = G(a[1], a[2]);
                flow(buttonW(label));
                local mine = aop and aop.value == i - 1;
                if button(label .. '##xifedit_la' .. i, mine and 'pend' or ((ft.lacc or 0) == i - 1 and 'on' or 'ghost')) then
                    if mine or (ft.lacc or 0) == i - 1 then unqueue('lockacc'); else
                        enqueue({ key = 'lockacc', value = i - 1, action = 'locker lease max ' .. (i - 1),
                                  title = 'Mog Locker access: ' .. G(a[1]:lower(), a[2]) });
                    end
                end
            end
        end
    end

    imgui.Spacing();
    subheading('Warps');
    wrapped('Opened as the game opens them. Closing one again has no live counterpart: use the desktop app for that.', C.muted);
    local nation = (S.nation and S.nation.nation) or 0;
    local outs = {};
    for r = 0, #OUTPOSTS - 1 do
        if eraOn(OUTPOST_ERA[r]) then
            outs[#outs + 1] = { key = tostring(r), name = J.placeName(OUTPOSTS[r + 1]),
                                on = bit.band(ft.outposts or 0, bit.lshift(1, r + 5)) ~= 0 };
        end
    end
    openList('Outposts (' .. (({ [0] = "San d'Oria", 'Bastok', 'Windurst' })[nation] or '?') .. ')', 'outpost', outs, 'Open',
        'outpost', nil, 'アウトポストワープ (' .. (J.NATION_NAMES_JA[nation] or '?') .. ')');
    if eraOn('TOAU') then
        local runic = {};
        for n, name in ipairs(RUNIC_PORTALS) do
            runic[#runic + 1] = { key = tostring(n), name = J.placeName(name), on = bit.band(ft.runic or 0, bit.lshift(1, n)) ~= 0 };
        end
        openList('Runic portals (staging points)', 'runic', runic, 'Open', 'runic', nil, '移送の幻灯');
        wrapped('Their portals back stay shut before Immortal Sentries and while you hold the Supplies Package: hand ' ..
            'it to the Immortal by the portal (none at Nyzul Isle).', C.muted);
    end
    local hps = {};
    for _, hp in ipairs(HOME_POINTS) do
        if eraOn(hp[3]) then
            hps[#hps + 1] = { key = tostring(hp[1]), name = J.homePointName(hp[2]), on = (u.hp or {})[tostring(hp[1])] == true };
        end
    end
    openList('Home Points', 'homepoint', hps, 'Open', 'homepoint', nil, 'ホームポイント');
    local sgs = {};
    for _, g in ipairs(SURVIVAL_GUIDES) do
        if eraOn(g[4]) then
            local k = g[1] .. ':' .. g[2];
            sgs[#sgs + 1] = { key = k, name = J.zoneName(g[3]), on = (u.sg or {})[k] == true };
        end
    end
    openList('Survival Guides', 'guide', sgs, 'Open', 'guide', nil, 'サバイバルガイド');

    if eraOn('TOAU') then
        imgui.Spacing();
        subheading('Automaton attachments');
        if (ft.pup or 0) == 0 then
            wrapped("You aren't a Puppetmaster yet: unlocking needs Bypass.", C.muted);
        end
        local ats = {};
        for _, a in ipairs(ATTACHMENTS) do
            if not a[3] or eraOn('SOA') then
                local name = isJa() and J.itemJa(a[1]) or prettyName(a[2]);
                ats[#ats + 1] = { key = tostring(a[1]), name = name, on = (u.at or {})[tostring(a[1])] == true };
            end
        end
        openList('Attachments', 'attachment', ats, 'Unlock', 'attachment', nil, 'アタッチメント');

        imgui.Spacing();
        subheading('Assaults cleared');
        wrapped('Your rank is the Wildcat Badge you hold (Key items). A Second Lieutenant or higher with every assault ' ..
            'through Nyzul Isle Investigation cleared holds 4 assault tags.', C.muted);
        for _, area in ipairs(ASSAULT_AREAS) do
            local list = {};
            for id = area[1], area[1] == 51 and #ASSAULTS or area[1] + 9 do
                list[#list + 1] = { key = tostring(id), name = ASSAULTS[id], on = (u.as or {})[tostring(id)] == true };
            end
            openList(area[2], 'assault' .. area[1], list, 'Clear', 'assault', 'area' .. area[1]);
        end
    end
end

-- { title, text }
local DESKTOP_ONLY = {
    { 'Name, race, face and size', 'The game reads them only at log-in, so they change with the character logged out.' },
    { 'Job levels other than your main job, and locking a job again',
      'The server changes the level of the job you are on. Change jobs at your Mog House to set another one.' },
    { 'Single merit upgrades', 'Set unspent merit points under Points & unlocks, then spend them at a moogle.' },
    { 'The delivery box, one row at a time, mailing gil, and repairing its numbering',
      'Collect all and mailing items work here (Bags, and Items & Gil).' },
    { 'Closing warps, locking automaton attachments and un-clearing assaults', 'They open here, but only the desktop app takes them back.' },
    { 'Taking back a quest that unlocked a job or support jobs', 'That would lock the job again.' },
    { 'Sending the character to its home point', 'For a character stuck where it can\'t move. Here, warp home the usual way.' },
    { 'Backups', 'The desktop app keeps one before every save, and puts them back. This window makes none: back up ' ..
      'with the desktop app or the launcher before big changes.' },
};

local function desktopTab()
    heading('Desktop app only');
    wrapped('These change with the character logged out, in the XI Forever Character Editor on this PC.', C.muted);
    for _, row in ipairs(DESKTOP_ONLY) do
        imgui.Spacing();
        txt(row[1]);
        wrapped(row[2], C.muted);
    end
end

local TABS = { { 'jobs', 'Jobs', jobsTab }, { 'items', 'Items & Gil', itemsTab }, { 'bags', 'Bags', bagsTab },
               { 'spells', 'Spells', spellsTab }, { 'skills', 'Skills', skillsTab }, { 'quests', 'Quests', questsTab },
               { 'missions', 'Nation & missions', missionsTab }, { 'kis', 'Key items & titles', kisTab },
               { 'unlocks', 'Points & unlocks', unlocksTab }, { 'desktop', 'Desktop app only', desktopTab } };

-------------------------------------------------------------------------------- the language switch
-- The choice is kept in <Ashita>\config\addons\xifedit\lang.txt; with none yet, the desktop app's
-- (%LOCALAPPDATA%\XIForeverCharEditor\settings.json, "lang"), else English. Japanese needs a Japanese font from
-- Windows: one is loaded with the add-on (adding a font in the middle of a frame can crash the game), and without one
-- Japanese can't be picked.
local LANG = {
    FONTS = { 'meiryo.ttc', 'YuGothM.ttc', 'msgothic.ttc' },
    WHY = 'Japanese game names need a Japanese font (meiryo.ttc, YuGothM.ttc or msgothic.ttc in Windows\\Fonts), and ' ..
        'none could be loaded: they stay in English.',
};

function LANG.folder()
    local ok, base = pcall(function() return AshitaCore:GetInstallPath(); end);
    if not ok or type(base) ~= 'string' or base == '' then return nil; end
    if not base:match('[/\\]$') then base = base .. '\\'; end
    return base .. 'config\\addons\\xifedit\\';
end

function LANG.saved()
    local dir = LANG.folder();
    local f = dir and io.open(dir .. 'lang.txt', 'r');
    if not f then return nil; end
    local text = f:read('*a') or '';
    f:close();
    return text:match('%a+');
end

function LANG.save(code)
    local dir = LANG.folder();
    if not dir then return; end
    if ashita and ashita.fs and ashita.fs.create_directory then
        pcall(ashita.fs.create_directory, (dir:gsub('xifedit\\$', '')));
        pcall(ashita.fs.create_directory, dir);
    end
    pcall(function()
        local f = io.open(dir .. 'lang.txt', 'w');
        if f then f:write(code); f:close(); end
    end);
end

function LANG.desktop()
    local base = os.getenv('LOCALAPPDATA');
    local f = base and base ~= '' and io.open(base .. '\\XIForeverCharEditor\\settings.json', 'r');
    if not f then return nil; end
    local text = f:read('*a') or '';
    f:close();
    return text:match('"lang"%s*:%s*"(%a+)"');
end

-- the first Japanese font that loads (on the load event only)
function LANG.loadFont()
    local dir = (os.getenv('WINDIR') or 'C:\\Windows') .. '\\Fonts\\';
    for _, file in ipairs(LANG.FONTS) do
        local path = dir .. file;
        local there = nil;
        if ashita and ashita.fs and ashita.fs.exists then
            local ok, e = pcall(ashita.fs.exists, path);
            if ok then there = e == true; end
        end
        if there == nil then
            local f = io.open(path, 'rb');
            there = f ~= nil;
            if f then f:close(); end
        end
        if there then
            local ok, face = pcall(imgui.AddFontFromFileTTF, path, 18);
            if ok and face then S.font = face; return; end
        end
    end
end

-- picks the window's language; false (and says why) when Japanese has no font
function LANG.set(code)
    code = code == 'ja' and 'ja' or 'en';
    if code == 'ja' and not S.font then
        S.langWhy = true;
        print(LANG.WHY);
        return false;
    end
    S.langWhy = nil;
    if S.lang ~= code then
        S.lang = code;
        LANG.save(code);
        if S.server then S.langToSend = code; end   -- the server answers in it from now on
    end
    return true;
end

-- runs fn with the Japanese font pushed (when there is one and push is true); popped again whatever fn does
function LANG.withFont(push, fn)
    local pushed = push and S.font ~= nil and pcall(function() imgui.PushFont(S.font, imgui.GetFontSize()); end);
    local ok, err = pcall(fn);
    if pushed then pcall(imgui.PopFont); end
    if not ok then error(err, 0); end
    return err;
end

-------------------------------------------------------------------------------- the window

local function header()
    flowStart();
    local title = ' Character Editor';
    flow(textW('XI Forever' .. title) * 1.2);
    fontScale(1.2);
    txt('XI Forever', C.accent); same(0); txt(title);
    fontScale(1.0);
    local v = 'v' .. addon.version .. ' by NaturalGhast + v' .. OWN_VERSION .. ' by Kenny Wong';
    flow(textW(v)); txt(v, C.muted);
    -- English / 日本語 (without a Japanese font the second says Japanese, and picking it says why)
    local jaL = S.font and '日本語' or 'Japanese';
    flow(buttonW('English') + GAP + buttonW(jaL));
    if button('English##xifedit_langen', S.lang == 'en' and 'on' or 'ghost') then LANG.set('en'); end
    same();
    local pick = LANG.withFont(S.lang ~= 'ja', function()
        return button(jaL .. '##xifedit_langja', S.lang == 'ja' and 'on' or 'ghost');
    end);
    if pick then LANG.set('ja'); end
    local function addPill(label, kind) flow(textW(label) + 16); pill(label, kind); end
    if S.isLocal then
        local status = S.status or 'Not asked yet';
        addPill(S.refused and 'Refused' or (S.server and 'Your world on this PC'
                or status), S.refused and 'bad' or (S.server and 'ok' or 'warn'));
        if S.server and S.server.version and J.older(S.server.version, SERVER_NEEDED) then
            -- an older world half misses what this add-on asks for
            addPill('World has v' .. S.server.version .. ', needs v' .. SERVER_NEEDED .. ': restart the world', 'warn');
        end
        if S.char then
            local sub = S.char.sub ~= '-' and S.char.sub or '';
            addPill(string.format('%s  %s%d/%s%d  -  cap %d', S.char.name, J.jobShort(S.char.main), S.char.mlvl,
                sub ~= '' and J.jobShort(sub) or '', S.char.slvl, S.char.cap));
        end
        if S.busy then addPill('Asking the server...', 'warn');
        elseif S.server then
            local refresh = 'Refresh';
            flow(buttonW(refresh));
            if button(refresh .. '##xifedit_refresh') then S.result = nil; ask('hello'); end
        end
    else
        addPill('Not available here', 'bad');
    end
    if S.langWhy then wrapped(LANG.WHY, C.warn); end
end

local function nav()
    for _, t in ipairs(TABS) do
        local on = S.tab == t[1];
        styled({ { 'ImGuiCol_Button', on and C.panel2 or C.none }, { 'ImGuiCol_ButtonHovered', C.panel },
                 { 'ImGuiCol_Border', on and C.line or C.none }, { 'ImGuiCol_Text', on and C.text or C.muted } },
               { { 'ImGuiStyleVar_ButtonTextAlign', { 0, 0.5 } }, { 'ImGuiStyleVar_FramePadding', { 10, 8 } } }, function()
            if imgui.Button(t[2] .. '##xifedit_tab' .. t[1], { -1, 0 }) then S.tab = t[1]; end
        end);
    end
end

local function pending()
    heading('Pending changes');
    if #S.queue == 0 then
        wrapped('Nothing yet. Changes you make wait here until you Apply them.', C.muted);
    end
    for i, op in ipairs(S.queue) do
        local x0, w = cursorX(), avail();
        local xW = S.applying and 0 or buttonW('x');
        imgui.PushTextWrapPos(x0 + w - xW - GAP);
        imgui.TextWrapped((i .. '. ' .. op.title):gsub('%%', '%%%%'));
        imgui.PopTextWrapPos();
        if not S.applying then
            atRight(x0, w, xW);
            if button('x##xifedit_unq' .. i, 'ghost') then table.remove(S.queue, i); break; end
        end
        imgui.Indent(16);
        for _, line in ipairs(op.auto or {}) do
            txt('auto', C.auto); same(); wrapped(line);
        end
        if op.note then wrapped(op.note, C.muted); end
        if op.ok == false and op.answer then wrapped(op.answer, C.bad); end
        if op.ok == false and op.bypass and not S.applying then
            if button('Bypass##xifedit_byp' .. i, 'pend') then bypass(op); end
        end
        imgui.Unindent(16);
    end
    imgui.Spacing();
    wrapped('Each change is sent top to bottom when you Apply. The server checks each one again; an error stops the ' ..
        'rest, so you can fix it or take it off.', C.muted);
    imgui.Spacing();
    local x0, w = cursorX(), avail();
    local clearL = 'Clear';
    if S.applying or #S.queue == 0 then disabledButton(clearL);
    elseif button(clearL .. '##xifedit_clear', 'ghost') then S.queue = {}; end
    local label = S.applying and 'Applying...' or 'Apply';
    atRight(x0, w, buttonW(label));
    if S.applying then disabledButton(label);
    elseif #S.queue == 0 or S.busy then disabledButton(label);
    elseif button(label .. '##xifedit_apply', 'primary') then apply(); end

    if S.applied and #S.applied > 0 then
        imgui.Spacing();
        subheading('Last applied');
        for _, a in ipairs(S.applied) do
            wrapped(a.text, a.ok and C.ok or C.bad);
        end
    end
    if S.result then wrapped(S.result.text, S.result.ok and C.ok or C.bad); end
end

local function body()
    local total, h = avail();
    local navW = 0;
    for _, t in ipairs(TABS) do navW = math.max(navW, buttonW(t[2]) + 24); end
    region('##xifedit_nav', navW, h, false, nav);
    same();
    local w = avail();
    local pendW = math.min(420, math.max(260, total * 0.27));
    styled({ { 'ImGuiCol_ChildBg', C.panel } }, { { 'ImGuiStyleVar_WindowPadding', { 18, 16 } } }, function()
        region('##xifedit_panel', math.max(300, w - pendW - GAP), h, true, function()
            local again = 'Ask again##xifedit_again';
            if not S.isLocal then
                heading('Not available here');
                wrapped(S.why, C.bad);
            elseif S.refused then
                heading('The server refused');
                wrapped(S.refused, C.bad);
                if button(again) then S.refused = nil; ask('hello'); end
            elseif S.char == nil or S.rules == nil then
                heading('Connecting');
                txt(S.busy and 'Asking your world\'s server...'
                    or 'No answer yet.', C.muted);
                if not S.busy and button(again) then ask('hello'); end
            else
                for _, t in ipairs(TABS) do
                    if S.tab == t[1] then t[3](); end
                end
            end
        end);
        same();
        region('##xifedit_pending', 0, h, true, pending);
    end);
end

local function draw()
    if not S.open[1] then return; end
    uid = 0;
    imgui.SetNextWindowSize({ 1320, 800 }, ImGuiCond_FirstUseEver);
    pcall(imgui.SetNextWindowSizeConstraints, { 820, 480 }, { 6000, 4000 });
    -- in Japanese the whole window is drawn with the Japanese font (pushed before Begin, popped after End)
    local font = S.lang == 'ja' and S.font ~= nil and pcall(function() imgui.PushFont(S.font, imgui.GetFontSize()); end);
    local n = push(WINDOW_COLORS, WINDOW_VARS);
    -- (### keeps one window, its place and size, in both languages)
    local shown = imgui.Begin('XI Forever Character Editor###xifedit', S.open,
        rawget(_G, 'ImGuiWindowFlags_NoCollapse') or 0);
    local ok, err = true, nil;
    if shown then
        ok, err = pcall(function()
            if S.drawError then wrapped('Window error: ' .. S.drawError, C.bad); end
            header();
            imgui.Separator();
            body();
        end);
    end
    imgui.End();
    pop(n);
    if font then pcall(imgui.PopFont); end
    if not ok then
        -- shown in the window instead of unloading the add-on; printed once to the log
        if S.drawError ~= tostring(err) then
            S.drawError = tostring(err);
            print('[xifedit] window error: ' .. S.drawError);
        end
    else
        S.drawError = nil;
    end
end

-------------------------------------------------------------------------------- events
ashita.events.register('load', 'xifedit_load', function ()
    checkLocal();
    LANG.loadFont();
    if (LANG.saved() or LANG.desktop()) == 'ja' then
        if S.font then S.lang = 'ja'; else S.langWhy = true; end
    end
    -- one line in the chat log, so a player whose add-on loads with the game knows how to open it
    if S.isLocal then
        J.say('[xifedit] Character Editor v' .. FULL_VERSION .. ' loaded. Type /xifedit to open it.');
    else
        J.say('[xifedit] Character Editor v' .. FULL_VERSION .. ' loaded, but it works only on your own XI: Forever ' ..
            'Offline world on this PC. Type /xifedit for why.');
    end
end);

ashita.events.register('command', 'xifedit_command', function (e)
    local args = e.command:args();
    if #args == 0 or args[1]:lower() ~= '/xifedit' then return; end
    e.blocked = true;
    if args[2] and args[2]:lower() == 'lang' then
        local code = (args[3] or ''):lower();
        if code ~= 'ja' and code ~= 'en' then
            J.say('[xifedit] Type /xifedit lang ja for Japanese game names, /xifedit lang en for English.');
        elseif LANG.set(code) then
            J.say(code == 'ja' and '[xifedit] Game names are in Japanese (the window stays in English).'
                or '[xifedit] Game names are in English.');
        end
        return;
    end
    S.open[1] = not S.open[1];
    if S.open[1] and S.isLocal and S.server == nil and not S.busy then ask('hello'); end
end);

ashita.events.register('d3d_present', 'xifedit_present', function ()
    if S.typedFallback and os.clock() >= S.typedFallback and S.isLocal then
        S.typedFallback = nil;
        pcall(function() AshitaCore:GetChatManager():QueueCommand(1, '/say !xifedit ' .. (S.lastAction or 'hello')); end);
    end
    -- the language the server should answer in, once nothing else is out
    if S.langToSend and S.server and S.isLocal and not S.busy and not S.applying then
        local code = S.langToSend;
        S.langToSend = nil;
        ask('lang ' .. code);
    end
    -- items on their way to a bag: moved as soon as the game shows them in the inventory, then checked
    for i = #S.moves, 1, -1 do
        local m = S.moves[i];
        local it = itemAt(0, m.slot);
        local here = it ~= nil and it.Id == m.id;
        local now = os.clock();
        local done, failed = false, nil;
        if m.sentAt == nil then
            if here then
                sendMove(0, m.slot, m.bag, tonumber(it.Count) or m.qty);
                m.sentAt = now;
            elseif now - m.since > 6 then
                failed = 'never showed up in the inventory';
            end
        elseif not here then
            done = true;
        elseif now - m.sentAt > 5 then
            failed = 'stayed in your inventory: the game would not move it there';
        end
        if done or failed then
            local name = itemName(m.id);
            local bag = BAG_NAMES[m.bag] and J.bagName(m.bag) or 'bag';
            S.applied = S.applied or {};
            if done then
                S.applied[#S.applied + 1] = { ok = true, text = string.format('%d x %s moved to the %s.', m.qty, name, bag) };
            else
                S.applied[#S.applied + 1] = { ok = false, text = string.format('%d x %s %s (%s).', m.qty, name, failed, bag) };
            end
            table.remove(S.moves, i);
        end
    end
    AUTO.tick();
    STACK.tick();
    -- a question that never got an answer frees the window after a while
    if S.busy and S.sentAt and os.clock() - S.sentAt > 12 then
        S.busy, S.applying, S.status, S.qAsk = false, false, 'No answer', nil;
        if S.current then
            S.current.ok, S.current.answer = false, 'The server did not answer.';
            opFinished();
        end
    end
    draw();
end);

ashita.events.register('text_in', 'xifedit_text_in', function (e)
    local text = e.message_modified or e.message or '';
    local at = text:find('xifedit:', 1, true);
    if at then
        e.blocked = true;                          -- data for the window, not for the chat log
        if S.isLocal then onLine((text:sub(at + 8):gsub('[%c]', ''))); end
        return;
    end
    -- the echo of a typed question and the client's generic line after it
    if S.sentAt and os.clock() - S.sentAt < 6 and (text:find('!xifedit', 1, true) or text:match('A command error occurred')) then
        e.blocked = true;
    end
end);
