"""Deck Legacy's own storage and validation. No game files are overwritten."""
from collections import Counter
import math
import campaign as game
import random_cards
import storage

MOD_ID = "rogue-ascension-community"
COPY_LIMIT = 3
SAVE_CARDS = 5
SAVE_RELICS = 5
# Starting cards and relics by Duelist Progression level: (level, cards, relics). Same levels as the titles.
START_TIERS = ((1, 5, 1), (5, 10, 1), (10, 15, 2), (20, 20, 3), (30, 25, 4), (40, 30, 4), (50, 30, 5))

def player_level(data):
    """Level stored in the same save; a missing or damaged record counts as level 1 and is left alone."""
    from . import progression
    if not isinstance(data, dict) or progression.FIELD not in data:
        return 1
    try:
        return progression.level(progression.profile(data)["xp"])
    except ValueError:
        return 1

def start_limits(data):
    lvl = player_level(data)
    _, cards, relics = next(t for t in reversed(START_TIERS) if lvl >= t[0])
    from . import growth
    return cards + growth.bonus(data, "start"), relics + growth.bonus(data, "relic")

def save_limit(data):
    from . import growth
    return SAVE_CARDS + growth.bonus(data, "keep")

def limits_view(data):
    lvl = player_level(data)
    cards, relics = start_limits(data)
    own = next(t for t in reversed(START_TIERS) if lvl >= t[0])
    following = next((t for t in START_TIERS if t[0] > lvl), None)
    return {"level": lvl, "startCards": cards, "startRelics": relics, "saveCards": save_limit(data), "saveRelics": SAVE_RELICS,
            "next": {"level": following[0], "cards": following[1] + cards - own[1], "relics": following[2] + relics - own[2]} if following else None}

TOKEN_TYPE = 0x4000
TOKEN_REASON = "Spielmarke – nicht im Deck verwendbar"

def is_token(cid):
    """Use the registered type bit, not names, artwork or flavor text."""
    if type(cid) is not int:
        return False
    card = game.BY_ID.get(cid)
    if not isinstance(card, dict):
        return False
    data = card.get("data") or {}
    flags = data.get("type") if isinstance(data, dict) else None
    if isinstance(flags, str):
        try:
            flags = int(flags, 0)
        except ValueError:
            try: flags = int(flags, 10)
            except ValueError: flags = None
    return type(flags) is int and bool(flags & TOKEN_TYPE)

def deck_card(cid):
    """Registered playable-card definition; random pool cards are retained."""
    return type(cid) is int and cid in game.BY_ID and not is_token(cid)

def valid_id(cid):
    return type(cid) is int and 0 < cid < 2**31 and not random_cards.is_random(cid) and not is_token(cid)

def card_permission(cid, profile=None):
    if is_token(cid):
        return False
    import unlocks
    return unlocks.card_allowed(game.BY_ID[cid], storage.profile() if profile is None else profile)

def profile_snapshot():
    try:
        return storage.profile()
    except Exception:
        return None

def availability_reason(cid, profile=None):
    if type(cid) is not int or cid <= 0 or cid >= 2**31:
        return "Karte nicht installiert"
    if is_token(cid):
        return TOKEN_REASON
    if random_cards.is_random(cid):
        return "Nur in diesem Run"
    if cid not in game.BY_ID:
        return "Karte nicht installiert"
    # Installed does not necessarily mean playable: some mods retain
    # retired card definitions to display old runs and archives.
    try:
        if not card_permission(cid, profile):
            return "Karte derzeit gesperrt"
    except Exception:
        # Keep the archive intact and do not grant an unverified card.
        return "Kartenfreigabe nicht prüfbar"
    return ""

def available(cid):
    return not availability_reason(cid)

def empty():
    return {"version": 1, "archive": {}, "loadout": [], "claimed": {},
            "relic_archive": {}, "relic_loadout": [], "relic_claimed": {}}

def read_raw(save):
    data = save.read(None)
    if data is None:
        return empty()
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError("Das Deck-Legacy-Archiv hat ein unbekanntes Format.")
    return data

