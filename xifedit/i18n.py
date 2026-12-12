"""The editor's two languages, English and Japanese, for the names of game things only.

The page's own words (buttons, labels, messages) are English in both. On the Japanese page the names of game things
(jobs, items, spells, key items, titles, quests, missions, merits, zones) come from the player's own client, through
clientnames. A name the client doesn't have stays in English, and with no client at all the Japanese page still works,
with English game names. The fixed lists below (bags, races, points, craft ranks...) use the game's Japanese terms;
game(en, ja) picks one of those.

One person uses the editor at a time, so the language is one setting for the whole program (set_lang).
"""
import unicodedata

LANGS = ("en", "ja")
_state = {"lang": "en", "client": None}


def set_lang(code):
    _state["lang"] = code if code in LANGS else "en"
    return _state["lang"]


def lang():
    return _state["lang"]


def is_ja():
    return _state["lang"] == "ja"


def game(en, ja):
    """A game term (a bag, nation, skill, point...): ja, the game's own Japanese word, on the Japanese page; else en."""
    return ja if _state["lang"] == "ja" else en


def use_client(names):
    """names: a clientnames.ClientNames (or None) to take Japanese game names from."""
    _state["client"] = names


def client():
    return _state["client"]


def has_names():
    c = _state["client"]
    return bool(c and c.available() and c.data().get("items"))


def name(kind, key, en, sub=None):
    """A game name in the current language: the client's Japanese name, else en. kind: jobs, items, spells, key_items,
    titles, zones, regions, actions (weapon skills), merits, quests and missions (sub = the log)."""
    if _state["lang"] != "ja" or _state["client"] is None:
        return en
    try:
        return _state["client"].get(kind, key, sub) or en
    except Exception:          # an unreadable client never breaks the editor: English names instead
        return en


def info(kind, key, sub=None):
    """The client's Japanese description of a key item, or a quest's client and summary (Japanese page only)."""
    if _state["lang"] != "ja" or _state["client"] is None:
        return None
    try:
        return _state["client"].info(kind, key, sub)
    except Exception:
        return None


def term(en, ja=None):
    """A word given in English (a zone, region, menu word): ja if given, else the client's Japanese, else en."""
    if _state["lang"] != "ja":
        return en
    if ja:
        return ja
    try:
        return (_state["client"].term(en) if _state["client"] else None) or en
    except Exception:
        return en


def fold(text):
    """Text as search compares it: width and case folded, hiragana as katakana (so けある finds ケアル)."""
    t = unicodedata.normalize("NFKC", str(text or "")).lower()
    return "".join(chr(ord(ch) + 0x60) if "ぁ" <= ch <= "ゖ" else ch for ch in t)


# ----------------------------------------------------------------- jobs
# The one-character forms Japanese players write (戦/忍, 白75...), by job id 1..22
JOB_SHORT_JA = ("戦", "モ", "白", "黒", "赤", "シ", "ナ", "暗", "獣", "詩", "狩", "侍", "忍", "竜", "召", "青", "コ", "か",
                "踊", "学", "風", "剣")
JOB_NAMES_JA = ("戦士", "モンク", "白魔道士", "黒魔道士", "赤魔道士", "シーフ", "ナイト", "暗黒騎士", "獣使い", "吟遊詩人",
                "狩人", "侍", "忍者", "竜騎士", "召喚士", "青魔道士", "コルセア", "からくり士", "踊り子", "学者", "風水士",
                "魔導剣士")


def job_name(job, en):
    """A job's full name (job id 1..22)."""
    return name("jobs", job, JOB_NAMES_JA[job - 1] if is_ja() and 1 <= job <= 22 else en)


def job_short(job, en):
    """A job's short form: WAR in English, 戦 in Japanese."""
    return JOB_SHORT_JA[job - 1] if is_ja() and 1 <= job <= 22 else en


# ----------------------------------------------------------------- fixed lists, in the game's Japanese
RACES_JA = {"Hume": "ヒューム", "Elvaan": "エルヴァーン", "Tarutaru": "タルタル", "Mithra": "ミスラ", "Galka": "ガルカ"}
GENDERS_JA = {"Male": "♂", "Female": "♀"}
SIZES_JA = ("S", "M", "L")
NATIONS_JA = ("サンドリア", "バストゥーク", "ウィンダス")
FAME_AREAS_JA = {"sandoria": "サンドリア", "bastok": "バストゥーク", "windurst": "ウィンダス", "norg": "ノーグ",
                 "Jeuno": "ジュノ", "Selbina/Rabao": "セルビナ／ラバオ"}
CONTAINERS_JA = {0: "かばん", 1: "モグ金庫", 2: "収納家具", 4: "モグロッカー", 5: "モグサッチェル", 6: "モグサック",
                 7: "モグケース"}
