# XI Forever Character Editor

By **NaturalGhast**

<!-- web-only -->
[![Support on Ko-fi](https://img.shields.io/badge/Ko--fi-Support-FF5E5B?logo=ko-fi&logoColor=white)](https://ko-fi.com/naturalghast)
<!-- /web-only -->

A character editor for [XI: Forever Offline](https://github.com/Hurami89/xi-forever-offline).

Level jobs, unlock features, learn spells and weapon skills, raise skills and crafts, move through missions, spend merits, and give items, gil and points. You can also set fame and quests, or rename a character and change their looks. Every change follows the game's own rules, so the character loads and plays normally afterwards.

It only edits characters in a database on your own PC. It can't be used on characters on a remote server.

It also comes as a window **inside the game**: an Ashita add-on that edits your character while you play. The app installs it with one button: see [In the game](#in-the-game).

**This copy:** v2.0.9 by NaturalGhast + v0.13.5 by Kenny Wong. See [Kenny Wong's changes](#kenny-wongs-changes).

![The editor: the Jobs tab, and the pending changes with the steps each one adds](docs/screenshot.png)

**New in 2.0.10:** works on XI: Forever Offline v0.4.22, which moved the spells out of the database (the "spell_list doesn't exist" error). Echo Drops can be given in the game again, Therion Ichor is in the points list, and the Item Browser's "Up to level" box goes to 99 again (giving gear above the level cap is still refused). Update the add-on on the app's In-game add-on tab, then restart the world.

**New in 2.0.9:** The Item Browser's "Up to level" box now stops at your world's level cap instead of 99.

**New in 2.0.8:** the Missions tab has Chains of Promathia, 1-0 Ancient Flames Beckon through 8-4 Dawn. The game counts every CoP mission before the current one as done, so a jump sets the current mission, with the titles and key items those missions give (less the ones they use up). The in-game window does it too. Update the add-on on the app's In-game add-on tab, then restart the world.

**New in 2.0.7:** the Skills tab has the automaton's skills (Melee, Archery, Magic), as Puppetmaster's: up to what the best frame and head allow at its level. Clear and Apply stay in view under a long list of changes. A mission jump past Immortal Sentries takes away the Supplies Package, which kept every staging point's portal back to Whitegate shut. Update the add-on on the app's In-game add-on tab, then restart the world.

**New in 2.0.6:** the Feature Unlocks tab has an **Assaults cleared** list: all 52 assaults by area, ticked as cleared as finishing them does, without touching the orders you hold. The in-game window clears them too, one at a time or a whole area at once; taking one back stays the desktop app's. Update the add-on on the app's In-game add-on tab, then restart the world.

**New in 2.0.5:** the runic portals on the Feature Unlocks tab (and in the game) are now also called what most players know them as: the staging points. Their note lists every way the game lets you make the trip, 200 Imperial Standing included.

**New in 2.0.4:** the app finds your XI Forever Offline folder when the launcher's setup put the game server in a folder of its own (config.json's `server_dir`). If a folder is refused, the message says what is missing. Picking the folder around it (an unzipped "XI Forever Offline" inside one of the same name) works too.

**New in 2.0.3:** the app no longer sits on "Loading" without a word when the database doesn't answer: after a minute it says so (security software holding up its connection is the usual cause). `%LOCALAPPDATA%\XIForeverCharEditor\editor.log` now notes each step it takes, so a problem report can show where it stopped.

**New in 2.0.2:** a mission jump now gives the key items those missions hand out, as the world's own `!skipmissions` does. Jumping Treasures of Aht Urhgan past Immortal Sentries gives its mercenary badge, which the Runic Portal, the staging points and Assault need. In the app and in the game: update the add-on on the app's In-game add-on tab, then restart the world.

**New in 2.0.1:** the in-game editor no longer refuses a world whose co-op was never switched on ("works only in an XI: Forever Offline world"). Update the app, press **Update to v2.0.1** on its In-game add-on tab, then restart the world.

**New in 2.0.0**
- **The in-game editor, 2.0.0:** the editor's tabs in an Ashita window, for your own world on this PC. The app's new **In-game add-on** tab installs it, updates it and takes it out again.
- **An item browser** on the Items & Points tab: the auction house's categories, filters for job, level, Rare, Ex and what can be given, and sorting by name or level.
- The app and the in-game add-on now share one version number.

## Download

Get `XIForeverCharEditor-<version>.zip` from the [Releases page](../../releases/latest). Unzip it anywhere, then run `XIForeverCharEditor.exe` from the unzipped folder. Keep the folder together: the exe needs the files next to it.

**You need:**
- Windows 10 or 11. The window uses Microsoft Edge WebView2, which Windows 11 and current Windows 10 already have.
- XI: Forever Offline set up with its launcher. The editor reads that folder and doesn't include any game files itself.

Windows SmartScreen may warn the first time, since the exe isn't code-signed: click **More info › Run anyway**.

### Updates

From 1.4.0 on, the editor updates itself. When it opens, it asks GitHub for its latest release; if there's a newer one, a bar at the top offers **Update now**. That downloads the release's zip from this page, checks it against the checksum GitHub lists for it, and restarts the editor on the new version a few seconds later (changes not yet applied are lost, so apply them first). The check sends nothing but the editor's name and version. Turn it off, or check by hand, under **Backups › Updates**. If the editor's folder can't be written to (for example under Program Files), download the new zip yourself.

## Using it

1. In the XI Forever launcher, **STOP** the world if it's running. The editor won't write while the game server runs: the server keeps characters in memory and would overwrite the edit.
2. Start `XIForeverCharEditor.exe`. It finds your XI: Forever Offline folder by itself, or asks for it once.
3. The editor needs the world's database running, since that's where characters live. If it isn't, press **Start database**: the editor starts it the way the launcher does, and stops it again when you close the window. A database the launcher started stays running.
4. Pick a character. Make your changes in the tabs: they line up under **Pending changes**, each one showing what it will do. Nothing is written yet.
5. Press **Apply**. The editor first saves a backup of the character, then writes everything in one go.

To undo, restore a backup from the **Backups** tab, or from the launcher's Co-op page › Restore. Backups go to the `backups` folder of your XI: Forever Offline folder, in the launcher's own format. The launcher's backups leave out the delivery box, so when a change touches it, the editor also saves the box in a `.delivery.json` file beside the backup. Restoring from the editor's Backups tab puts the box back too; the launcher's Restore doesn't.

## Kenny Wong's changes

This copy is NaturalGhast's editor plus Kenny Wong's own changes, shown as **v2.0.10 by NaturalGhast + v0.16.0 by Kenny Wong** (on the page, in the window title and in the in-game window). Upstream's version stays as upstream writes it; the own changes count on their own line, 0.x.y, kept in `xifedit/own.py`. The server module and the add-on have a version each (`OWN_VERSION` in their file), which goes up only when that file changes. They were numbered 2.1.0 to 2.10.0 before, so 2.N.x then is 0.N.x now. Upstream's releases come in by merging them with git: the update bar never installs upstream's download over this copy.

**v0.16.0**
- **Give items while you play.** On the Items & Gil tab, **Add** now puts the item in the game at once while you play, as removals and moves do (a "Playing: Add gives at once" pill says so), instead of lining up under Pending changes. It goes into the bag you picked, from anywhere, and a stackable item joins the stack you had. With the world stopped it lines up under Pending changes as before. Mail to the delivery box still waits for Apply. Needs the in-game editor's server half 0.15.0 (**Restart map server** once).

**v0.15.0**
- **Add more of an item from the Bags tab.** Point at an item and press **+**: it asks how many, at first enough to fill its stack, and adds them to that bag. With the world stopped it lines up under Pending changes as a Give, which tops up the stacks in that bag first; press Apply. While you play it happens in the game at once, from anywhere (the Mog Safe too): the in-game editor's server half (own 0.15.0) gives it with the same checks as in the game and moves it to the bag, then the in-game add-on stacks the bag so it joins the stack you had. The new server half needs **Restart map server** (between games) once. Rare items have no +.

**v0.14.0**
- **Stack a bag.** A bag with part stacks of the same item shows a **Stack** button at its top, with how many slots it frees. It merges them as the game's own Sort does: each part stack, from the first slot on, fills up from the ones after it. Worn items, items in the bazaar and signed stacks are left alone. With the world stopped it is written at once (no Apply, no backup: nothing is taken away). While you play, the in-game add-on (own 0.14.0) sends the game's own Sort request for that bag, so the world does the merging, from anywhere; the add-on's Bags tab has the same button. The world ignores a second Sort of a bag within a second, so the add-on never sends one bag twice within 2 seconds.

**v0.13.5**
- **Auto drop asks no more.** "Auto drop picked" and dragging items onto the Auto-drop list add them at once, without a yes/no window. The list opens beside the bag, where ✕ takes an item off again.

**v0.13.4**
- **The Bags tab notices PLAY.** When the world started after a character was opened, the header said "World running" but the Bags tab kept "World stopped" until the page was reloaded. The open character is now read again when the world starts as well as when it stops.

**v0.13.3**
- **A STOP and PLAY in the launcher brings in a newer server module.** While the editor is open, it looks every 2 seconds whether the map server is stopped, and if the world's copy of the server module is older than the editor's, it puts the new one in. Before, only the editor's **Restart map server** button did, so a restart from the launcher loaded the old module again and the editor kept asking.
- **Restart map server no longer touches the world while you play.** When it answers "quit the game first" (or no launcher answers), it now leaves the server's files alone. Before, it copied the new module into the running map server, which re-runs a module whose file changes.

**v0.13.2**
- **Works with a server that keeps its spells in `data/spells.yaml`.** Newer servers moved the spell list out of `sql/spell_list.sql` and the database. The editor, the server module and the add-on now read the new file, with the changes the world's era modules make to it (Reraise at WHM 33, for example). On an older server they read the old table as before.

**v0.13.1**
- The second pane of the Bags tab has tabs instead of a drop-down: every bag, then the **Auto-drop list**. Items can be dropped on them too. With one bag shown, the list's tab is beside the bags' tabs at the top.

**v0.13.0**
- **The auto-drop list opens beside the bag.** The **Auto-drop list** tab, next to the bags' tabs, shows the list as the second pane, where the Mog Safe is at first; **✕ Close** (or the tab again) brings the second bag back. Each item shows how many you still have and in which bags. Drag items onto the pane or its tab to put them on the list, or use **Auto drop picked** as before. It replaces the strip above the bags.

**v0.12.2**
- Fixed: after **Restart editor** the page stayed on "Restarting the editor…" although the new copy was running. It waited for the version in a form the page no longer showed; now it reloads by itself.

**v0.12.1**
- **The editor, the server module and the add-on have a version each.** An editor update no longer asks for a map server restart when the server module didn't change. The **In-game add-on** tab shows which server module and add-on this editor supports, and which one needs an update; the bar at the top and the in-game window only speak up when a part is older than what is needed.

**v0.12.0**
- **Auto drop.** Pick items on the Bags tab and press **Auto drop picked**: from then on every one of them is thrown away by itself as soon as it is in the Inventory, the ones there now too. The **Auto-drop list** above the bags shows what is on it; ✕ takes an item off, and the box switches the whole list off without losing it. Each character has its own list, and it can be changed with the world stopped or running.
- The in-game add-on does the dropping while you play, with the request the game's own menu sends, so things go to the Recycle Bin (which keeps the last 10) where the world has one. It needs the add-on 0.12.0 loaded (In-game add-on tab › Update, then `/addon reload xifedit`); the world needs no restart for it. It leaves alone what is worn or in the bazaar, other bags, gil and linkshells, and waits while you zone or watch an event. An item moved from another bag into the Inventory goes too while it is on the list.

**v0.11.2**
- The page reads the characters again by itself when the database comes back or the world stops (for example after a server restart elsewhere), instead of only updating the status line until you reload.

**v0.11.1**
- The tests find a real server folder only through `XIF_SERVER`; a code comment names no particular server.

**v0.11.0**
- **Upstream's 2.0.1 to 2.0.6 merged in:** assaults cleared, `query fame` in every area, mission jumps that hand out the missions' key items, a world whose co-op was never switched on counts as private, the world folder found through `server_dir`, loading time limits and `editor.log`, runic portals also called staging points. Their notes are at the top of this page.
- **Own version line:** the version reads "v2.0.6 by NaturalGhast + v0.11.0 by Kenny Wong". The editor, the two Lua halves and the world's heartbeat compare both parts ("2.0.6+0.11.0"), so either one changing asks for an update or a restart. A server half from before the split that says 2.9.0 counts as 0.9.0 (moving items needs 0.9.0 or later).

**v0.10.0**
- **Japanese now means Japanese game names, with English menus.** The **日本語** setting keeps every game name Japanese, read from your FFXI client: jobs, items, spells, key items, titles, quests, missions, merits, places, bags, skills, crafts and the auction house's categories. Buttons, tabs, hints and messages stay in English (for example "Spell 'ケアル' learned."). The in-game window does the same. Item search still finds Japanese names in hiragana or katakana.

**v0.9.0**
- **Move items between bags by dragging.** The Bags tab shows two bags side by side (the Inventory and the Mog Safe at first; the right one has its own bag menu, a tab click changes the left one). Drag an item onto the other bag, or onto any bag's tab at the top, and it moves to that bag's first free slot, as in the game's own menu. Drag one of several picked items and they all go. **Move picked to…** does the same from the keyboard. Equipped items stay put. With the world stopped the move is written at once (no Apply, no backup: nothing is taken away, and dragging it back undoes it). While you play it happens in the game at once, from anywhere, the Mog Safe and Locker too: this needs the in-game editor's server half 0.9.0 or later (**Restart map server** on the bar at the top) and a map server that offers `XifoMoveItem` to Lua; without it, STOP the world and move items then. **Two bags side by side** turns the second bag off. Dragging a box over items still picks them.

**v0.8.0**
- **Click an item to keep its window open.** The item window stays where it is (pointing at other items leaves it alone), shows every use, and its names are links: the item, the NMs, quests, missions, battlefields and NPCs open their wiki page in your browser (BG Wiki; on the Japanese page, Japanese names go to FF11用語辞典). ×, Esc or a click elsewhere closes it; clicking the item again does too. On the Bags tab a plain click no longer picks: tick the item's box, Ctrl+click it, Shift+click, drag a box or use Space to pick.

**v0.7.0**
- **What each item is for.** The item window (point at an item on the Bags tab or in the item browser) has a **Used for** list, read from your world's own scripts and database: the ??? it is traded to for an NM and which NM appears ("Pops Deviator at ??? (Promyvion-Vahzl)"), the battlefields it opens (orbs, chips), the quests and missions that take it, the crafts it goes into (each craft's level range, how many recipes and a few of what it makes), what desynthesis gives, crystals, the guild that takes it for guild points (from which rank, how many points), and other NPCs that take it in a trade (seals at Shami, a pickaxe at mining points, thief's tools at chests). Only real trades count: an item a script merely gives as a reward isn't listed. NM and NPC names are in English on the Japanese page.

**v0.6.0**
- **Picking on the Bags tab:** drag a box over items to pick them (start on a picked item to unpick); a box on each group's header picks the whole group; the keyboard moves through the bag (Up/Down down the list, Left/Right across the columns), Space picks, Shift+arrow picks on the way, Ctrl+A picks the bag, Esc clears, Delete removes the picked items. The item window follows the keyboard too.
- The remove buttons are bigger and right above the items: a row with **All**, the count, **Remove N picked** and **Clear**; each item's own remove button is bigger.

**v0.5.3**
- Fixed: with several stacks of one item, removing one in the game could take from another stack of it (the server's `delItem` takes from the first stack it finds), and removing the next one then failed. Removals now take the stack in the slot you picked (`delItemAt`). Needs the server half 0.5.3 in the world: **Restart map server** on the bar (between games), or STOP and PLAY.

**v0.5.2**
- The Bags tab no longer leaves a scroll bar: the help moved into a **?** beside the sort buttons, the header stays on one line, the tab list is more compact on short windows, and the tiles fit the room really left (up to 64 px tall on big screens). While the world runs the tab looks again every 15 seconds, so it switches to removing at once as soon as the world is ready. The restart bar follows the page's language.

**v0.5.1**
- Fixed: removing an item from the bags in the game (the in-game editor, and the Bags tab while you play) was always refused as "no longer in that slot", and shrinking a bag could say slots were full. The server half read the main hand's gear instead of the bag's slot. Needs the server half 0.5.1 in the world: **Restart map server** on the bar at the top (between games), or STOP and PLAY.

**v0.5.0**
- **Restart buttons when something runs old code.** A bar at the top offers **Restart editor** when the editor's files on this PC are newer than the copy running (it starts again on them in a few seconds and the page reloads; pending changes stay), and **Restart map server** when the world runs an older server half of the in-game editor than this editor carries (it puts the new one in, then asks the XI Forever launcher to restart the map server, the way the World monitor's Server tab does). The launcher restarts it between games only: while you're in the game, quit first (the map server stays up), or STOP and PLAY. **Later** hides a bar until the page is opened again.
- **Bigger tiles on bigger screens.** The Bags tab picks the largest tiles (and text and icons) that still show every item of the bag on one screen.
- **Grouped by the sort.** Sorted by type, the bag is grouped by the auction house's top menus (Weapons, Armor, Materials…) with each item's own menu, level and jobs; by time got, by day (Today, Yesterday, a date, Before tracking); by level, in steps of ten. Click a group's header to pick the whole group.

**v0.4.0**
- **Bags is its own tab**, one bag at a time, with every item of the bag on one screen (up to 80): compact tiles, as many columns as the window needs. The Pending changes column steps aside on this tab while nothing is queued.
- **Remove items while you play.** With the world running and the character logged in, removals happen in the game at once (within about 3 seconds), after a yes and a backup. This needs the in-game editor's server half 0.4.0 (In-game add-on tab › Update, then STOP and PLAY the world once). The server takes the request from the editor through a file in its own `log` folder and removes the item the same way the in-game editor does, with the same checks (equipped items are refused). With the world stopped, removals queue up as before. While playing, the tab refreshes every 15 seconds.

**v0.3.0**
- **Bags show items the way the game does.** Each item has its icon from the game, and pointing at an item shows what the game's item window shows: slot, races, its text (stats for gear), level and jobs, plus where it is and whether it's equipped.
- **Pick several items and remove them together.** Click items (Shift+click picks every item in between), or tick **all** for a bag, then **Remove picked**.
- **Sort the bags** by bag order, name, when the item was got, type (the auction house's categories), level or quantity. Click again to reverse.
- **When you got each item.** The world doesn't record it, so the editor watches the players' bags once a minute while it runs and notes when each new item turns up (it follows items moved to another slot or bag). Items that were already there when it started watching say "before tracking".
- Fixed: some gear had a blank Japanese name (Fighter's Torque, Onion Cap…).
- Fixed: a second copy of the editor no longer shares port 8770 with the first; it says the port is in use.

**v0.2.0**
- **The in-game editor in Japanese too.** `/xifedit lang ja` or the 日本語 button in its window; it starts in the language you chose in the app. Game names come from your client, and the window uses a Japanese font from Windows (Meiryo, Yu Gothic or MS Gothic). See [In the game](ingame/README.md#japanese).

**v0.1.0**
- **Japanese (日本語).** Switch the whole editor to Japanese with the buttons at the top. Game names (jobs, items, spells, key items, titles, quests, missions, merits, places) are the Japanese game's own, read from your FFXI client; quests and key items also show the client's Japanese summary when you point at them. Item search finds Japanese names in hiragana or katakana. See [日本語版](README.ja.md).

## Language

The **English / 日本語** buttons at the top switch the language of the game's names; the editor remembers the choice. The first time, it follows Windows' display language.

On the Japanese setting, game names (jobs, items, spells, key items, titles, quests, missions, merits, places, bags, skills, crafts, nations, the auction house's categories) are the Japanese game's own; quests and key items also show the client's Japanese summary when you point at them. The editor's own wording (buttons, tabs, hints, messages) stays in English. Game names come from the FFXI client in your XI: Forever Offline folder (the launcher's `ffxi_client_dir`): the client carries every name in both languages, so nothing from the game is copied into the editor. A name the client doesn't have stays in English. Without the client, game names stay in English.

The in-game add-on works the same way: see [its README](ingame/README.md#japanese).

## What you can change

| Tab | What |
|---|---|
| Identity | Name, race and gender, face (picked from the character creation portraits), size. Allegiance (nation). Send the character back to its home point. |
| Jobs | Level of every job, unlocking and locking jobs, main and support job. |
| Feature Unlocks | Level cap and Limit Breaks, support jobs, Gobbiebag, Mog Locker, Mog Sack, Mog House exits, outpost warps, runic portals (staging points), Home Point and Survival Guide warps, automaton attachments, assaults cleared. |
| Spells | Single spells, or every spell the levels allow, for all jobs or for one job. |
| Skills | Combat and magic skills up to what the character's jobs allow, one by one or all at once. Quest weapon skills. Craft levels and guild ranks. |
| Missions | How far the nation's story, Rise of the Zilart and Treasures of Aht Urhgan are done, with the nation rank, titles and key items they give. |
| Merits | Merit upgrades and unspent merit points. |
| Items & Points | Give items to any bag from an item browser: the auction house's categories (gear it doesn't sell is filed by its weapon skill or slot), search by name, filters for job, level, Rare, Ex and what can be given, sorted by name or level. Set gil. The delivery box: see what waits there, take things out, or send items and gil by mail. Conquest points, Imperial Standing, assault points, Zeni and guild points. |
| Bags | Two bags side by side (or one), every item on one screen, with its game icon and item window; sorted by bag order, name, time got, type, level or quantity. Drag items between bags to move them, at once. **+** adds more of an item. **Stack** merges a bag's part stacks, as the game's Sort does. Remove items one by one or several at once: queued while the world is stopped, at once in the game while you play. Items on the auto-drop list are thrown away by themselves. |
| Fame | San d'Oria, Bastok, Windurst and Norg fame levels. |
| Quests | Any quest of the world's era: not started, in progress or complete. |
| Key Items, Titles | Give or take key items, sorted into categories (maps, claim slips, each mission and quest line…). Earn titles and choose the one shown. |
| In-game add-on | Install, update or remove the in-game editor (see [In the game](#in-the-game)). |

**Never edited:** stats (HP, MP, STR…), which the server works out from race, jobs, levels, merits and gear; and Chains of Promathia missions, which keep their progress in steps inside each mission.

## How it keeps characters valid

**It adds the steps a change needs, shown as "auto" lines.** For example, unlocking Paladin also:
- flags A Knight's Test complete;
- gives the gesture key item and the title.

And raising a job past the level cap does the Limit Break quests on the way.

**Changes put themselves in order.** Changes are written top to bottom, and one that needs another first moves below it by itself. Queue "Unlock PLD" and then "WAR → 30": the list reorders to WAR first, with a note saying why.

**Requirements can be bypassed, one by one.** Some checks are the game's own requirements, things it wants before you may do something. The server stores only the result and never checks them again, so each one can be bypassed. A change that hits one shows a **Bypass this requirement** button; a bypassed one shows **Undo**. The requirements are:
- an advanced job needs another job at 30;
- support jobs need a job at 18;
- each Limit Break needs a job at the old cap;
- a single spell needs a job at its learn level;
- a Rare item can be held only once;
- each Gobbiebag part needs a Jeuno fame level;
- the Mog Sack grows only up to the inventory's size;
- automaton attachments need the Puppetmaster job unlocked;
- merits need a job at the level cap;
- allegiance changes only with no nation mission under way.

**Hard limits are never bypassed:**
- the world's era (only its expansions, jobs and quests) and its level cap;
- skill caps: a skill goes no higher than the best cap among the character's jobs at their levels; crafts stop at 100 (Veteran);
- merit caps: each merit's own maximum, the upgrades a category shares, and `MAX_MERIT_POINTS` unspent;
- only the character's own nation's missions;
- bag room, and bags never shrink below an item they hold;
- currencies, linkshells, and gear above the level cap can't be given;
- name rules: 3–15 letters, unique in the world;
- the main job and the starting jobs can't be locked.

**It refuses to edit:**
- while the world runs;
- a character away visiting another world (co-op), or a visitor from one;
- bot players' characters, which aren't even listed.

A hardcore character can be edited, with a warning.

<details>
<summary>The rules in detail</summary>

| Area | Rules |
|---|---|
| Era | Only the world's era, from its `server\settings\main.lua` (for example RotZ, CoP, ToAU: jobs WAR–PUP, level cap `MAX_LEVEL` 75). |
| Job levels | 1 to the cap. Raising a level past the character's level cap does the Limit Break quests for it: In Defiant Challenge → … → Shattering Stars, or the BLU/COR/PUP quest. Lowering the cap lowers jobs above it and unflags those quests. Experience inside the level resets to 0. |
| Unlocking jobs | Flags the job's unlock quest complete and gives its gesture key item and title (SMN also gets Carbuncle). An advanced job needs another job at `ADVANCED_JOB_LEVEL` (30). Locking does the reverse. |
| Support jobs | Unlocking flags Elder Memories (The Old Lady for Windurst) and needs a job at `SUBJOB_QUEST_LEVEL` (18). The support level follows `SUBJOB_RATIO`. |
| Gear | After any change, gear the main job or level can no longer wear is taken off, as the server would do. |
| Spells | A single spell needs a job at the level that learns it. "Learn all" adds every era spell the levels allow, for every job, the main job, main and support, or one chosen job. Avatars (quest and fight spells) are left out unless ticked. Trusts only in eras that have them. |
| Items | Stacks fill up to the item's stack size. A Rare item can be held only once. Rechargeable items start with full charges. Gil (0–999,999,999) lives in the inventory only. |
| Fame | Set by fame level 1–9, using the server's own table (`scripts\data\fame.lua`). Jeuno and Selbina/Rabao follow from the three nations, as the server works them out. |
| Quests | Quests that unlock something stay in step with it: job unlocks, Limit Breaks, support jobs, Mog House exits. A quest's progress is cleared when its flag changes. Other quest rewards (items, gil, fame) are not given. |
| Key items, titles | Key items are given as already seen. Categories come from the scripts that use each one (a mission, a quest line, a zone's events) or its kind (maps, claim slips, gestures…). Key items of later expansions are hidden unless shown. |
| Skills | Each job's rank in a skill (A+ … G) and the cap per rank and level come from the world's `server\data\skills.yaml`, with the era module's changes (`server\modules\era\data\skills.yaml`: the ranks from before the 2014–2015 updates). A skill goes up to the highest cap among the character's jobs at their current levels, as skill gained on one job stays. "Every skill to its cap" runs after the level changes in the same batch and only raises. The automaton's skills are left out. |
| Crafts | Fishing and the eight crafts, 0–100. The guild rank goes with the level (Amateur up to 10 … Veteran 91–100), as the guild tests would have given it. Crafts above `CRAFT_COMMON_CAP` share `CRAFT_SPECIALIZATION_POINTS` (`server\settings\map.lua`). Expert (110) needs a later mini-quest and is left out. |
| Weapon skills | The quest weapon skills (Steel Cyclone, Mercy Stroke…). Learning one flags its quest complete; flagging the quest does the same the other way. |
| Missions | Done in order from the first: the missions are flagged complete, their progress variables cleared, and the next one becomes current (a nation's next mission is taken from a gate guard). The nation rank is the highest the done missions give, rank points reset. Titles are given, and so are the key items the missions hand out, less the ones a done mission uses up (as the world's own `!skipmissions` does): Treasures of Aht Urhgan's mercenary badge, for one, which Runic Portals and Assault need. Gil is not given, and missions marked not done keep their key items. |
| Merits | Each merit up to its own maximum and its category's shared one, from the world's `server\data\merits.yaml` with the era module's changes. Merits of jobs outside the era are left out. The merit points upgrades cost aren't taken. |
| Points | 0 to 9,999,999 each, only those of the era's expansions. |
| Delivery box | Items and gil sent to the incoming box arrive as mail from a name you choose, in stacks, the way the launcher sends them; the server numbers them and the box shows 8 at a time. The Rare rule counts what waits in the box. **Collect** takes a delivery out the way the game does: into the Inventory (gil into the gil), keeping its charges. **Remove** deletes it. Both also work on every delivery at once (**Collect all**, **Remove all**) or on the ones you tick; what doesn't fit in the Inventory, or a second Rare item, stays in the box. What the character sent is shown only. While the box is full, the server numbers each new delivery one higher than the last, and it reads those numbers only up to 255: past that, taking anything out fails in the game with "You can only hold one item of that type". Whenever it changes the box, the editor numbers what waits from 8 again; **Repair numbering** does just that, and **Collect gil** turns the waiting gil (auction sales) into the character's gil. Sending stops where the numbers would pass 255, and restoring a backup numbers what waits from 8 too. |
| Allegiance | The game charges gil for a change of allegiance at rank 1–3; that isn't charged here. Rank points reset and Expeditionary Force insignias are taken, as the game does. |
| Send home | Moves the character to its home point, as returning home after a KO would. Useful when it is stuck. |
| Warps | Home Points and Survival Guides of the era, registered one by one or all at once. |
| Automaton | Attachments are unlocked or locked; the automaton's frames and heads are left alone. (ToAU) |
| Name, race, looks | Race decides gender. Faces 1A–8B, size S/M/L. A backup only restores under the name it was made with: to undo a rename with a backup, rename back first. |
| Gobbiebag | Parts I–X: the quests are flagged and the inventory and satchel grow 5 slots per part, never below the world's `START_INVENTORY`. |
| Mog Locker | Never opened, lease run out, or leased for a number of days or for good, Al Zahbi only or all areas. Opening it gives 30 slots. (ToAU) |
| Mog Sack | Not bought, or 30–80 slots. The 9,980 gil it costs in the game isn't charged. |
| Outposts, runic portals | Outpost warps of the character's nation; the six runic portals (ToAU), the staging points the Runic Portal in Whitegate takes you to. Using them still needs what the game asks: the region in allied hands for an outpost; for a staging point, assault orders, a Runic Portal Use Permit or 200 Imperial Standing (free with the Captain badge). |

</details>

## Options

The app finds the XI: Forever Offline folder itself, trying in this order:
- `--kit <folder>`;
- the folder chosen last time;
- the folder the app sits in, or one above it;
- `XIForeverOffline` at the top of any drive.

If none fits, it asks for the folder once.

Other options: `--db-port <port>` and `--backup-dir <folder>`.

The app keeps its settings and a log in `%LOCALAPPDATA%\XIForeverCharEditor`.

## In the game

The editor also runs as a window inside the game: an Ashita add-on and a small server module, in [`ingame/`](ingame/README.md). It has the desktop app's tabs and rules, as far as the server can change them while you play. It works only on your own XI: Forever Offline world on this PC, never over a network connection. The [in-game README](ingame/README.md) shows every tab.

**What stays in the desktop app.** Some changes can't be made while the character is logged in, so only the app does them: name, race, face and size; levels of jobs other than the current one, and locking a job; single merit upgrades; the delivery box row by row and mailing gil; closing warps and locking attachments; undoing a quest that unlocked a job; sending a character home; and backups. The in-game editor lists these in its own **Desktop app only** tab; the [in-game README](ingame/README.md#what-only-the-desktop-app-does) says why for each.

![The in-game editor: the Jobs tab, with changes waiting in Pending changes](docs/ingame/01-jobs-and-pending-changes.png)

**Installing it with the app** (one button):
1. Open the app's **In-game add-on** tab. It shows what's installed and the version the app carries.
2. Press **Install the add-on** (**Update to v…** when an older one is there). Leave **Load it with the game** ticked so the add-on starts with the game.
3. Restart the world so it loads the server half: **STOP** in the launcher, then **PLAY**.
4. In the game, type `/xifedit`. (If the game was already open, type `/addon load xifedit` first, or `/addon reload xifedit` after an update.)

The button copies two things into your XI: Forever Offline folder: `server\modules\custom\late\xifedit.lua` and the `Ashita\addons\xifedit` folder. "Load it with the game" adds one line, `/addon load xifedit`, to the launcher's Ashita startup script (`Ashita\scripts\xiforever.txt`); the launcher's Addons tab then shows the add-on as on, and can turn it off. **Remove** takes all of it out again. Nothing else is changed.

When the app updates itself, it brings the new in-game files too: open the **In-game add-on** tab and press **Update**. If the add-on and the world's half differ, the add-on's header says so ("World has v…: restart the world").

**Installing it by hand** is described in the [in-game README](ingame/README.md#install-by-hand).

## For developers

The editor is Python. A small server bound to 127.0.0.1 serves a page and a JSON API, and the desktop app shows that page in its own window (pywebview).

**Running from source** (Python 3.13):

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install pymysql pywebview pyinstaller
.venv\Scripts\pythonw.exe run_app.py
```

`run_editor.py` (or `run_editor.bat`) runs it as a page in your browser instead, at http://127.0.0.1:8770/. Its options are `--kit`, `--port`, `--db-port`, `--backup-dir` and `--no-browser`.

**Building the app.** This writes `build\dist\XIForeverCharEditor\` and the zip to share, `build\XIForeverCharEditor-<version>.zip`:

```powershell
powershell -File packaging\build.ps1
```

The version is `__version__` in `xifedit\__init__.py`, and also in `packaging\version_info.txt`, `ingame\server\xifedit.lua` (`VERSION`) and `ingame\addon\xifedit\xifedit.lua` (`addon.version`): the app and the in-game editor share one number.

**Testing.** The tests run against a **throwaway copy** of the world's database on port 3317, never the real one:

```powershell
powershell -File tests\start_test_db.ps1          # -Fresh re-copies the database files (world stopped)
.venv\Scripts\python.exe -m unittest tests.test_editor -v
```

`tests.test_i18n` and `tests.test_app_parts` need no database (`test_i18n` also checks names in the real client when the kit's `config.json` points at one).

Before each test, they restore the copy's first character to `_testdb\baseline-<Name>.zip` (when there is one).

The in-game editor's tests need no database: they run its Lua files in LuaJIT through the `lupa` package. Nor do the tests of the item browser's filing and of the installer, which installs into a made-up folder in a temp directory.

```powershell
.venv\Scripts\python.exe -m pip install lupa
.venv\Scripts\python.exe -m unittest tests.test_ingame tests.test_app_parts -v
```

**Files**
- `xifedit\rules.py`: game rules read from the world's `server\settings` and `server\scripts` (quest, key item and title enums, fame table, era switches).
- `xifedit\character.py`: loads a character, applies changes with their prerequisites, writes only what changed.
- `xifedit\db.py`: the database login (from the launcher's `config.json`), safety checks, starting and stopping the database, backups (with the launcher's own code).
- `xifedit\service.py`, `xifedit\server.py`, `xifedit\static\`: the page and its JSON API. Requests that change things need the page's own token.
- `xifedit\i18n.py`: the language of game names. The editor's own wording is English; on the Japanese setting the game's names come from `xifedit\clientnames.py`, which reads the client's string tables (`d_msg`) and item files, and a few fixed lists of game terms (bags, nations, skills, crafts, the auction house's categories) are in `i18n.py`.
- `xifedit\own.py`: this copy's own version line (0.x.y by Kenny Wong) on top of upstream's `__version__`, and the comparison of the two Lua halves' versions with the ones the editor needs.
- `xifedit\restarts.py`: the Restart editor / Restart map server bar (asks the launcher through its `logs` folder).
- `xifedit\live.py`: removals and moves while the world runs, handed to the in-game editor's server half through files in the server's `log` folder.
- `xifedit\stacking.py`: the Stack button: the merge as the game's Sort does it (world stopped), and the request file the in-game add-on takes while you play (`Ashita\config\addons\xifedit\stack-<charid>.txt`).
- `xifedit\autodrop.py`: each character's auto-drop list, kept in the in-game add-on's settings folder (`Ashita\config\addons\xifedit\autodrop.txt`), where the add-on reads it.
- `xifedit\itemart.py`: item icons and the item window's text, read from the client's item files.
- `xifedit\itemtimes.py`: when items came into the bags, noted while the editor runs (`%LOCALAPPDATA%\XIForeverCharEditor\item-times-<world>.json`).
- `xifedit\ingame.py`: the In-game add-on tab's installer (copies the two files, adds or takes out the startup line).
- `ingame\`: the in-game editor itself, its server module and Ashita add-on (the build bundles both).
- `xifedit\desktop.py`, `run_app.py`: the desktop window, on a free port whose token only that window knows.
- `packaging\`: the PyInstaller recipe and build script.
- `tests\`: the tests.

<!-- web-only -->
## Support

The XI Forever Character Editor is free and always will be. If it's saved you some time and you'd like to
support its development, you can buy me a coffee on [Ko-fi](https://ko-fi.com/naturalghast).
<!-- /web-only -->

## License

MIT: see [LICENSE](LICENSE).