def check_fields(data,scope):
    cards=(("archive",dict),("loadout",list),("claimed",dict))
    relics=(("relic_archive",dict),("relic_loadout",list),("relic_claimed",dict))
    fields=cards if scope=="cards" else relics
    error="Das Deck-Legacy-Archiv ist beschädigt." if scope=="cards" else "Das Deck-Legacy-Reliktarchiv ist beschädigt."
    for field,cls in fields:
        if scope=="relics" and field not in data:
            data[field]=cls() # migration of original v1 archives
        elif not isinstance(data.get(field),cls):
            raise ValueError(error)
    if scope=="cards":
        for key,row in data["archive"].items():
            try:
                if not isinstance(row,dict) or int(key)<=0 or int(row["count"])<0:raise ValueError()
            except (TypeError,KeyError,ValueError,OverflowError):
                raise ValueError(error) from None
    elif any(not isinstance(row,dict) for row in data["relic_archive"].values()):
        raise ValueError(error)
    return data

def read(save,scope=None):
    data=read_raw(save)
    for section in ("cards","relics") if scope is None else (scope,):
        check_fields(data,section)
    return data

def view_data(save):
    # Presentation only: a broken section is blocked while the other can
    # still be viewed and written. Never save these temporary placeholders.
    from copy import deepcopy
    data=deepcopy(read_raw(save));issues={}
    for section,fields in (("cards",("archive","loadout","claimed")),("relics",("relic_archive","relic_loadout","relic_claimed"))):
        try:check_fields(data,section)
        except ValueError as exc:
            issues[section]=str(exc)
            for field in fields:data[field]=empty()[field]
    return data,issues

# --- Selections -----------------------------------------------------------------------------------------------------
# Several named starting selections (cards and relics together). One is the default; a duelist can have its own.
# "loadout" and "relic_loadout" always mirror the default one, so older versions of this mod keep reading the archive.
MAX_SETS = 12
SET_NAME = 30

def clean_name(value, fallback="1"):
    name = " ".join(str(value).split())[:SET_NAME].strip() if isinstance(value, str) else ""
    return name or fallback

def sets(data):
    """The stored selections, repaired where needed. The first one is made from the former single selection."""
    store = data.get("sets")
    if not isinstance(store, dict):
        store = {}
    rows, seen = [], set()
    for row in store.get("list") if isinstance(store.get("list"), list) else []:
        if not isinstance(row, dict) or type(row.get("id")) is not int or row["id"] in seen:
            continue
        seen.add(row["id"])
        rows.append({"id": row["id"], "name": clean_name(row.get("name"), str(row["id"])),
                     "cards": [c for c in row.get("cards") or [] if type(c) is int] if isinstance(row.get("cards"), list) else [],
                     "relics": [k for k in row.get("relics") or [] if isinstance(k, str)] if isinstance(row.get("relics"), list) else []})
    if not rows:
        rows = [{"id": 1, "name": "1", "cards": [], "relics": []}]
    ids = {row["id"] for row in rows}
    active = store.get("active") if store.get("active") in ids else rows[0]["id"]
    links = store.get("characters") if isinstance(store.get("characters"), dict) else {}
    out = {"list": rows, "active": active,
           "characters": {str(k): v for k, v in links.items() if type(v) is int and v in ids}}
    # The mirrored fields win for the default selection: another version of the mod may have changed them since.
    default = find_set(out, active)
    for field, key in (("loadout", "cards"), ("relic_loadout", "relics")):
        if isinstance(data.get(field), list):
            default[key] = list(data[field])
    return out

def find_set(store, sid):
    row = next((row for row in store["list"] if row["id"] == sid), None)
    if row is None:
        raise ValueError("Diese Auswahl gibt es nicht mehr.")
    return row

def write_sets(data, store):
    default = find_set(store, store["active"])
    data["sets"] = store
    data["loadout"] = list(default["cards"])
    data["relic_loadout"] = list(default["relics"])

def set_for(data, character=None):
    store = sets(data)
    return find_set(store, store["characters"].get(character, store["active"]))

def new_set(data, name=None, copy=None):
    store = sets(data)
    if len(store["list"]) >= MAX_SETS:
        raise ValueError("Maximal 12 Auswahlen. Lösche zuerst eine.")
    sid = max(row["id"] for row in store["list"]) + 1
    source = find_set(store, copy) if copy is not None else {"cards": [], "relics": []}
    taken = {row["name"] for row in store["list"]}
    fallback = next(str(n) for n in range(len(taken) + 1, len(taken) + 99) if str(n) not in taken)
    store["list"].append({"id": sid, "name": clean_name(name, fallback), "cards": list(source["cards"]), "relics": list(source["relics"])})
    write_sets(data, store)
    return sid