# as the game's quest menu names its lists (サンドリア　オファーリスト...): Crystal War is 過去世界
QUEST_LOGS_JA = ("サンドリア", "バストゥーク", "ウィンダス", "ジュノ", "その他", "辺境", "アトルガン", "過去世界", "アビセア",
                 "アドゥリン", "ワークス")
MISSION_LOGS_JA = {0: "サンドリア", 1: "バストゥーク", 2: "ウィンダス", 3: "ジラートの幻影", 4: "アトルガンの秘宝",
                   6: "プロマシアの呪縛"}
SKILLS_JA = {"hand_to_hand": "格闘", "dagger": "短剣", "sword": "片手剣", "great_sword": "両手剣", "axe": "片手斧",
             "great_axe": "両手斧", "scythe": "両手鎌", "polearm": "両手槍", "katana": "片手刀",
             "great_katana": "両手刀", "club": "片手棍", "staff": "両手棍", "archery": "弓術", "marksmanship": "射撃",
             "throwing": "投てき", "guard": "ガード", "evasion": "回避", "shield": "盾", "parry": "受け流し",
             "divine_magic": "神聖魔法", "healing_magic": "回復魔法", "enhancing_magic": "強化魔法",
             "enfeebling_magic": "弱体魔法", "elemental_magic": "精霊魔法", "dark_magic": "暗黒魔法",
             "summoning_magic": "召喚魔法", "ninjutsu": "忍術", "singing": "歌唱", "string_instrument": "弦楽器",
             "wind_instrument": "管楽器", "blue_magic": "青魔法", "geomancy": "風水魔法", "handbell": "風水鈴",
             "automaton_melee": "白兵戦", "automaton_ranged": "射撃戦", "automaton_magic": "魔法戦"}
CRAFTS_JA = {48: "釣り", 49: "木工", 50: "鍛冶", 51: "彫金", 52: "裁縫", 53: "革細工", 54: "骨細工", 55: "錬金術",
             56: "調理"}
