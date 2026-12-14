-----------------------------------
-- XI Forever Character Editor, in-game (server half), by NaturalGhast. Phase 2: gil, levels, the cap, and items.
--
-- The add-on (ingame/addon/xifedit) sends "!xifedit <action>" over the add-on channel (or as a typed line) and reads
-- the "xifedit:" lines this module answers with; it keeps them out of the chat log.
--
-- ONLY FOR YOUR OWN WORLD, PLAYED ON THIS PC. The command answers nothing but a refusal when:
--   * the server is not an XI: Forever Offline world: one without the kit's co-op script (custom/late/coop.lua), or
--     with a coop_config.lua the launcher did not write, is refused (the launcher writes that file at every PLAY once
--     co-op has been switched on; with co-op never switched on there is none, and the world is private);
--   * the character is a co-op visitor (it came from another world over the network);
--   * the world is hosting co-op (the launcher then points the game at a network address, so other PCs can play in it).
-- With hosting off, the launcher points every zone at 127.0.0.1: only a game on this PC can be in the world at all.
-- The add-on also refuses to run unless the game was started for a server on this PC (--server 127.0.0.1).
--
-- Install: copy this file to server/modules/custom/late/xifedit.lua and restart the world. Every file in custom/late
-- loads (the launcher keeps that folder in modules/init.txt, as its last entry), so no init.txt line is needed, and a
-- launcher update that replaces init.txt leaves it alone.
-----------------------------------
require('modules/module_utils')

local m = {} -- (a plain table: this file overrides nothing)