def rename_set(data, sid, name):
    store = sets(data)
    row = find_set(store, sid)
    row["name"] = clean_name(name, row["name"])
    write_sets(data, store)

def delete_set(data, sid):
    store = sets(data)
    find_set(store, sid)
    if len(store["list"]) < 2:
        raise ValueError("Die letzte Auswahl kann nicht gelöscht werden.")
    store["list"] = [row for row in store["list"] if row["id"] != sid]
    if store["active"] == sid:
        store["active"] = store["list"][0]["id"]
    store["characters"] = {k: v for k, v in store["characters"].items() if v != sid}
    write_sets(data, store)

def activate_set(data, sid):
    store = sets(data)
    find_set(store, sid)
    store["active"] = sid
    write_sets(data, store)

def link_character(data, character, sid=None):
    """A duelist is stored by name: its number changes when a mod or a game update adds duelists."""
    if not isinstance(character, str) or not character.strip() or len(character) > 120:
        raise ValueError("Ungültiger Duellant.")
    store = sets(data)
    if sid is None:
        store["characters"].pop(character, None)
    else:
        find_set(store, sid)
        store["characters"][character] = sid
    write_sets(data, store)

def sets_view(data):
    store = sets(data)
    return {"active": store["active"], "max": MAX_SETS, "characters": store["characters"],
            "list": [{"id": row["id"], "name": row["name"], "cards": len(usable_loadout(data, row["cards"])),
                      "relics": len(usable_relics(data, row["relics"]))} for row in store["list"]]}

def usable_relics(data, picks):
    return [key for key in list(dict.fromkeys(k for k in picks if isinstance(k, str)))[:start_limits(data)[1]]
            if key in data["relic_archive"] and relic_metadata(key)["available"]]

def metadata(cid):
    c = game.BY_ID.get(cid)
    if not c:
        return {"id": cid, "name": "Karte " + str(cid), "extra": False, "available": False}
    return {"id": cid, "name": str(c.get("name", cid)), "extra": bool(game.is_extra(cid)), "available": True}

def card_key(cid):
    """Use the game's actual copy-limit identity, also for alternate artwork."""
    if cid in game.BY_ID:
        return "card:" + str(game.limit_identity(cid))
    return "id:" + str(cid)

def owned_counts(data):
    totals = Counter()
    for key, row in data["archive"].items():
        try:
            cid, n = int(key), int(row["count"])
        except (ValueError, KeyError, TypeError):
            continue
        if n > 0 and not is_token(cid):
            totals[card_key(cid)] += n
    return totals

def card_kind(cid):
    card = game.BY_ID.get(cid) or {}
    d = card.get("data") or {}
    t = d.get("type") if isinstance(d, dict) else None
    if type(t) is int:
        if t & 1:
            return "Monster"
        if t & 2:
            return "Zauber"
        if t & 4:
            return "Falle"
    label = str(card.get("type", "")).casefold()
    if "spell" in label or "zauber" in label:
        return "Zauber"
    if "trap" in label or "falle" in label:
        return "Falle"
    if "monster" in label:
        return "Monster"
    return "Sonstige"

SUBTYPES = ((0x40, "fusion"), (0x2000, "synchro"), (0x800000, "xyz"), (0x4000000, "link"))

def sort_info(cid):
    """Values used to group and sort the archive pages; missing data sorts last."""
    card = game.BY_ID.get(cid) or {}
    d = card.get("data") if isinstance(card.get("data"), dict) else {}
    kind, t = card_kind(cid), d.get("type")
    t = t if type(t) is int else 0
    zone = {"Monster": "monster", "Zauber": "spell", "Falle": "trap"}.get(kind, "other")
    if cid in game.BY_ID and game.is_extra(cid):
        zone = next((name for bit, name in SUBTYPES if t & bit), "extra")
    def num(*names):
        for source in (d, card):
            for name in names:
                v = source.get(name)
                if type(v) is int:
                    return v
        return None
    # Pendulum scales live in the upper bits of the level value.
    level = num("level", "linkval")
    return {"zone": zone, "level": level & 0xff if level is not None else None, "atk": num("attack", "atk")}