# guild ranks 素人 (Amateur) .. 師範 (Veteran), as far as the editor sets them (later ranks stay in English)
CRAFT_RANKS_JA = ("素人", "見習", "徒弟", "下級職人", "名取", "目録", "印可", "高弟", "皆伝", "師範")
LOCKER_ACCESS_JA = {0: "アルザビのみ", 1: "全エリア"}
POINTS_JA = {
    "sandoria_cp": "サンドリアのコンクェストポイント", "bastok_cp": "バストゥークのコンクェストポイント",
    "windurst_cp": "ウィンダスのコンクェストポイント", "imperial_standing": "皇国軍戦績",
    "leujaoam_assault_point": "ルジャワン霊窟のアサルト戦績", "mamool_assault_point": "マムージャ兵訓練所のアサルト戦績",
    "lebros_assault_point": "レベロス風穴のアサルト戦績", "periqia_assault_point": "ペリキアのアサルト戦績",
    "ilrusi_assault_point": "イルルシ環礁のアサルト戦績", "nyzul_isle_assault_point": "ナイズル島のアサルト戦績",
    "zeni_point": "ゼニ", "therion_ichor": "Therion Ichor",   # (no Japanese name known yet)
    "guild_fishing": "釣りギルドポイント", "guild_woodworking": "木工ギルドポイント", "guild_smithing": "鍛冶ギルドポイント",
    "guild_goldsmithing": "彫金ギルドポイント", "guild_weaving": "裁縫ギルドポイント",
    "guild_leathercraft": "革細工ギルドポイント", "guild_bonecraft": "骨細工ギルドポイント",
    "guild_alchemy": "錬金術ギルドポイント", "guild_cooking": "調理ギルドポイント",
}
POINT_GROUPS_JA = {"Conquest": "コンクェスト", "Aht Urhgan": "アトルガン", "Einherjar": "アインヘリヤル", "Guild points": "ギルドポイント"}
# places the client's term tables don't have (zones and regions come from the client: place())
PLACES_JA = {"Azouph Isle": "アズーフ島", "Dvucca Isle": "ドゥブッカ島"}
# the key item categories (gamedata.KI_PATTERNS / FOLDER_CATEGORY)
KI_CATEGORIES_JA = {
    "Maps": "地図", "Claim slips": "預かり証", "Job gestures": "ジョブエモート", "Other": "その他",
    "Conquest and Expeditionary Force": "コンクェスト・遠征軍", "Passes, permits and licenses": "通行証・許可証",
    "Abyssea": "アビセア", "Other quests and events": "その他のクエスト・イベント",
    "Missions: San d'Oria": "ミッション：サンドリア", "Missions: Bastok": "ミッション：バストゥーク",
    "Missions: Windurst": "ミッション：ウィンダス", "Missions: Rise of the Zilart": "ミッション：ジラートの幻影",
    "Missions: Chains of Promathia": "ミッション：プロマシアの呪縛",
    "Missions: Treasures of Aht Urhgan": "ミッション：アトルガンの秘宝",
    "Missions: Wings of the Goddess": "ミッション：アルタナの神兵",
    "Missions: A Crystalline Prophecy": "ミッション：石の見る夢", "Missions: A Moogle Kupo d'Etat": "ミッション：戦慄！モグ祭りの夜",
    "Missions: A Shantotto Ascension": "ミッション：シャントット帝国の陰謀",
    "Missions: Seekers of Adoulin": "ミッション：アドゥリンの魔境", "Missions: Rhapsodies of Vana'diel": "ミッション：ヴァナ・ディールの星唄",
    "Quests: San d'Oria": "クエスト：サンドリア", "Quests: Bastok": "クエスト：バストゥーク",
    "Quests: Windurst": "クエスト：ウィンダス", "Quests: Jeuno": "クエスト：ジュノ",
    "Quests: Other areas": "クエスト：その他のエリア", "Quests: Outlands": "クエスト：辺境",
    "Quests: Aht Urhgan": "クエスト：アトルガン", "Quests: Crystal War": "クエスト：クリスタル大戦",
    "Quests: Abyssea": "クエスト：アビセア", "Quests: Adoulin": "クエスト：アドゥリン", "Quests: Coalition": "クエスト：ワークス",
}
# the auction house's menus (item_basic.sql labels, "Weapons->Sword"), each part in the Japanese menu's words
AH_JA = {
    "Weapons": "武器", "H2h": "格闘", "H2H": "格闘", "Dagger": "短剣", "Sword": "片手剣", "Greatsword": "両手剣", "Axe": "片手斧",
    "Greataxe": "両手斧", "Scythe": "両手鎌", "Polearm": "両手槍", "Katana": "片手刀", "Greatkatana": "両手刀",
    "Club": "片手棍", "Staff": "両手棍", "Bow": "弓術・射撃", "Instruments": "楽器", "Ammo&Misc": "矢弾・その他",
    "Ammunition": "矢・弾", "Fishing Gear": "釣り具", "Pet Items": "獣の餌", "Grips": "グリップ",
    "Armor": "防具", "Shield": "盾", "Head": "頭", "Body": "胴", "Hands": "両手", "Legs": "両脚", "Feet": "両足",
    "Neck": "首", "Waist": "腰", "Earrings": "耳", "Rings": "指", "Back": "背",
    "Scrolls": "魔法スクロール", "White Magic": "白魔法", "Black Magic": "黒魔法", "Summoning": "召喚魔法",
    "Ninjutsu": "忍術", "Songs": "歌", "Geomancy": "風水魔法", "Dice": "ダイス",
    "Medicines": "薬品", "Furnishing": "調度品", "Crystals": "クリスタル",
    "Materials": "素材", "Smithing": "金属材", "Goldsmithing": "貴金属材", "Clothcraft": "布材",
    "Leathercraft": "皮革材", "Bonecraft": "骨材", "Woodworking": "木材", "Alchemy": "錬金術材", "Alchemy 2": "錬金術材2",
    "Food": "食品", "Fish": "水産物", "Meals": "料理", "Meat&Eggs": "肉・卵料理", "Seafood": "魚介料理",
    "Vegetables": "野菜料理", "Soups": "スープ類", "Breads&Rice": "穀物料理", "Sweets": "スィーツ", "Drinks": "ドリンク",
    "Ingredients": "食材",
    "Others": "その他", "Cards": "カード", "Cursed Items": "呪物", "Misc.": "雑貨", "Misc.2": "雑貨2", "Misc.3": "雑貨3",
    "Ninja Tools": "忍具", "Beast-made": "獣人製品", "Automaton": "からくり部品", "Not sold at auction": "競売に出ない品",
}


def place(en):
    """A zone, region or place given in English: the client's Japanese name, else ours, else en."""
    if not is_ja():
        return en
    return term(en, None) if term(en, None) != en else PLACES_JA.get(en, en)


def craft_rank(rank, en):
    return CRAFT_RANKS_JA[rank] if is_ja() and 0 <= rank < len(CRAFT_RANKS_JA) else en


def ah_part(en):
    return AH_JA.get(en, en) if is_ja() else en


def race(race_name, gender):
    """'Hume Male' / 'ヒューム♂'."""
    if is_ja():
        return f"{RACES_JA.get(race_name, race_name)}{GENDERS_JA.get(gender, '')}"
    return f"{race_name} {gender}"
