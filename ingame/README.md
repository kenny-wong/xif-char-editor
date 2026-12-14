# XI Forever Character Editor, in the game

The character editor as a window inside the game, for **XI: Forever Offline only, on your own world on this PC**. Version 2.0.8 has the desktop app's editing, tab for tab, as far as the server can change it while you play ([what it can't do](#what-only-the-desktop-app-does)). It comes with the desktop app, whose **In-game add-on** tab installs it with one button: see [Install](#install).

![The in-game editor: the Jobs tab, with changes waiting in Pending changes](../docs/ingame/01-jobs-and-pending-changes.png)

- **Jobs:** the level of the job you are on, the level cap in the world's steps (with its Limit Break quests), unlocking jobs and support jobs, and changing main and support job.
- **Items & Gil:** gil, and an item browser with the auction house's categories, filters (name, job, level, Rare, Ex) and sorting. Items go into the inventory or any open bag, or to your **delivery box** as mail from a sender you name.
- **Bags:** what each bag holds, removing items, **Stack** (merges part stacks of the same item, as the game's Sort does) and **Collect all** for the delivery box.
- **Auto drop:** the add-on throws away the items on the character's auto-drop list, which the desktop app's Bags tab keeps. It works with the window closed too.
- **Stack from the desktop app:** the desktop app's Stack button reaches the game through the add-on, which sends the game's own Sort request for that bag. It works with the window closed too.
- **Spells:** learn or forget spells of the world's era, one at a time or all a job can learn.
- **Skills:** combat and magic skills up to the cap of your job and level, crafts with their ranks and the world's specialization rule, and the weapon skills quests teach.
- **Quests:** every quest log of the era, set to not started, active or complete (a quest that unlocks a job, support jobs or a level cap does that too).
- **Nation & missions:** allegiance, the missions done in each log (with their titles and nation rank), and fame.
- **Key items & titles:** give or take key items; earn titles and pick the one shown.
- **Points & unlocks:** conquest points and the other point balances, unspent merit points, the Gobbiebag, Mog Sack and Mog Locker, and warps (outposts, runic portals for the staging points, Home Points, Survival Guides), automaton attachments and assaults cleared.
- **Desktop app only:** a list of what the in-game editor can't do, inside the game itself (see [below](#what-only-the-desktop-app-does)).

The window is laid out like the desktop app: tabs on the left, the tab in the middle, and **Pending changes** on the right. Edits wait there until you press Apply; then they go to the server one at a time, top to bottom. The server checks each one again before it changes anything, with the desktop app's rules, and an error stops the rest so you can fix it or take it off. When a change breaks a game rule that the desktop app lets you bypass (a second Rare item, a job unlocked without its quest...), it waits with a **Bypass** button. Level edits are refused in a fight and while your level is synced or restricted.

The window reads the world's own lists from the `server` folder next to Ashita (items, spells, quests, key items, titles), so names match the world you play.

## Japanese

The window can show the game's names in Japanese: press **日本語** in its header, or type `/xifedit lang ja` (`/xifedit lang en` goes back). It remembers the choice; the first time, it follows the language picked in the desktop app.

- Game names (items, spells, key items, titles, quests, missions, weapon skills, places, jobs, nations) are the Japanese game's own, read from your client through Ashita. A name the client doesn't have stays in English.
- The window's own wording and the world's answers stay in English, with the game names in them in Japanese.
- The window draws Japanese with a font from Windows (Meiryo, else Yu Gothic, else MS Gothic). Ashita's own font has no Japanese, so without one of these Japanese can't be picked.

## What only the desktop app does

Some changes can't be made while the character is logged in, so the in-game editor leaves them to the [desktop app](../README.md). Make these with the character logged out, and with the world stopped (STOP in the launcher), since the app doesn't write while the world runs:

| What | Why, and what to do instead |
|---|---|
| Name, race, face and size | The game reads them only when the character logs in. |
| Levels of jobs other than the one you're on, and locking a job again | The server changes only the level of your current job. Change jobs at your Mog House to set another job's level in the game. |
| Single merit upgrades | In the game, set unspent merit points under **Points & unlocks** and spend them at a moogle. |
| The delivery box row by row (collecting or removing one delivery), mailing gil, repairing the box's numbering | In the game, **Collect all** (Bags) and mailing items (Items & Gil) work. |
| Closing warps (outposts, runic portals, Home Points, Survival Guides) locking automaton attachments, and un-clearing assaults | The game opens them only; taking them back is the app's. |
| Setting a quest that unlocked a job or support jobs back to not done | That would lock the job again. |
| Sending the character to its home point | It's for a character stuck where it can't move. In the game, warp home the usual way. |
| Backups and restoring them | The app saves one before every Apply. The in-game editor makes no backups, so back up with the app (or the launcher) before big changes. |

While you play, the in-game editor also refuses level and level cap changes in a fight, or while your level is synced or restricted. Chains of Promathia missions and character stats (HP, MP, STR...) aren't edited by either one.

## Screenshots

**Items & Gil:** the item browser, here mailing a sword to the delivery box.

![The item browser filtered to swords, sending to the delivery box](../docs/ingame/02-item-browser.png)

**Bags:** what each bag holds, and Collect all for the delivery box.

![The Bags tab with the delivery box card](../docs/ingame/03-bags-and-delivery-box.png)

**Spells:** the world's spells by type and job.

![The Spells tab filtered to White Magic, with two spells queued](../docs/ingame/04-spells.png)

**Skills:** combat and magic skills, and crafts with their guild ranks.

![The Skills tab showing the crafts, with craft levels queued](../docs/ingame/05-skills-and-crafts.png)

**Quests:** every quest log of the era.

![The Quests tab, San d'Oria log](../docs/ingame/06-quests.png)

**Nation & missions:** allegiance, fame and how far each mission line is done.

![The Nation & missions tab, Bastok missions](../docs/ingame/07-nation-and-missions.png)

**Key items & titles:**

![The Key items tab searched for job gestures](../docs/ingame/08-key-items.png)

**Points & unlocks:** point balances, merit points, bags, and warps.

![The Points & unlocks tab with point changes queued](../docs/ingame/09-points-and-unlocks.png)

![The warps section: outposts, runic portals and Home Points](../docs/ingame/10-warps.png)

**A requirement the game enforces:** the change waits with a Bypass button.

![A level cap change refused until a job reaches the old cap, with its Bypass button](../docs/ingame/11-requirement-bypass.png)

## Only your own world, on this PC

The in-game editor never works over a network connection. It checks that twice, and both checks must pass:

- **The add-on** reads the address the game was started for (`--server` in the launcher's boot settings). Unless that address is this PC (`127.0.0.1`, `localhost`), the add-on sends the server nothing at all, and its window only says it isn't available there.
- **The server module** answers nothing but a refusal when:
  - the server is **not an XI: Forever Offline world started by its launcher**. The launcher writes `coop_config.lua` every time it starts the world, and the world loads its co-op script. Any other server has neither, so it is refused;
  - the character is a **co-op visitor** from another world;
  - the world is **hosting co-op**, open to other PCs. With hosting off, the launcher points the whole world at `127.0.0.1`, so only a game on this PC can play in it.

## Install

The in-game editor has two halves, and both are needed:
- **the server module** `server/xifedit.lua`, which the world loads when it starts and which makes the changes;
- **the Ashita add-on** `addon/xifedit/xifedit.lua`, the window you see in the game.

Each has its own version, which goes up only when that half changes. The desktop app's **In-game add-on** tab shows which versions it supports and whether one needs an update. When the world's half is older than the add-on needs, the add-on's header says "World has v…, needs v…: restart the world".

### With the desktop app (one button)

1. Download the [XI Forever Character Editor](../README.md#download) 2.0.8 or later and start it.
2. Open its **In-game add-on** tab. It shows what's installed and the version the app carries.
3. Press **Install the add-on** (or **Update to v…**). Leave **Load it with the game** ticked to have the add-on start with the game.
4. Restart the world so it loads the server half: **STOP** in the launcher, then **PLAY**.
5. In the game, type `/xifedit`. If the game was already open when you installed, type `/addon load xifedit` first (or `/addon reload xifedit` after an update).

The button puts the two files where the manual steps below do, and with **Load it with the game** adds the line `/addon load xifedit` to the launcher's Ashita startup script. **Remove** on the same tab takes all of it out again.

### Install by hand

1. Get the files: the `ingame` folder of this repository (or of the source zip on the [Releases page](../../../releases/latest)). The desktop app's own zip carries them too, in `_internal\ingame`.
2. **STOP** the world in the XI: Forever Offline launcher.
3. Server half: copy `server/xifedit.lua` to `<XI Forever Offline>\server\modules\custom\late\xifedit.lua`. Every file in that folder loads, so `init.txt` needs no change.
4. Add-on: copy the `addon/xifedit` folder to `<XI Forever Offline>\Ashita\addons\xifedit`.
5. To have the add-on load with the game, either turn it on in the launcher's **Addons** tab, or add this line at the end of `<XI Forever Offline>\Ashita\scripts\xiforever.txt`:

   ```
   /addon load xifedit
   ```

6. **PLAY**. In the game, type `/addon load xifedit` if you skipped step 5, then `/xifedit` to open the window.

**Updating** is the same copy over the old files, then a world restart (STOP, PLAY) and `/addon reload xifedit` in the game.

**Removing:** delete `server\modules\custom\late\xifedit.lua` and the `Ashita\addons\xifedit` folder, and take the `/addon load xifedit` line out of the startup script (or turn the add-on off in the launcher's Addons tab).

A launcher update replaces `init.txt` but keeps the `custom/late` folder in it, so the module survives updates. If `/xifedit` ever stops answering after an update, check that `xifedit.lua` is still in that folder.