def card_detail(cid):
    """Read the exact loaded card definition, including other active mods."""
    if type(cid) is not int or cid <= 0:
        raise ValueError("Ungültige Karten-ID.")
    card = game.BY_ID.get(cid)
    if not card:
        return {"available": False, "description": ""}
    # Game definitions normally expose desc; tolerate alternate data layouts.
    text = ""
    for entry in (card, card.get("strings"), card.get("data")):
        if isinstance(entry, dict):
            for field in ("desc", "description", "text"):
                value = entry.get(field)
                if isinstance(value, str) and value.strip():
                    text = value
                    break
        if text:
            break
    return {**metadata(cid), "description": text, "kind": card_kind(cid)}

def deck_ids(run):
    pool = run.get("pool") or []
    return [pool[i] for i in dict.fromkeys(run.get("selected") or [])
            if type(i) is int and 0 <= i < len(pool)]

def run_key(run, historic=False):
    # started_at identifies the original run even across Endless loops.
    ts = run.get("started_at")
    if type(ts) in (float, int) and math.isfinite(ts) and ts > 0:
        return "run:" + repr(float(ts))
    stable = run.get("id" if historic else "history_id")
    return "id:" + str(stable).split(":")[0] if stable else None

def eligible_run(run):
    return (isinstance(run, dict) and run.get("stage") in ("complete", "gameover")
            and not run.get("secret_challenge") and run.get("history_mode") != "tag"
            and not _pending(run))

def _pending(run):
    from .ascension import pending_rewards
    return pending_rewards(run)

def sources(current, history):
    out = {}
    if eligible_run(current):
        k = run_key(current)
        if k:
            out[k] = {"key": k, "deck": deck_ids(current), "result": current["stage"],
                      "relics": current.get("artifacts") or [],
                      "character": current.get("character"), "round": current.get("round", 0),
                      "time": current.get("finished_at") or current.get("started_at"), "current": True}
    blocked_key=run_key(current) if isinstance(current,dict) and current.get("stage") in ("complete","gameover") and _pending(current) else None
    for row in history:
        if not isinstance(row, dict) or row.get("mode") == "tag" or row.get("secret_challenge"):
            continue
        if row.get("result") not in ("complete", "lost", "gameover"):
            continue
        k = run_key(row, True)
        if not k or k in out or k==blocked_key:
            continue
        out[k] = {"key": k, "deck": row.get("deck") or [], "result": row["result"],
                  "relics": row.get("artifacts") or [],
                  "character": row.get("character"), "round": row.get("round", 0),
                  "time": row.get("finished_at") or row.get("started_at"), "current": False}
    return out

def available_from(source, data):
    counts = Counter(cid for cid in source["deck"] if type(cid) is int and 0 < cid < 2**31)
    totals = owned_counts(data)
    rows = []
    profile = profile_snapshot()
    for cid, count in counts.items():
        group = card_key(cid)
        owned = totals[group]
        remaining = max(0, COPY_LIMIT - owned)
        # Full cards disappear only from the saving view, not the start archive.
        if not remaining:
            continue
        reason = availability_reason(cid, profile)
        left = min(count, remaining) if not reason else 0
        rows.append({**metadata(cid), "available": not reason, "count": left,
                     "inDeck": count, "owned": owned, "reason": reason, "group": group,
                     "groupLimit": remaining, "kind": card_kind(cid), **sort_info(cid)})
    return sorted(rows, key=lambda x: (x["extra"], x["name"].casefold(), x["id"]))

def parse_picks(value, maximum):
    if not isinstance(value, list) or not all(valid_id(x) for x in value):
        raise ValueError("Ungültige Kartenauswahl.")
    if len(value) > maximum:
        raise ValueError("Zu viele Karten ausgewählt.")
    return value