local VERSION = '2.0.10'
local PREFIX = 'xifedit:'
local COOP_CONFIG = 'modules/custom/lua/coop_config.lua'     -- written by the launcher at every PLAY
-- this file's own version line on top of upstream's VERSION: hello and the heartbeat say both. It goes up only when this
-- file changes (to the editor's version of that day, xifedit/own.py), so an editor update alone asks for no restart.
-- The add-on's SERVER_NEEDED goes up with it.
local OWN_VERSION = '0.15.0'
local FULL_VERSION = VERSION .. '+' .. OWN_VERSION

local JOBS = { 'WAR', 'MNK', 'WHM', 'BLM', 'RDM', 'THF', 'PLD', 'DRK', 'BST', 'BRD', 'RNG', 'SAM', 'NIN', 'DRG',
               'SMN', 'BLU', 'COR', 'PUP', 'DNC', 'SCH', 'GEO', 'RUN' }

-- ---------------------------------------------------------------------------------------------- languages
-- Each player picks English or Japanese ("!xifedit lang ja|en", sent by the add-on). The language of the player
-- being answered is set at the start of every command (cur). The editor's own words are English for everyone; in
-- Japanese only the game's names change: game names go out as tokens the add-on swaps for the client's Japanese
-- name (tok), and the few fixed game terms below are picked with G(en, ja). Machine-readable lines (state, lists)
-- are never translated.
local langs = {}                      -- player id -> 'ja' (absent: 'en'); kept while the world runs
local cur = 'en'

local function langOf(player)
    local ok, id = pcall(function() return player:getID() end)
    return ok and langs[id] or 'en'
end

-- a game term (a bag, a nation, a skill...): the game's Japanese word for a Japanese player
local function G(en, ja)
    if cur == 'ja' then
        return ja
    end

    return en
end

-- In Japanese, a game name is a token the add-on swaps for the name in the player's own client:
-- {kind:args|fallback}, the fallback being the English name (shown when the client has none). In English the
-- plain name, exactly as before.
local function tok(kind, args, en)
    if cur ~= 'ja' then
        return en
    end

    return '{' .. kind .. ':' .. args .. '|' .. (tostring(en or ''):gsub('[|{}%%]', '')) .. '}'
end

-- the words the Japanese game uses (xifedit/i18n.py), by job id
local JOB_NAMES_JA = { '戦士', 'モンク', '白魔道士', '黒魔道士', '赤魔道士', 'シーフ', 'ナイト', '暗黒騎士', '獣使い',
                       '吟遊詩人', '狩人', '侍', '忍者', '竜騎士', '召喚士', '青魔道士', 'コルセア', 'からくり士', '踊り子',
                       '学者', '風水士', '魔導剣士' }
local JOB_SHORT_JA = { '戦', 'モ', '白', '黒', '赤', 'シ', 'ナ', '暗', '獣', '詩', '狩', '侍', '忍', '竜', '召', '青',
                       'コ', 'か', '踊', '学', '風', '剣' }
local NATIONS_JA = { [0] = 'サンドリア', [1] = 'バストゥーク', [2] = 'ウィンダス' }

-- a job in a Japanese sentence (ナイト), and short (ナ) where a list is compact
local function jobJa(job)
    return JOB_NAMES_JA[job] or JOBS[job] or '-'
end

local function jobShortJa(job)
    return JOB_SHORT_JA[job] or JOBS[job] or '-'
end

-- a job in a sentence: WAR in English, the game's full Japanese name in Japanese
local function jobW(job)
    return G(JOBS[job], jobJa(job))
end

-- The game shows only the first 150 characters of a chat line: a longer answer goes on in "more|" lines, split
-- between words, and the add-on joins them up again.
local LINE_MAX = 140

-- Japanese goes over the chat as ASCII: every byte from 0x80 up, and '%', as %XX. The pieces a line may not be cut
-- inside: a {token}, a whole UTF-8 character, an ASCII character. Each comes back escaped.
local function escape(s)
    return (s:gsub('[%%\128-\255]', function(c) return string.format('%%%02X', c:byte()) end))
end

local function pieces(text)
    local out, i, n = {}, 1, #text
    while i <= n do
        local c, j = text:byte(i), i
        if c == 123 then                                     -- '{': a whole token stays together
            local close = text:find('}', i, true)
            if close and text:sub(i, close):match('^{%a+:[^{}|]*|[^{}|]*}$') then
                j = close
            end
        elseif c >= 0xF0 then
            j = i + 3
        elseif c >= 0xE0 then
            j = i + 2
        elseif c >= 0xC0 then
            j = i + 1
        end

        j = math.min(j, n)
        out[#out + 1] = escape(text:sub(i, j))
        i = j + 1
    end

    return out
end

-- Japanese lines: cut at the last space when it is in the second half of the room, else at the last piece that
-- fits. Nothing is dropped: a space at a cut starts the next line as %20, so the add-on joins the lines as they are.
local function lineJa(player, text)
    local parts, k, lead = pieces(text), 1, ''
    if #parts == 0 then
        parts[1] = ''
    end

    repeat
        local room = LINE_MAX - #PREFIX - #lead
        local size, last, space = 0, k - 1, nil
        while last < #parts and size + #parts[last + 1] <= room do
            last = last + 1
            size = size + #parts[last]
            if parts[last] == ' ' and last > k and size - 1 >= room / 2 then
                space = last
            end
        end

        if last < k then
            last = k                                         -- a piece wider than a line goes alone
        elseif last < #parts and space then
            last = space - 1
            parts[space] = '%20'
        end

        player:printToPlayer(PREFIX .. lead .. table.concat(parts, '', k, last), xi.msg.channel.SYSTEM_3)
        k, lead = last + 1, 'more|'
    until k > #parts
end

local function line(player, text)
    if langOf(player) == 'ja' then
        return lineJa(player, text)
    end

    local lead = ''
    repeat
        local room = LINE_MAX - #PREFIX - #lead
        local part, rest = text, ''
        if #text > room then
            local cut = text:sub(1, room + 1):match('^.*() ')   -- the last space that fits
            if cut == nil or cut <= 1 then
                cut = room + 1
            end

            part, rest = text:sub(1, cut - 1), (text:sub(cut):gsub('^ ', ''))
        end

        player:printToPlayer(PREFIX .. lead .. part, xi.msg.channel.SYSTEM_3)
        text, lead = rest, 'more|'
    until text == ''
end

-- The launcher's word on this world, read again at every command (it rewrites the file at every PLAY):
-- 'private', 'hosting', or nil for a file that is there but can't be read (not one the launcher wrote).
-- No file at all is 'private': the launcher writes it only once co-op has been switched on (CO-OP page), so a
-- player who never did has none, and the world's co-op script (coop.lua) then takes it as hosting off too.
local function worldState(load)
    local chunk, err = (load or loadfile)(COOP_CONFIG)
    if not chunk then
        if tostring(err):find('cannot open', 1, true) then
            return 'private'
        end

        return nil
    end

    local ok, cfg = pcall(chunk)
    if not ok or type(cfg) ~= 'table' or type(cfg.hosting) ~= 'boolean' then
        return nil
    end

    return cfg.hosting and 'hosting' or 'private'
end

local function worldIsPrivate(load)
    return worldState(load) == 'private'
end

local function hasCoopScript()
    return type(xi.coop) == 'table' and type(xi.coop.isGuest) == 'function'
end

local function isVisitor(player)
    return xi.coop.isGuest(player) or player:getCharVar('COOP_GUEST') == 1
end

-- why this player may not use the editor (nil = may)
local function refusal(player, load)
    if player:getObjType() ~= xi.objType.PC then
        return 'notpc', 'Only a player character can use the character editor.'
    end

    local state = worldState(load)
    if state == nil or not hasCoopScript() then
        return 'notxifo', 'The character editor works only in an XI: Forever Offline world started from its launcher, ' ..
            'on this PC.'
    end

    if isVisitor(player) then
        return 'visitor', 'Visitors from another world cannot use the character editor here.'
    end

    if state ~= 'private' then
        return 'hosting', 'This world is open to co-op visitors: the character editor works only while it is private ' ..
            '(turn hosting off on the launcher\'s CO-OP page, then PLAY again).'
    end

    return nil
end

-- ---------------------------------------------------------------------------------------------- the world's rules
local GIL_MAX = 999999999
local GENKAI_STEPS = { 50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 99 }
-- Limit Break quests (quest log, quest name) per cap; Blue Mage, Corsair and Puppetmaster break the 70 cap with one of
-- their own (scripts/quests/jeuno/LB*.lua and the jobs' quests)
local LIMIT_BREAK = {
    [55] = { 3, 'IN_DEFIANT_CHALLENGE' },  [60] = { 3, 'ATOP_THE_HIGHEST_MOUNTAINS' },
    [65] = { 3, 'WHENCE_BLOWS_THE_WIND' }, [70] = { 3, 'RIDING_ON_THE_CLOUDS' }, [75] = { 3, 'SHATTERING_STARS' },
    [80] = { 3, 'NEW_WORLDS_AWAIT' },      [85] = { 3, 'EXPANDING_HORIZONS' },   [90] = { 3, 'BEYOND_THE_STARS' },
    [95] = { 3, 'DORMANT_POWERS_DISLODGED' }, [99] = { 3, 'BEYOND_INFINITY' },
}
local LIMIT_BREAK_75_JOB = { [16] = { 6, 'THE_BEAST_WITHIN' }, [17] = { 6, 'BREAKING_THE_BONDS_OF_FATE' },
                             [18] = { 1, 'ACHIEVING_TRUE_POWER' } }
local QUEST_LOG_NAME = { [1] = 'bastok', [3] = 'jeuno', [6] = 'ahtUrhgan' }

local function setting(name, default)
    local main = xi.settings and xi.settings.main
    local v = main and tonumber(main[name])
    return v or default
end

local function maxLevel()
    return math.min(99, setting('MAX_LEVEL', 75))
end

local function capSteps()
    local first, last, steps = setting('INITIAL_LEVEL_CAP', 50), maxLevel(), {}
    for _, step in ipairs(GENKAI_STEPS) do
        if step >= first and step <= last then
            steps[#steps + 1] = step
        end
    end

    if #steps == 0 then
        steps[1] = last
    end

    return steps
end

local function pretty(name)
    local words = {}
    for w in tostring(name):gsub('_', ' '):gmatch('%S+') do
        if w:match('^[ivx]+$') then
            words[#words + 1] = w:upper()
        else
            words[#words + 1] = w:sub(1, 1):upper() .. w:sub(2)
        end
    end

    return table.concat(words, ' ')
end

-- name tokens for a quest (its log 0..10 and id) and a weapon skill (by its xi.weaponskill name, the id the client's
-- names go by); without an id, the English name
local function questTok(log, id, name)
    return tok('q', log .. ':' .. id, pretty(tostring(name):lower()))
end

local function wsTok(name)
    local id = xi.weaponskill and xi.weaponskill[name]
    local en = pretty(tostring(name):lower())
    if type(id) ~= 'number' then
        return en
    end

    return tok('ws', id, en)
end

local function comma(n)
    local s = tostring(n)
    while true do
        local t, k = s:gsub('^(%d+)(%d%d%d)', '%1,%2')
        s = t
        if k == 0 then
            return s
        end
    end
end

local function questId(entry)
    local ids = xi.quest and xi.quest.id and xi.quest.id[QUEST_LOG_NAME[entry[1]]]
    return ids and ids[entry[2]]
end

local function highestJobLevel(player)
    local top = 0
    for id = 1, #JOBS do
        top = math.max(top, player:getJobLevel(id) or 0)
    end

    return top
end

-- ---------------------------------------------------------------------------------------------- the state

-- ---------------------------------------------------------------------------------------------- the edits
-- Each returns what it did (a sentence for the window), or nil and why not. Like the desktop editor, they keep the
-- character one the game itself could have made: a cap above 50 comes with its Limit Break quests done, and a level
-- above the cap raises the cap with it.
local function levelsAreSynced(player)
    local fx = xi.effect or {}
    return (fx.LEVEL_SYNC and player:hasStatusEffect(fx.LEVEL_SYNC))
        or (fx.LEVEL_RESTRICTION and player:hasStatusEffect(fx.LEVEL_RESTRICTION))
end

local function raiseCap(player, target)
    local job, flagged = player:getMainJob(), {}
    for _, step in ipairs(capSteps()) do
        if step > player:getLevelCap() and step <= target then
            local entry = (step == 75 and LIMIT_BREAK_75_JOB[job]) or LIMIT_BREAK[step]
            local id = entry and questId(entry)
            if id then
                player:completeQuest(entry[1], id)
                flagged[#flagged + 1] = entry[2]
            end
        end
    end

    player:setLevelCap(target)
    return #flagged > 0 and ' (Limit Break quests done: ' .. #flagged .. ')'
        or ''
end

local function lowerCap(player, target)
    for _, step in ipairs(capSteps()) do
        if step > target and step <= player:getLevelCap() then
            local entries = { LIMIT_BREAK[step] }
            if step == 75 then
                for _, e in pairs(LIMIT_BREAK_75_JOB) do
                    entries[#entries + 1] = e
                end
            end

            for _, entry in ipairs(entries) do
                local id = questId(entry)
                if id and player:hasCompletedQuest(entry[1], id) then
                    player:delQuest(entry[1], id)
                end
            end
        end
    end

    player:setLevelCap(target)
end

local edits = {}

-- A requirement the game itself checks (a job at the old cap before a Limit Break, a job at 30 before an advanced
-- job, one of a Rare item): refused with "need|..." unless the change came with "force", the Bypass button.
local bypassing = false
local NEED = {}                       -- the marker an edit returns as its third value for such a refusal

-- what a "need|" refusal ends with
local function bypassHint()
    return ' Bypass the requirement to do it anyway.'
end

local function need(text)
    return nil, text .. bypassHint(), NEED
end

-- ---------------------------------------------------------------------------------------------- jobs
-- The quest that unlocks each advanced job, with the gesture key item and title it gives (and SMN's Carbuncle), as
-- the desktop editor flags them. Log names as xi.quest.id has them.
local JOB_UNLOCK = {
    [7] = { 'sandoria', 'A_KNIGHTS_TEST', 'JOB_GESTURE_PALADIN', 'TRIED_AND_TESTED_KNIGHT' },
    [8] = { 'bastok', 'BLADE_OF_DARKNESS', 'JOB_GESTURE_DARK_KNIGHT', 'DARK_SIDER' },
    [9] = { 'jeuno', 'PATH_OF_THE_BEASTMASTER', 'JOB_GESTURE_BEASTMASTER', 'ANIMAL_TRAINER' },
    [10] = { 'jeuno', 'PATH_OF_THE_BARD', 'JOB_GESTURE_BARD', 'WANDERING_MINSTREL' },
    [11] = { 'windurst', 'THE_FANGED_ONE', 'JOB_GESTURE_RANGER', 'THE_FANGED_ONE' },
    [12] = { 'outlands', 'FORGE_YOUR_DESTINY', 'JOB_GESTURE_SAMURAI', 'BUSHIDO_BLADE' },
    [13] = { 'bastok', 'AYAME_AND_KAEDE', 'JOB_GESTURE_NINJA', 'SHADOW_WALKER' },
    [14] = { 'sandoria', 'THE_HOLY_CREST', 'JOB_GESTURE_DRAGOON', 'HEIR_TO_THE_HOLY_CREST' },
    [15] = { 'windurst', 'I_CAN_HEAR_A_RAINBOW', 'JOB_GESTURE_SUMMONER', 'RAINBOW_WEAVER', 'CARBUNCLE' },
    [16] = { 'ahtUrhgan', 'AN_EMPTY_VESSEL', 'JOB_GESTURE_BLUE_MAGE', 'BEARER_OF_THE_MARK_OF_ZAHAK' },
    [17] = { 'ahtUrhgan', 'LUCK_OF_THE_DRAW', 'JOB_GESTURE_CORSAIR', 'SEAGULL_PHRATRIE_CREW_MEMBER' },
    [18] = { 'ahtUrhgan', 'NO_STRINGS_ATTACHED', 'JOB_GESTURE_PUPPETMASTER', 'PROUD_AUTOMATON_OWNER' },
}
local LOG_ID = { sandoria = 0, bastok = 1, windurst = 2, jeuno = 3, otherAreas = 4, outlands = 5, ahtUrhgan = 6,
                 crystalWar = 7, abyssea = 8, adoulin = 9, coalition = 10 }
local JOB_ERA = { [16] = 'TOAU', [17] = 'TOAU', [18] = 'TOAU', [19] = 'WOTG', [20] = 'WOTG', [21] = 'SOA', [22] = 'SOA' }
local SUBJOB_QUESTS = { { 'otherAreas', 'ELDER_MEMORIES' }, { 'otherAreas', 'THE_OLD_LADY' } }

local function jobId(word)
    local n = tonumber(word)
    if n then
        return JOBS[n] and n or nil
    end

    word = string.upper(tostring(word or ''))
    for id, abbr in ipairs(JOBS) do
        if abbr == word then
            return id
        end
    end

    return nil
end

local function jobInEra(job)
    local era = JOB_ERA[job]
    if era == nil then
        return true
    end

    local on = setting('ENABLE_' .. era, 0)
    return on ~= 0
end

local function hasJob(player, job)
    if job >= 1 and job <= 6 then
        return true
    end

    local ok, has = pcall(function() return player:hasJob(job) end)
    if ok and type(has) == 'boolean' then
        return has
    end

    return (player:getJobLevel(job) or 0) > 0
end

local function subjobUnlocked(player)
    local ok, has = pcall(function() return player:hasJob(0) end)
    if ok and type(has) == 'boolean' then
        return has
    end

    return player:getSubJob() ~= 0
end

local function flagQuest(player, logName, quest)
    local log = LOG_ID[logName]
    local ids = xi.quest and xi.quest.id and xi.quest.id[logName]
    local id = ids and ids[quest]
    if log and id and not player:hasCompletedQuest(log, id) then
        player:completeQuest(log, id)
        return true
    end

    return false
end

local function topLevelExcept(player, except)
    local top = 0
    for id = 1, #JOBS do
        if id ~= except then
            top = math.max(top, player:getJobLevel(id) or 0)
        end
    end

    return top
end

-- unlocks a job as its quest would; returns what it did (a list), or nil and why not
local function unlockJob(player, job, why)
    if hasJob(player, job) then
        return {}
    end

    local need = setting('ADVANCED_JOB_LEVEL', 30)
    if topLevelExcept(player, job) < need and not bypassing then
        return nil, 'Unlocking ' .. jobW(job) .. ' needs another job at level ' .. need .. ' first (its quest can\'t ' ..
            'be started before then).', NEED
    end

    player:unlockJob(job)
    local did = { jobW(job) .. ' unlocked' .. (why or '') .. '.' }
    local u = JOB_UNLOCK[job]
    if u then
        if flagQuest(player, u[1], u[2]) then
            local id = xi.quest.id[u[1]][u[2]]
            did[#did + 1] = 'Its quest flagged complete.'
        end

        local ki = xi.keyItem and xi.keyItem[u[3]]
        if ki and not player:hasKeyItem(ki) then
            player:addKeyItem(ki)
            did[#did + 1] = 'Its gesture key item given.'
        end

        local title = xi.title and xi.title[u[4]]
        if title then
            pcall(function() player:addTitle(title) end)
        end

        local spell = u[5] and xi.magic and xi.magic.spell and xi.magic.spell[u[5]]
        if spell and not player:hasSpell(spell) then
            player:addSpell(spell)
            did[#did + 1] = tok('sp', spell, 'Carbuncle') .. ' learned.'
        end
    end

    return did
end

local function unlockSubjob(player)
    if subjobUnlocked(player) then
        return {}
    end

    local need = setting('SUBJOB_QUEST_LEVEL', 18)
    if highestJobLevel(player) < need and not bypassing then
        return nil, 'The support job quest needs a job at level ' .. need .. ' first.', NEED
    end

    player:unlockJob(0)
    local quest = player:getNation() == 2 and SUBJOB_QUESTS[2] or SUBJOB_QUESTS[1]
    flagQuest(player, quest[1], quest[2])
    return { 'Support jobs unlocked.' }
end

local function checkJob(word)
    local job = jobId(word)
    if job == nil then
        return nil, 'Unknown job ' .. tostring(word) .. '.'
    end

    if not jobInEra(job) then
        return nil, jobW(job) .. " is not in this world's era."
    end

    return job
end

local function notBusy(player)
    if player:isEngaged() then
        return 'Not in the middle of a fight.'
    end

    if levelsAreSynced(player) then
        return 'Not while your level is synced or restricted.'
    end

    return nil
end

-- sentences joined: with a space in English, as they are in Japanese (each ends with 。)
local function finish(did)
    return table.concat(did, ' ')
end

function edits.unlock(player, word)
    local job, err = checkJob(word)
    if not job then
        return nil, err
    end

    if job <= 6 then
        return jobW(job) .. ' is a starting job: every character has it.'
    end

    if hasJob(player, job) then
        return jobW(job) .. ' is already unlocked.'
    end

    local did, why, mark = unlockJob(player, job)
    if not did then
        return nil, why .. (mark and bypassHint() or ''), mark
    end

    return finish(did)
end

function edits.subjob(player)
    if subjobUnlocked(player) then
        return 'Support jobs are already unlocked.'
    end

    local did, why, mark = unlockSubjob(player)
    if not did then
        return nil, why .. bypassHint(), mark
    end

    return finish(did)
end

function edits.main(player, word)
    local job, err = checkJob(word)
    if not job then
        return nil, err
    end

    local busy = notBusy(player)
    if busy then
        return nil, busy
    end

    if job == player:getMainJob() then
        return jobW(job) .. ' is already the main job.'
    end

    local did, why, mark = unlockJob(player, job, ' (to make it the main job)')
    if not did then
        return nil, why .. (mark and bypassHint() or ''), mark
    end

    local oldId = player:getMainJob()
    local old = JOBS[oldId] or '-'
    if player:getSubJob() == job then
        player:changesJob(0)
        did[#did + 1] = 'Support job cleared (it was the new main job).'
    end

    if job == 18 and xi.petType and xi.petName and player:getAutomatonName() == '' then
        player:setPetName(xi.petType.AUTOMATON, xi.petName.MK_IV)
    end

    if player:getPet() then
        player:despawnPet()
    end

    player:changeJob(job)
    if (player:getMainLvl() or 0) < 1 then
        player:setLevel(1)
    end

    table.insert(did, 1, 'Main job ' .. G(old, jobJa(oldId)) .. ' -> ' .. jobW(job) .. '.')
    return finish(did)
end

function edits.sub(player, word)
    local busy = notBusy(player)
    if busy then
        return nil, busy
    end

    local w = string.lower(tostring(word or ''))
    if w == '' or w == 'none' or w == '-' or w == '0' then
        if player:getSubJob() == 0 then
            return 'There is no support job.'
        end

        local oldId = player:getSubJob()
        local old = JOBS[oldId]
        player:changesJob(0)
        return 'Support job ' .. tostring(jobW(oldId)) .. ' removed.'
    end

    local job, err = checkJob(word)
    if not job then
        return nil, err
    end

    if job == player:getMainJob() then
        return nil, "The support job can't be the main job."
    end

    if job == player:getSubJob() then
        return jobW(job) .. ' is already the support job.'
    end

    local did, why, mark = unlockSubjob(player)
    if not did then
        return nil, why .. bypassHint(), mark
    end

    local more, why2, mark2 = unlockJob(player, job, ' (to use it as support job)')
    if not more then
        return nil, why2 .. (mark2 and bypassHint() or ''), mark2
    end

    for _, d in ipairs(more) do
        did[#did + 1] = d
    end

    local oldId = player:getSubJob()
    local old = JOBS[oldId] or '-'
    player:changesJob(job)
    table.insert(did, 1, 'Support job ' .. G(old, jobJa(oldId)) .. ' -> ' .. jobW(job) .. '.')
    return finish(did)
end

-- ---------------------------------------------------------------------------------------------- items
-- The server's Lua can't see an item's stack size, so it comes from the world's own item table (sql/item_basic.sql,
-- read once): id -> { name, type, stack, flags } (type and flags as the file writes them: '@USABLE_TYPE', '@FLAG_EX | ...').
local paths = { items = 'sql/item_basic.sql', spells = 'data/spells.yaml', spellTable = 'sql/spell_list.sql', modules = 'modules/' }
-- getStorageItem(container, slot, equipID): equipID 255 is "the item in that slot of that container"; any other value
-- is an equipment slot (0 = main hand) and the container and slot are not looked at
local IN_BAG = 255
local itemTable = nil

local function loadItems()
    if itemTable then
        return itemTable
    end

    local f = io.open(paths.items, 'r')
    if not f then
        return nil
    end

    local t = {}
    for row in f:lines() do
        local id, name, typ, stack, flags = row:match("^INSERT INTO `item_basic` VALUES %((%d+),%d+,'([^']*)','[^']*','[^']*',([@%w_]+),(%d+),([^,]*),")
        if id then
            t[tonumber(id)] = { name = name:gsub('_', ' '), type = typ, stack = tonumber(stack), flags = flags }
        end
    end

    f:close()
    itemTable = t
    return t
end

local function hasFlag(item, flag)
    return (item.flags .. ' '):find('@' .. flag .. '[^%w_]') ~= nil
end

-- Only weapons and armor have a level: the server answers getReqLvl() for other items too (Echo Drops came back as
-- level 99), so a medicine or a crystal is never "gear above the level cap". As the desktop editor (item_equipment).
local function itemLevel(id, item)
    if item and item.type ~= '@WEAPON_TYPE' and item.type ~= '@EQUIPMENT_TYPE' then
        return 0
    end

    local ok, level = pcall(function()
        local item = GetItemByID(id)
        return item and item:getReqLvl() or 0
    end)
    return ok and tonumber(level) or 0
end


-- The bags (xi.inv). The server's Lua can only add an item to the inventory: for another bag the add-on then moves it
-- there the way the game's own menu does (the client's item-move request), so the game's rules for that bag apply.
local BAGS = {
    [0] = { name = 'inventory', ja = 'かばん' }, [1] = { name = 'Mog Safe', ja = 'モグ金庫', home = true },
    [2] = { name = 'Storage', ja = '収納家具', home = true, furniture = true },
    [4] = { name = 'Mog Locker', ja = 'モグロッカー', home = true },
    [5] = { name = 'Mog Satchel', ja = 'モグサッチェル' }, [6] = { name = 'Mog Sack', ja = 'モグサック' },
    [7] = { name = 'Mog Case', ja = 'モグケース' }, [8] = { name = 'Mog Wardrobe', ja = 'モグワードローブ', gear = true },
    [9] = { name = 'Mog Safe 2', ja = 'モグ金庫2', home = true },
}
for n = 2, 8 do
    BAGS[8 + n] = { name = 'Mog Wardrobe ' .. n, ja = 'モグワードローブ' .. n, gear = true }
end

-- a bag in a sentence: its English name, or the game's Japanese one
local function bagW(bag)
    return G(BAGS[bag].name, BAGS[bag].ja)
end

local function bagSize(player, bag)
    local ok, size = pcall(function() return player:getContainerSize(bag) end)
    return ok and tonumber(size) or 0
end

local function bagFree(player, bag)
    local ok, free = pcall(function() return player:getFreeSlotsCount(bag) end)
    return ok and tonumber(free) or nil
end

local function inMogHouse(player)
    local ok, inside = pcall(function() return player:inMogHouse() end)
    return ok and inside == true
end

-- why an item can't go into a bag (nil = it can)
-- true while a give for the desktop app runs (liveTick): the server moves its stacks with XifoMoveItem, from any zone,
-- so the Mog House bags are not refused there (the add-on moves them with the game's own request, in the Mog House only)
local serverMoves = false

local function bagRefusal(player, bag, item)
    local b = BAGS[bag]
    if b == nil then
        return 'Pick one of your bags.'
    end

    if bag ~= 0 and bagSize(player, bag) <= 0 then
        return 'You have no ' .. G(b.name, b.ja) .. ' (it is not open for this character).'
    end

    if b.home and not inMogHouse(player) and not (serverMoves and type(XifoMoveItem) == 'function') then
        return 'The ' .. G(b.name, b.ja) .. ' can only be reached in your Mog House.'
    end

    if b.gear and item and item.type ~= '@WEAPON_TYPE' and item.type ~= '@EQUIPMENT_TYPE' then
        return 'The ' .. G(b.name, b.ja) .. ' holds only equipment.'
    end

    if b.furniture and item and item.type ~= '@FURNISHING_TYPE' and item.type ~= '@FLOWERPOT_TYPE' then
        return 'The ' .. G(b.name, b.ja) .. ' holds only furnishings.'
    end

    return nil
end

-- "give <id> <quantity> [bag]": a stack at a time. As the desktop editor: no gil or other currency (gil has its own
-- box), no linkshells (made in the game), no gear above the world's level cap, one of a Rare item.
function edits.give(player, id, qty, bag)
    id, qty, bag = tonumber(id), tonumber(qty or 1), tonumber(bag or 0)
    if id == nil or id ~= math.floor(id) or id < 1 or id > 65535 then
        return nil, 'Pick an item first.'
    end

    if qty == nil or qty ~= math.floor(qty) or qty < 1 then
        return nil, 'Give at least one.'
    end

    local items = loadItems()
    if items == nil then
        return nil, 'The server could not read its item list (' .. paths.items .. ').'
    end

    local item = items[id]
    if item == nil then
        return nil, 'Item ' .. id .. " is not in this world's item list."
    end

    local name = item.name
    local shown = tok('it', id, name)
    if id == 65535 or item.type == '@CURRENCY_TYPE' then
        return nil, shown .. ' is currency: use the gil box.'
    end

    if item.type == '@LINKSHELL_TYPE' or hasFlag(item, 'FLAG_LINKSHELL') or (id >= 513 and id <= 515) then
        return nil, 'Linkshells are made in the game.'
    end

    local level = itemLevel(id, item)
    if level > maxLevel() then
        return nil, shown .. ' is level ' .. level .. " gear, above this world's level cap (" .. maxLevel() .. ').'
    end

    if hasFlag(item, 'FLAG_RARE') and (qty > 1 or player:hasItem(id)) and not bypassing then
        return need(shown .. ' is Rare: a character can hold only one' ..
            (player:hasItem(id) and ', and you already have one.' or '.'))
    end

    local why = bagRefusal(player, bag, item)
    if why then
        return nil, why
    end

    local stack = math.max(1, item.stack or 1)
    local stacks, free = math.ceil(qty / stack), player:getFreeSlotsCount()
    if stacks > free then
        return nil, string.format('Not enough room in the inventory: %d %s needed, %d free.%s', stacks,
            stacks == 1 and 'slot' or 'slots', free, bag ~= 0 and ' (Items pass through it on the way to a bag.)' or '')
    end

    if bag ~= 0 then
        local bagRoom = bagFree(player, bag)
        if bagRoom and stacks > bagRoom then
            return nil, string.format('Not enough room in the %s: %d %s needed, %d free.', bagW(bag), stacks,
                stacks == 1 and 'slot' or 'slots', bagRoom)
        end
    end

    local given, left, slots = 0, qty, {}
    while left > 0 do
        local put = math.min(stack, left)
        local added = player:addItem({ id = id, quantity = put })
        if not added then
            break
        end

        if bag ~= 0 then
            local ok, slot = pcall(function() return added:getSlotID() end)
            if ok and tonumber(slot) then
                slots[#slots + 1] = slot .. ':' .. put
            end
        end

        given, left = given + put, left - put
    end

    if given == 0 then
        return nil, 'The server would not add ' .. shown .. ' to the inventory.'
    end

    local extra = nil
    local said = string.format('%d x %s put in the inventory.', given, shown)
    if bag ~= 0 then
        said = string.format('%d x %s put in the inventory, on its way to the %s.', given, shown, bagW(bag))
        extra = { 'move|' .. bag .. '|' .. id .. '|' .. table.concat(slots, ',') }
    end
    if given < qty then
        said = said .. ' The server stopped at ' .. given .. ' of ' .. qty .. '.'
    end

    if hasFlag(item, 'FLAG_EX') then
        said = said .. " It is Ex: it can't be traded away again."
    end

    return said, nil, extra
end

-- "remove <bag> <slot> <id>": the item in that slot of that bag, if it is still the one the window showed
function edits.remove(player, bag, slot, id)
    bag, slot, id = tonumber(bag), tonumber(slot), tonumber(id)
    if bag == nil or BAGS[bag] == nil or slot == nil or id == nil then
        return nil, 'Pick an item in one of your bags.'
    end

    -- (2.5.1) equipID 255 reads the bag's slot; until 2.5.0 this asked with 0, which is the main hand's gear, so every
    -- removal was refused as "moved" (lua_base_entity.cpp getStorageItem)
    local okGet, found = pcall(function() return player:getStorageItem(bag, slot, IN_BAG) end)
    local item = okGet and found or nil

    local okId, itemId = pcall(function() return item and item:getID() end)
    if not okId or itemId ~= id then
        return nil, 'That item is no longer in that slot (it moved). Refresh and try again.'
    end

    for equipSlot = 0, 15 do
        local okE, same = pcall(function()
            local e = player:getEquippedItem(equipSlot)
            return e ~= nil and e:getLocationID() == bag and e:getSlotID() == slot
        end)
        if okE and same then
            return nil, 'It is equipped: take it off first.'
        end
    end

    local qty = item:getQuantity()
    local items = loadItems()
    local name = items and items[id] and items[id].name or ('item ' .. id)
    local shown = tok('it', id, name)
    -- (2.5.3) delItemAt takes the stack in this very slot. delItem takes from the first stack of the item it finds in the
    -- bag, so with two stacks of one item it emptied the wrong one, and the next removal found too few and failed.
    -- A server without delItemAt: delItem only when this slot holds the bag's first stack of the item.
    local okAt, removed = pcall(function() return player:delItemAt(id, qty, bag, slot) end)
    if not okAt then
        for s = 0, slot - 1 do
            local okS, other = pcall(function() return player:getStorageItem(bag, s, IN_BAG) end)
            if okS and other and other:getID() == id then
                return nil, string.format('This server can only remove the first stack of %s in the %s: remove that one first.',
                    shown, bagW(bag))
            end
        end

        removed = player:delItem(id, qty, bag)
    end

    if not removed then
        return nil, 'The server would not remove ' .. shown .. '.'
    end

    return string.format('%d x %s removed from the %s.', qty, shown, bagW(bag))
end


-- "move <bag> <slot> <id> <to bag>": the whole stack in that slot to the first free slot of another bag (own 0.9.0, the
-- desktop app's Bags tab, by dragging). The server's Lua can't move an item between bags itself: this needs a map
-- server that offers XifoMoveItem to Lua, which moves it as the game's own item menu does, from any zone (the Mog
-- Safe and Locker too: a single-player world).
local MOVE_WHY = {
    closed = 'That bag is not open for this character.',
    gone = 'That item is no longer in that slot (it moved). Refresh and try again.',
    worn = 'It is equipped: take it off first.',
    busy = 'It is in use (a trade, the bazaar): try again in a moment.',
    gear = 'A wardrobe holds only equipment.',
    offline = 'The character is not logged in.',
}

function edits.move(player, bag, slot, id, to)
    bag, slot, id, to = tonumber(bag), tonumber(slot), tonumber(id), tonumber(to)
    if bag == nil or BAGS[bag] == nil or slot == nil or id == nil then
        return nil, 'Pick an item in one of your bags.'
    end

    if to == nil or BAGS[to] == nil or to == bag then
        return nil, 'Pick another bag to move it to.'
    end

    if type(XifoMoveItem) ~= 'function' then
        return nil, "This map server can't move items between bags while you play (it needs XifoMoveItem). " ..
            'STOP the world and move them in the desktop app.'
    end

    local okGet, found = pcall(function() return player:getStorageItem(bag, slot, IN_BAG) end)
    local item = okGet and found or nil
    local okId, itemId = pcall(function() return item and item:getID() end)
    if not okId or itemId ~= id then
        return nil, MOVE_WHY.gone
    end

    local items = loadItems()
    local name = items and items[id] and items[id].name or ('item ' .. id)
    local shown = tok('it', id, name)
    local full = string.format('The %s is full.', bagW(to))
    local free = bagFree(player, to)
    if free ~= nil and free <= 0 then
        return nil, full
    end

    local qty = item:getQuantity()
    local okMove, result = pcall(XifoMoveItem, player:getID(), bag, slot, id, to)
    if not okMove or type(result) ~= 'table' then
        print('[xifedit] move: ' .. tostring(result))
        return nil, 'The server would not move ' .. shown .. '.'
    end

    if not result.ok then
        if result.why == 'full' then
            return nil, full
        end

        local why = MOVE_WHY[result.why]
        if why == nil then
            return nil, 'The server would not move ' .. shown .. '.'
        end

        return nil, why
    end

    return string.format('%d x %s moved from the %s to the %s.', qty, shown, bagW(bag), bagW(to))
end


-- The delivery box. The server's Lua can post an item to a character's incoming box (SendItemToDeliveryBox, a stack
-- at a time, as a reward or the launcher's mail) and, on this world, take the whole box out at once (DeliveryTakeAll,
-- the !deliverybox command's C++). Taking out or deleting one row, and mailing gil, are done in the desktop app.
local DELIVERY_MAX_STACKS = 100
local DELIVERY_SENDER = 'Moogle'

local function senderName(text)
    local s = tostring(text or ''):gsub('_', ' '):match('^%s*(.-)%s*$')
    if s == '' then
        return DELIVERY_SENDER
    end
    if #s > 15 or not s:match('^%w') or not s:match("^[%w '%-]+$") then
        return nil
    end
    return s
end

-- "deliver <id> <quantity> from:<sender, spaces as _>": the item into the incoming delivery box, as mail
function edits.deliver(player, id, qty, from)
    if tostring(id or ''):lower() == 'gil' or tonumber(id) == 65535 then
        return nil, "Gil can't be mailed from in the game: set it in the gil box, or mail it with the desktop app."
    end

    id, qty = tonumber(id), tonumber(qty or 1)
    if id == nil or id ~= math.floor(id) or id < 1 or id > 65535 then
        return nil, 'Pick an item first.'
    end

    if qty == nil or qty ~= math.floor(qty) or qty < 1 then
        return nil, 'Send at least one.'
    end

    local sender = senderName(tostring(from or ''):match('^from:(.*)$'))
    if sender == nil then
        return nil, "A sender's name is 1-15 letters, digits, spaces, ' or -."
    end

    if type(SendItemToDeliveryBox) ~= 'function' then
        return nil, "This map server can't post to the delivery box from Lua."
    end

    local items = loadItems()
    if items == nil then
        return nil, 'The server could not read its item list (' .. paths.items .. ').'
    end

    local item = items[id]
    if item == nil then
        return nil, 'Item ' .. id .. " is not in this world's item list."
    end

    local name = item.name
    local shown = tok('it', id, name)
    if item.type == '@CURRENCY_TYPE' then
        return nil, shown .. " can't be sent: it is a currency."
    end

    if item.type == '@LINKSHELL_TYPE' or hasFlag(item, 'FLAG_LINKSHELL') or (id >= 513 and id <= 515) then
        return nil, shown .. " can't be sent: linkshells are made in the game."
    end

    local level = itemLevel(id, item)
    if level > maxLevel() then
        return nil, shown .. " can't be sent: it is level " .. level .. " gear, above this world's level cap (" ..
            maxLevel() .. ').'
    end

    if hasFlag(item, 'FLAG_RARE') and (qty > 1 or player:hasItem(id)) and not bypassing then
        return need(shown .. ' is Rare: a character can hold only one' ..
            (player:hasItem(id) and ', and you already have one' or '') ..
            ". The game won't hand out a second from the box.")
    end

    local stack = math.max(1, item.stack or 1)
    local stacks = math.ceil(qty / stack)
    if stacks > DELIVERY_MAX_STACKS then
        return nil, string.format("That's %d stacks of %s: send at most %d at a time.", stacks, shown,
            DELIVERY_MAX_STACKS)
    end

    local who, sent, left = player:getName(), 0, qty
    while left > 0 do
        local put = math.min(stack, left)
        local code = tonumber(SendItemToDeliveryBox(who, id, put, sender))
        if code ~= 0 and code ~= 1 then
            break
        end
        sent, left = sent + put, left - put
    end

    if sent == 0 then
        return nil, 'The server would not post ' .. shown .. ' to the delivery box (the box may be too full).'
    end

    local said = string.format('%d x %s sent to the delivery box, from %s%s.', sent, shown, sender,
        stacks > 1 and string.format(' (%d stacks)', math.ceil(sent / stack)) or '')
    if sent < qty then
        said = said .. ' The server stopped at ' .. sent .. ' of ' .. qty .. ' (the box may be too full).'
    end
    said = said .. ' Collect it at a moogle, or with Collect all.'

    if hasFlag(item, 'FLAG_EX') then
        said = said .. " It is Ex: it can't be traded away again."
    end

    return said
end

-- "collect": everything waiting in the incoming box into the inventory, until it is full (DeliveryTakeAll)
function edits.collect(player)
    if type(DeliveryTakeAll) ~= 'function' then
        return nil, 'Collecting needs the newer map server (the one with !deliverybox).'
    end

    local taken, left, why = DeliveryTakeAll(player:getID())
    taken, left, why = tonumber(taken) or 0, tonumber(left) or 0, tostring(why or '')
    if why == 'open' then
        return nil, 'Close the delivery box window first.'
    end

    if why == 'offline' then
        return nil, 'The server could not find you in the world.'
    end

    if taken == 0 and left == 0 then
        return 'Your delivery box is empty.'
    end

    local said = string.format('Took %d item%s from the delivery box into the inventory.', taken,
        taken == 1 and '' or 's')
    if left > 0 then
        if why == 'full' then
            said = said .. string.format(' The inventory is full: %d still waiting.', left)
        else
            said = said .. string.format(" %d left (Rare items you already have, or ones this server doesn't know, " ..
                'stay in the box).', left)
        end
    end

    return said
end


function edits.gil(player, amount)
    amount = tonumber(amount)
    if amount == nil or amount ~= math.floor(amount) or amount < 0 or amount > GIL_MAX then
        return nil, 'Gil goes from 0 to ' .. comma(GIL_MAX) .. '.'
    end

    local old = player:getGil()
    if amount == old then
        return 'Gil is already ' .. comma(amount) .. '.'
    end

    player:setGil(amount)
    return 'Gil ' .. comma(old) .. ' -> ' .. comma(amount) .. '.'
end

function edits.level(player, level)
    level = tonumber(level)
    local top = maxLevel()
    if level == nil or level ~= math.floor(level) or level < 1 or level > top then
        return nil, 'Levels go from 1 to ' .. top .. ' in this world.'
    end

    if levelsAreSynced(player) then
        return nil, 'Not while your level is synced or restricted.'
    end

    if player:isEngaged() then
        return nil, 'Not in the middle of a fight.'
    end

    local job, old = JOBS[player:getMainJob()] or '?', player:getMainLvl()
    local jobName = G(job, JOB_NAMES_JA[player:getMainJob()] or job)
    if level == old then
        return jobName .. ' is already level ' .. level .. '.'
    end

    local note = ''
    if level > player:getLevelCap() then
        local cap = top
        for _, step in ipairs(capSteps()) do
            if step >= level then
                cap = step
                break
            end
        end

        local from = player:getLevelCap()
        local quests = raiseCap(player, cap)
        note = ' Level cap ' .. from .. ' -> ' .. cap .. quests .. '.'
    end

    player:setLevel(level)
    return jobName .. ' level ' .. old .. ' -> ' .. level .. ' (experience in the level reset to 0).' .. note
end

function edits.cap(player, cap)
    cap = tonumber(cap)
    local steps, ok = capSteps(), false
    for _, step in ipairs(steps) do
        ok = ok or step == cap
    end

    if not ok then
        return nil, 'The level cap can be ' .. table.concat(steps, ', ') .. ' in this world.'
    end

    local old = player:getLevelCap()
    if cap == old then
        return 'The level cap is already ' .. cap .. '.'
    end

    if cap > old then
        local prev = steps[1]
        for _, step in ipairs(steps) do
            if step < cap then
                prev = step
            end
        end

        if highestJobLevel(player) < prev and not bypassing then
            return need('Breaking the limit to ' .. cap .. ' needs a job at level ' .. prev .. ' first (each Limit ' ..
                'Break quest is done at the old cap). Raise this job\'s level instead: the cap follows it.')
        end

        local quests = raiseCap(player, cap)
        return 'Level cap ' .. old .. ' -> ' .. cap .. quests .. '.'
    end

    -- lower: only the current job's level can change here, so every other job must already fit under the new cap
    for id, abbr in ipairs(JOBS) do
        if id ~= player:getMainJob() and (player:getJobLevel(id) or 0) > cap then
            return nil, G(abbr, jobJa(id)) .. ' is level ' .. player:getJobLevel(id) .. ', above ' .. cap ..
                '. Only the job you are on can be changed here: lower it in the desktop editor, or change to it and ' ..
                'lower it first.'
        end
    end

    local note = ''
    if player:getMainLvl() > cap then
        if levelsAreSynced(player) or player:isEngaged() then
            return nil, 'Not while your level is synced or restricted, or in a fight.'
        end

        note = ' ' .. G(JOBS[player:getMainJob()] or '?', jobJa(player:getMainJob())) .. ' lowered ' ..
            player:getMainLvl() .. ' -> ' .. cap .. '.'
        player:setLevel(cap)
    end

    lowerCap(player, cap)
    return 'Level cap ' .. old .. ' -> ' .. cap .. '.' .. note
end

-- ---------------------------------------------------------------------------------------------- spells
-- What each job learns at which level, from the world's own spell list (read once): data/spells.yaml with the modules'
-- patches over it, or sql/spell_list.sql on a server from before that file. As the
-- desktop editor does it: a spell can be learned when any unlocked job of the character is at its level, it has to
-- be in the world's era (its content tag; trusts came with Seekers of Adoulin), and the avatars and other spells that
-- come from a quest or a fight are left out of "learn all".
local spellTable = nil
local SPELL_GROUP_TRUST = 8
local SPELL_GROUPS = { song = 1, black = 2, blue = 3, ninjutsu = 4, summoning = 5, white = 6, geomancy = 7, trust = SPELL_GROUP_TRUST }
local QUEST_SPELLS = { ifrit = true, titan = true, leviathan = true, garuda = true, shiva = true, ramuh = true,
                       fenrir = true, diabolos = true, alexander = true, odin = true, atomos = true, cait_sith = true,
                       siren = true }

-- One spells.yaml into t (name -> { id, levels, group, tag }). A spell is "  name:" with a field a line below it, or
-- "  name: { field: value, ... }" in a module's patch, which changes only what it names.
local function readSpellYaml(path, t)
    local f = io.open(path, 'r')
    if not f then
        return
    end

    local inside, cur = false, nil
    for raw in f:lines() do
        local line = raw:gsub('\r$', ''):gsub('^%s*#.*$', ''):gsub('%s+#.*$', '')
        if line:match('^%S') then
            inside, cur = line:match('^spells:%s*$') ~= nil, nil
        elseif inside and line ~= '' then
            local name, rest = line:match('^  ([%w_]+):%s*(.*)$')
            if name then
                t[name] = t[name] or { name = name, levels = {}, group = 0 }
                cur, line = t[name], rest
            end

            -- (upstream 84ba1de) a spell whose id is marked "# Capture needed" was commented out of spell_list.sql
            if cur and raw:match('^%s+id:%s*%d+%s*#%s*Capture needed') then
                cur.uncaptured = true
            end

            if cur then
                for job, level in (line:match('jobs:%s*(%b{})') or ''):gmatch('(%a+):%s*(%w+)') do
                    for id, abbr in ipairs(JOBS) do
                        if abbr:lower() == job then
                            level = tonumber(level) or 0
                            cur.levels[id] = level > 0 and level or nil
                        end
                    end
                end

                for key, value in (',' .. line):gmatch('[{,]%s*(%a+):%s*([%w_]+)') do
                    if key == 'id' then
                        cur.id = tonumber(value)
                    elseif key == 'group' then
                        cur.group = SPELL_GROUPS[value] or 0
                    elseif key == 'content' then
                        cur.tag = value ~= 'null' and value ~= 'none' and value:upper() or nil
                    end
                end
            end
        end
    end

    f:close()
end

-- data/spells.yaml, then the spells.yaml of each module folder modules/init.txt loads, in its order
local function loadSpellYaml()
    local byName = {}
    readSpellYaml(paths.spells, byName)
    if next(byName) == nil then
        return nil
    end

    local f = io.open(paths.modules .. 'init.txt', 'r')
    if f then
        for raw in f:lines() do
            local entry = raw:gsub('#.*$', ''):gsub('%s+$', ''):gsub('^%s+', ''):gsub('/$', '')
            if entry:find('/data', 1, true) then
                readSpellYaml(paths.modules .. entry .. '/spells.yaml', byName)
            elseif entry ~= '' and not entry:find('%.%a+$') then
                readSpellYaml(paths.modules .. entry .. '/data/spells.yaml', byName)
            end
        end

        f:close()
    end

    local t = {}
    for _, s in pairs(byName) do
        if s.id and not s.uncaptured then
            t[s.id] = s
        end
    end

    return t
end

local function loadSpells()
    if spellTable then
        return spellTable
    end

    spellTable = loadSpellYaml()
    if spellTable then
        return spellTable
    end

    local f = io.open(paths.spellTable, 'r')
    if not f then
        return nil
    end

    local t = {}
    for row in f:lines() do
        local id, name, hex, group = row:match("^INSERT INTO `spell_list` VALUES %((%d+),'([^']*)',0x(%x+),(%d+),")
        if id then
            local levels = {}
            for job = 1, #JOBS do
                local level = tonumber(hex:sub(2 * job - 1, 2 * job), 16) or 0
                if level > 0 then
                    levels[job] = level
                end
            end

            t[tonumber(id)] = { name = name, levels = levels, group = tonumber(group),
                                tag = row:match(",'(%u+)',[^,]+,[^,]+%);%s*$") }
        end
    end

    f:close()
    spellTable = t
    return t
end

local ERA_TAGS = { 'ROTZ', 'COP', 'TOAU', 'WOTG', 'ACP', 'AMK', 'ASA', 'ABYSSEA', 'SOA', 'ROV', 'TVR' }

local function tagInEra(tag)
    return tag == nil or setting('ENABLE_' .. tag, 0) ~= 0
end

-- the era jobs the character has, at a level above 0
local function heldJobs(player)
    local out = {}
    for job = 1, #JOBS do
        if jobInEra(job) and hasJob(player, job) and (player:getJobLevel(job) or 0) > 0 then
            out[#out + 1] = job
        end
    end

    return out
end

local function spellInEra(s)
    if not tagInEra(s.tag) or (s.group == SPELL_GROUP_TRUST and not tagInEra('SOA')) then
        return false
    end

    for job in pairs(s.levels) do
        if jobInEra(job) then
            return true
        end
    end

    return false
end

-- the job of `jobs` that learns a spell at the lowest level, if one is at that level
local function learnableBy(player, s, jobs)
    local best = nil
    for _, job in ipairs(jobs) do
        local need = s.levels[job]
        if need and (player:getJobLevel(job) or 0) >= need and (best == nil or need < s.levels[best]) then
            best = job
        end
    end

    return best
end

local function spellNeeds(s)
    local parts = {}
    for job = 1, #JOBS do
        if s.levels[job] and jobInEra(job) then
            parts[#parts + 1] = G(JOBS[job], jobShortJa(job)) .. ' ' .. s.levels[job]
        end
    end

    return table.concat(parts, ', ')
end

local function spellTableMissing()
    return "The world's spell list (data/spells.yaml) can't be read."
end

local function findSpell(word)
    local spells = loadSpells()
    if not spells then
        return nil, spellTableMissing()
    end

    local id = tonumber(word)
    local s = id and spells[id]
    if not s or not spellInEra(s) then
        return nil, 'Spell ' .. tostring(word) .. " doesn't exist in this world's era."
    end

    return id, s
end

-- "all", "main" or a job: the jobs a "learn all" or "cap all" works from, and how to name them
local function scopeJobs(player, scope)
    scope = string.lower(tostring(scope or 'all'))
    if scope == 'all' then
        return heldJobs(player), 'every unlocked job'
    elseif scope == 'main' then
        local job = player:getMainJob()
        return { job }, 'the main job (' .. jobW(job) .. ' ' .. player:getMainLvl() .. ')'
    end

    local job = jobId(scope)
    if job == nil or not jobInEra(job) then
        return nil, 'Unknown job ' .. scope .. '.'
    end

    if not hasJob(player, job) then
        return nil, jobW(job) .. ' is locked: unlock it first.'
    end

    return { job }, jobW(job) .. ' ' .. (player:getJobLevel(job) or 0)
end

function edits.spell(player, word)
    local id, s = findSpell(word)
    if not id then
        return nil, s
    end

    local shown = tok('sp', id, pretty(s.name))
    if player:hasSpell(id) then
        return shown .. ' is already known.'
    end

    if not bypassing and learnableBy(player, s, heldJobs(player)) == nil then
        return need('No job of yours can learn ' .. shown .. ' yet (needs ' .. spellNeeds(s) .. ').')
    end

    player:addSpell(id)
    local text = 'Spell ' .. shown .. ' learned.'
    if QUEST_SPELLS[s.name] then
        text = text .. ' It normally comes from a quest or a fight, not from leveling.'
    end

    return text
end

function edits.forget(player, word)
    local id, s = findSpell(word)
    if not id then
        return nil, s
    end

    local shown = tok('sp', id, pretty(s.name))
    if not player:hasSpell(id) then
        return shown .. ' is not known.'
    end

    player:delSpell(id)
    return 'Spell ' .. shown .. ' forgotten.'
end

function edits.spells(player, scope)
    local spells = loadSpells()
    if not spells then
        return nil, spellTableMissing()
    end

    local jobs, what = scopeJobs(player, scope)
    if not jobs then
        return nil, what
    end

    local list, per = {}, {}
    for id, s in pairs(spells) do
        if spellInEra(s) and not QUEST_SPELLS[s.name] and not player:hasSpell(id) then
            local by = learnableBy(player, s, jobs)
            if by then
                list[#list + 1] = id
                per[by] = (per[by] or 0) + 1
            end
        end
    end

    if #list == 0 then
        return 'No new spells: ' .. what .. ' already know' .. (#jobs == 1 and 's' or '') .. ' everything ' ..
            (#jobs == 1 and 'its level allows.' or 'their levels allow.')
    end

    table.sort(list)
    for i, id in ipairs(list) do
        -- one spell list to the game at the end, not one per spell
        player:addSpell(id, { silentLog = true, saveToDB = true, sendUpdate = i == #list })
    end

    local parts = {}
    for job = 1, #JOBS do
        if per[job] then
            parts[#parts + 1] = G(JOBS[job], jobShortJa(job)) .. ' ' .. per[job]
        end
    end

    return 'Learned ' .. #list .. ' spells available at the current levels of ' .. what .. ' (' ..
        table.concat(parts, ', ') .. ').'
end

-- ---------------------------------------------------------------------------------------------- skills
-- Combat and magic skills: the most one can hold is the best cap of the character's jobs at their levels (skill
-- gained on one job stays), as the server works it out. Lowering is always allowed. Chocobo digging is left out, as
-- in the desktop editor. The automaton's skills (auto) are Puppetmaster's: see automatonCap.
local SKILLS = { { 1, 'Hand-to-Hand', '格闘' }, { 2, 'Dagger', '短剣' }, { 3, 'Sword', '片手剣' },
    { 4, 'Great Sword', '両手剣' }, { 5, 'Axe', '片手斧' }, { 6, 'Great Axe', '両手斧' }, { 7, 'Scythe', '両手鎌' },
    { 8, 'Polearm', '両手槍' }, { 9, 'Katana', '片手刀' }, { 10, 'Great Katana', '両手刀' }, { 11, 'Club', '片手棍' },
    { 12, 'Staff', '両手棍' },
    { 22, 'Automaton Melee', '白兵戦', auto = true }, { 23, 'Automaton Archery', '射撃戦', auto = true },
    { 24, 'Automaton Magic', '魔法戦', auto = true },
    { 25, 'Archery', '弓術' }, { 26, 'Marksmanship', '射撃' }, { 27, 'Throwing', '投てき' },
    { 28, 'Guard', 'ガード' }, { 29, 'Evasion', '回避' }, { 30, 'Shield', '盾' }, { 31, 'Parry', '受け流し' },
    { 32, 'Divine Magic', '神聖魔法' }, { 33, 'Healing Magic', '回復魔法' }, { 34, 'Enhancing Magic', '強化魔法' },
    { 35, 'Enfeebling Magic', '弱体魔法' }, { 36, 'Elemental Magic', '精霊魔法' }, { 37, 'Dark Magic', '暗黒魔法' },
    { 38, 'Summoning Magic', '召喚魔法' }, { 39, 'Ninjutsu', '忍術' }, { 40, 'Singing', '歌唱' },
    { 41, 'String Instrument', '弦楽器' }, { 42, 'Wind Instrument', '管楽器' }, { 43, 'Blue Magic', '青魔法' },
    { 44, 'Geomancy', '風水魔法' }, { 45, 'Handbell', '風水鈴' } }

local function maxSkill(player, level, job, id)
    local ok, cap = pcall(function() return player:getMaxSkillLevel(level, job, id) end)
    return ok and tonumber(cap) or 0
end

-- The automaton's skills are kept on its Puppetmaster. In use they stop at the cap of the frame and head it wears
-- (puppetutils getSkillCap); a skill-up raises them to that cap, so the most one can hold is the best frame and
-- head's: the best frame rank in xi.pets.automaton.skillCaps, bettered by the best head bonus.
local PUP = 18
local function automatonRank(id)
    local caps = xi.pets and xi.pets.automaton and xi.pets.automaton.skillCaps
    local best, bonus = nil, 0
    for _, frame in pairs(caps and caps.frames or {}) do
        local r = tonumber(frame[id])
        if r and r > 0 and (best == nil or r < best) then
            best = r
        end
    end

    for _, head in pairs(caps and caps.heads or {}) do
        local b = tonumber(head[id])
        if b and b < bonus then
            bonus = b
        end
    end

    return best and math.max(1, best + bonus)
end

-- No Lua call gives a rank's cap, so a job's skill of that rank stands in: the n-th best of the distinct caps at the
-- top level is rank n's (A+ 1, A 2 ...).
local rankRefs = nil
local function automatonCap(player, id, level)
    local rank = automatonRank(id)
    if not rank or level < 1 then
        return 0
    end

    if not rankRefs then
        local seen = {}
        rankRefs = {}
        for _, sk in ipairs(SKILLS) do
            for job = 1, #JOBS do
                local cap = not sk.auto and maxSkill(player, maxLevel(), job, sk[1]) or 0
                if cap > 0 and not seen[cap] then
                    seen[cap] = true
                    rankRefs[#rankRefs + 1] = { cap = cap, job = job, id = sk[1] }
                end
            end
        end

        table.sort(rankRefs, function(a, b) return a.cap > b.cap end)
    end

    local ref = rankRefs[rank]
    return ref and maxSkill(player, level, ref.job, ref.id) or 0
end
m.automatonCap = automatonCap -- (for the tests)

-- the skills some job of the era has
local function eraSkills(player)
    local out = {}
    for _, sk in ipairs(SKILLS) do
        if sk.auto then
            if jobInEra(PUP) and automatonCap(player, sk[1], maxLevel()) > 0 then
                out[#out + 1] = sk
            end
        end

        for job = 1, sk.auto and 0 or #JOBS do
            if jobInEra(job) and maxSkill(player, maxLevel(), job, sk[1]) > 0 then
                out[#out + 1] = sk
                break
            end
        end
    end

    return out
end

local function skillNow(player, id)
    return math.floor((player:getCharSkillLevel(id) or 0) / 10)
end

-- (cap, job) the jobs allow in a skill
local function skillCap(player, id, jobs)
    local best, by = 0, nil
    for _, job in ipairs(jobs) do
        local cap = (id >= 22 and id <= 24) and (job == PUP and automatonCap(player, id, player:getJobLevel(job) or 0) or 0) or
            maxSkill(player, player:getJobLevel(job) or 0, job, id)
        if cap > best then
            best, by = cap, job
        end
    end

    return best, by
end

local function findSkill(player, word)
    local id = tonumber(word)
    for _, sk in ipairs(eraSkills(player)) do
        if sk[1] == id then
            return sk
        end
    end

    return nil
end

function edits.skill(player, word, value)
    local sk = findSkill(player, word)
    if not sk then
        return nil, 'Unknown skill ' .. tostring(word) .. " (or no job of this world's era has it)."
    end

    local level = tonumber(value)
    if level == nil or level < 0 or level ~= math.floor(level) then
        return nil, 'A skill goes from 0 up.'
    end

    local now = skillNow(player, sk[1])
    if level == now then
        return G(sk[2], sk[3]) .. ' is already ' .. level .. '.'
    end

    if level > now then
        local cap, by = skillCap(player, sk[1], heldJobs(player))
        if by == nil then
            return nil, 'No job of yours has ' .. G(sk[2], sk[3]) .. ' skill: unlock one that has it first.'
        elseif level > cap then
            return nil, G(sk[2], sk[3]) .. ' goes up to ' .. cap .. ' for you (' .. jobW(by) .. ' ' ..
                player:getJobLevel(by) .. ' is your best job for it). Raise a job for more.'
        end
    end

    player:setSkillLevel(sk[1], level * 10)
    return G(sk[2], sk[3]) .. ' skill ' .. now .. ' -> ' .. level .. '.'
end

function edits.skills(player, scope)
    local jobs, what = scopeJobs(player, scope)
    if not jobs then
        return nil, what
    end

    local raised = {}
    for _, sk in ipairs(eraSkills(player)) do
        local cap = skillCap(player, sk[1], jobs)
        if cap > skillNow(player, sk[1]) then
            player:setSkillLevel(sk[1], cap * 10)
            raised[#raised + 1] = G(sk[2], sk[3]) .. ' ' .. cap
        end
    end

    if #raised == 0 then
        return 'No skill to raise: every skill is already at the cap of ' .. what .. '.'
    end

    return 'Raised ' .. #raised .. ' skill' .. (#raised > 1 and 's' or '') .. ' to the cap of ' .. what .. ': ' ..
        table.concat(raised, ', ') .. '.'
end

-- ---------------------------------------------------------------------------------------------- crafts
-- A craft's level and its guild rank go together (Amateur up to 10, Recruit 11-20 ... Veteran 91-100); the crafts
-- other than fishing share the levels above the world's common cap (settings/map.lua).
local CRAFTS = { { 48, 'Fishing', '釣り' }, { 49, 'Woodworking', '木工' }, { 50, 'Smithing', '鍛冶' },
    { 51, 'Goldsmithing', '彫金' }, { 52, 'Clothcraft', '裁縫' }, { 53, 'Leathercraft', '革細工' },
    { 54, 'Bonecraft', '骨細工' }, { 55, 'Alchemy', '錬金術' }, { 56, 'Cooking', '調理' } }
local CRAFT_RANKS = { [0] = 'Amateur', 'Recruit', 'Initiate', 'Novice', 'Apprentice', 'Journeyman', 'Craftsman',
    'Artisan', 'Adept', 'Veteran', 'Expert', 'Authority', 'Luminary', 'Master' }
-- the Japanese guild ranks as far as the editor sets them (the later ones stay in English)
local CRAFT_RANKS_JA = { [0] = '素人', '見習', '徒弟', '下級職人', '名取', '目録', '印可', '高弟', '皆伝', '師範' }
local CRAFT_MAX = 100

local function mapSetting(name, default)
    local map = xi.settings and xi.settings.map
    local v = map and tonumber(map[name])
    return v or default
end

local function craftRankFor(level)
    return math.max(0, math.ceil(level / 10) - 1)
end

function edits.craft(player, word, value)
    local craft = nil
    for _, c in ipairs(CRAFTS) do
        if c[1] == tonumber(word) or string.lower(c[2]) == string.lower(tostring(word)) then
            craft = c
        end
    end

    if not craft then
        return nil, 'Unknown craft ' .. tostring(word) .. '.'
    end

    local level = tonumber(value)
    if level == nil or level < 0 or level > CRAFT_MAX or level ~= math.floor(level) then
        return nil, 'A craft goes from 0 to ' .. CRAFT_MAX .. ' (Veteran) in this era.'
    end

    local id, rank = craft[1], craftRankFor(level)
    local old, oldRank = player:getCharSkillLevel(id) or 0, player:getSkillRank(id) or 0
    if math.floor(old / 10) == level and oldRank == rank then
        return G(craft[2], craft[3]) .. ' is already ' .. level .. '.'
    end

    if id ~= 48 then
        local common, points = mapSetting('CRAFT_COMMON_CAP', 700), mapSetting('CRAFT_SPECIALIZATION_POINTS', 400)
        local used = 0
        for _, c in ipairs(CRAFTS) do
            if c[1] ~= 48 then
                local v = c[1] == id and level * 10 or (player:getCharSkillLevel(c[1]) or 0)
                used = used + math.max(0, v - common)
            end
        end

        if used > points then
            return nil, string.format('Crafts above level %d share %d levels in this world: %s %d would need %d. ' ..
                'Lower another craft first.', math.floor(common / 10), math.floor(points / 10), G(craft[2], craft[3]),
                level, math.ceil(used / 10))
        end
    end

    -- the rank first: the level is written after it, as it is
    player:setSkillRank(id, rank)
    player:setSkillLevel(id, level * 10)
    return string.format('%s %d (%s) -> %d (%s).', G(craft[2], craft[3]), math.floor(old / 10),
        G(CRAFT_RANKS[oldRank] or '?', CRAFT_RANKS_JA[oldRank] or CRAFT_RANKS[oldRank] or '?'), level,
        G(CRAFT_RANKS[rank], CRAFT_RANKS_JA[rank] or CRAFT_RANKS[rank]))
end

-- ---------------------------------------------------------------------------------------------- weapon skills
-- The weapon skills a quest teaches, and the quest: learning one flags its quest complete, forgetting it takes the
-- quest back, as the desktop editor does. (The Mythic ones came later.)
local WS_QUESTS = {
    { 'ASURAN_FISTS', 'bastok', 'THE_WALLS_OF_YOUR_MIND' }, { 'BLACK_HALO', 'windurst', 'ORASTERY_WOES' },
    { 'BLADE_KU', 'outlands', 'BUGI_SODEN' }, { 'DECIMATION', 'jeuno', 'AXE_THE_COMPETITION' },
    { 'DETONATOR', 'bastok', 'SHOOT_FIRST_ASK_QUESTIONS_LATER' }, { 'EMPYREAL_ARROW', 'windurst', 'FROM_SAPLINGS_GROW' },
    { 'EVISCERATION', 'outlands', 'CLOAK_AND_DAGGER' }, { 'GROUND_STRIKE', 'bastok', 'INHERITANCE' },
    { 'IMPULSE_DRIVE', 'sandoria', 'METHODS_CREATE_MADNESS' }, { 'RETRIBUTION', 'windurst', 'BLOOD_AND_GLORY' },
    { 'SAVAGE_BLADE', 'sandoria', 'OLD_WOUNDS' }, { 'SPIRAL_HELL', 'sandoria', 'SOULS_IN_SHADOW' },
    { 'STEEL_CYCLONE', 'bastok', 'THE_WEIGHT_OF_YOUR_LIMITS' }, { 'TACHI_KASHA', 'outlands', 'THE_POTENTIAL_WITHIN' },
}

-- { name, ws id, quest log, quest id } of the rows this world has
local function wsRows()
    local out = {}
    for _, row in ipairs(WS_QUESTS) do
        local ws = xi.wsUnlock and xi.wsUnlock[row[1]]
        local ids = xi.quest and xi.quest.id and xi.quest.id[row[2]]
        local quest = ids and ids[row[3]]
        if ws and quest and LOG_ID[row[2]] then
            out[#out + 1] = { name = row[1], ws = ws, log = LOG_ID[row[2]], quest = quest, questName = row[3] }
        end
    end

    return out
end

function edits.ws(player, word, onoff)
    local row = nil
    for _, r in ipairs(wsRows()) do
        if r.name == string.upper(tostring(word)) then
            row = r
        end
    end

    if not row then
        return nil, 'No quest of this world teaches weapon skill ' .. tostring(word) .. '.'
    end

    local on = onoff ~= 'off'
    local name = pretty(string.lower(row.name))
    local shown = wsTok(row.name)
    if player:hasLearnedWeaponskill(row.ws) == on then
        return shown .. (on and ' is already learned.' or ' is not learned.')
    end

    if on then
        player:addLearnedWeaponskill(row.ws)
        if not player:hasCompletedQuest(row.log, row.quest) then
            player:completeQuest(row.log, row.quest)
        end

        return 'Weapon skill ' .. shown .. ' learned. The quest that teaches it flagged complete.'
    end

    player:delLearnedWeaponskill(row.ws)
    player:delQuest(row.log, row.quest)
    return 'Weapon skill ' .. shown .. ' forgotten. The quest that teaches it flagged not started.'
end

-- ---------------------------------------------------------------------------------------------- quests
-- A quest set not started, in progress or complete, as the desktop editor sets it: the quests that carry a game state
-- of their own keep it in step (a job's quest unlocks the job, a Limit Break quest moves the cap, a weapon skill
-- quest teaches it). Locking a job again can't be done live, so taking such a quest back is refused.
local LOG_KEY = {}
for key, id in pairs(LOG_ID) do
    LOG_KEY[id] = key
end

local QUEST_LOG_ERA = { [6] = 'TOAU', [7] = 'WOTG', [8] = 'ABYSSEA', [9] = 'SOA', [10] = 'SOA' }
local QUEST_STATUS = { none = 0, active = 1, done = 2 }
local QUEST_WORD = { [0] = 'not started', [1] = 'in progress', [2] = 'complete' }

local function questLogInEra(log)
    local era = QUEST_LOG_ERA[log]
    return LOG_KEY[log] ~= nil and (era == nil or tagInEra(era))
end

local function questName(log, id)
    local ids = xi.quest and xi.quest.id and xi.quest.id[LOG_KEY[log]]
    for name, qid in pairs(ids or {}) do
        if qid == id then
            return name
        end
    end

    return nil
end

local function clearVars(player, prefix)
    pcall(function() player:clearVarsWithPrefix(prefix) end)
end

-- the step of the cap a Limit Break quest is for, or nil
local function limitBreakStep(log, name)
    for step, e in pairs(LIMIT_BREAK) do
        if e[1] == log and e[2] == name then
            return step
        end
    end

    for _, e in pairs(LIMIT_BREAK_75_JOB) do
        if e[1] == log and e[2] == name then
            return 75
        end
    end

    return nil
end

function edits.quest(player, logWord, idWord, status)
    local log, id = tonumber(logWord), tonumber(idWord)
    local want = QUEST_STATUS[tostring(status)]
    if want == nil then
        return nil, 'A quest is not started, in progress or complete.'
    end

    if log == nil or not questLogInEra(log) then
        return nil, "That quest log is not in this world's era."
    end

    local name = id and questName(log, id)
    if not name then
        return nil, 'This world has no quest ' .. tostring(idWord) .. ' in that log.'
    end

    local label = "'" .. questTok(log, id, name) .. "'"
    local now = player:getQuestStatus(log, id)
    if now == want then
        return 'Quest ' .. label .. ' is already ' .. QUEST_WORD[want] .. '.'
    end

    local key, did = LOG_KEY[log], {}
    local function add(list)
        for _, d in ipairs(list) do
            did[#did + 1] = d
        end
    end

    for job, u in pairs(JOB_UNLOCK) do
        if u[1] == key and u[2] == name and jobInEra(job) then
            if want == 2 then
                local more, why, mark = unlockJob(player, job,
                    ' (its quest was flagged complete)')
                if not more then
                    return nil, why .. (mark and bypassHint() or ''), mark
                end

                add(more)
            elseif hasJob(player, job) then
                return nil, jobW(job) .. " is unlocked, and this quest is what unlocks it: locking a job again can't " ..
                    'be done while you are logged in. Use the desktop app with the world stopped.'
            end
        end
    end

    for i, sq in ipairs(SUBJOB_QUESTS) do
        if sq[1] == key and sq[2] == name then
            if want == 2 then
                local more, why, mark = unlockSubjob(player)
                if not more then
                    return nil, why .. bypassHint(), mark
                end

                add(more)
            else
                local other = SUBJOB_QUESTS[3 - i]
                local otherId = xi.quest.id[other[1]] and xi.quest.id[other[1]][other[2]]
                local otherDone = otherId and player:hasCompletedQuest(LOG_ID[other[1]], otherId)
                if subjobUnlocked(player) and not otherDone then
                    return nil, "Support jobs are unlocked, and this quest is what unlocks them: locking them again " ..
                        "can't be done while you are logged in. Use the desktop app with the world stopped."
                end
            end
        end
    end

    local step = limitBreakStep(log, name)
    if step and step <= maxLevel() then
        local cap = player:getLevelCap()
        local target = nil
        if want == 2 and cap < step then
            target = step
        elseif want ~= 2 and cap >= step then
            target = setting('INITIAL_LEVEL_CAP', 50)
            for _, st in ipairs(capSteps()) do
                if st < step then
                    target = st
                end
            end
        end

        if target then
            local text, why, mark = edits.cap(player, target)
            if not text then
                return nil, why, mark
            end

            did[#did + 1] = text
        end
    end

    for _, r in ipairs(wsRows()) do
        if r.log == log and r.quest == id and player:hasLearnedWeaponskill(r.ws) ~= (want == 2) then
            if want == 2 then
                player:addLearnedWeaponskill(r.ws)
                did[#did + 1] = 'Weapon skill ' .. wsTok(r.name) .. ' learned (its quest teaches it).'
            else
                player:delLearnedWeaponskill(r.ws)
                did[#did + 1] = 'Weapon skill ' .. wsTok(r.name) .. ' forgotten (its quest teaches it).'
            end
        end
    end

    local st = player:getQuestStatus(log, id)
    if want == 0 then
        if st ~= 0 then
            player:delQuest(log, id)
        end
    elseif want == 1 then
        if st == 2 then
            player:delQuest(log, id)
        end

        player:addQuest(log, id)
    elseif st ~= 2 then
        player:completeQuest(log, id)
    end

    if want ~= 1 then
        clearVars(player, string.format('Quest[%d][%d]', log, id))
    end

    table.insert(did, 1, 'Quest ' .. label .. ' flagged ' .. QUEST_WORD[want] ..
        (want ~= 1 and ' (its progress variables are cleared).' or '.'))
    return finish(did)
end

-- ---------------------------------------------------------------------------------------------- missions
-- "Done through" a mission of a log, as the desktop editor sets it: the missions before it are flagged done in the
-- order they are played, the ones after it not done; a nation's rank and the titles come with them. The steps, their
-- numbers, ranks and titles are the desktop editor's reading of the world's mission scripts (they don't change).
local MISSION_NONE = 65535
local NATIONS = { [0] = "San d'Oria", [1] = 'Bastok', [2] = 'Windurst' }
local MISSIONS = {
    [0] = { area = 'sandoria', name = "San d'Oria", ja = 'サンドリア', era = nil,
        steps = {
            { "1-1", "SMASH_THE_ORCISH_SCOUTS", "Smash the Orcish Scouts" },
            { "1-2", "BAT_HUNT", "Bat Hunt" },
            { "1-3", "SAVE_THE_CHILDREN", "Save the Children", 2 },
            { "2-1", "THE_RESCUE_DRILL", "The Rescue Drill" },
            { "2-2", "THE_DAVOI_REPORT", "The Davoi Report" },
            { "2-3-0", "JOURNEY_ABROAD", "Journey Abroad", 3, "CERTIFIED_ADVENTURER" },
            { "3-1", "INFILTRATE_DAVOI", "Infiltrate Davoi" },
            { "3-2", "THE_CRYSTAL_SPRING", "The Crystal Spring" },
            { "3-3", "APPOINTMENT_TO_JEUNO", "Appointment to Jeuno", 4 },
            { "4-1", "MAGICITE", "Magicite", 5 },
            { "5-1", "THE_RUINS_OF_FEI_YIN", "The Ruins of FeiYin" },
            { "5-2", "THE_SHADOW_LORD", "The Shadow Lord", 6 },
            { "6-1", "LEAUTES_LAST_WISHES", "Leautes Last Wishes" },
            { "6-2", "RANPERRES_FINAL_REST", "Ranperres Final Rest", 7 },
            { "7-1", "PRESTIGE_OF_THE_PAPSQUE", "Prestige of the Papsque" },
            { "7-2", "THE_SECRET_WEAPON", "The Secret Weapon", 8 },
            { "8-1", "COMING_OF_AGE", "Coming of Age" },
            { "8-2", "LIGHTBRINGER", "Lightbringer", 9 },
            { "9-1", "BREAKING_BARRIERS", "Breaking Barriers" },
            { "9-2", "THE_HEIR_TO_THE_LIGHT", "The Heir to the Light", 10, "SAN_DORIAN_ROYAL_HEIR" },
        },
        extra = { "JOURNEY_TO_BASTOK", "JOURNEY_TO_WINDURST", "JOURNEY_TO_BASTOK2", "JOURNEY_TO_WINDURST2" },
    },
    [1] = { area = 'bastok', name = "Bastok", ja = 'バストゥーク', era = nil,
        steps = {
            { "1-1", "THE_ZERUHN_REPORT", "The Zeruhn Report" },
            { "1-2", "GEOLOGICAL_SURVEY", "A Geological Survey" },
            { "1-3", "FETICHISM", "Fetichism", 2 },
            { "2-1", "THE_CRYSTAL_LINE", "The Crystal Line" },
            { "2-2", "WADING_BEASTS", "Wading Beasts" },
            { "2-3-0", "THE_EMISSARY", "The Emissary", 3, "CERTIFIED_ADVENTURER" },
            { "3-1", "THE_FOUR_MUSKETEERS", "The Four Musketeers" },
            { "3-2", "TO_THE_FORSAKEN_MINES", "To the Forsaken Mines" },
            { "3-3", "JEUNO", "Jeuno", 4 },
            { "4-1", "MAGICITE", "Magicite", 5 },
            { "5-1", "DARKNESS_RISING", "Darkness Rising" },
            { "5-2", "XARCABARD_LAND_OF_TRUTHS", "Xarcabard Land of Truths", 6 },
            { "6-1", "RETURN_OF_THE_TALEKEEPER", "Return of the Talekeeper" },
            { "6-2", "THE_PIRATES_COVE", "The Pirates Cove", 7 },
            { "7-1", "THE_FINAL_IMAGE", "The Final Image" },
            { "7-2", "ON_MY_WAY", "On My Way", 8 },
            { "8-1", "THE_CHAINS_THAT_BIND_US", "The Chains That Bind Us" },
            { "8-2", "ENTER_THE_TALEKEEPER", "Enter the Talekeeper", 9 },
            { "9-1", "THE_SALT_OF_THE_EARTH", "The Salt of the Earth" },
            { "9-2", "WHERE_TWO_PATHS_CONVERGE", "Where Two Paths Converge", 10, "HERO_AMONG_HEROES" },
        },
        extra = { "THE_EMISSARY_SANDORIA", "THE_EMISSARY_WINDURST", "THE_EMISSARY_SANDORIA2", "THE_EMISSARY_WINDURST2" },
    },
    [2] = { area = 'windurst', name = "Windurst", ja = 'ウィンダス', era = nil,
        steps = {
            { "1-1", "THE_HORUTOTO_RUINS_EXPERIMENT", "The Horutoto Ruins Experiment" },
            { "1-2", "THE_HEART_OF_THE_MATTER", "The Heart of the Matter" },
            { "1-3", "THE_PRICE_OF_PEACE", "The Price of Peace", 2 },
            { "2-1", "LOST_FOR_WORDS", "Lost for Words" },
            { "2-2", "A_TESTING_TIME", "A Testing Time" },
            { "2-3-0", "THE_THREE_KINGDOMS", "The Three Kingdoms", 3, "CERTIFIED_ADVENTURER" },
            { "3-1", "TO_EACH_HIS_OWN_RIGHT", "To Each His Own Right" },
            { "3-2", "WRITTEN_IN_THE_STARS", "Written in the Stars" },
            { "3-3", "A_NEW_JOURNEY", "A New Journey", 4 },
            { "4-1", "MAGICITE", "Magicite", 5 },
            { "5-1", "THE_FINAL_SEAL", "The Final Seal" },
            { "5-2", "THE_SHADOW_AWAITS", "The Shadow Awaits", 6 },
            { "6-1", "FULL_MOON_FOUNTAIN", "Full Moon Fountain" },
            { "6-2", "SAINTLY_INVITATION", "Saintly Invitation", 7 },
            { "7-1", "THE_SIXTH_MINISTRY", "The Sixth Ministry" },
            { "7-2", "AWAKENING_OF_THE_GODS", "Awakening of the Gods", 8 },
            { "8-1", "VAIN", "Vain" },
            { "8-2", "THE_JESTER_WHOD_BE_KING", "The Jester Whod be King", 9 },
            { "9-1", "DOLL_OF_THE_DEAD", "Doll of the Dead", nil, "GUIDING_STAR" },
            { "9-2", "MOON_READING", "Moon Reading", 10, "VESTAL_CHAMBERLAIN" },
        },
        extra = { "THE_THREE_KINGDOMS_SANDORIA", "THE_THREE_KINGDOMS_BASTOK", "THE_THREE_KINGDOMS_SANDORIA2", "THE_THREE_KINGDOMS_BASTOK2" },
    },
    [3] = { area = 'zilart', name = "Rise of the Zilart", ja = 'ジラートの幻影', era = "ROTZ",
        steps = {
            { "1", "THE_NEW_FRONTIER", "The New Frontier" },
            { "2", "WELCOME_TNORG", "Welcome to Norg" },
            { "3", "KAZHAMS_CHIEFTAINESS", "Kazhams Chieftainess" },
            { "4", "THE_TEMPLE_OF_UGGALEPIH", "The Temple of Uggalepih", nil, "BEARER_OF_THE_WISEWOMANS_HOPE" },
            { "5", "HEADSTONE_PILGRIMAGE", "Headstone Pilgrimage", nil, "BEARER_OF_THE_EIGHT_PRAYERS" },
            { "6", "THROUGH_THE_QUICKSAND_CAVES", "Through the Quicksand Caves" },
            { "7", "THE_CHAMBER_OF_ORACLES", "The Chamber of Oracles", nil, "LIGHTWEAVER" },
            { "8", "RETURN_TO_DELKFUTTS_TOWER", "Return to Delkfutts Tower" },
            { "9", "ROMAEVE", "RoMaeve" },
            { "10", "THE_TEMPLE_OF_DESOLATION", "The Temple of Desolation", nil, "SEALER_OF_THE_PORTAL_OF_THE_GODS" },
            { "11", "THE_HALL_OF_THE_GODS", "The Hall of the Gods" },
            { "12", "THE_MITHRA_AND_THE_CRYSTAL", "The Mithra and the Crystal" },
            { "13", "THE_GATE_OF_THE_GODS", "The Gate of the Gods" },
            { "14", "ARK_ANGELS", "Ark Angels" },
            { "15", "THE_SEALED_SHRINE", "The Sealed Shrine" },
            { "16", "THE_CELESTIAL_NEXUS", "The Celestial Nexus", nil, "BURIER_OF_THE_ILLUSION" },
            { "17", "AWAKENING", "Awakening" },
        },
    },
    [4] = { area = 'toau', name = "Treasures of Aht Urhgan", ja = 'アトルガンの秘宝', era = "TOAU",
        steps = {
            { "1", "LAND_OF_SACRED_SERPENTS", "Land of Sacred Serpents" },
            { "2", "IMMORTAL_SENTRIES", "Immortal Sentries", nil, "PRIVATE_SECOND_CLASS" },
            { "3", "PRESIDENT_SALAHEEM", "President Salaheem" },
            { "4", "KNIGHT_OF_GOLD", "Knight of Gold" },
            { "5", "CONFESSIONS_OF_ROYALTY", "Confessions of Royalty" },
            { "6", "EASTERLY_WINDS", "Easterly Winds" },
            { "7", "WESTERLY_WINDS", "Westerly Winds" },
            { "8", "A_MERCENARY_LIFE", "A Mercenary Life" },
            { "9", "UNDERSEA_SCOUTING", "Undersea Scouting" },
            { "10", "ASTRAL_WAVES", "Astral Waves" },
            { "11", "IMPERIAL_SCHEMES", "Imperial Schemes" },
            { "12", "ROYAL_PUPPETEER", "Royal Puppeteer" },
            { "13", "LOST_KINGDOM", "Lost Kingdom" },
            { "14", "THE_DOLPHIN_CREST", "The Dolphin Crest" },
            { "15", "THE_BLACK_COFFIN", "The Black Coffin" },
            { "16", "GHOSTS_OF_THE_PAST", "Ghosts of the Past" },
            { "17", "GUESTS_OF_THE_EMPIRE", "Guests of the Empire", nil, "OVJANGS_ERRAND_RUNNER" },
            { "18", "PASSING_GLORY", "Passing Glory" },
            { "19", "SWEETS_FOR_THE_SOUL", "Sweets for the Soul", nil, "KARABABAS_TOUR_GUIDE" },
            { "20", "TEAHOUSE_TUMULT", "Teahouse Tumult" },
            { "21", "FINDERS_KEEPERS", "Finders Keepers" },
            { "22", "SHIELD_OF_DIPLOMACY", "Shield of Diplomacy", nil, "KARABABAS_BODYGUARD" },
            { "23", "SOCIAL_GRACES", "Social Graces" },
            { "24", "FOILED_AMBITION", "Foiled Ambition", nil, "KARABABAS_SECRET_AGENT" },
            { "25", "PLAYING_THE_PART", "Playing the Part" },
            { "26", "SEAL_OF_THE_SERPENT", "Seal of the Serpent" },
            { "27", "MISPLACED_NOBILITY", "Misplaced Nobility" },
            { "28", "BASTION_OF_KNOWLEDGE", "Bastion of Knowledge", nil, "APHMAUS_MERCENARY" },
            { "29", "PUPPET_IN_PERIL", "Puppet in Peril" },
            { "30", "PREVALENCE_OF_PIRATES", "Prevalence of Pirates" },
            { "31", "SHADES_OF_VENGEANCE", "Shades of Vengeance", nil, "NASHMEIRAS_MERCENARY" },
            { "32", "IN_THE_BLOOD", "In the Blood" },
            { "33", "SENTINELS_HONOR", "Sentinels Honor" },
            { "34", "TESTING_THE_WATERS", "Testing the Waters", nil, "TREASURE_TROVE_TENDER" },
            { "35", "LEGACY_OF_THE_LOST", "Legacy of the Lost", nil, "GESSHOS_MERCY" },
            { "36", "GAZE_OF_THE_SABOTEUR", "Gaze of the Saboteur", nil, "EMISSARY_OF_THE_EMPRESS" },
            { "37", "PATH_OF_BLOOD", "Path of Blood" },
            { "38", "STIRRINGS_OF_WAR", "Stirrings of War" },
            { "39", "ALLIED_RUMBLINGS", "Allied Rumblings" },
            { "40", "UNRAVELING_REASON", "Unraveling Reason", nil, "ENDYMION_PARATROOPER" },
            { "41", "LIGHT_OF_JUDGMENT", "Light of Judgement" },
            { "42", "PATH_OF_DARKNESS", "Path of Darkness", nil, "NAJAS_COMRADE_IN_ARMS" },
            { "43", "FANGS_OF_THE_LION", "Fangs of the Lion", nil, "NASHMEIRAS_LOYALIST" },
            { "44", "NASHMEIRAS_PLEA", "Nashmeiras Plea", nil, "PREVENTER_OF_RAGNAROK" },
            { "45", "RAGNAROK", "Ragnarok" },
            { "46", "IMPERIAL_CORONATION", "Imperial Coronation" },
            { "47", "THE_EMPRESS_CROWNED", "The Empress Crowned", nil, "ETERNAL_MERCENARY" },
            { "48", "ETERNAL_MERCENARY", "Eternal Mercenary" },
        },
    },
    [6] = { area = 'cop', name = "Chains of Promathia", ja = 'プロマシアの呪縛', era = "COP", cop = true,
        steps = {
            { "1-0", "ANCIENT_FLAMES_BECKON", "Ancient Flames Beckon" },
            { "1-1", "THE_RITES_OF_LIFE", "The Rites of Life" },
            { "1-2", "BELOW_THE_ARKS", "Below the Arks" },
            { "1-3", "THE_MOTHERCRYSTALS", "The Mothercrystals", nil, "ANCIENT_FLAME_FOLLOWER" },
            { "2-1", "AN_INVITATION_WEST", "An Invitation West", nil, "DEAD_BODY" },
            { "2-2", "THE_LOST_CITY", "The Lost City" },
            { "2-3", "DISTANT_BELIEFS", "Distant Beliefs" },
            { "2-4", "AN_ETERNAL_MELODY", "An Eternal Melody" },
            { "2-5", "ANCIENT_VOWS", "Ancient Vows" },
            { "3-1", "THE_CALL_OF_THE_WYRMKING", "The Call of the Wyrmking" },
            { "3-2", "A_VESSEL_WITHOUT_A_CAPTAIN", "A Vessel Without a Captain" },
            { "3-3", "THE_ROAD_FORKS", "The Road Forks" },
            { "3-4", "TENDING_AGED_WOUNDS", "Tending Aged Wounds" },
            { "3-5", "DARKNESS_NAMED", "Darkness Named" },
            { "4-1", "SHELTERING_DOUBT", "Sheltering Doubt" },
            { "4-2", "THE_SAVAGE", "The Savage", nil, "NAGMOLADAS_UNDERLING" },
            { "4-3", "THE_SECRETS_OF_WORSHIP", "The Secrets of Worship" },
            { "4-4", "SLANDEROUS_UTTERINGS", "Slanderous Utterings", nil, "THE_LOST_ONE" },
            { "5-1", "THE_ENDURING_TUMULT_OF_WAR", "The Enduring Tumult of War" },
            { "5-2", "DESIRES_OF_EMPTINESS", "Desires of Emptiness" },
            { "5-3", "THREE_PATHS", "Three Paths", nil, "TREADER_OF_AN_ICY_PAST" },
            { "6-1", "FOR_WHOM_THE_VERSE_IS_SUNG", "For Whom the Verse is Sung" },
            { "6-2", "A_PLACE_TO_RETURN", "A Place to Return" },
            { "6-3", "MORE_QUESTIONS_THAN_ANSWERS", "More Questions than Answers" },
            { "6-4", "ONE_TO_BE_FEARED", "One to be Feared" },
            { "7-1", "CHAINS_AND_BONDS", "Chains and Bonds" },
            { "7-2", "FLAMES_IN_THE_DARKNESS", "Flames in the Darkness", nil, "ESHANTARLS_COMRADE_IN_ARMS" },
            { "7-3", "FIRE_IN_THE_EYES_OF_MEN", "Fire in the Eyes of Men", nil, "PRISHES_BUDDY" },
            { "7-4", "CALM_BEFORE_THE_STORM", "Calm Before the Storm" },
            { "7-5", "THE_WARRIORS_PATH", "The Warriors Path", nil, "SEEKER_OF_THE_LIGHT" },
            { "8-1", "GARDEN_OF_ANTIQUITY", "Garden of Antiquity" },
            { "8-2", "A_FATE_DECIDED", "A Fate Decided" },
            { "8-3", "WHEN_ANGELS_FALL", "When Angels Fall" },
            { "8-4", "DAWN", "Dawn" },
        },
    },
}

-- [log][mission] = { the key items its script hands out, the ones it takes back }: read the way the world's own
-- !skipmissions reads them (scripts/commands/skipmissions.lua), so a jump hands out what a skip would.
local MISSION_KEY_ITEMS = {
    [0] = {
        SAVE_THE_CHILDREN = { { 'ORCISH_HUT_KEY' }, { 'ORCISH_HUT_KEY' } },
        THE_RESCUE_DRILL = { { 'RESCUE_TRAINING_CERTIFICATE' }, { 'RESCUE_TRAINING_CERTIFICATE' } },
        THE_DAVOI_REPORT = { { 'TEMPLE_KNIGHTS_DAVOI_REPORT' }, { 'LOST_DOCUMENT', 'TEMPLE_KNIGHTS_DAVOI_REPORT' } },
        JOURNEY_ABROAD = {
            { 'LETTER_TO_THE_CONSULS_SANDORIA', 'ADVENTURERS_CERTIFICATE' },
            { 'KINDRED_REPORT', 'LETTER_TO_THE_CONSULS_SANDORIA' },
        },
        INFILTRATE_DAVOI = {
            { 'ROYAL_KNIGHTS_DAVOI_REPORT' },
            { 'ROYAL_KNIGHTS_DAVOI_REPORT', 'EAST_BLOCK_CODE', 'SOUTH_BLOCK_CODE', 'NORTH_BLOCK_CODE' },
        },
        APPOINTMENT_TO_JEUNO = { { 'LETTER_TO_THE_AMBASSADOR', 'DELKFUTT_KEY' }, { 'LETTER_TO_THE_AMBASSADOR' } },
        MAGICITE = {
            { 'ARCHDUCAL_AUDIENCE_PERMIT', 'LETTER_TO_ALDO', 'SILVER_BELL', 'AIRSHIP_PASS', 'YAGUDO_TORCH',
              'MAGICITE_ORASTONE', 'MAGICITE_OPTISTONE', 'MAGICITE_AURASTONE', 'MESSAGE_TO_JEUNO_SANDORIA' },
            { 'LETTER_TO_ALDO', 'MAGICITE_OPTISTONE', 'MAGICITE_AURASTONE', 'MAGICITE_ORASTONE' },
        },
        THE_RUINS_OF_FEI_YIN = {
            { 'NEW_FEIYIN_SEAL', 'BURNT_SEAL' },
            { 'MESSAGE_TO_JEUNO_SANDORIA', 'BURNT_SEAL', 'NEW_FEIYIN_SEAL' },
        },
        THE_SHADOW_LORD = { { 'SHADOW_FRAGMENT' }, { 'SHADOW_FRAGMENT' } },
        LEAUTES_LAST_WISHES = { { 'PIECE_OF_PAPER' }, { 'DREAMROSE' } },
        RANPERRES_FINAL_REST = { { 'ANCIENT_SAN_DORIAN_BOOK' }, { 'PIECE_OF_PAPER', 'ANCIENT_SAN_DORIAN_BOOK' } },
        PRESTIGE_OF_THE_PAPSQUE = { {}, { 'ANCIENT_SAN_DORIAN_TABLET' } },
        THE_SECRET_WEAPON = { { 'CRYSTAL_DOWSER' }, { 'CRYSTAL_DOWSER' } },
        COMING_OF_AGE = { {}, { 'DROPS_OF_AMNIO' } },
        LIGHTBRINGER = {
            { 'CRYSTAL_DOWSER' },
            { 'CRYSTAL_DOWSER', 'PIECE_OF_A_BROKEN_KEY1', 'PIECE_OF_A_BROKEN_KEY2', 'PIECE_OF_A_BROKEN_KEY3' },
        },
        BREAKING_BARRIERS = {
            { 'FIGURE_OF_TITAN', 'FIGURE_OF_GARUDA', 'FIGURE_OF_LEVIATHAN' },
            { 'FIGURE_OF_LEVIATHAN', 'FIGURE_OF_GARUDA', 'FIGURE_OF_TITAN' },
        },
        JOURNEY_TO_WINDURST = { { 'SHIELD_OFFERING' }, { 'SHIELD_OFFERING' } },
    },
    [1] = {
        THE_ZERUHN_REPORT = { { 'ZERUHN_REPORT' }, { 'ZERUHN_REPORT' } },
        GEOLOGICAL_SURVEY = {
            { 'RED_ACIDITY_TESTER', 'BLUE_ACIDITY_TESTER' },
            { 'BLUE_ACIDITY_TESTER', 'RED_ACIDITY_TESTER' },
        },
        THE_CRYSTAL_LINE = { { 'C_L_REPORT' }, { 'C_L_REPORT' } },
        THE_EMISSARY = {
            { 'LETTER_TO_THE_CONSULS_BASTOK', 'ADVENTURERS_CERTIFICATE' },
            { 'KINDRED_REPORT', 'LETTER_TO_THE_CONSULS_BASTOK' },
        },
        JEUNO = { { 'LETTER_TO_THE_AMBASSADOR', 'DELKFUTT_KEY' }, { 'LETTER_TO_THE_AMBASSADOR' } },
        MAGICITE = {
            { 'ARCHDUCAL_AUDIENCE_PERMIT', 'LETTER_TO_ALDO', 'SILVER_BELL', 'AIRSHIP_PASS', 'YAGUDO_TORCH',
              'MAGICITE_ORASTONE', 'MAGICITE_OPTISTONE', 'MAGICITE_AURASTONE', 'MESSAGE_TO_JEUNO_BASTOK' },
            { 'LETTER_TO_ALDO', 'MAGICITE_OPTISTONE', 'MAGICITE_AURASTONE', 'MAGICITE_ORASTONE' },
        },
        DARKNESS_RISING = {
            { 'NEW_FEIYIN_SEAL', 'BURNT_SEAL' },
            { 'MESSAGE_TO_JEUNO_BASTOK', 'BURNT_SEAL', 'NEW_FEIYIN_SEAL' },
        },
        XARCABARD_LAND_OF_TRUTHS = { { 'SHADOW_FRAGMENT' }, { 'SHADOW_FRAGMENT' } },
        RETURN_OF_THE_TALEKEEPER = { {}, { 'ALTEPA_MOONPEBBLE' } },
        THE_FINAL_IMAGE = { {}, { 'REINFORCED_CERMET' } },
        ON_MY_WAY = { { 'LETTER_FROM_WEREI' }, { 'LETTER_FROM_WEREI' } },
        ENTER_THE_TALEKEEPER = { { 'OLD_PIECE_OF_WOOD' }, { 'OLD_PIECE_OF_WOOD' } },
        THE_EMISSARY_WINDURST = { { 'SWORD_OFFERING', 'DULL_SWORD' }, { 'DULL_SWORD', 'SWORD_OFFERING' } },
    },
    [2] = {
        THE_HORUTOTO_RUINS_EXPERIMENT = { { 'CRACKED_MANA_ORB' }, { 'CRACKED_MANA_ORB' } },
        THE_HEART_OF_THE_MATTER = {
            { 'FIRST_DARK_MANA_ORB', 'SECOND_DARK_MANA_ORB', 'THIRD_DARK_MANA_ORB', 'FOURTH_DARK_MANA_ORB',
              'FIFTH_DARK_MANA_ORB', 'SIXTH_DARK_MANA_ORB', 'SOUTHEASTERN_STAR_CHARM' },
            { 'SOUTHEASTERN_STAR_CHARM' },
        },
        THE_PRICE_OF_PEACE = { { 'FOOD_OFFERING', 'DRINK_OFFERING' }, { 'FOOD_OFFERING', 'DRINK_OFFERING' } },
        LOST_FOR_WORDS = { { 'LAPIS_MONOCLE', 'HIDEOUT_KEY' }, { 'LAPIS_CORAL', 'LAPIS_MONOCLE', 'HIDEOUT_KEY' } },
        A_TESTING_TIME = { { 'CREATURE_COUNTER_MAGIC_DOLL' }, { 'CREATURE_COUNTER_MAGIC_DOLL' } },
        THE_THREE_KINGDOMS = {
            { 'LETTER_TO_THE_CONSULS_WINDURST', 'ADVENTURERS_CERTIFICATE' },
            { 'KINDRED_REPORT', 'LETTER_TO_THE_CONSULS_WINDURST' },
        },
        TO_EACH_HIS_OWN_RIGHT = { { 'STARWAY_STAIRWAY_BAUBLE' }, {} },
        WRITTEN_IN_THE_STARS = { { 'CHARM_OF_LIGHT' }, { 'CHARM_OF_LIGHT' } },
        A_NEW_JOURNEY = {
            { 'STAR_CRESTED_SUMMONS_1', 'LETTER_TO_THE_AMBASSADOR', 'DELKFUTT_KEY' },
            { 'STAR_CRESTED_SUMMONS_1', 'LETTER_TO_THE_AMBASSADOR' },
        },
        MAGICITE = {
            { 'ARCHDUCAL_AUDIENCE_PERMIT', 'LETTER_TO_ALDO', 'SILVER_BELL', 'MAGICITE_ORASTONE', 'YAGUDO_TORCH',
              'MAGICITE_OPTISTONE', 'MAGICITE_AURASTONE', 'AIRSHIP_PASS', 'MESSAGE_TO_JEUNO_WINDURST' },
            { 'LETTER_TO_ALDO', 'MAGICITE_OPTISTONE', 'MAGICITE_AURASTONE', 'MAGICITE_ORASTONE' },
        },
        THE_FINAL_SEAL = {
            { 'NEW_FEIYIN_SEAL', 'BURNT_SEAL' },
            { 'MESSAGE_TO_JEUNO_WINDURST', 'BURNT_SEAL', 'NEW_FEIYIN_SEAL' },
        },
        THE_SHADOW_AWAITS = {
            { 'STAR_CRESTED_SUMMONS_1', 'SHADOW_FRAGMENT' },
            { 'STAR_CRESTED_SUMMONS_1', 'SHADOW_FRAGMENT' },
        },
        FULL_MOON_FOUNTAIN = { { 'SOUTHWESTERN_STAR_CHARM' }, { 'SOUTHWESTERN_STAR_CHARM' } },
        SAINTLY_INVITATION = {
            { 'HOLY_ONES_INVITATION', 'BALGA_CHAMPION_CERTIFICATE', 'HOLY_ONES_OATH' },
            { 'HOLY_ONES_OATH', 'HOLY_ONES_INVITATION', 'BALGA_CHAMPION_CERTIFICATE' },
        },
        THE_SIXTH_MINISTRY = { { 'OPTISTERY_RING', 'BLANK_BOOK_OF_THE_GODS' }, { 'OPTISTERY_RING' } },
        AWAKENING_OF_THE_GODS = { { 'BOOK_OF_THE_GODS' }, { 'BLANK_BOOK_OF_THE_GODS' } },
        VAIN = { { 'STAR_SEEKER', 'MAGIC_DRAINED_STAR_SEEKER' }, { 'MAGIC_DRAINED_STAR_SEEKER', 'STAR_SEEKER' } },
        THE_JESTER_WHOD_BE_KING = {
            { 'AURASTERY_RING', 'RHINOSTERY_RING', 'ORASTERY_RING', 'GLOVE_OF_PERPETUAL_TWILIGHT', 'OPTISTERY_RING',
              'MANUSTERY_RING' },
            { 'BOOK_OF_THE_GODS', 'MANUSTERY_RING', 'OPTISTERY_RING', 'AURASTERY_RING', 'RHINOSTERY_RING',
              'ORASTERY_RING', 'GLOVE_OF_PERPETUAL_TWILIGHT' },
        },
        DOLL_OF_THE_DEAD = { { 'LETTER_FROM_ZONPA_ZIPPA' }, { 'LETTER_FROM_ZONPA_ZIPPA' } },
        MOON_READING = {
            { 'ANCIENT_VERSE_OF_ALTEPA', 'ANCIENT_VERSE_OF_ROMAEVE', 'ANCIENT_VERSE_OF_UGGALEPIH' },
            { 'ANCIENT_VERSE_OF_ROMAEVE', 'ANCIENT_VERSE_OF_ALTEPA', 'ANCIENT_VERSE_OF_UGGALEPIH' },
        },
    },
    [3] = {
        THE_NEW_FRONTIER = { { 'MAP_OF_NORG' }, {} },
        KAZHAMS_CHIEFTAINESS = { { 'SACRIFICIAL_CHAMBER_KEY' }, {} },
        THE_TEMPLE_OF_UGGALEPIH = { { 'DARK_FRAGMENT' }, { 'SACRIFICIAL_CHAMBER_KEY' } },
        THE_CHAMBER_OF_ORACLES = { { 'PRISMATIC_FRAGMENT' }, {} },
        THE_MITHRA_AND_THE_CRYSTAL = { { 'SCRAP_OF_PAPYRUS', 'CERULEAN_CRYSTAL' }, { 'SCRAP_OF_PAPYRUS' } },
    },
    [4] = {
        LAND_OF_SACRED_SERPENTS = { { 'SUPPLIES_PACKAGE' }, {} },
        IMMORTAL_SENTRIES = { { 'PSC_WILDCAT_BADGE' }, { 'SUPPLIES_PACKAGE' } },
        KNIGHT_OF_GOLD = { { 'RAILLEFALS_LETTER' }, {} },
        CONFESSIONS_OF_ROYALTY = { {}, { 'RAILLEFALS_LETTER' } },
        WESTERLY_WINDS = { { 'RAILLEFALS_NOTE' }, { 'RAILLEFALS_NOTE' } },
        UNDERSEA_SCOUTING = { { 'ASTRAL_COMPASS' }, {} },
        ROYAL_PUPPETEER = { { 'VIAL_OF_SPECTRAL_SCENT' }, {} },
        LOST_KINGDOM = { { 'EPHRAMADIAN_GOLD_COIN' }, { 'VIAL_OF_SPECTRAL_SCENT' } },
        PREVALENCE_OF_PIRATES = { { 'PERIQIA_ASSAULT_AREA_ENTRY_PERMIT' }, {} },
        SHADES_OF_VENGEANCE = { { 'PERIQIA_ASSAULT_AREA_ENTRY_PERMIT' }, {} },
        TESTING_THE_WATERS = { { 'PERCIPIENT_EYE' }, { 'EPHRAMADIAN_GOLD_COIN' } },
        GAZE_OF_THE_SABOTEUR = { { 'LUMINIAN_DAGGER' }, { 'PERCIPIENT_EYE' } },
        STIRRINGS_OF_WAR = { { 'ALLIED_COUNCIL_SUMMONS' }, {} },
        LIGHT_OF_JUDGMENT = { { 'NYZUL_ISLE_ROUTE' }, {} },
        PATH_OF_DARKNESS = { { 'NYZUL_ISLE_ROUTE' }, {} },
        FANGS_OF_THE_LION = { { 'MYTHRIL_MIRROR' }, {} },
        NASHMEIRAS_PLEA = { { 'MYTHRIL_MIRROR' }, {} },
    },
    [6] = {
        THE_RITES_OF_LIFE = { { 'MYSTERIOUS_AMULET' }, {} },
        AN_INVITATION_WEST = { {}, { 'MYSTERIOUS_AMULET' } },
        AN_ETERNAL_MELODY = { { 'MYSTERIOUS_AMULET' }, {} },
        THE_ROAD_FORKS = { { 'CRACKED_MIMEO_MIRROR', 'MIMEO_JEWEL', 'MIMEO_FEATHER', 'SECOND_MIMEO_FEATHER', 'THIRD_MIMEO_FEATHER' }, { 'MIMEO_JEWEL', 'CRACKED_MIMEO_MIRROR', 'MIMEO_FEATHER', 'SECOND_MIMEO_FEATHER', 'THIRD_MIMEO_FEATHER' } },
        DARKNESS_NAMED = { { 'PSOXJA_PASS' }, { 'MYSTERIOUS_AMULET' } },
        THE_SECRETS_OF_WORSHIP = { { 'RELIQUIARIUM_KEY' }, {} },
        THE_ENDURING_TUMULT_OF_WAR = { { 'MYSTERIOUS_AMULET_DRAINED', 'LIGHT_OF_VAHZL' }, {} },
        THREE_PATHS = { { 'ENVELOPE_FROM_MONBERAUX', 'DELKFUTT_RECOGNITION_DEVICE' }, {} },
        CALM_BEFORE_THE_STORM = { { 'VESSEL_OF_LIGHT', 'LETTERS_FROM_ULMIA_AND_PRISHE' }, {} },
        THE_WARRIORS_PATH = { { 'LIGHT_OF_ALTAIEU' }, { 'MYSTERIOUS_AMULET_DRAINED' } },
        WHEN_ANGELS_FALL = { { 'BRAND_OF_DAWN', 'BRAND_OF_TWILIGHT', 'MYSTERIOUS_AMULET_PRISHE' }, { 'MYSTERIOUS_AMULET_PRISHE' } },
        DAWN = { { 'TEAR_OF_ALTANA' }, {} },
    },
}
m.missionKeyItems = MISSION_KEY_ITEMS -- (for the tests)

local function missionLog(logWord)
    local log = tonumber(logWord)
    local m = log and MISSIONS[log]
    if not m or (m.era and not tagInEra(m.era)) then
        return nil, "That mission log is not in this world's era."
    end

    local ids = xi.mission and xi.mission.id and xi.mission.id[m.area]
    if not ids then
        return nil, 'This world has no ' .. G(m.name, m.ja) .. ' missions.'
    end

    local steps = {}
    for _, st in ipairs(m.steps) do
        if ids[st[2]] then
            steps[#steps + 1] = { number = st[1], enum = st[2], id = ids[st[2]], name = st[3], rank = st[4], title = st[5] }
        end
    end

    return log, m, steps, ids
end

function edits.missions(player, logWord, doneWord)
    local log, m, steps, ids = missionLog(logWord)
    if not log then
        return nil, m
    end

    if log <= 2 and log ~= player:getNation() then
        return nil, 'You serve ' .. (G(NATIONS[player:getNation()], NATIONS_JA[player:getNation()]) or 'no nation') ..
            ": only its own nation's missions can be done. Change allegiance first."
    end

    local done = tonumber(doneWord)
    if done == nil or done < 0 or done > #steps or done ~= math.floor(done) then
        return nil, 'That log has ' .. #steps .. ' missions.'
    end

    local changed, auto, kis = 0, {}, MISSION_KEY_ITEMS[log] or {}
    local nowDone, undoneGave = {}, false
    for i = #steps, done + 1, -1 do
        if player:hasCompletedMission(log, steps[i].id) then
            player:delMission(log, steps[i].id)
            clearVars(player, string.format('Mission[%d][%d]', log, steps[i].id))
            changed = changed + 1
            undoneGave = undoneGave or (kis[steps[i].enum] ~= nil and #kis[steps[i].enum][1] > 0)
        end
    end

    if log <= 2 then                -- the nation's 2-3 journey steps follow their main mission
        for _, e in ipairs(m.extra or {}) do
            if ids[e] and player:hasCompletedMission(log, ids[e]) then
                player:delMission(log, ids[e])
            end
        end
    end

    for i = 1, done do
        local st = steps[i]
        if not player:hasCompletedMission(log, st.id) then
            if not m.cop then                   -- CoP's follow its current mission, set below
                player:addMission(log, st.id)   -- the game completes only the current mission
                player:completeMission(log, st.id)
            end
            clearVars(player, string.format('Mission[%d][%d]', log, st.id))
            changed = changed + 1
            nowDone[#nowDone + 1] = st
        end
    end

    local cur = player:getCurrentMission(log)
    if m.cop then
        -- Chains of Promathia keeps no flags: the server counts every mission below the current one as done. 0 is
        -- not begun (Ancient Flames Beckon starts at Lower Delkfutt's Tower); the story ends on The Last Verse.
        local target = done == 0 and 0 or done == #steps and ids.THE_LAST_VERSE or steps[done + 1].id
        if target and cur ~= target then
            if cur ~= 0 then
                player:delMission(log, cur)
            end

            if target ~= 0 then
                player:addMission(log, target)
            end

            changed = math.max(changed, 1)
            auto[#auto + 1] = done == #steps and 'Current mission: none, the story is done.' or
                'Current mission: ' .. steps[done + 1].number .. ' ' ..
                tok('m', log .. ':' .. steps[done + 1].id, steps[done + 1].name) .. '.'
        end
    elseif log <= 2 then
        if cur ~= MISSION_NONE and not player:hasCompletedMission(log, cur) then
            player:delMission(log, cur)
            auto[#auto + 1] = 'No nation mission under way: take the next one from a gate guard.'
        end
    elseif done < #steps and cur ~= steps[done + 1].id then
        local nxt = steps[done + 1]
        player:addMission(log, nxt.id)
        auto[#auto + 1] = 'Current mission: ' .. nxt.number .. ' ' .. tok('m', log .. ':' .. nxt.id, nxt.name) .. '.'
    end

    pcall(function() player:setMissionStatus(log, 0) end)
    for i = 1, done do
        local t = steps[i].title and xi.title and xi.title[steps[i].title]
        if t and not player:hasTitle(t) then
            player:addTitle(t)
            local en = pretty(steps[i].title:lower())
            auto[#auto + 1] = "Title '" .. tok('ti', t, en) .. "' earned."
        end
    end

    -- key items: what the missions marked done now hand out, less what a done mission takes back (ToA's mercenary
    -- badge stays, its Supplies Package is used up at once); no second badge for a mercenary promoted already
    local taken, badge = {}, false
    for i = 1, done do
        for _, name in ipairs((kis[steps[i].enum] or { {}, {} })[2]) do
            taken[name] = true
        end
    end

    for name, ki in pairs(xi.keyItem or {}) do
        if type(name) == 'string' and name:find('_WILDCAT_BADGE$') and player:hasKeyItem(ki) then
            badge = true
        end
    end

    for _, st in ipairs(nowDone) do
        for _, name in ipairs((kis[st.enum] or { {}, {} })[1]) do
            local ki = xi.keyItem and xi.keyItem[name]
            if ki and not taken[name] and not (badge and name:find('_WILDCAT_BADGE$')) and not player:hasKeyItem(ki) then
                player:addKeyItem(ki)
                auto[#auto + 1] = "Key item '" .. pretty(name:lower()) .. "' given (" .. st.name .. ').'
            end
        end
    end

    -- and what they used up goes, as finishing them takes it (else ToA's Supplies Package past Immortal Sentries
    -- keeps every staging point's portal shut, with no one left to hand it to)
    local last = {}
    for i = 1, done do
        local k = kis[steps[i].enum] or { {}, {} }
        for _, name in ipairs(k[1]) do last[name] = steps[i] end
        for _, name in ipairs(k[2]) do last[name] = steps[i] end
    end

    for _, st in ipairs(nowDone) do
        for _, name in ipairs((kis[st.enum] or { {}, {} })[2]) do
            local ki = xi.keyItem and xi.keyItem[name]
            if ki and last[name] == st and player:hasKeyItem(ki) then
                player:delKeyItem(ki)
                auto[#auto + 1] = "Key item '" .. pretty(name:lower()) .. "' taken away (" .. st.name .. ' uses it up).'
            end
        end
    end

    if undoneGave then
        auto[#auto + 1] = 'Key items from the missions marked not done are not taken back.'
    end

    if log <= 2 then
        local rank = 1
        for i = 1, done do
            rank = math.max(rank, steps[i].rank or 1)
        end

        local old = player:getRank(log)
        if old ~= rank then
            player:setRank(rank)
            player:setRankPoints(0)
            auto[#auto + 1] = G(NATIONS[log], NATIONS_JA[log]) .. ' rank ' .. old .. ' -> ' .. rank ..
                ' (it comes with those missions; rank points reset to 0).'
        end
    end

    local last = done > 0 and (steps[done].number .. ' ' .. tok('m', log .. ':' .. steps[done].id, steps[done].name))
        or 'none'
    if changed == 0 and #auto == 0 then
        return G(m.name, m.ja) .. ' missions are already done through ' .. last .. '.'
    end

    table.insert(auto, 1, G(m.name, m.ja) .. ' missions: done through ' .. last .. ' (' .. done .. ' of ' .. #steps ..
        ').')
    return finish(auto)
end

-- ---------------------------------------------------------------------------------------------- nation and fame
function edits.nation(player, word)
    local n = tonumber(word)
    if n == nil or NATIONS[n] == nil then
        return nil, "A nation is San d'Oria (0), Bastok (1) or Windurst (2)."
    end

    local old = player:getNation()
    if n == old then
        return 'You already serve ' .. G(NATIONS[n], NATIONS_JA[n]) .. '.'
    end

    if NATIONS[old] and not bypassing then
        local status = 0
        pcall(function() status = player:getMissionStatus(old) or 0 end)
        if player:getCurrentMission(old) ~= MISSION_NONE or status ~= 0 then
            return need('You have a ' .. G(NATIONS[old], NATIONS_JA[old]) .. ' mission under way: the game changes ' ..
                'allegiance only between missions. Finish or reset it in Missions first.')
        end
    end

    player:setNation(n)
    local cost = ({ [1] = 40000, [2] = 12000, [3] = 4000 })[player:getRank(n)]
    local did = { 'Allegiance ' .. (G(NATIONS[old], NATIONS_JA[old]) or '?') .. ' -> ' ..
        G(NATIONS[n], NATIONS_JA[n]) ..
        (cost and (' (the game charges ' .. comma(cost) .. ' gil at that rank; not charged here).') or '.') }
    if (player:getRankPoints() or 0) > 0 then
        player:setRankPoints(0)
        did[#did + 1] = 'Rank points reset to 0, as a change of allegiance does.'
    end

    local taken = 0
    for name, ki in pairs(xi.keyItem or {}) do
        if type(name) == 'string' and name:match('_EF_INSIGNIA$') and player:hasKeyItem(ki) then
            player:delKeyItem(ki)
            taken = taken + 1
        end
    end

    if taken > 0 then
        did[#did + 1] = taken .. ' expeditionary force insignia' .. (taken > 1 and 's' or '') ..
            ' taken away (they end with the allegiance).'
    end

    return finish(did)
end

-- Jeuno and Selbina / Rabao follow the three nations, so the four below are the ones set
local FAME_AREAS = { { 'sandoria', "San d'Oria", 0, 'サンドリア' }, { 'bastok', 'Bastok', 1, 'バストゥーク' },
                     { 'windurst', 'Windurst', 2, 'ウィンダス' }, { 'norg', 'Norg', 5, 'ノーグ' } }
local FAME_POINTS = { 0, 50, 125, 225, 325, 425, 488, 550, 613 }

local function famePoints()
    local t = xi.data and xi.data.fame and xi.data.fame.rankPoints
    return (type(t) == 'table' and #t >= 9) and t or FAME_POINTS
end

local function fameLevel(points)
    local level = 1
    for i, threshold in ipairs(famePoints()) do
        if points >= threshold then
            level = i
        end
    end

    return level
end

function edits.fame(player, word, levelWord)
    local area = nil
    for _, a in ipairs(FAME_AREAS) do
        if a[1] == string.lower(tostring(word)) then
            area = a
        end
    end

    if not area then
        return nil, "Fame can be set for San d'Oria, Bastok, Windurst and Norg (Jeuno and Selbina / Rabao follow " ..
            'from the three nations).'
    end

    local level = tonumber(levelWord)
    if level == nil or level < 1 or level > 9 or level ~= math.floor(level) then
        return nil, 'Fame levels go from 1 to 9.'
    end

    local old = player:getFame(area[3]) or 0
    if fameLevel(old) == level then
        return G(area[2], area[4]) .. ' fame is already level ' .. level .. '.'
    end

    local points = famePoints()[level]
    player:setFame(area[3], points)
    return G(area[2], area[4]) .. ' fame ' .. old .. ' -> ' .. points .. ' points (level ' .. level .. ').'
end

-- ---------------------------------------------------------------------------------------------- key items, titles
local function enumName(tbl, id)
    for name, v in pairs(tbl or {}) do
        if v == id then
            return name
        end
    end

    return nil
end

function edits.ki(player, idWord, onoff)
    local id = tonumber(idWord)
    local name = id and enumName(xi.keyItem, id)
    if not name then
        return nil, 'Unknown key item ' .. tostring(idWord) .. '.'
    end

    local on = onoff ~= 'off'
    local label = "'" .. tok('ki', id, pretty(name:lower())) .. "'"
    if player:hasKeyItem(id) == on then
        return 'Key item ' .. label .. (on and ' is already held.' or ' is not held.')
    end

    if on then
        player:addKeyItem(id)
    else
        player:delKeyItem(id)
    end

    return 'Key item ' .. label .. (on and ' given.' or ' taken away.')
end

function edits.title(player, idWord, what)
    local id = tonumber(idWord)
    local name = id and enumName(xi.title, id)
    if not name or id == 0 then
        return nil, 'Unknown title ' .. tostring(idWord) .. '.'
    end

    local label = "'" .. tok('ti', id, pretty(name:lower())) .. "'"
    local did = {}
    if not player:hasTitle(id) then
        player:addTitle(id)
        did[#did + 1] = 'Title ' .. label .. ' earned.'
    end

    if what == 'show' and player:getTitle() ~= id then
        player:setTitle(id)
        did[#did + 1] = 'Shown title set to ' .. label .. '.'
    end

    if #did == 0 then
        return 'Title ' .. label .. (what == 'show' and ' is already shown.' or ' is already earned.')
    end

    return finish(did)
end

-- ---------------------------------------------------------------------------------------------- points, merits
-- The point balances of the era (char_points, as the server names them for get/setCurrency), up to 9,999,999.
local POINTS = {
    { 'sandoria_cp', "San d'Oria conquest points", 'BASE', 'サンドリアのコンクェストポイント' },
    { 'bastok_cp', 'Bastok conquest points', 'BASE', 'バストゥークのコンクェストポイント' },
    { 'windurst_cp', 'Windurst conquest points', 'BASE', 'ウィンダスのコンクェストポイント' },
    { 'imperial_standing', 'Imperial Standing', 'TOAU', '皇国軍戦績' },
    { 'leujaoam_assault_point', 'Leujaoam assault points', 'TOAU', 'ルジャワン霊窟のアサルト戦績' },
    { 'mamool_assault_point', 'Mamool Ja assault points', 'TOAU', 'マムージャ兵訓練所のアサルト戦績' },
    { 'lebros_assault_point', 'Lebros assault points', 'TOAU', 'レベロス風穴のアサルト戦績' },
    { 'periqia_assault_point', 'Periqia assault points', 'TOAU', 'ペリキアのアサルト戦績' },
    { 'ilrusi_assault_point', 'Ilrusi assault points', 'TOAU', 'イルルシ環礁のアサルト戦績' },
    { 'nyzul_isle_assault_point', 'Nyzul Isle assault points', 'TOAU', 'ナイズル島のアサルト戦績' },
    { 'zeni_point', 'Zeni', 'TOAU', 'ゼニ' },
    { 'therion_ichor', 'Therion Ichor', 'TOAU', 'Therion Ichor' },
    { 'guild_fishing', 'Fishing guild points', 'BASE', '釣りギルドポイント' },
    { 'guild_woodworking', 'Woodworking guild points', 'BASE', '木工ギルドポイント' },
    { 'guild_smithing', 'Smithing guild points', 'BASE', '鍛冶ギルドポイント' },
    { 'guild_goldsmithing', 'Goldsmithing guild points', 'BASE', '彫金ギルドポイント' },
    { 'guild_weaving', 'Clothcraft guild points', 'BASE', '裁縫ギルドポイント' },
    { 'guild_leathercraft', 'Leathercraft guild points', 'BASE', '革細工ギルドポイント' },
    { 'guild_bonecraft', 'Bonecraft guild points', 'BASE', '骨細工ギルドポイント' },
    { 'guild_alchemy', 'Alchemy guild points', 'BASE', '錬金術ギルドポイント' },
    { 'guild_cooking', 'Cooking guild points', 'BASE', '調理ギルドポイント' },
}
local POINTS_MAX = 9999999

local function eraOn(tag)
    return tag == 'BASE' or tagInEra(tag)
end

function edits.points(player, column, value)
    local info = nil
    for _, pt in ipairs(POINTS) do
        if pt[1] == column and eraOn(pt[3]) then
            info = pt
        end
    end

    if not info then
        return nil, tostring(column) .. " isn't a point balance of this world's era."
    end

    local amount = tonumber(value)
    if amount == nil or amount < 0 or amount > POINTS_MAX or amount ~= math.floor(amount) then
        return nil, 'Points go from 0 to ' .. comma(POINTS_MAX) .. '.'
    end

    local old = player:getCurrency(column) or 0
    if old == amount then
        return G(info[2], info[4]) .. ' are already ' .. comma(amount) .. '.'
    end

    player:setCurrency(column, amount)
    return G(info[2], info[4]) .. ' ' .. comma(old) .. ' -> ' .. comma(amount) .. '.'
end

local function maxMerits()
    return mapSetting('MAX_MERIT_POINTS', 30)
end

function edits.merits(player, value)
    local n, cap = tonumber(value), maxMerits()
    if n == nil or n < 0 or n > cap or n ~= math.floor(n) then
        return nil, 'Unspent merit points go from 0 to ' .. cap .. ' in this world (map.lua MAX_MERIT_POINTS).'
    end

    local old = player:getMeritCount() or 0
    if n == old then
        return 'Unspent merit points are already ' .. n .. '.'
    end

    if n > old and highestJobLevel(player) < maxLevel() and not bypassing then
        return need('Merit points are earned at level ' .. maxLevel() .. ': none of your jobs is there yet.')
    end

    player:setMerits(n)
    return 'Unspent merit points ' .. old .. ' -> ' .. n .. '.'
end

-- ---------------------------------------------------------------------------------------------- feature unlocks
-- What the game's own quests and NPCs open, as the desktop editor sets it. Taking a warp or an attachment away again
-- has no live counterpart in the server, so that stays with the desktop app.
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

local GOBBIEBAG = { 'THE_GOBBIEBAG_PART_I', 'THE_GOBBIEBAG_PART_II', 'THE_GOBBIEBAG_PART_III', 'THE_GOBBIEBAG_PART_IV',
    'THE_GOBBIEBAG_PART_V', 'THE_GOBBIEBAG_PART_VI', 'THE_GOBBIEBAG_PART_VII', 'THE_GOBBIEBAG_PART_VIII',
    'THE_GOBBIEBAG_PART_IX', 'THE_GOBBIEBAG_PART_X' }
local GOBBIEBAG_FAME = { 1, 1, 1, 1, 3, 3, 4, 4, 5, 5 }     -- the Jeuno fame level each part asks for
local ROMAN = { 'I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X' }
local BAG_MIN, BAG_MAX = 30, 80
local LOCKER_EXPIRY_VAR, LOCKER_ACCESS_VAR = 'mog-locker-expiry-timestamp', 'mog-locker-access-type'
local VANADIEL_EPOCH, INT_MAX = 1009810800, 2147483647
local OUTPOSTS = { "Ronfaure", 'Zulkheim', 'Norvallen', 'Gustaberg', 'Derfland', 'Sarutabaruta', 'Kolshushu', 'Aragoneu',
    'Fauregandi', 'Valdeaunia', 'Qufim Island', "Li'Telor", 'Kuzotz', 'Vollbow', 'Elshimo Lowlands', 'Elshimo Uplands',
    "Tu'Lia", 'Movalpolos', 'Tavnazian Archipelago' }       -- region 0 ..
local OUTPOST_ERA = { [17] = 'COP', [18] = 'COP' }
local RUNIC_PORTALS = { 'Azouph Isle', 'Dvucca Isle', 'Mamool Ja Training Grounds', 'Halvung', 'Ilrusi Atoll', 'Nyzul Isle' }
local TELE = { RUNIC_PORTAL = 3, HOMEPOINT = 9, SURVIVAL = 10 }

-- a zone by its English name, as a token (the id from xi.zone: "Ru'Lude Gardens" is RULUDE_GARDENS); a name with no
-- such zone stays in English
local function zoneTok(name)
    if cur ~= 'ja' then
        return name
    end

    local key = (name:gsub("[%[%]'%-#]", ''):gsub('%s+', '_'):upper())
    local id = type(xi.zone) == 'table' and xi.zone[key]
    if type(id) ~= 'number' then
        return name
    end

    return tok('zone', id, name)
end

local function teleType(name)
    return xi.teleport and xi.teleport.type and xi.teleport.type[name] or TELE[name]
end

local function gobbieParts(player)
    local ids = xi.quest.id.jeuno or {}
    local done = 0
    for _, name in ipairs(GOBBIEBAG) do
        if ids[name] and player:hasCompletedQuest(LOG_ID.jeuno, ids[name]) then
            done = done + 1
        else
            break
        end
    end

    return done
end

-- items in a bag past a size: the server would lose them
local function itemsPast(player, bag, size)
    local cut = {}
    for slot = size + 1, BAG_MAX do
        if player:getStorageItem(bag, slot, IN_BAG) then
            cut[#cut + 1] = slot
        end
    end

    return cut
end

local function resize(player, bag, size, label)
    local old = player:getContainerSize(bag) or 0
    if size == old then
        return nil
    end

    local cut = itemsPast(player, bag, size)
    if #cut > 0 then
        return false, string.format('The %s has items in slot %s, past the new size %d: move or remove them first.',
            G(label, BAGS[bag].ja), table.concat(cut, ', '), size)
    end

    player:changeContainerSize(bag, size - old)    -- the server takes the difference
    return true, old
end

function edits.gobbiebag(player, value)
    local parts = tonumber(value)
    if parts == nil or parts < 0 or parts > #GOBBIEBAG or parts ~= math.floor(parts) then
        return nil, 'The Gobbiebag has ' .. #GOBBIEBAG .. ' parts.'
    end

    local ids = xi.quest.id.jeuno or {}
    local fameNeeded = 0
    for i = 1, parts do
        if ids[GOBBIEBAG[i]] and not player:hasCompletedQuest(LOG_ID.jeuno, ids[GOBBIEBAG[i]]) then
            fameNeeded = math.max(fameNeeded, GOBBIEBAG_FAME[i])
        end
    end

    local jeuno = player:getFameLevel(3)
    if fameNeeded > jeuno and not bypassing then
        return need('Those Gobbiebag parts need Jeuno fame level ' .. fameNeeded .. ' (you are at ' .. jeuno ..
            "; Jeuno fame follows San d'Oria, Bastok and Windurst).")
    end

    local size = math.max(setting('START_INVENTORY', BAG_MIN), BAG_MIN + 5 * parts)
    local did = {}
    local ok, old = resize(player, 0, size, 'inventory')
    if ok == false then
        return nil, old
    elseif ok then
        did[#did + 1] = 'Inventory ' .. old .. ' -> ' .. size .. ' slots.'
    end

    local satchel = player:getContainerSize(5) or 0
    if satchel > 0 and satchel ~= size then
        local sok, sold = resize(player, 5, size, 'Mog Satchel')
        if sok == false then
            return nil, sold
        elseif sok then
            did[#did + 1] = 'Mog Satchel ' .. sold .. ' -> ' .. size .. ' slots.'
        end
    end

    local changed = false
    for i, name in ipairs(GOBBIEBAG) do
        local id = ids[name]
        if id then
            local done = player:hasCompletedQuest(LOG_ID.jeuno, id)
            if i <= parts and not done then
                player:completeQuest(LOG_ID.jeuno, id)
                changed = true
            elseif i > parts and (done or player:getQuestStatus(LOG_ID.jeuno, id) ~= 0) then
                player:delQuest(LOG_ID.jeuno, id)
                changed = true
            end
        end
    end

    if not changed and #did == 0 then
        return 'The Gobbiebag is already at ' .. (parts > 0 and ('Part ' .. ROMAN[parts]) or 'no part') .. '.'
    end

    table.insert(did, 1,
        parts > 0 and ('Gobbiebag: Parts I-' .. ROMAN[parts] .. ' complete.') or 'Gobbiebag: no part done.')
    if size == setting('START_INVENTORY', BAG_MIN) and #did == 1 then
        did[#did + 1] = 'This world starts every bag at ' .. size .. ' slots, so the parts change only the quest log.'
    end

    return finish(did)
end

function edits.sack(player, value)
    local size = tonumber(value)
    if size == nil or (size ~= 0 and (size % 5 ~= 0 or size < BAG_MIN or size > BAG_MAX)) then
        return nil, 'The Mog Sack is not bought (0) or ' .. BAG_MIN .. ' to ' .. BAG_MAX .. ' slots, in steps of 5.'
    end

    local old = player:getContainerSize(6) or 0
    if size == old then
        return 'The Mog Sack is already ' .. (size > 0 and (size .. ' slots') or 'not bought') .. '.'
    end

    local inv = player:getContainerSize(0) or 0
    if size > BAG_MIN and size > inv and not bypassing then
        return need('The Artisan Moogle grows the Mog Sack only up to the inventory size (' .. inv .. ').')
    end

    local ok, why = resize(player, 6, size, 'Mog Sack')
    if ok == false then
        return nil, why
    end

    if old == 0 then
        return 'Mog Sack bought (' .. size .. ' slots; it costs 9,980 gil in the game, not charged here).'
    end

    return 'Mog Sack ' .. (size > 0 and (old .. ' -> ' .. size .. ' slots.') or 'closed.')
end

local function vanaNow()
    return os.time() - VANADIEL_EPOCH
end

local function lockerText(expiry)
    if expiry == 0 then
        return 'never opened'
    elseif expiry == -1 or expiry < vanaNow() then
        return 'opened, lease run out'
    elseif expiry >= INT_MAX then
        return 'leased for good'
    end

    local days = math.floor((expiry - vanaNow()) / 86400)
    return 'leased for ' .. days .. ' more days'
end

function edits.locker(player, state, days, access)
    if not tagInEra('TOAU') then
        return nil, 'The Mog Locker came with Treasures of Aht Urhgan, which is off in this world.'
    end

    local old = player:getCharVar(LOCKER_EXPIRY_VAR) or 0
    local new
    if state == 'closed' then
        new = 0
    elseif state == 'expired' then
        new = -1
    elseif state == 'lease' then
        if days == nil or days == 'max' then
            new = INT_MAX
        else
            local d = tonumber(days)
            if d == nil or d < 1 or d > 9999 then
                return nil, 'A lease runs 1 to 9999 days (or for good).'
            end

            new = math.min(INT_MAX, vanaNow() + math.floor(d) * 86400)
        end
    else
        return nil, 'The Mog Locker is closed, expired or leased.'
    end

    local did = {}
    if new == 0 then
        local ok, why = resize(player, 4, 0, 'Mog Locker')
        if ok == false then
            return nil, 'The Mog Locker still holds items: move or remove them first.'
        end

        player:setCharVar(LOCKER_ACCESS_VAR, 0)
    elseif (player:getContainerSize(4) or 0) == 0 then
        resize(player, 4, 30, 'Mog Locker')
        did[#did + 1] = 'Mog Locker opened (30 slots).'
    end

    if new ~= old then
        player:setCharVar(LOCKER_EXPIRY_VAR, new)
        table.insert(did, 1, 'Mog Locker ' .. lockerText(old) .. ' -> ' .. lockerText(new) .. '.')
    end

    local a = tonumber(access)
    if a ~= nil and new ~= 0 then
        if a ~= 0 and a ~= 1 then
            return nil, 'Locker access is Al Zahbi only (0) or all areas (1).'
        end

        if a ~= (player:getCharVar(LOCKER_ACCESS_VAR) or 0) then
            player:setCharVar(LOCKER_ACCESS_VAR, a)
            did[#did + 1] = 'Mog Locker access: ' ..
                (a == 1 and G('all areas', '全エリア') or G('Al Zahbi only', 'アルザビのみ')) .. '.'
        end
    end

    if #did == 0 then
        return 'The Mog Locker is already ' .. lockerText(new) .. '.'
    end

    return finish(did)
end

-- "<what> <which|all> on": opens a warp or an attachment. Off can't be done live.
local function openList(player, onoff, what, list, has, add, label)
    if onoff == 'off' then
        return nil, 'Closing ' .. what .. " again can't be done while you are logged in (the server has no way to " ..
            'take one back live). Use the desktop app with the world stopped.'
    end

    local opened = {}
    for _, e in ipairs(list) do
        if not has(e) then
            add(e)
            opened[#opened + 1] = label(e)
        end
    end

    return opened
end

local function opened(list, all, noun, verb)
    if #list == 0 then
        return 'Already ' .. verb .. ': nothing to do.'
    end

    local what = (all and #list > 3) and ('all ' .. #list .. ' of the era') or table.concat(list, ', ')
    return noun .. (#list > 1 and 's' or '') .. ' ' .. verb .. ': ' .. what .. '.'
end

function edits.outpost(player, which, onoff)
    local nation = player:getNation()
    if nation < 0 or nation > 2 then
        return nil, 'You have no nation, so no outpost warps.'
    end

    local list = {}
    for region = 0, #OUTPOSTS - 1 do
        local era = OUTPOST_ERA[region]
        if (which == 'all' or tonumber(which) == region) and (era == nil or tagInEra(era)) then
            list[#list + 1] = region
        end
    end

    if #list == 0 then
        return nil, "There is no outpost " .. tostring(which) .. " in this world's era."
    end

    local done, why = openList(player, onoff, 'an outpost warp', list,
        function(r) return player:hasTeleport(nation, r + 5) end,
        function(r) player:addTeleport(nation, r + 5) end,
        function(r) return OUTPOSTS[r + 1] end)
    if not done then
        return nil, why
    end

    return opened(done, which == 'all', 'Outpost warp', 'opened')
end

function edits.runic(player, which, onoff)
    if not tagInEra('TOAU') then
        return nil, 'Runic portals came with Treasures of Aht Urhgan, which is off in this world.'
    end

    local list = {}
    for portal = 1, #RUNIC_PORTALS do
        if which == 'all' or tonumber(which) == portal then
            list[#list + 1] = portal
        end
    end

    if #list == 0 then
        return nil, 'There is no runic portal ' .. tostring(which) .. '.'
    end

    local t = teleType('RUNIC_PORTAL')
    local done, why = openList(player, onoff, 'a runic portal', list,
        function(n) return player:hasTeleport(t, n) end,
        function(n) player:addTeleport(t, n) end,
        function(n) return G(RUNIC_PORTALS[n], ({ 'アズーフ島', 'ドゥブッカ島' })[n] or zoneTok(RUNIC_PORTALS[n])) end)
    if not done then
        return nil, why
    end

    return opened(done, which == 'all', 'Runic portal', 'attuned')
end

function edits.homepoint(player, which, onoff)
    local list = {}
    for _, hp in ipairs(HOME_POINTS) do
        if (which == 'all' or tonumber(which) == hp[1]) and eraOn(hp[3]) then
            list[#list + 1] = hp
        end
    end

    if #list == 0 then
        return nil, 'There is no Home Point ' .. tostring(which) .. " in this world's era."
    end

    local t = teleType('HOMEPOINT')
    local done, why = openList(player, onoff, 'a Home Point', list,
        function(hp) return player:hasTeleport(t, hp[1] % 32, math.floor(hp[1] / 32)) end,
        function(hp) player:addTeleport(t, hp[1] % 32, math.floor(hp[1] / 32)) end,
        function(hp)
            local place, number = hp[2]:match('^(.-)%s+(#%d+)$')   -- "Port Jeuno #2": the zone, then its number
            return G(hp[2], place and (zoneTok(place) .. ' ' .. number) or zoneTok(hp[2]))
        end)
    if not done then
        return nil, why
    end

    return opened(done, which == 'all', 'Home Point warp', 'registered')
end

function edits.guide(player, which, onoff)
    local list = {}
    for _, g in ipairs(SURVIVAL_GUIDES) do
        if (which == 'all' or which == (g[1] .. ':' .. g[2])) and eraOn(g[4]) then
            list[#list + 1] = g
        end
    end

    if #list == 0 then
        return nil, 'There is no Survival Guide ' .. tostring(which) .. " in this world's era."
    end

    local t = teleType('SURVIVAL')
    local done, why = openList(player, onoff, 'a Survival Guide', list,
        function(g) return player:hasTeleport(t, g[2], g[1]) end,
        function(g) player:addTeleport(t, g[2], g[1]) end,
        function(g) return zoneTok(g[3]) end)
    if not done then
        return nil, why
    end

    return opened(done, which == 'all', 'Survival Guide', 'registered')
end

function edits.attachment(player, which, onoff)
    if not tagInEra('TOAU') then
        return nil, 'Automatons came with Treasures of Aht Urhgan, which is off in this world.'
    end

    local list = {}
    for _, a in ipairs(ATTACHMENTS) do
        if (which == 'all' or tonumber(which) == a[1]) and (not a[3] or tagInEra('SOA')) then
            list[#list + 1] = a
        end
    end

    if #list == 0 then
        return nil, 'There is no attachment ' .. tostring(which) .. " in this world's era."
    end

    if onoff ~= 'off' and not hasJob(player, 18) and not bypassing then
        return need("You aren't a Puppetmaster yet: attachments are unlocked by trading them as one.")
    end

    local done, why = openList(player, onoff, 'an attachment', list,
        function(a) return player:hasAttachment(a[1]) end,
        function(a) player:unlockAttachment(a[1]) end,
        function(a) return tok('it', a[1], pretty(a[2])) end)
    if not done then
        return nil, why
    end

    return opened(done, which == 'all', 'Automaton attachment', 'unlocked')
end

-- Assault missions (enum/assault.lua: xi.assault.mission ids), ten an area, then Nyzul Isle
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
}

-- "assault <id|areaN|all> on": flags assaults cleared (areaN = the area starting at id N). The order in hand stays.
function edits.assault(player, which, onoff)
    if not tagInEra('TOAU') then
        return nil, 'Assaults came with Treasures of Aht Urhgan, which is off in this world.'
    end

    local first = tonumber(tostring(which):match('^area(%d+)$'))
    local list = {}
    for id = 1, #ASSAULTS do
        if which == 'all' or tonumber(which) == id or (first and id >= first and (first == 51 or id < first + 10)) then
            list[#list + 1] = id
        end
    end

    if #list == 0 then
        return nil, 'There is no assault ' .. tostring(which) .. '.'
    end

    if onoff == 'off' then
        return nil, "Taking back a cleared assault can't be done while you are logged in. Use the desktop app with the world stopped."
    end

    -- completeAssault clears the order in hand: each is made the current order first, then the old order put back
    local current = player:getCurrentAssault() or 0
    local done = {}
    for _, id in ipairs(list) do
        if not player:hasCompletedAssault(id) then
            player:addAssault(id)
            player:completeAssault(id)
            done[#done + 1] = ASSAULTS[id]
        end
    end

    if current ~= 0 and player:getCurrentAssault() ~= current then
        player:addAssault(current)
    end

    if #done == 0 then
        return 'Already cleared: nothing to do.'
    end

    local what = (#done > 3 and not tonumber(which)) and ('all ' .. #done) or table.concat(done, ', ')
    return 'Assault' .. (#done > 1 and 's' or '') .. ' cleared: ' .. what .. '.'
end

-- a list sent as lines of one kind, each short enough for the chat (the add-on joins them)
local function listLines(player, kind, parts)
    local cur = {}
    local size = #PREFIX + #kind + 1
    for _, part in ipairs(parts) do
        if #cur > 0 and size + #part + 1 > LINE_MAX then
            line(player, kind .. '|' .. table.concat(cur, ','))
            cur, size = {}, #PREFIX + #kind + 1
        end

        cur[#cur + 1] = part
        size = size + #part + 1
    end

    line(player, kind .. '|' .. table.concat(cur, ','))
end

local function sendState(player)
    line(player, string.format('char|%s|%s|%d|%s|%d|%d|%d', player:getName(),
        JOBS[player:getMainJob()] or '?', player:getMainLvl(), JOBS[player:getSubJob()] or '-', player:getSubLvl(),
        player:getGil(), player:getLevelCap()))
    local parts = {}
    for id, abbr in ipairs(JOBS) do
        local level = player:getJobLevel(id) or 0
        if level > 0 then
            parts[#parts + 1] = abbr .. '=' .. level
        end
    end

    line(player, 'jobs|' .. table.concat(parts, ','))
    local unlocked = {}
    for id, abbr in ipairs(JOBS) do
        if hasJob(player, id) and jobInEra(id) then
            unlocked[#unlocked + 1] = abbr
        end
    end

    local era = {}
    for id, abbr in ipairs(JOBS) do
        if jobInEra(id) then
            era[#era + 1] = abbr
        end
    end

    line(player, 'unlocked|' .. table.concat(unlocked, ',') .. '|' .. (subjobUnlocked(player) and 1 or 0) .. '|' ..
        table.concat(era, ','))
    -- skills, crafts, weapon skills and eras: if one of them fails, the rest of the state still goes
    local ok, err = pcall(function()
        local held, skills = heldJobs(player), {}
        for _, sk in ipairs(eraSkills(player)) do
            local now, cap = skillNow(player, sk[1]), skillCap(player, sk[1], held)
            if now > 0 or cap > 0 then
                skills[#skills + 1] = sk[1] .. '=' .. now .. '/' .. cap
            end
        end

        listLines(player, 'skills', skills)
        local crafts = { math.floor(mapSetting('CRAFT_COMMON_CAP', 700) / 10) .. '/' ..
            math.floor(mapSetting('CRAFT_SPECIALIZATION_POINTS', 400) / 10) }
        for _, c in ipairs(CRAFTS) do
            crafts[#crafts + 1] = c[1] .. '=' .. math.floor((player:getCharSkillLevel(c[1]) or 0) / 10)
        end

        listLines(player, 'crafts', crafts)
        local ws = {}
        for _, r in ipairs(wsRows()) do
            ws[#ws + 1] = r.name .. '=' .. (player:hasLearnedWeaponskill(r.ws) and 1 or 0)
        end

        listLines(player, 'ws', ws)
        local eras = {}
        for _, tag in ipairs(ERA_TAGS) do
            if tagInEra(tag) then
                eras[#eras + 1] = tag
            end
        end

        line(player, 'eras|' .. table.concat(eras, ','))
        local fame = {}
        for _, a in ipairs(FAME_AREAS) do
            local pts = player:getFame(a[3]) or 0
            fame[#fame + 1] = a[1] .. '=' .. pts .. '/' .. fameLevel(pts)
        end

        line(player, string.format('nation|%d|%d,%d,%d|%d|%d|%s', player:getNation(), player:getRank(0), player:getRank(1),
            player:getRank(2), player:getRankPoints() or 0, player:getTitle() or 0, table.concat(fame, ',')))
    end)
    if not ok then
        print('[xifedit] state: ' .. tostring(err))
    end

    line(player, 'rules|' .. maxLevel() .. '|' .. table.concat(capSteps(), ',') .. '|' .. GIL_MAX)
    line(player, 'end|state')
end

-- ---------------------------------------------------------------------------------------------- the long lists
-- Asked for when the window shows them, not with every state: "query <what> [log]", then "end|query".
local queries = {}

function queries.quests(player, logWord)
    local log = tonumber(logWord)
    if log == nil or not questLogInEra(log) then
        return
    end

    local ids = {}
    for _, id in pairs(xi.quest.id[LOG_KEY[log]] or {}) do
        ids[#ids + 1] = id
    end

    table.sort(ids)
    local parts = { 'log=' .. log }
    for _, id in ipairs(ids) do
        local st = player:getQuestStatus(log, id)
        if st and st > 0 then
            parts[#parts + 1] = id .. '=' .. st
        end
    end

    listLines(player, 'qs', parts)
end

function queries.missions(player, logWord)
    local log, _, steps = missionLog(logWord)
    if not log then
        return
    end

    local parts = { 'log=' .. log }
    for i, st in ipairs(steps) do
        -- (in Japanese the name is a token, so the add-on shows the client's name for this mission id)
        parts[#parts + 1] = i .. ':' .. (player:hasCompletedMission(log, st.id) and 1 or 0) .. ':' .. st.number .. ':' ..
            tok('m', log .. ':' .. st.id, st.name)
    end

    listLines(player, 'ms', parts)
end

-- Fame in every area the world has: "fame|<area>=<points>/<level>,..." by xi.fameArea's numbers. Jeuno (3) and
-- Selbina / Rabao (4) are the server's own sums of the nations'. Abyssea's nine (6-14) only with Abyssea on, Adoulin
-- (15) only with Seekers of Adoulin. For add-ons that show fame (xifui's Reputation page); nothing is changed.
local FAME_AREA_ERA = { [6] = 'ABYSSEA', [7] = 'ABYSSEA', [8] = 'ABYSSEA', [9] = 'ABYSSEA', [10] = 'ABYSSEA',
                        [11] = 'ABYSSEA', [12] = 'ABYSSEA', [13] = 'ABYSSEA', [14] = 'ABYSSEA', [15] = 'SOA' }

function queries.fame(player)
    local parts = {}
    for area = 0, 15 do
        if tagInEra(FAME_AREA_ERA[area]) then
            local pts = player:getFame(area) or 0
            parts[#parts + 1] = area .. '=' .. pts .. '/' .. fameLevel(pts)
        end
    end

    listLines(player, 'fame', parts)
end

function queries.kis(player)
    local parts = {}
    for _, id in pairs(xi.keyItem or {}) do
        if type(id) == 'number' and player:hasKeyItem(id) then
            parts[#parts + 1] = tostring(id)
        end
    end

    table.sort(parts, function(a, b) return tonumber(a) < tonumber(b) end)
    listLines(player, 'kis', parts)
end

function queries.titles(player)
    local ids = {}
    for _, id in pairs(xi.title or {}) do
        if type(id) == 'number' and id > 0 and player:hasTitle(id) then
            ids[#ids + 1] = id
        end
    end

    table.sort(ids)
    local parts = { 'cur=' .. (player:getTitle() or 0) }
    for _, id in ipairs(ids) do
        parts[#parts + 1] = tostring(id)
    end

    listLines(player, 'ti', parts)
end

function queries.unlocks(player)
    local pts = {}
    for _, pt in ipairs(POINTS) do
        if eraOn(pt[3]) then
            pts[#pts + 1] = pt[1] .. '=' .. (player:getCurrency(pt[1]) or 0)
        end
    end

    listLines(player, 'pt', pts)
    local nation = player:getNation()
    local outposts = (nation >= 0 and nation <= 2) and (player:getTeleport(nation) or 0) or 0
    listLines(player, 'ft', { 'merits=' .. (player:getMeritCount() or 0), 'meritmax=' .. maxMerits(),
        'inv=' .. (player:getContainerSize(0) or 0), 'sat=' .. (player:getContainerSize(5) or 0),
        'sack=' .. (player:getContainerSize(6) or 0), 'locker=' .. (player:getContainerSize(4) or 0),
        'lexp=' .. (player:getCharVar(LOCKER_EXPIRY_VAR) or 0), 'lnow=' .. vanaNow(),
        'lacc=' .. (player:getCharVar(LOCKER_ACCESS_VAR) or 0), 'gobbie=' .. gobbieParts(player),
        'start=' .. setting('START_INVENTORY', BAG_MIN), 'outposts=' .. outposts,
        'runic=' .. (player:getTeleport(teleType('RUNIC_PORTAL')) or 0), 'pup=' .. (hasJob(player, 18) and 1 or 0) })
    local hps, t = {}, teleType('HOMEPOINT')
    for _, hp in ipairs(HOME_POINTS) do
        if eraOn(hp[3]) and player:hasTeleport(t, hp[1] % 32, math.floor(hp[1] / 32)) then
            hps[#hps + 1] = tostring(hp[1])
        end
    end

    listLines(player, 'hp', hps)
    local sgs, g = {}, teleType('SURVIVAL')
    for _, sg in ipairs(SURVIVAL_GUIDES) do
        if eraOn(sg[4]) and player:hasTeleport(g, sg[2], sg[1]) then
            sgs[#sgs + 1] = sg[1] .. ':' .. sg[2]
        end
    end

    listLines(player, 'sg', sgs)
    local ats = {}
    if tagInEra('TOAU') then
        for _, a in ipairs(ATTACHMENTS) do
            if player:hasAttachment(a[1]) then
                ats[#ats + 1] = tostring(a[1])
            end
        end
    end

    listLines(player, 'at', ats)
    local done = {}
    if tagInEra('TOAU') then
        for id = 1, #ASSAULTS do
            if player:hasCompletedAssault(id) then
                done[#done + 1] = tostring(id)
            end
        end
    end

    listLines(player, 'as', done)
end

local command = {}
command.cmdprops = { permission = 0, parameters = 'ssssssss' } -- every player, on their own character only

command.onTrigger = function(player, ...)
    local words = {}
    for _, part in ipairs({ ... }) do
        for w in tostring(part or ''):gmatch('%S+') do
            words[#words + 1] = w
        end
    end

    local action = string.lower(words[1] or 'hello')
    cur = langOf(player)                  -- every text of this answer in the language of this player
    local code, why = refusal(player)
    if code then
        line(player, 'refused|' .. code .. '|' .. why)
        return
    end

    if action == 'hello' then
        line(player, 'hello|' .. FULL_VERSION .. '|private')
    elseif action == 'lang' then
        -- "lang ja|en": this player's language from now on (anything else is English)
        cur = string.lower(words[2] or '') == 'ja' and 'ja' or 'en'
        langs[player:getID()] = cur ~= 'en' and cur or nil
        line(player, 'lang|' .. cur)
        line(player, 'end|lang')
    elseif action == 'state' then
        sendState(player)
    elseif action == 'query' then
        local ask = queries[string.lower(words[2] or '')]
        if ask then
            local ok, err = pcall(ask, player, words[3])
            if not ok then
                print('[xifedit] query: ' .. tostring(err))
            end
        end

        line(player, 'end|query')
    elseif edits[action] then
        bypassing = words[#words] == 'force'
        if bypassing then
            table.remove(words)
        end

        local ok, did, err, extra = pcall(edits[action], player, (table.unpack or unpack)(words, 2))
        bypassing = false
        if not ok then
            line(player, 'error|Something went wrong on the server; nothing more was changed.')
            print('[xifedit] ' .. tostring(did))
        elseif did then
            for _, more in ipairs(extra or {}) do
                line(player, more)          -- for the add-on (a "move" for items on their way to a bag), before done
            end

            line(player, 'done|' .. did)
        elseif extra == NEED then
            line(player, 'need|' .. err)
        else
            line(player, 'error|' .. err)
        end

        sendState(player)
    else
        line(player, 'unknown|' .. action)
    end
end

xi.module.registerCommand('xifedit', command)

-- ---------------------------------------------------------------------------------------------- the desktop app, live
-- While the world runs, the desktop app writes no character itself: the server keeps characters in memory and would
-- write over the edit. For a character who is logged in, it hands the change to this module instead, through files in
-- the server's log folder (a folder only this PC can write to):
--   log/xifedit-live-in.txt   the app's requests, one per line: <request id> <charid> <en|ja> remove <bag> <slot> <item>
--                             or ... move <bag> <slot> <item> <to bag> (own 0.9.0)
--                             or ... give <item> <quantity> <bag> (own 0.15.0: into the inventory, then moved to the
--                             bag as the add-on does it after "!xifedit give")
--   log/xifedit-live-out.txt  the answers, added at the end: <request id>|ok|<text>, |error|<text> or |offline|<text>
-- At every time server tick (2.4 s) the requests are read, the file is deleted, and each request goes through the same
-- edit and the same refusals as the add-on's "!xifedit remove". Each tick also writes log/xifedit-live.txt,
-- "<VERSION> <os.time()>", so the app knows this module is loaded and the world is ticking.
local LIVE = { input = 'log/xifedit-live-in.txt', output = 'log/xifedit-live-out.txt', alive = 'log/xifedit-live.txt' }
local LIVE_EDITS = { remove = true, move = true, give = true }

-- A give to a bag puts the stacks in the inventory and says where they are ("move|<bag>|<item>|<slot>:<qty>,..."); the
-- add-on moves them after "!xifedit give", and for the desktop app this does, with the same move. Returns the answer.
local function liveGiveToBag(player, said, plan)
    local bag, id, list = (plan or ''):match('^move|(%d+)|(%d+)|(.*)$')
    if bag == nil then
        return said
    end

    local moved, why = 0, nil
    for slot in list:gmatch('(%d+):%d+') do
        local did, err = edits.move(player, 0, tonumber(slot), tonumber(id), tonumber(bag))
        if did then
            moved = moved + 1
        else
            why = why or err
        end
    end

    if why == nil then
        return (said:gsub(', on its way to the ', ', then moved to the ', 1))
    end

    return string.format('%s %d of the stacks moved; the rest stayed in the inventory: %s', said, moved, why)
end

-- open / remove / find: io.open, os.remove and GetPlayerByID (the tests pass their own)
local function liveTick(open, remove, find)
    open, remove, find = open or io.open, remove or os.remove, find or GetPlayerByID
    local beat = open(LIVE.alive, 'w')
    if beat then
        beat:write(string.format('%s %d', FULL_VERSION, os.time()))
        beat:close()
    end

    local f = open(LIVE.input, 'r')
    if not f then
        return
    end

    local text = f:read('*a') or ''
    f:close()
    remove(LIVE.input)
    local answers = {}
    for request in text:gmatch('[^\r\n]+') do
        local words = {}
        for w in request:gmatch('%S+') do
            words[#words + 1] = w
        end

        local id, charid, action = words[1], tonumber(words[2]), words[4]
        cur = words[3] == 'ja' and 'ja' or 'en'
        local kind, said = 'error', 'Unknown request.'
        local player = nil
        if charid then
            local okFind, found = pcall(find, charid)
            player = okFind and found or nil
        end

        if id == nil or not LIVE_EDITS[action or ''] then
            kind = 'error'
        elseif player == nil then
            kind, said = 'offline', 'The character is not logged in.'
        else
            local code, why = refusal(player)
            if code then
                said = why
            else
                serverMoves = action == 'give'
                local ok, did, err, extra = pcall(edits[action], player, (table.unpack or unpack)(words, 5))
                serverMoves = false
                if ok and did and action == 'give' and extra then
                    did = liveGiveToBag(player, did, extra[1])
                end

                if not ok then
                    print('[xifedit] live: ' .. tostring(did))
                    said = 'Something went wrong on the server; nothing more was changed.'
                elseif did then
                    kind, said = 'ok', did
                else
                    said = err
                end
            end
        end

        answers[#answers + 1] = string.format('%s|%s|%s', id or '?', kind, (tostring(said or ''):gsub('[\r\n]', ' ')))
    end

    cur = 'en'
    local out = #answers > 0 and open(LIVE.output, 'a')
    if out then
        out:write(table.concat(answers, '\n') .. '\n')
        out:close()
    end
end

if Module ~= nil then                 -- (the loader's Module; the tests load this file without it)
    local live = Module:new('xifedit_live')
    live:addOverride('xi.server.onTimeServerTick', function(...)
        local result = super(...)
        local ok, err = pcall(liveTick)
        if not ok then
            print('[xifedit] live: ' .. tostring(err))
        end

        return result
    end)
end

-- for the tests (tests/test_ingame.py): the guard on its own
m.refusal = refusal
m.worldIsPrivate = worldIsPrivate
m.command = command
m.edits = edits
m.paths = paths
m.line = line                         -- (the Japanese escaping and splitting on their own)
m.liveTick = liveTick
m.LIVE = LIVE

return m
