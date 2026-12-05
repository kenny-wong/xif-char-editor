--[[
XI Forever Character Editor, in-game (Ashita v4 add-on), by NaturalGhast. Phase 2: gil, levels, the cap, and items (with an item browser), laid out like the desktop app.

ONLY FOR YOUR OWN XI: FOREVER OFFLINE WORLD, PLAYED ON THIS PC. The add-on reads the address the game was started
for (xiloader's --server) and does nothing at all, not even a hello to the server, unless it is this PC
(127.x.x.x, localhost or ::1). The server half (server/modules/custom/late/xifedit.lua) refuses on its own too: on a
server that isn't an XI: Forever Offline world started by its launcher, for a co-op visitor, and while the world is
hosting co-op, it answers nothing but a refusal.

/xifedit opens and closes the window.
]]
addon.name    = 'xifedit';
addon.author  = 'NaturalGhast';
addon.version = '2.1.0';
addon.desc    = 'XI Forever Character Editor in the game: for your own offline world on this PC only.';
addon.link    = 'https://github.com/NaturalGhast/xif-char-editor';

require('common');
local imgui = require('imgui');
local ffi = require('ffi');

ffi.cdef[[
    const wchar_t* GetCommandLineW(void);
    int WideCharToMultiByte(unsigned int cp, unsigned long flags, const wchar_t* w, int wn, char* s, int sn, const char* d, int* u);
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
};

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

local function onLine(payload)
    S.typedFallback = nil;
    local kind, rest = payload:match('^(%a+)|?(.*)$');
    if kind == 'more' then
        if S.continues == 'answer' and S.current then S.current.answer = (S.current.answer or '') .. ' ' .. rest;
        elseif S.continues == 'answer' and S.result then S.result.text = S.result.text .. ' ' .. rest;
        elseif S.continues == 'refused' and S.refused then S.refused = S.refused .. ' ' .. rest; end
        return;
    end
    S.continues = nil;
    if kind == 'hello' then
        local version, private = rest:match('^([^|]*)|(%a+)$');
        S.server, S.refused = { version = version }, nil;
        S.status = 'Connected';
        if private == 'private' then ask('state'); end
    elseif kind == 'refused' then
        local _, why = rest:match('^([^|]*)|(.*)$');
        S.refused, S.server, S.char = why or rest, nil, nil;
        S.continues = 'refused';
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
    elseif (kind == 'pt' or kind == 'ft' or kind == 'hp' or kind == 'sg' or kind == 'at') and S.qAsk then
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
                if i then b[tonumber(i)] = { number = number, name = name, done = done == '1' }; end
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
        opAnswered(kind == 'done', rest, kind == 'need');
        S.continues = 'answer';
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
                    skill = tonumber(it.Skill) or 0, shield = tonumber(it.ShieldSize) or 0 };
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

local JOB_ORDER = { 'WAR', 'MNK', 'WHM', 'BLM', 'RDM', 'THF', 'PLD', 'DRK', 'BST', 'BRD', 'RNG', 'SAM', 'NIN', 'DRG',
                    'SMN', 'BLU', 'COR', 'PUP', 'DNC', 'SCH', 'GEO', 'RUN' };
local ALL_JOBS = 0;
for i = 1, #JOB_ORDER do ALL_JOBS = bit.bor(ALL_JOBS, bit.lshift(1, i)); end

local function jobsText(mask)
    if mask == 0 then return ''; end
    if bit.band(mask, ALL_JOBS) == ALL_JOBS then return 'All jobs'; end
    local t = {};
    for i, abbr in ipairs(JOB_ORDER) do
        if bit.band(mask, bit.lshift(1, i)) ~= 0 then t[#t + 1] = abbr; end
    end
    if #t > 6 then return #t .. ' jobs'; end
    return table.concat(t, ' ');
end

-- the items that pass the filters, sorted; cached until a filter changes
local filtered = { key = nil, list = {} };

local function filterItems(f, maxLevel)
    local key = table.concat({ f.cat or '', f.group or '', f.text, f.job, f.maxLvl, tostring(f.hideRare), tostring(f.hideEx),
                               tostring(f.giveable), f.sort }, '|');
    if filtered.key == key then return filtered.list; end
    local words = {};
    for w in f.text:lower():gmatch('%S+') do words[#words + 1] = w; end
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
            for _, w in ipairs(words) do
                if not it.lower:find(w, 1, true) then ok = false; break; end
            end
        end
        if ok then list[#list + 1] = it; end
    end
    if f.sort == 'level' then
        table.sort(list, function(a, b) return a.level < b.level or (a.level == b.level and a.lower < b.lower); end);
    else
        table.sort(list, function(a, b) return a.lower < b.lower; end);
    end
    filtered.key, filtered.list = key, list;
    return list;
end

-- an item's name: from the catalog once it is built, else straight from the game's item data
local function itemName(id)
    if catalog.byId[id] then return catalog.byId[id].name; end
    local ok, name = pcall(function()
        local it = AshitaCore:GetResourceManager():GetItemById(id);
        return it and it.Name and it.Name[1];
    end);
    return ok and type(name) == 'string' and name ~= '' and name or ('item ' .. id);
end

local function itemDescription(id)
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
                        if c.mlvl > step then lines[2] = c.main .. ' lowered ' .. c.mlvl .. ' -> ' .. step .. '.'; end
                    end
                    enqueue({ key = 'cap', value = step, action = 'cap ' .. step,
                              title = 'Level cap ' .. c.cap .. ' -> ' .. step, auto = lines });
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
            atRight(x0, w, buttonW('Unlock'));
            if button('Unlock##xifedit_subjob', subOp and 'pend' or nil) then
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
    local actW = math.max(buttonW('Main') + GAP + buttonW('Support'), textW('not in this era'));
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
            for _, j in ipairs(JOB_NAMES) do
                local abbr, name = j[1], j[2];
                local level = S.jobs[abbr] or 0;
                local isMain, isSub = abbr == c.main, abbr == c.sub;
                local has, era = hasJob(abbr), inEra(abbr);
                local unlockOp = queued('unlock:' .. abbr);
                imgui.TableNextRow();
                imgui.TableNextColumn();
                local dim = not has and not isMain;
                txt(abbr, dim and C.muted or C.text); same(); txt(name, C.muted);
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
                                      title = c.main .. ' -> level ' .. l, auto = lines,
                                      note = 'Experience in the level resets to 0.' });
                        end
                    end
                    imgui.PopItemWidth();
                else
                    txt(level > 0 and tostring(level) or '-', C.muted);
                end

                imgui.TableNextColumn();
                if not era then
                    txt('not in this era', C.muted);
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
                    if button('Main##xifedit_main' .. abbr, isMain and 'on' or (mainPend and 'pend' or nil)) then
                        if isMain or mainPend then
                            unqueue('main');
                        else
                            enqueue({ key = 'main', value = abbr, action = 'main ' .. abbr,
                                      title = 'Main job ' .. c.main .. ' -> ' .. abbr,
                                      auto = isSub and { 'Support job cleared: ' .. abbr .. ' was it.' } or nil });
                        end
                    end
                    same();
                    local subPend = supOp and supOp.value == abbr;
                    local offPend = isSub and supOp and supOp.value == 'none';
                    if isMain then
                        disabledButton('Support##xifedit_sup' .. abbr);
                    elseif button('Support##xifedit_sup' .. abbr,
                            (subPend or offPend) and 'pend' or (isSub and 'on' or nil)) then
                        if subPend or offPend then
                            unqueue('sub');
                        elseif isSub then
                            enqueue({ key = 'sub', value = 'none', action = 'sub none',
                                      title = 'Remove the support job ' .. abbr });
                        else
                            enqueue({ key = 'sub', value = abbr, action = 'sub ' .. abbr,
                                      title = 'Support job ' .. c.sub .. ' -> ' .. abbr,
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
    if imgui.Selectable(string.format('All items  (%s)##xifedit_all', comma(#catalog.items)), all) then
        f.cat, f.group = nil, nil;
    end
    for _, g in ipairs(catalog.tree) do
        local open = S.openGroups[g.name];
        local label = string.format('%s %s  (%s)##xifedit_grp_%s', (#g.cats > 0) and (open and 'v' or '>') or ' ',
            g.name, comma(g.count), g.name);
        if imgui.Selectable(label, f.group == g.name and f.cat == nil) then
            f.group, f.cat = g.name, nil;
            S.openGroups[g.name] = not open;
        end
        if open and #g.cats > 0 then
            for _, cat in ipairs(g.cats) do
                if imgui.Selectable(string.format('      %s  (%s)##xifedit_cat_%s', cat.label, comma(cat.count), cat.key),
                        f.cat == cat.key) then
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
    for i = 1, shown do
        local it = list[i];
        local why = blocked(it, maxLevel);
        local x0, w = cursorX(), avail();
        local right = why and textW(why) or buttonW('Add');
        -- line 1: the name and its tags, and Add at the right
        txt(it.name, why and C.muted or C.text);
        if imgui.IsItemHovered() then
            local d = itemDescription(it.id);
            if d and d ~= '' then imgui.SetTooltip((it.name .. '\n\n' .. d):gsub('%%', '%%%%')); end
        end
        if it.rare then same(); tag('Rare'); end
        if it.ex then same(); tag('Ex'); end
        atRight(x0, w, right);
        if why then
            txt(why, C.muted);
        elseif button('Add##xifedit_add' .. it.id) then
            local q = it.rare and 1 or S.qty[1];
            local op = { key = 'give:' .. it.id .. ':' .. nextId(), action = string.format('give %d %d %d', it.id, q, S.giveBag),
                         title = string.format('Give %d x %s -> %s', q, it.name, BAG_NAMES[S.giveBag]) };
            if S.giveBag == MAIL then
                local from = S.sender[1]:match('^%s*(.-)%s*$');
                if from == '' then from = 'Moogle'; end
                op.action = string.format('deliver %d %d from:%s', it.id, q, from:gsub(' ', '_'));
                op.title = string.format('Mail %d x %s to the delivery box, from %s', q, it.name, from);
            elseif S.giveBag ~= 0 then
                op.auto = { 'Through the inventory, then moved to the ' .. BAG_NAMES[S.giveBag] .. '.' };
            end
            if it.rare and S.qty[1] > 1 then op.note = 'Rare: one at most, so 1.'; end
            if it.ex then op.note = "Ex: it can't be traded away again."; end
            if q > it.stack then op.note = string.format('%d stacks of %d.', math.ceil(q / it.stack), it.stack); end
            enqueue(op);
        end
        -- line 2: level, jobs, stack
        local parts = {};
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
        flow(textW('Gil') + GAP + 190);
        txt('Gil'); same();
        imgui.PushItemWidth(190);
        if imgui.InputInt('##xifedit_gil', S.edit.gil, 1000, 100000) then
            local g = math.max(0, math.min(r.gilMax, S.edit.gil[1]));
            S.edit.gil[1] = g;
            if g == c.gil then unqueue('gil');
            else enqueue({ key = 'gil', value = g, action = 'gil ' .. g, title = 'Gil -> ' .. comma(g) }); end
        end
        imgui.PopItemWidth();
        flow(textW('0 - ' .. comma(r.gilMax)));
        txt('0 - ' .. comma(r.gilMax), C.muted);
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
    flow(textW('Qty') + GAP + 120);
    txt('Qty'); same();
    imgui.PushItemWidth(120);
    imgui.InputInt('##xifedit_qty', S.qty, 1, 12);
    imgui.PopItemWidth();
    if S.qty[1] < 1 then S.qty[1] = 1; end
    local bagW = textW('Mog Wardrobe 8  (80 free)') + frameH() + 2 * PAD_X;
    flow(textW('to') + GAP + bagW);
    txt('to'); same();
    imgui.PushItemWidth(bagW);
    local function bagLabel(bag)
        if bag == MAIL then return 'Delivery box (as mail)'; end
        local b = readBag(bag);
        return string.format('%s  (%d free)', BAG_NAMES[bag], b and (b.size - b.used) or 0);
    end
    if S.giveBag ~= MAIL and readBag(S.giveBag) == nil then S.giveBag = 0; end
    if imgui.BeginCombo('##xifedit_bag', bagLabel(S.giveBag)) then
        local ok, err = pcall(function()
            for _, bag in ipairs(BAG_ORDER) do
                if bag ~= 3 and readBag(bag) then
                    local label = bagLabel(bag) .. (BAG_NOTE[bag] and ('  - ' .. BAG_NOTE[bag]) or '');
                    if imgui.Selectable(label .. '##xifedit_bag' .. bag, S.giveBag == bag) then S.giveBag = bag; end
                end
            end
            if imgui.Selectable(bagLabel(MAIL) .. '  - collect it at a moogle##xifedit_bag' .. MAIL, S.giveBag == MAIL) then
                S.giveBag = MAIL;
            end
        end);
        imgui.EndCombo();
        if not ok then error(err, 0); end
    end
    imgui.PopItemWidth();
    if S.giveBag == MAIL then
        flow(textW('from') + GAP + 170);
        txt('from'); same();
        imgui.PushItemWidth(170);
        imgui.InputText('##xifedit_sender', S.sender, 16);
        imgui.PopItemWidth();
        local from = S.sender[1]:match('^%s*(.-)%s*$');
        if from ~= '' and not goodSender(from) then
            flow(textW("1-15 letters, digits, spaces, ' or -"));
            txt("1-15 letters, digits, spaces, ' or -", C.dangerText);
        end
    end

    flowStart();
    local comboW = textW('WAR') + frameH() + 2 * PAD_X + 10;
    flow(textW('Job') + GAP + comboW);
    txt('Job'); same();
    imgui.PushItemWidth(comboW);
    if imgui.BeginCombo('##xifedit_job', f.job == 0 and 'Any' or JOB_ORDER[f.job]) then
        local ok, err = pcall(function()
            if imgui.Selectable('Any##xifedit_job0', f.job == 0) then f.job = 0; end
            for i, abbr in ipairs(JOB_ORDER) do
                if imgui.Selectable(abbr .. '##xifedit_job' .. i, f.job == i) then f.job = i; end
            end
        end);
        imgui.EndCombo();
        if not ok then error(err, 0); end
    end
    imgui.PopItemWidth();
    local lvlW = textW('99') + 2 * frameH() + 2 * PAD_X + 16;
    flow(textW('Up to level') + GAP + lvlW);
    txt('Up to level'); same();
    imgui.PushItemWidth(lvlW);
    imgui.InputInt('##xifedit_maxlvl', f.maxLvl, 1, 10);
    imgui.PopItemWidth();
    f.maxLvl[1] = math.max(0, math.min(99, f.maxLvl[1]));
    flow(buttonW('My job & level'));
    if button('My job & level') then
        for i, abbr in ipairs(JOB_ORDER) do
            if abbr == c.main then f.job = i; end
        end
        f.maxLvl[1] = c.mlvl;
    end
    flow(buttonW('Clear filters'));
    if button('Clear filters') then
        f.job, f.maxLvl[1], f.hideRare[1], f.hideEx[1], f.giveable[1] = 0, 0, false, false, true;
        S.find[1] = '';
    end

    flowStart();
    flow(checkboxW('Hide Rare')); imgui.Checkbox('Hide Rare##xifedit_hr', f.hideRare);
    flow(checkboxW('Hide Ex')); imgui.Checkbox('Hide Ex##xifedit_hx', f.hideEx);
    flow(checkboxW('Only what can be given')); imgui.Checkbox('Only what can be given##xifedit_give', f.giveable);
    flow(textW('Sort') + 2 * GAP + buttonW('Name') + buttonW('Level'));
    txt('Sort'); same();
    if button('Name##xifedit_sortn', f.sort == 'name' and 'on' or nil) then f.sort = 'name'; end
    same();
    if button('Level##xifedit_sortl', f.sort == 'level' and 'on' or nil) then f.sort = 'level'; end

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
        'have to come off first). The Mog Safe, Storage and Mog Locker change only in your Mog House.', C.muted);
    imgui.Spacing();
    card('##xifedit_mailcard', 3, function()
        flowStart();
        flow(textW('Delivery box') + GAP);
        txt('Delivery box');
        local pend = queued('collect');
        local label = pend and 'Collect all (queued)' or 'Collect all';
        flow(buttonW(label));
        if pend then
            disabledButton(label);
        elseif button('Collect all##xifedit_collect') then
            enqueue({ key = 'collect', action = 'collect', title = 'Collect everything in the delivery box',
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
            if imgui.Selectable(string.format('%s %s  %d/%d##xifedit_bagh%d', open and 'v' or '>', BAG_NAMES[bag],
                    b.used, b.size, bag), false) then
                S.openBags[bag] = not open;
            end
            if open then
                if #b.items == 0 then txt('   empty', C.muted); end
                for _, it in ipairs(b.items) do
                    local x0, w = cursorX(), avail();
                    local name = itemName(it.id);
                    local key = 'rm:' .. bag .. ':' .. it.slot;
                    local pend = queued(key);
                    txt('   ' .. name .. (it.count > 1 and (' x ' .. it.count) or ''));
                    if it.equipped then same(); tag('equipped', 'main'); end
                    if pend then same(); tag('to remove', 'pend'); end
                    if not it.equipped and not pend then
                        atRight(x0, w, buttonW('Remove'));
                        if button('Remove##xifedit_rm' .. bag .. '_' .. it.slot, 'danger') then
                            enqueue({ key = key, action = string.format('remove %d %d %d', bag, it.slot, it.id),
                                      title = string.format('Remove %s%s from the %s', name,
                                          it.count > 1 and (' x ' .. it.count) or '', BAG_NAMES[bag]) });
                        end
                    end
                end
            end
        end
    end
end

-------------------------------------------------------------------------------- spells
-- Every spell of the world's era, from the world's own spell table (server/sql/spell_list.sql, next to this
-- Ashita), named as the game names them. What the character knows comes from the game on this PC.
local SPELL_GROUPS = { { 6, 'White Magic' }, { 2, 'Black Magic' }, { 5, 'Summoning' }, { 4, 'Ninjutsu' },
    { 1, 'Songs' }, { 3, 'Blue Magic' }, { 7, 'Geomancy' }, { 8, 'Trusts' } };
local spellCat = { list = nil, tried = false, view = nil, viewKey = nil, viewAt = 0 };

local function prettyName(name)
    local words = {};
    for w in tostring(name):gsub('_', ' '):gmatch('%S+') do
        words[#words + 1] = w:match('^[ivx]+$') and w:upper() or (w:sub(1, 1):upper() .. w:sub(2));
    end
    return table.concat(words, ' ');
end

local function serverFile(name)
    local items = serverItemFile();
    return items and items:gsub('item_basic%.sql$', name) or nil;
end

local function readSpells()
    if spellCat.tried then return spellCat.list; end
    spellCat.tried = true;
    local path = serverFile('spell_list.sql');
    local f = path and io.open(path, 'r');
    if not f then return nil; end
    local okR, rm = pcall(function() return AshitaCore:GetResourceManager(); end);
    local list = {};
    for row in f:lines() do
        local id, name, hex, group = row:match("^INSERT INTO `spell_list` VALUES %((%d+),'([^']*)',0x(%x+),(%d+),");
        if id then
            id = tonumber(id);
            local levels = {};
            for job = 1, #JOB_NAMES do
                local level = tonumber(hex:sub(2 * job - 1, 2 * job), 16) or 0;
                if level > 0 then levels[job] = level; end
            end
            local shown = prettyName(name);
            if okR and rm ~= nil then
                local ok, sp = pcall(rm.GetSpellById, rm, id);
                local n = ok and sp ~= nil and sp.Name and sp.Name[1];
                if type(n) == 'string' and #n > 1 then shown = n; end
            end
            list[#list + 1] = { id = id, name = shown, lower = shown:lower(), raw = name, levels = levels,
                                group = tonumber(group), tag = row:match(",'(%u+)',[^,]+,[^,]+%);%s*$") };
        end
    end
    f:close();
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
            parts[#parts + 1] = JOB_NAMES[job][1] .. ' ' .. sp.levels[job];
        end
    end
    return table.concat(parts, '  ');
end

-- the spells the filters let through (worked out again when a filter changes, and twice a second for "known")
local function spellView()
    local f = S.spellFilter;
    local text = S.spellFind[1]:lower();
    local key = table.concat({ text, f.group, f.job, tostring(f.hideKnown[1]), tostring(f.learnable[1]) }, '|');
    if spellCat.view and spellCat.viewKey == key and os.clock() - spellCat.viewAt < 0.5 then return spellCat.view; end
    local out = {};
    for _, sp in ipairs(spellCat.list or {}) do
        local ok = spellInEra(sp);
        if ok and f.group ~= 0 and sp.group ~= f.group then ok = false; end
        if ok and f.job ~= 0 and sp.levels[f.job] == nil then ok = false; end
        if ok and text ~= '' and not sp.lower:find(text, 1, true) then ok = false; end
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
            return a.name < b.name;
        end);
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

local function spellsTab()
    heading('Spells');
    card('##xifedit_spellall', 2, function()
        scopeButtons('Learn every spell the levels allow:', 'spells', 'spells',
            { main = 'Learn every spell the main job can at its level', all = 'Learn every spell your jobs can at their levels' },
            'Avatars and the other spells that come from a quest or a fight are left out.');
        wrapped('As in the desktop app, a spell can be learned once one of your jobs is at its level. The game ' ..
            'shows what you know.', C.muted);
    end);

    local list = readSpells();
    if list == nil then
        wrapped("The world's spell table (server/sql/spell_list.sql, next to this Ashita) can't be read here.", C.bad);
        return;
    end
    if S.eraTags == nil then
        wrapped('The server module in your world is older than this add-on: copy the new one, then stop the world ' ..
            'and PLAY again.', C.bad);
        return;
    end

    local f = S.spellFilter;
    flowStart();
    local findW = math.min(320, math.max(180, row.w * 0.45));
    flow(findW);
    imgui.PushItemWidth(findW);
    imgui.InputText('##xifedit_spellfind', S.spellFind, 48);
    imgui.PopItemWidth();
    local typeW = textW('White Magic') + frameH() + 2 * PAD_X + 10;
    flow(textW('Type') + GAP + typeW);
    txt('Type'); same();
    imgui.PushItemWidth(typeW);
    local typeName = 'Any';
    for _, g in ipairs(SPELL_GROUPS) do if g[1] == f.group then typeName = g[2]; end end
    if imgui.BeginCombo('##xifedit_spelltype', typeName) then
        local ok, err = pcall(function()
            if imgui.Selectable('Any##xifedit_st0', f.group == 0) then f.group = 0; end
            for _, g in ipairs(SPELL_GROUPS) do
                if imgui.Selectable(g[2] .. '##xifedit_st' .. g[1], f.group == g[1]) then f.group = g[1]; end
            end
        end);
        imgui.EndCombo();
        if not ok then error(err, 0); end
    end
    imgui.PopItemWidth();
    local comboW = textW('WAR') + frameH() + 2 * PAD_X + 10;
    flow(textW('Job') + GAP + comboW);
    txt('Job'); same();
    imgui.PushItemWidth(comboW);
    if imgui.BeginCombo('##xifedit_spelljob', f.job == 0 and 'Any' or JOB_NAMES[f.job][1]) then
        local ok, err = pcall(function()
            if imgui.Selectable('Any##xifedit_sj0', f.job == 0) then f.job = 0; end
            for i, j in ipairs(JOB_NAMES) do
                if inEra(j[1]) and imgui.Selectable(j[1] .. '##xifedit_sj' .. i, f.job == i) then f.job = i; end
            end
        end);
        imgui.EndCombo();
        if not ok then error(err, 0); end
    end
    imgui.PopItemWidth();
    flow(checkboxW('Hide known')); imgui.Checkbox('Hide known##xifedit_hk', f.hideKnown);
    flow(checkboxW('At my levels')); imgui.Checkbox('At my levels##xifedit_lm', f.learnable);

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
        txt(sp.name, (sp.known or able) and C.text or C.muted);
        if sp.known then same(); tag('known', 'sub'); end
        if op then same(); tag('pending', 'pend'); end
        atRight(x0, w, buttonW(label));
        if button(label .. '##xifedit_sp' .. sp.id, op and 'pend' or (sp.known and 'ghost' or nil)) then
            if op then
                unqueue(key);
            elseif sp.known then
                enqueue({ key = key, action = 'forget ' .. sp.id, title = 'Forget ' .. sp.name });
            else
                enqueue({ key = key, action = 'spell ' .. sp.id, title = 'Learn ' .. sp.name,
                          note = (not able) and ('No job of yours is at its level yet (' .. spellLevels(sp, 0) .. ').') or nil });
            end
        end
        wrapped(spellLevels(sp, 0), C.muted);
        imgui.Separator();
    end
end

-------------------------------------------------------------------------------- skills, crafts, weapon skills
local SKILL_NAMES = { [1] = 'Hand-to-Hand', [2] = 'Dagger', [3] = 'Sword', [4] = 'Great Sword', [5] = 'Axe',
    [6] = 'Great Axe', [7] = 'Scythe', [8] = 'Polearm', [9] = 'Katana', [10] = 'Great Katana', [11] = 'Club',
    [12] = 'Staff', [25] = 'Archery', [26] = 'Marksmanship', [27] = 'Throwing', [28] = 'Guard', [29] = 'Evasion',
    [30] = 'Shield', [31] = 'Parry', [32] = 'Divine Magic', [33] = 'Healing Magic', [34] = 'Enhancing Magic',
    [35] = 'Enfeebling Magic', [36] = 'Elemental Magic', [37] = 'Dark Magic', [38] = 'Summoning Magic',
    [39] = 'Ninjutsu', [40] = 'Singing', [41] = 'String Instrument', [42] = 'Wind Instrument', [43] = 'Blue Magic',
    [44] = 'Geomancy', [45] = 'Handbell' };
local CRAFT_NAMES = { { 48, 'Fishing' }, { 49, 'Woodworking' }, { 50, 'Smithing' }, { 51, 'Goldsmithing' },
    { 52, 'Clothcraft' }, { 53, 'Leathercraft' }, { 54, 'Bonecraft' }, { 55, 'Alchemy' }, { 56, 'Cooking' } };
local CRAFT_RANKS = { [0] = 'Amateur', 'Recruit', 'Initiate', 'Novice', 'Apprentice', 'Journeyman', 'Craftsman',
    'Artisan', 'Adept', 'Veteran' };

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
            { main = 'Every skill to the cap of the main job', all = 'Every skill to the cap of your jobs' },
            'Never lowers a skill.');
        wrapped('A skill goes up to the best cap of your jobs at their levels: skill gained on one job stays.', C.muted);
    end);

    imgui.Spacing();
    subheading('Combat and magic');
    if #S.skills == 0 then wrapped('None of your jobs has a skill yet.', C.muted); end
    local numW = textW('9999') + 2 * frameH() + 2 * PAD_X + 16;
    table4('##xifedit_skills', { 'Skill', 'Now', 'Cap', 'Set' }, { nil, textW('Now  '), textW('Cap  '), numW }, function()
        for _, sk in ipairs(S.skills) do
            local name = SKILL_NAMES[sk.id] or ('Skill ' .. sk.id);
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
    table4('##xifedit_crafts', { 'Craft', 'Level', 'Rank', 'Set' }, { nil, textW('Level  '), textW('Journeyman  '), numW }, function()
        for _, cr in ipairs(CRAFT_NAMES) do
            local id, name = cr[1], cr[2];
            local level = S.crafts[id] or 0;
            local key = 'craft:' .. id;
            imgui.TableNextRow();
            imgui.TableNextColumn();
            txt(name);
            if queued(key) then same(); tag('pending', 'pend'); end
            imgui.TableNextColumn(); txt(tostring(level));
            imgui.TableNextColumn(); txt(CRAFT_RANKS[math.max(0, math.ceil(level / 10) - 1)] or '', C.muted);
            imgui.TableNextColumn();
            S.edit.crafts[id] = S.edit.crafts[id] or { level };
            local buf = S.edit.crafts[id];
            imgui.PushItemWidth(numW);
            if imgui.InputInt('##xifedit_cr' .. id, buf, 1, 10) then
                buf[1] = math.max(0, math.min(100, buf[1]));
                if buf[1] == level then
                    unqueue(key);
                else
                    local rank = CRAFT_RANKS[math.max(0, math.ceil(buf[1] / 10) - 1)];
                    enqueue({ key = key, value = buf[1], action = 'craft ' .. id .. ' ' .. buf[1],
                              title = name .. ' ' .. level .. ' -> ' .. buf[1], auto = { 'Guild rank ' .. rank .. '.' } });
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
        local name = prettyName(w.name:lower());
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
-- { list = { { id, name, lower } } by name, byId } from the "NAME = id," lines of a file of the world's scripts
local function readEnum(rel)
    if enumCache[rel] ~= nil then return enumCache[rel] or nil; end
    enumCache[rel] = false;
    local path = serverPath(rel);
    local f = path and io.open(path, 'r');
    if not f then return nil; end
    local list, byId = {}, {};
    for row in f:lines() do
        local name, id = row:match('^%s+([%u%d_]+)%s*=%s*(%d+)');
        id = tonumber(id);
        if name and id and id > 0 and byId[id] == nil then
            local e = { id = id, name = prettyName(name:lower()) };
            e.lower = e.name:lower();
            list[#list + 1] = e;
            byId[id] = e;
        end
    end
    f:close();
    table.sort(list, function(a, b) return a.name < b.name; end);
    enumCache[rel] = { list = list, byId = byId };
    return enumCache[rel];
end

-- a filtered list, worked out again when its filter or its data changes
local views = {};
local function view(key, list, text, pass, version)
    local v = views[key];
    local sig = text .. '|' .. tostring(version);
    if v and v.sig == sig and v.list == list then return v.out; end
    local out = {};
    for _, e in ipairs(list) do
        if (text == '' or e.lower:find(text, 1, true)) and pass(e) then out[#out + 1] = e; end
    end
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
            flow(buttonW(l[2]));
            if button(l[2] .. '##xifedit_ql' .. l[1], S.questLog == l[1] and 'on' or nil) then S.questLog = l[1]; end
        end
    end
    local log = S.questLog;
    local key = 'quests:' .. log;
    want(key, 'quests ' .. log);
    flowStart();
    searchBox('##xifedit_questfind', S.questFind);
    for i, st in ipairs({ { -1, 'Any' }, { 0, 'Not started' }, { 1, 'In progress' }, { 2, 'Complete' } }) do
        flow(buttonW(st[2]));
        if button(st[2] .. '##xifedit_qshow' .. i, S.questShow == st[1] + 1 and 'on' or nil) then S.questShow = st[1] + 1; end
    end
    local statuses = S.q[key];
    if statuses == nil then txt('Asking the server...', C.muted); return; end
    local list = view('quests' .. log, cat[log] or {}, S.questFind[1]:lower(), function(e)
        return S.questShow == 0 or (statuses[e.id] or 0) == S.questShow - 1;
    end, tostring(statuses) .. S.questShow);
    shownCount(#list);
    imgui.Separator();
    for i = 1, math.min(#list, SHOW_MOST) do
        local e = list[i];
        local now = statuses[e.id] or 0;
        local qk = 'quest:' .. log .. ':' .. e.id;
        local op = queued(qk);
        txt(e.name, now == 2 and C.text or (now == 1 and C.accent or C.muted));
        if op then same(); tag('pending', 'pend'); end
        flowStart();
        for _, st in ipairs(QUEST_STATES) do
            flow(buttonW(st[2]));
            local kind = (op and op.value == st[1]) and 'pend' or (now == st[3] and 'on' or 'ghost');
            if button(st[2] .. '##xifedit_q' .. log .. '_' .. e.id .. st[1], kind) then
                if (op and op.value == st[1]) or now == st[3] then
                    unqueue(qk);
                else
                    enqueue({ key = qk, value = st[1], action = string.format('quest %d %d %s', log, e.id, st[1]),
                              title = "Quest '" .. e.name .. "' -> " .. st[2]:lower() });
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
    { 4, 'Treasures of Aht Urhgan', 'TOAU' } };

local function missionsTab()
    local n = S.nation;
    heading('Nation & missions');
    if n == nil then
        wrapped('The server module in your world is older than this add-on: copy the new one, then stop the world ' ..
            'and PLAY again.', C.bad);
        return;
    end
    local natOp = queued('nation');
    card('##xifedit_nationcard', 3, function()
        flowStart();
        flow(textW('Allegiance'));
        txt('Allegiance');
        for i = 0, 2 do
            local mine = natOp and natOp.value == i;
            flow(buttonW(NATION_NAMES[i]));
            if button(NATION_NAMES[i] .. '##xifedit_nat' .. i, mine and 'pend' or (n.nation == i and 'on' or nil)) then
                if mine or n.nation == i then
                    unqueue('nation');
                else
                    enqueue({ key = 'nation', value = i, action = 'nation ' .. i,
                              title = 'Allegiance ' .. (NATION_NAMES[n.nation] or '?') .. ' -> ' .. NATION_NAMES[i],
                              auto = { 'Rank points reset to 0; expeditionary force insignias taken away.' },
                              note = 'Only between missions, as in the game. The gil the game charges is not charged.' });
                end
            end
        end
        wrapped(string.format("Ranks: San d'Oria %d, Bastok %d, Windurst %d. Rank points %s.", n.ranks[0] or 1,
            n.ranks[1] or 1, n.ranks[2] or 1, comma(n.points or 0)), C.muted);
    end);

    imgui.Spacing();
    subheading('Fame');
    local lvlW = textW('9') + 2 * frameH() + 2 * PAD_X + 16;
    flowStart();
    for _, a in ipairs(FAME_AREAS) do
        local f = n.fame[a[1]] or { points = 0, level = 1 };
        local key = 'fame:' .. a[1];
        S.edit.fame[a[1]] = S.edit.fame[a[1]] or { f.level };
        local buf = S.edit.fame[a[1]];
        flow(textW(a[2]) + GAP + lvlW);
        txt(a[2], queued(key) and C.pendText or C.text);
        same();
        imgui.PushItemWidth(lvlW);
        if imgui.InputInt('##xifedit_fame' .. a[1], buf, 1, 1) then
            buf[1] = math.max(1, math.min(9, buf[1]));
            if buf[1] == f.level then
                unqueue(key);
            else
                enqueue({ key = key, value = buf[1], action = 'fame ' .. a[1] .. ' ' .. buf[1],
                          title = a[2] .. ' fame level ' .. f.level .. ' -> ' .. buf[1] });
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
            flow(buttonW(l[2]));
            if button(l[2] .. '##xifedit_ml' .. l[1], S.missionLog == l[1] and 'on' or nil) then S.missionLog = l[1]; end
        end
    end
    local log = S.missionLog;
    local key = 'missions:' .. log;
    want(key, 'missions ' .. log);
    if log <= 2 and log ~= n.nation then
        wrapped('You serve ' .. (NATION_NAMES[n.nation] or 'no nation') .. ": only its own nation's missions can be " ..
            'done. Change allegiance above first (it can go in the same Apply).', C.muted);
    end
    wrapped('"Done through" flags the missions before it done and the ones after it not done, as in the desktop app; ' ..
        "a nation's rank and the titles come with them. Mission key items are not given or taken: give the ones you " ..
        'want in Key items.', C.muted);
    local steps = S.q[key];
    if steps == nil then txt('Asking the server...', C.muted); return; end
    local mk = 'missions:' .. log;
    local op = queued(mk);
    local x0, w = cursorX(), avail();
    txt('None done', C.muted);
    atRight(x0, w, buttonW('Done through here'));
    if button('Done through here##xifedit_m' .. log .. '_0', (op and op.value == 0) and 'pend' or 'ghost') then
        if op and op.value == 0 then unqueue(mk); else
            enqueue({ key = mk, value = 0, action = 'missions ' .. log .. ' 0', title = 'No ' .. MISSION_LOGS[log + 1][2] .. ' missions done' });
        end
    end
    imgui.Separator();
    for i = 1, #steps do
        local st = steps[i];
        x0, w = cursorX(), avail();
        txt(st.number .. '  ' .. st.name, st.done and C.text or C.muted);
        if st.done then same(); tag('done', 'sub'); end
        if op and op.value == i then same(); tag('pending', 'pend'); end
        atRight(x0, w, buttonW('Done through here'));
        if button('Done through here##xifedit_m' .. log .. '_' .. i, (op and op.value == i) and 'pend' or 'ghost') then
            if op and op.value == i then unqueue(mk); else
                enqueue({ key = mk, value = i, action = 'missions ' .. log .. ' ' .. i,
                          title = MISSION_LOGS[log + 1][2] .. ' missions done through ' .. st.number .. ' ' .. st.name });
            end
        end
        imgui.Separator();
    end
end

-------------------------------------------------------------------------------- key items and titles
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
        flow(checkboxW('Held only')); imgui.Checkbox('Held only##xifedit_kih', S.kiHeld);
        local held = S.q.kis;
        if held == nil then txt('Asking the server...', C.muted); return; end
        local list = view('kis', cat.list, S.kiFind[1]:lower(), function(e)
            return not S.kiHeld[1] or held[e.id] == true;
        end, tostring(held) .. tostring(S.kiHeld[1]));
        shownCount(#list);
        imgui.Separator();
        for i = 1, math.min(#list, SHOW_MOST) do
            local e = list[i];
            local has = held[e.id] == true;
            local key = 'ki:' .. e.id;
            local op = queued(key);
            local label = has and 'Take away' or 'Give';
            local x0, w = cursorX(), avail();
            txt(e.name, has and C.text or C.muted);
            if has then same(); tag('held', 'sub'); end
            if op then same(); tag('pending', 'pend'); end
            atRight(x0, w, buttonW(label));
            if button(label .. '##xifedit_ki' .. e.id, op and 'pend' or (has and 'ghost' or nil)) then
                if op then unqueue(key); else
                    enqueue({ key = key, action = 'ki ' .. e.id .. (has and ' off' or ' on'),
                              title = (has and 'Take away ' or 'Give ') .. e.name });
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
    if got and got.cur and cat.byId[got.cur] then
        txt('Shown title'); same(); txt(cat.byId[got.cur].name, C.accent);
    end
    flowStart();
    searchBox('##xifedit_titlefind', S.titleFind);
    flow(checkboxW('Earned only')); imgui.Checkbox('Earned only##xifedit_te', S.titleEarned);
    if got == nil then txt('Asking the server...', C.muted); return; end
    local list = view('titles', cat.list, S.titleFind[1]:lower(), function(e)
        return not S.titleEarned[1] or got[e.id] == true;
    end, tostring(got) .. tostring(S.titleEarned[1]));
    shownCount(#list);
    imgui.Separator();
    for i = 1, math.min(#list, SHOW_MOST) do
        local e = list[i];
        local earned, shown = got[e.id] == true, got.cur == e.id;
        local key = 'title:' .. e.id;
        local op = queued(key);
        local x0, w = cursorX(), avail();
        txt(e.name, earned and C.text or C.muted);
        if shown then same(); tag('shown', 'main'); elseif earned then same(); tag('earned', 'sub'); end
        if op then same(); tag('pending', 'pend'); end
        local bw = (earned and 0 or (buttonW('Earn') + GAP)) + buttonW('Show');
        atRight(x0, w, bw);
        if not earned then
            if button('Earn##xifedit_te' .. e.id, (op and op.value == 'earn') and 'pend' or 'ghost') then
                if op then unqueue(key); else
                    enqueue({ key = key, value = 'earn', action = 'title ' .. e.id .. ' earn', title = 'Earn the title ' .. e.name });
                end
            end
            same();
        end
        if shown then
            disabledButton('Show##xifedit_ts' .. e.id);
        elseif button('Show##xifedit_ts' .. e.id, (op and op.value == 'show') and 'pend' or 'ghost') then
            if op and op.value == 'show' then unqueue(key); else
                enqueue({ key = key, value = 'show', action = 'title ' .. e.id .. ' show', title = 'Show the title ' .. e.name,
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
    { 'guild_fishing', 'Fishing guild points', 'BASE' }, { 'guild_woodworking', 'Woodworking guild points', 'BASE' },
    { 'guild_smithing', 'Smithing guild points', 'BASE' }, { 'guild_goldsmithing', 'Goldsmithing guild points', 'BASE' },
    { 'guild_weaving', 'Clothcraft guild points', 'BASE' }, { 'guild_leathercraft', 'Leathercraft guild points', 'BASE' },
    { 'guild_bonecraft', 'Bonecraft guild points', 'BASE' }, { 'guild_alchemy', 'Alchemy guild points', 'BASE' },
    { 'guild_cooking', 'Cooking guild points', 'BASE' },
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

-- a list of things to open (warps, attachments): each with Open, and Open all
local function openList(title, id, entries, verb, action)
    local open = S.openLists[id];
    local got = 0;
    for _, e in ipairs(entries) do if e.on then got = got + 1; end end
    local x0, w = cursorX(), avail();
    if imgui.Selectable(string.format('%s %s  %d/%d##xifedit_ol%s', open and 'v' or '>', title, got, #entries, id), false) then
        S.openLists[id] = not open;
    end
    if got < #entries then
        local key = id .. ':all';
        local op = queued(key);
        same();
        atRight(x0, w, buttonW(verb .. ' all'));
        if button(verb .. ' all##xifedit_all' .. id, op and 'pend' or 'ghost') then
            if op then unqueue(key); else
                enqueue({ key = key, action = action .. ' all on', title = verb .. ' all ' .. title:lower() });
            end
        end
    end
    if not open then return; end
    for _, e in ipairs(entries) do
        local key = id .. ':' .. e.key;
        local op = queued(key);
        local ex, ew = cursorX(), avail();
        txt('   ' .. e.name, e.on and C.text or C.muted);
        if e.on then same(); tag(verb:lower() == 'unlock' and 'unlocked' or 'open', 'sub'); end
        if op then same(); tag('pending', 'pend'); end
        if not e.on then
            atRight(ex, ew, buttonW(verb));
            if button(verb .. '##xifedit_o' .. id .. e.key, op and 'pend' or nil) then
                if op then unqueue(key); else
                    enqueue({ key = key, action = action .. ' ' .. e.key .. ' on', title = verb .. ' ' .. e.name });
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
            txt(p[2], queued('pt:' .. p[1]) and C.pendText or C.text);
            atRight(x0, w, numW);
            numberBox('pt_' .. p[1], 'pt:' .. p[1], pt[p[1]], 0, 9999999, 100, numW, function(v)
                return { key = 'pt:' .. p[1], value = v, action = 'points ' .. p[1] .. ' ' .. v,
                         title = p[2] .. ' ' .. comma(pt[p[1]]) .. ' -> ' .. comma(v) };
            end);
        end
    end
    do
        local x0, w = cursorX(), avail();
        txt('Unspent merit points', queued('merits') and C.pendText or C.text);
        atRight(x0, w, numW);
        numberBox('merits', 'merits', ft.merits or 0, 0, ft.meritmax or 30, 1, numW, function(v)
            return { key = 'merits', value = v, action = 'merits ' .. v, title = 'Unspent merit points -> ' .. v,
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
        txt(string.format('Mog Sack slots (%s)', (ft.sack or 0) > 0 and 'bought' or 'not bought'), queued('sack') and C.pendText or C.text);
        atRight(x0, w, numW);
        numberBox('sack', 'sack', ft.sack or 0, 0, 80, 5, numW, function(v)
            if v > 0 and v < 30 then v = 30; end
            v = v - v % 5;
            return { key = 'sack', value = v, action = 'sack ' .. v, title = v > 0 and ('Mog Sack -> ' .. v .. ' slots') or 'Close the Mog Sack' };
        end);
    end
    if eraOn('TOAU') then
        local exp, now = ft.lexp or 0, ft.lnow or 0;
        local text = exp == 0 and 'never opened' or ((exp == -1 or exp < now) and 'lease run out' or
            (exp >= 2147483647 and 'leased for good' or (math.floor((exp - now) / 86400) .. ' days left')));
        flowStart();
        flow(textW('Mog Locker: ' .. text));
        txt('Mog Locker: ' .. text, queued('locker') and C.pendText or C.text);
        local op = queued('locker');
        for _, st in ipairs({ { 'lease max', 'Lease for good' }, { 'lease 30', 'Lease 30 days' }, { 'expired', 'Run out' },
                              { 'closed', 'Close' } }) do
            flow(buttonW(st[2]));
            if button(st[2] .. '##xifedit_lk' .. st[1], (op and op.value == st[1]) and 'pend' or 'ghost') then
                if op and op.value == st[1] then unqueue('locker'); else
                    enqueue({ key = 'locker', value = st[1], action = 'locker ' .. st[1], title = 'Mog Locker: ' .. st[2]:lower() });
                end
            end
        end
        if exp ~= 0 then
            local aop = queued('lockacc');
            for i, a in ipairs({ 'Al Zahbi only', 'All areas' }) do
                flow(buttonW(a));
                local mine = aop and aop.value == i - 1;
                if button(a .. '##xifedit_la' .. i, mine and 'pend' or ((ft.lacc or 0) == i - 1 and 'on' or 'ghost')) then
                    if mine or (ft.lacc or 0) == i - 1 then unqueue('lockacc'); else
                        enqueue({ key = 'lockacc', value = i - 1, action = 'locker lease max ' .. (i - 1),
                                  title = 'Mog Locker access: ' .. a:lower() });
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
            outs[#outs + 1] = { key = tostring(r), name = OUTPOSTS[r + 1], on = bit.band(ft.outposts or 0, bit.lshift(1, r + 5)) ~= 0 };
        end
    end
    openList('Outposts (' .. (({ [0] = "San d'Oria", 'Bastok', 'Windurst' })[nation] or '?') .. ')', 'outpost', outs, 'Open', 'outpost');
    if eraOn('TOAU') then
        local runic = {};
        for n, name in ipairs(RUNIC_PORTALS) do
            runic[#runic + 1] = { key = tostring(n), name = name, on = bit.band(ft.runic or 0, bit.lshift(1, n)) ~= 0 };
        end
        openList('Runic portals', 'runic', runic, 'Open', 'runic');
    end
    local hps = {};
    for _, hp in ipairs(HOME_POINTS) do
        if eraOn(hp[3]) then hps[#hps + 1] = { key = tostring(hp[1]), name = hp[2], on = (u.hp or {})[tostring(hp[1])] == true }; end
    end
    openList('Home Points', 'homepoint', hps, 'Open', 'homepoint');
    local sgs = {};
    for _, g in ipairs(SURVIVAL_GUIDES) do
        if eraOn(g[4]) then
            local k = g[1] .. ':' .. g[2];
            sgs[#sgs + 1] = { key = k, name = g[3], on = (u.sg or {})[k] == true };
        end
    end
    openList('Survival Guides', 'guide', sgs, 'Open', 'guide');

    if eraOn('TOAU') then
        imgui.Spacing();
        subheading('Automaton attachments');
        if (ft.pup or 0) == 0 then wrapped("You aren't a Puppetmaster yet: unlocking needs Bypass.", C.muted); end
        local ats = {};
        for _, a in ipairs(ATTACHMENTS) do
            if not a[3] or eraOn('SOA') then
                ats[#ats + 1] = { key = tostring(a[1]), name = prettyName(a[2]), on = (u.at or {})[tostring(a[1])] == true };
            end
        end
        openList('Attachments', 'attachment', ats, 'Unlock', 'attachment');
    end
end

local DESKTOP_ONLY = {
    { 'Name, race, face and size', 'The game reads them only at log-in, so they change with the character logged out.' },
    { 'Job levels other than your main job, and locking a job again',
      'The server changes the level of the job you are on. Change jobs at your Mog House to set another one.' },
    { 'Single merit upgrades', 'Set unspent merit points under Points & unlocks, then spend them at a moogle.' },
    { 'The delivery box, one row at a time, mailing gil, and repairing its numbering',
      'Collect all and mailing items work here (Bags, and Items & Gil).' },
    { 'Closing warps and locking automaton attachments', 'They open here, but only the desktop app takes them back.' },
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

-------------------------------------------------------------------------------- the window
local function header()
    flowStart();
    flow(textW('XI Forever Character Editor') * 1.2);
    fontScale(1.2);
    txt('XI Forever', C.accent); same(0); txt(' Character Editor');
    fontScale(1.0);
    local v = 'v' .. addon.version .. ' - by NaturalGhast';
    flow(textW(v)); txt(v, C.muted);
    local function addPill(label, kind) flow(textW(label) + 16); pill(label, kind); end
    if S.isLocal then
        addPill(S.refused and 'Refused' or (S.server and 'Your world on this PC' or (S.status or 'Not asked yet')),
                S.refused and 'bad' or (S.server and 'ok' or 'warn'));
        if S.server and S.server.version and S.server.version ~= addon.version then
            -- the two halves come as one version: an older world half misses what this add-on asks for
            addPill('World has v' .. S.server.version .. ': restart the world', 'warn');
        end
        if S.char then
            addPill(string.format('%s  %s%d/%s%d  -  cap %d', S.char.name, S.char.main, S.char.mlvl,
                S.char.sub ~= '-' and S.char.sub or '', S.char.slvl, S.char.cap));
        end
        if S.busy then addPill('Asking the server...', 'warn');
        elseif S.server then flow(buttonW('Refresh')); if button('Refresh') then S.result = nil; ask('hello'); end end
    else
        addPill('Not available here', 'bad');
    end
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
    if S.applying or #S.queue == 0 then disabledButton('Clear'); else if button('Clear', 'ghost') then S.queue = {}; end end
    local label = S.applying and 'Applying...' or 'Apply';
    atRight(x0, w, buttonW(label));
    if S.applying then disabledButton(label);
    elseif #S.queue == 0 or S.busy then disabledButton(label);
    elseif button(label, 'primary') then apply(); end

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
            if not S.isLocal then
                heading('Not available here');
                wrapped(S.why, C.bad);
            elseif S.refused then
                heading('The server refused');
                wrapped(S.refused, C.bad);
                if button('Ask again') then S.refused = nil; ask('hello'); end
            elseif S.char == nil or S.rules == nil then
                heading('Connecting');
                txt(S.busy and 'Asking your world\'s server...' or 'No answer yet.', C.muted);
                if not S.busy and button('Ask again') then ask('hello'); end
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
    local n = push(WINDOW_COLORS, WINDOW_VARS);
    local shown = imgui.Begin('XI Forever Character Editor##xifedit', S.open, rawget(_G, 'ImGuiWindowFlags_NoCollapse') or 0);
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
    -- one line in the chat log, so a player whose add-on loads with the game knows how to open it
    if S.isLocal then
        print('[xifedit] Character Editor v' .. addon.version .. ' loaded. Type /xifedit to open it.');
    else
        print('[xifedit] Character Editor v' .. addon.version .. ' loaded, but it works only on your own XI: Forever ' ..
              'Offline world on this PC. Type /xifedit for why.');
    end
end);

ashita.events.register('command', 'xifedit_command', function (e)
    local args = e.command:args();
    if #args == 0 or args[1]:lower() ~= '/xifedit' then return; end
    e.blocked = true;
    S.open[1] = not S.open[1];
    if S.open[1] and S.isLocal and S.server == nil and not S.busy then ask('hello'); end
end);

ashita.events.register('d3d_present', 'xifedit_present', function ()
    if S.typedFallback and os.clock() >= S.typedFallback and S.isLocal then
        S.typedFallback = nil;
        pcall(function() AshitaCore:GetChatManager():QueueCommand(1, '/say !xifedit ' .. (S.lastAction or 'hello')); end);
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
            S.applied = S.applied or {};
            if done then
                S.applied[#S.applied + 1] = { ok = true, text = string.format('%d x %s moved to the %s.', m.qty, name,
                    BAG_NAMES[m.bag] or 'bag') };
            else
                S.applied[#S.applied + 1] = { ok = false, text = string.format('%d x %s %s (%s).', m.qty, name, failed,
                    BAG_NAMES[m.bag] or 'bag') };
            end
            table.remove(S.moves, i);
        end
    end
    -- a question that never got an answer frees the window after a while
    if S.busy and S.sentAt and os.clock() - S.sentAt > 12 then
        S.busy, S.applying, S.status, S.qAsk = false, false, 'No answer', nil;
        if S.current then S.current.ok, S.current.answer = false, 'The server did not answer.'; opFinished(); end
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