def claim(data, source, picks):
    picks = parse_picks(picks, save_limit(data))
    key = source["key"]
    if key in data["claimed"]:
        raise ValueError("Aus diesem Run wurden bereits Karten gespeichert.")
    if not picks:
        raise ValueError("Wähle mindestens eine Karte.")
    allowed = {r["id"]: r["count"] for r in available_from(source, data)}
    totals = owned_counts(data)
    for cid, n in Counter(picks).items():
        if n > allowed.get(cid, 0):
            raise ValueError("Eine ausgewählte Karte ist nicht (mehr) verfügbar oder bereits vollständig archiviert.")
    for group, n in Counter(card_key(cid) for cid in picks).items():
        if totals[group] + n > COPY_LIMIT:
            raise ValueError("Maximal 3 Exemplare derselben Karte im Archiv (auch verschiedene Illustrationen).")
    for cid, count in Counter(picks).items():
        k = str(cid)
        old = data["archive"].get(k, {})
        data["archive"][k] = {**metadata(cid), "count": int(old.get("count", 0)) + count}
    data["claimed"][key] = list(picks)
    return len(picks)

def set_loadout(data, picks, sid=None):
    picks = parse_picks(picks, start_limits(data)[0])
    for cid, count in Counter(picks).items():
        if not available(cid) or count > int(data["archive"].get(str(cid), {}).get("count", 0)):
            raise ValueError("Eine ausgewählte Startkarte ist nicht im Archiv verfügbar.")
    if any(n > COPY_LIMIT for n in Counter(card_key(cid) for cid in picks).values()):
        raise ValueError("Maximal 3 Exemplare derselben Startkarte.")
    store = sets(data)
    find_set(store, store["active"] if sid is None else sid)["cards"] = list(picks)
    write_sets(data, store)

def usable_loadout(data, saved=None):
    """Trim outdated saved picks without discarding existing archive entries."""
    picks, by_id, by_group = [], Counter(), Counter()
    for cid in (data["loadout"] if saved is None else saved)[:start_limits(data)[0]]:
        if not available(cid):
            continue
        group = card_key(cid)
        if by_id[cid] >= int(data["archive"].get(str(cid), {}).get("count", 0)) or by_group[group] >= COPY_LIMIT:
            continue
        by_id[cid] += 1
        by_group[group] += 1
        picks.append(cid)
    return picks

def archive_rows(data):
    rows = []
    profile = profile_snapshot()
    for k, row in data["archive"].items():
        try:
            cid = int(k)
            count = int(row["count"])
        except (ValueError, KeyError, TypeError):
            continue
        # Keep older token archive entries visible but unavailable; do not delete or grant them.
        if (not valid_id(cid) and not is_token(cid)) or count < 1:
            continue
        reason = availability_reason(cid, profile)
        m = metadata(cid) if not reason else {"id": cid, "name": str(row.get("name", k)), "extra": bool(row.get("extra")), "available": False}
        rows.append({**m, "reason": reason, "count": min(COPY_LIMIT, count), "group": card_key(cid),
                     "groupLimit": COPY_LIMIT, "kind": card_kind(cid), **sort_info(cid)})
    return sorted(rows, key=lambda x: (x["extra"], x["name"].casefold(), x["id"]))

def relic_fusion_type(key, known):
    """Use the live fusion recipes, including recipes installed by other mods."""
    import content
    info = getattr(content, "ART_INFO", {}).get(key, {})
    if isinstance(info, dict) and info.get("fused_from"):
        return True
    try:
        import relic_fusions
    except ImportError:
        # Without the registry, do not mislabel relics with shared effects.
        return None
    recipes = getattr(relic_fusions, "RECIPES", None)
    if isinstance(recipes, dict):
        if key in recipes:
            return True
        return False if known else None
    keys = getattr(relic_fusions, "KEYS", None)
    if isinstance(keys, (set, frozenset, list, tuple)):
        if key in keys:
            return True
        return False if known else None
    return None

def relic_metadata(key):
    import content
    row = getattr(content, "ARTIFACTS", {}).get(key)
    enabled = bool(row and key not in getattr(content, "RETIRED_ARTIFACTS", ()))
    return {"id": key, "name": str(row[0]) if row else key,
            "description": str(row[2]) if row and len(row) > 2 else "",
            "available": enabled, "count": 1 if enabled else 0,
            "fused": relic_fusion_type(key, bool(row)),
            "shadow": key.startswith("cursed_"),
            "price": row[1] if row and len(row) > 1 and type(row[1]) is int else None}

def relics_from(source, data):
    rows = []
    for key in dict.fromkeys(k for k in source.get("relics", []) if isinstance(k, str)):
        row = relic_metadata(key)
        owned = key in data["relic_archive"]
        row["owned"] = owned
        if owned:
            row["count"] = 0
            row["reason"] = "Bereits im Archiv"
        elif not row["available"]:
            row["reason"] = "Relikt nicht verfügbar"
        rows.append(row)
    return sorted(rows, key=lambda x: (x["name"].casefold(), x["id"]))

def parse_relics(value, maximum):
    if (not isinstance(value, list)
        or not all(isinstance(k, str) and k for k in value)
        or len(set(value)) != len(value)):
        raise ValueError("Wähle verschiedene gültige Relikte.")
    if len(value) > maximum:
        raise ValueError("Zu viele Relikte ausgewählt.")
    return list(value)

def claim_relics(data, source, picks):
    # A limited number of new relic identities per completed run; no total archive quota.
    # Each relic must be new to the archive and actually in the run.
    picks = parse_relics(picks, SAVE_RELICS)
    key = source["key"]
    if key in data["relic_claimed"]:
        raise ValueError("Aus diesem Run wurden bereits Relikte gespeichert.")
    if not picks:
        raise ValueError("Wähle mindestens ein Relikt.")
    allowed = {r["id"] for r in relics_from(source, data) if r["count"]}
    if any(k not in allowed for k in picks):
        raise ValueError("Ein Relikt fehlt im Run, ist nicht verfügbar oder bereits im Archiv.")
    for k in picks:
        data["relic_archive"][k] = relic_metadata(k)
    data["relic_claimed"][key] = list(picks)
    return len(picks)

def set_relic_loadout(data, picks, sid=None):
    picks = parse_relics(picks, start_limits(data)[1])
    if any(k not in data["relic_archive"] or not relic_metadata(k)["available"] for k in picks):
        raise ValueError("Ein ausgewähltes Startrelikt ist nicht verfügbar.")
    store = sets(data)
    find_set(store, store["active"] if sid is None else sid)["relics"] = list(picks)
    write_sets(data, store)

def relic_archive_rows(data):
    rows = []
    for key, old in data["relic_archive"].items():
        row = relic_metadata(key)
        if not row["available"] and isinstance(old, dict):
            row["name"] = old.get("name", key)
            row["description"] = old.get("description", "")
            row["reason"] = "Relikt nicht verfügbar"
        if row["fused"] is None and isinstance(old, dict) and type(old.get("fused")) is bool:
            row["fused"] = old["fused"]
        rows.append(row)
    return sorted(rows, key=lambda r: (r["name"].casefold(), r["id"]))

def view(data, all_sources, requested=None, sid=None):
    store = sets(data)
    shown = next((row for row in store["list"] if row["id"] == sid), None) or find_set(store, store["active"])
    rows = []
    relic_results = {}
    import content
    for s in all_sources.values():
        idx = s["character"]
        name = content.CHARACTERS[idx]["name"] if type(idx) is int and 0 <= idx < len(content.CHARACTERS) else "Duellant"
        complete = s["key"] in data["relic_claimed"]
        remaining = [row for row in relics_from(s, data) if row["count"]] if not complete else []
        relic_results[s["key"]] = (remaining, complete)
        rows.append({"key": s["key"], "name": name, "result": s["result"], "round": s["round"],
                     "time": s["time"], "current": s["current"], "claimed": s["key"] in data["claimed"],
                     "relic_claimed": complete, "relic_remaining": len(remaining)})
    rows.sort(key=lambda s: (s["current"], s["time"] or 0), reverse=True)
    key = requested if requested in all_sources else next((s["key"] for s in rows if s["current"]), None)
    if key is None:
        key = next((s["key"] for s in rows if not s["claimed"]), rows[0]["key"] if rows else None)
    source = all_sources.get(key)
    remaining, complete = relic_results.get(key, ([], False))
    return {"limits": limits_view(data), "archive": archive_rows(data), "loadout": usable_loadout(data, shown["cards"]),
            "sets": sets_view(data), "set": shown["id"], "runs": rows,
            "source": key, "claimed": key in data["claimed"], "cards": available_from(source, data) if source and key not in data["claimed"] else [],
            "relic_archive": relic_archive_rows(data),
            "relic_loadout": usable_relics(data, shown["relics"]),
            "relic_claimed": complete,
            "relics": remaining}

def apply_start(run):
    # TagCampaign.scope substitutes storage.write with its own profile capture
    # while building both players. Don't give a local archive to remote players.
    if getattr(storage.write, "__module__", None) == "tag_campaign":
        return
    if run.get("ra_community_cards_applied") or run.get("history_mode") == "tag" or run.get("secret_challenge"):
        return
    import content, approved_relics, mod_deck_rules
    char = content.CHARACTERS[run["character"]]
    # The game replaces these characters' decks after run_start; do not fight that rule.
    if char.get("copycat") and not content.randomized_run(run) or char.get("engine_deck"):
        return
    from mod_hooks import ModSave
    data = read(ModSave(MOD_ID),"cards")
    picks = usable_loadout(data, set_for(data, char.get("name"))["cards"])
    pool, selected = run["pool"], run["selected"]
    selected_counts = Counter(game.limit_identity(pool[i]) for i in selected)
    main = sum(not game.is_extra(pool[i]) for i in selected)
    extra = len(selected) - main
    actual = []
    for cid in picks:
        if len(pool) >= getattr(content, "MAX_POOL", 100000):
            break
        cap = approved_relics.card_limit(run, cid)
        # A zero native copy limit excludes the identity entirely.
        if cap is not None and cap <= 0:
            continue
        i = len(pool)
        pool.append(cid)
        actual.append(cid)
        identity, is_extra = game.limit_identity(cid), game.is_extra(cid)
        if cap is not None and selected_counts[identity] >= cap:
            continue
        if is_extra and extra >= mod_deck_rules.extra_max(run) or not is_extra and main >= mod_deck_rules.main_max(run):
            continue
        selected.append(i)
        selected_counts[identity] += 1
        if is_extra:
            extra += 1
        else:
            main += 1
    run["ra_community_cards_applied"] = True
    run["ra_community_cards"] = actual


def apply_relic_start(run):
    """Grant archived relics through the game's normal acquisition logic."""
    if (getattr(storage.write, "__module__", None) == "tag_campaign"
        or run.get("ra_community_relics_applied") or run.get("history_mode") == "tag"
        or run.get("secret_challenge") or run.get("challenge_level") == -1):
        return
    from mod_hooks import ModSave
    data = read(ModSave(MOD_ID),"relics")
    import content
    picks = set_for(data, content.CHARACTERS[run["character"]].get("name"))["relics"]
    if not picks:
        return
    # The card grant runs separately first; failure of a relic must not undo it.
    import approved_relics, cursed_relics
    from copy import deepcopy
    from random import Random
    import mod_hooks
    rng = Random(str(run.get("started_at", "")) + ":deck-legacy-relics")
    applied = []
    skipped = []
    for key in list(dict.fromkeys(k for k in picks if isinstance(k, str)))[:start_limits(data)[1]]:
        if (key not in data["relic_archive"] or not relic_metadata(key)["available"]
            or key in run.get("artifacts", [])):
            skipped.append(key)
            continue
        # Apply to a working copy: an incompatible custom relic cannot leave a
        # half-modified run. The game's own fusion/acquisition effects still run.
        trial = deepcopy(run)
        try:
            if not approved_relics.eligible(trial, key):
                skipped.append(key)
                continue
            if key in cursed_relics.approved():
                trial["cursed_artifacts"] = list(trial.get("cursed_artifacts") or []) + [key]
            obtained = game.acquire_relic(trial, key, rng) or []
            trial["pool"].extend(c for c in obtained if c in game.BY_ID)
            if key == "cursed_singleton_pact":
                approved_relics.trim_to_copy_limit(trial)
            approved_relics.reconcile_turn_order(trial)
            # start_choices() runs immediately after the run_start hook. Avoid
            # granting Name Changer's choice twice (acquire + starting choice).
            if key == "name_changer" and key in trial["artifacts"]:
                trial["name_change_picks"] = max(0, trial.get("name_change_picks", 0) - 1)
        except Exception as exc:
            skipped.append(key)
            mod_hooks.problems.append(f"Deck Legacy: Startrelikt {key} übersprungen ({exc}).")
            continue
        run.clear()
        run.update(trial)
        applied.append(key)
    run["ra_community_relics_applied"] = True
    run["ra_community_relics"] = applied
    run["ra_community_relics_skipped"] = skipped
