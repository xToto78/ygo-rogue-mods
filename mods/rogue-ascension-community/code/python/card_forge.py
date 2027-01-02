"""Six spare pool cards per exact Deck or active-character card, up to three at once."""
from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
import json
import campaign as game
from . import legacy, ascension, character_cards, deck_templates, forge_strategy, forge_support, growth

COST = 6
COPY_LIMIT = 3
FORGED_FIELD = "ra_community_forged_card_groups"

def forged_groups(run):
    """Persist crafted card identities, not mutable pool positions."""
    groups = run.get(FORGED_FIELD, [])
    if not isinstance(groups, list) or not all(isinstance(group, str) for group in groups):
        raise ValueError("Die geschmiedeten Karten konnten nicht geprüft werden.")
    return set(groups)

def shop_open(run):
    if not ascension.solo(run) or run.get("stage") != "shop":
        return False
    import run_timeline
    return not ascension.pending_rewards(run) and run_timeline.shop_open(run)

def can_buy_cards(run):
    import content
    char = content.CHARACTERS[run["character"]]
    return not (content.fixed_deck(run) or content.copies_deck(run) or char.get("engine_deck"))

def ready(run):
    if not shop_open(run):
        return "Die Kartenschmiede ist nur im geöffneten Shop nach den Duellbelohnungen verfügbar."
    if not can_buy_cards(run):
        return "Bei diesem Duellanten mit festem oder geliehenem Deck ist der Kartentausch nicht möglich."
    return ""

def loaded(cid):
    return legacy.deck_card(cid)

def valid_index(i, pool):
    return type(i) is int and 0 <= i < len(pool)

def inspect(run):
    """Build the same instance-level protection list for preview and execution."""
    pool, selected = run.get("pool"), run.get("selected")
    if not isinstance(pool, list) or not isinstance(selected, list):
        raise ValueError("Der Kartenpool ist nicht verfügbar.")
    if not all(valid_index(i,pool) for i in selected) or len(set(selected)) != len(selected):
        raise ValueError("Die aktuelle Deck-Auswahl muss zuerst korrigiert werden.")
    guaranteed = run.get("guaranteed") or []
    if not isinstance(guaranteed, list) or len(guaranteed) > len(pool):
        raise ValueError("Die Signaturkarten konnten nicht geprüft werden.")
    protected = set(selected) | set(range(len(guaranteed)))
    # Saved deck slots contain [pool index, card id] pairs, not just card IDs.
    # Do not silently destroy a card used in any of those slots.
    slots = run.get("deck_slots")
    if slots is not None:
        if not isinstance(slots,list):
            raise ValueError("Die gespeicherten Deckplätze konnten nicht geprüft werden.")
        for slot in slots:
            if slot is None:
                continue
            if not isinstance(slot,list):
                raise ValueError("Bitte aktualisiere zuerst deine gespeicherten Decks.")
            for pair in slot:
                if (not isinstance(pair,list) or len(pair)!=2 or not valid_index(pair[0],pool)
                        or pool[pair[0]] != pair[1]):
                    raise ValueError("Ein alter Deckplatz verweist auf eine andere Karte. Bitte aktualisiere zuerst das gespeicherte Deck.")
                protected.add(pair[0])
    # Protect upgraded/misprinted instances and keep all their index keys valid.
    modifications = run.get("card_mods") or {}
    if not isinstance(modifications,dict):
        raise ValueError("Die Kartenmodifikationen konnten nicht geprüft werden.")
    for key in modifications:
        try:
            index = int(key)
        except (ValueError,TypeError):
            raise ValueError("Die Kartenmodifikationen konnten nicht geprüft werden.")
        if not valid_index(index,pool):
            raise ValueError("Eine Kartenmodifikation verweist auf eine ungültige Kartenposition.")
        protected.add(index)
    spare = defaultdict(list)
    for i,cid in enumerate(pool):
        if i not in protected and loaded(cid):
            spare[cid].append(i)
    return pool, selected, protected, spare

def row(cid):
    return {**legacy.metadata(cid), "kind":legacy.card_kind(cid), "group":legacy.card_key(cid)}

def target_cap(run,cid):
    if legacy.is_token(cid):
        return 0
    from approved_relics import card_limit
    native = card_limit(run,cid)
    return COPY_LIMIT if native is None else min(COPY_LIMIT,max(0,int(native)))

def candidates(run,pool,selected):
    # Count copies by the game's rules, including alternate artwork/aliases.
    groups = Counter(legacy.card_key(cid) for cid in pool if loaded(cid))
    deck = Counter(pool[i] for i in selected if loaded(pool[i]))
    out = []
    profile = legacy.profile_snapshot()
    for cid,n in deck.items():
        # Existing random-pool cards retain their original duplication
        # behavior; ordinary cards must be currently permitted.
        if not legacy.random_cards.is_random(cid):
            try:
                if not legacy.card_permission(cid, profile):
                    continue
            except Exception:
                # The original deck-copy mode remains usable if optional
                # character metadata is broken. Native copy caps still apply.
                pass
        owned, cap = groups[legacy.card_key(cid)], target_cap(run,cid)
        if owned < cap:
            out.append({**row(cid),"count":owned,"inDeck":n,"copyLimit":cap})
    return sorted(out,key=lambda r:(r["extra"],r["name"].casefold(),r["id"]))

def themed_candidates(run,pool,selected,include_others=False):
    # This optional extension must never make the existing duplication
    # feature unavailable if another mod's character metadata is malformed.
    try:
        sources,name,reason=character_cards.catalog(run)
        groups=Counter(legacy.card_key(cid) for cid in pool if loaded(cid))
        deck=Counter(pool[i] for i in selected if loaded(pool[i]))
        out=[]
        if reason.startswith("Bei diesem Zufalls"):
            return [],name,reason
        selected_ids=[pool[i] for i in selected if loaded(pool[i])]
        profile=legacy.profile_snapshot()
        def eligible(cid):
            try:
                return loaded(cid) and legacy.valid_id(cid) and groups[legacy.card_key(cid)]<target_cap(run,cid) and legacy.card_permission(cid,profile)
            except Exception:
                return False
        ranked=forge_strategy.recommend(run,selected_ids,sources)
        ranked={cid:fit for cid,fit in ranked.items() if eligible(cid)}
        ranked=forge_support.extend(run,selected_ids,sources,ranked,eligible)
        if include_others:
            for cid,labels in sources.items():
                if cid not in ranked and eligible(cid):
                    ranked[cid]={"score":-100,"reasons":[forge_support.OTHER],"sources":labels,"other":True}
        for cid,fit in ranked.items():
            owned,cap=groups[legacy.card_key(cid)],target_cap(run,cid)
            if owned<cap:
                out.append({**row(cid),"count":owned,"inDeck":deck[cid],
                            "copyLimit":cap,"sources":fit["sources"],"fit":fit["score"],"fitReasons":fit["reasons"],"other":fit.get("other",False),"standard":forge_support.is_standard(cid) and not fit.get("other",False)})
        out.sort(key=lambda r:(-r["fit"],r["name"].casefold(),r["id"]))
        return out,name,"" if out else (reason or "Keine weiteren passenden Karten für dein aktuelles Deck gefunden.")
    except Exception as exc:
        # Optional data failure: report a useful message in this tab,
        # leave the original Deck-only trade and protections working.
        return [],"Duellant","Charakterkarten konnten nicht ermittelt werden: "+str(exc)

def revision(run,pool,selected,protected):
    # A stale UI (another shop action, edited deck or repeat network request)
    # must not pay for a card using a different pool layout.
    value=[run.get("started_at"),run.get("_save_slot"),run.get("character"),
           run.get("loop"),run.get("round"),run.get("variant"),run.get("pack_ids"),run.get(deck_templates.FIELD),
           pool,selected,sorted(protected)]
    return sha256(json.dumps(value,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()

def view(run,value=None):
    value=dict(value or {})
    value.setdefault("reference",run.get(deck_templates.FIELD,"auto"))
    reason = ready(run)
    if reason:
        return {"open":False,"reason":reason,"cost":growth.forge_cost(run,COST)}
    try:
        pool, selected, protected, spare = inspect(run)
        forged = forged_groups(run)
    except ValueError as exc:
        return {"open":False,"reason":str(exc),"cost":growth.forge_cost(run,COST)}
    template=deck_templates.selected(value)
    required=deck_templates.requirements(run,template) if template else []
    template_groups={r["group"] for r in required}
    template_targets=[dict(r,inDeck=r["current"]) for r in required if r["craftable"]>0]
    totals = Counter(legacy.card_key(cid) for cid in pool if loaded(cid))
    fodder = []
    for cid,indexes in spare.items():
        info = row(cid)
        group = info["group"]
        fodder.append({**info,"count":len(indexes),"poolCount":totals[group],
                       "autoProtected":group in forged or group in template_groups,"templateProtected":group in template_groups})
    fodder.sort(key=lambda r:(r["extra"],r["name"].casefold(),r["id"]))
    all_themed,name,theme_reason=themed_candidates(run,pool,selected,include_others=True)
    themed=[r for r in all_themed if not r["other"]]
    others=[r for r in all_themed if r["other"]]
    return {"open":True,"cost":growth.forge_cost(run,COST),"revision":revision(run,pool,selected,protected),
            "targets":candidates(run,pool,selected),"character_targets":themed,"character_other_targets":others,
            "template_targets":template_targets,"activeTemplate":deck_templates.summary(template) if template else None,
            "templateMissing":sum(r["missing"] for r in required),"templateCraftable":sum(r["craftable"] for r in required),
            "templateRandomPool":bool(template and legacy.random_cards.has_pool(run)),
            "character_name":name,"character_reason":theme_reason,"fodder":fodder,
            "spares":sum(len(indexes) for indexes in spare.values()),
            "protected":len(protected)}

def exchange(run,value):
    value=dict(value)
    value.setdefault("reference",run.get(deck_templates.FIELD,"auto"))
    reason = ready(run)
    if reason:
        raise ValueError(reason)
    pool, selected, protected, spare = inspect(run)
    forged = forged_groups(run)
    if value.get("revision") != revision(run,pool,selected,protected):
        raise ValueError("Der Kartenpool wurde geändert. Bitte aktualisiere die Schmiede.")
    picks, target = value.get("cards"),value.get("target")
    quantity = value.get("quantity", 1)
    if type(quantity) is not int or not 1 <= quantity <= COPY_LIMIT:
        raise ValueError("Wähle eine Menge zwischen eins und drei.")
    required = growth.forge_cost(run,COST) * quantity
    if not isinstance(picks,list) or len(picks)!=required or not all(type(cid) is int for cid in picks):
        raise ValueError(f"Wähle genau {required} ungenutzte Kartenexemplare.")
    if type(target) is not int:
        raise ValueError("Ungültige Wunschkarte.")
    if legacy.is_token(target) or any(legacy.is_token(cid) for cid in picks):
        raise ValueError(legacy.TOKEN_REASON)
    # Keep original Deck copy targets unchanged. Additional targets are
    # independently rebuilt from live character sources on the server.
    template=deck_templates.selected(value)
    required_cards=deck_templates.requirements(run,template) if template else []
    if value.get("targetMode")=="template":
        choice=next((r for r in required_cards if r["id"]==target and r["craftable"]>0),None)
    else:
        mode=value.get("targetMode")
        choice = next((r for r in candidates(run,pool,selected) if r["id"] == target), None) if mode!="character" else None
        if choice is None and mode!="deck":
            themed,_,_=themed_candidates(run,pool,selected,include_others=(mode=="character" and value.get("includeOther") is True))
            choice = next((r for r in themed if r["id"] == target), None)
    if choice is None:
        raise ValueError("Die Wunschkarte gehört nicht zu diesem Deck oder Charakter oder das Kopienlimit ist erreicht.")
    if choice["count"] + quantity > choice["copyLimit"]:
        raise ValueError("Das Kopienlimit würde überschritten.")
    target_group = legacy.card_key(target)
    # Template cards are never payment in template mode; manual trades in
    # legacy modes retain their prior behavior. The auto picker protects
    # all chosen template identities in every mode.
    template_groups={r["group"] for r in required_cards} if value.get("targetMode")=="template" else set()
    indexes = set()
    for cid,n in Counter(picks).items():
        if cid not in spare or n > len(spare[cid]):
            raise ValueError("Mindestens eine Opferkarte ist nicht mehr frei verfügbar.")
        if legacy.card_key(cid) == target_group:
            raise ValueError("Opfere keine Kopie deiner gewählten Wunschkarte.")
        if legacy.card_key(cid) in template_groups:
            raise ValueError("Karten der gewählten Deckvorlage sind bei diesem Tausch geschützt.")
        indexes.update(spare[cid][-n:])
    if len(indexes)!=required or indexes & protected:
        raise ValueError("Der Tausch würde eine geschützte Karte entfernen.")
    # Rebuild once and remap every known index reference. Preserve order and
    # copies in the active and saved decks, including special card instances.
    old_deck = [pool[i] for i in selected]
    remap, new_pool = {}, []
    for i,cid in enumerate(pool):
        if i not in indexes:
            remap[i] = len(new_pool)
            new_pool.append(cid)
    new_pool.extend([target] * quantity)
    if sum(legacy.card_key(cid)==target_group for cid in new_pool if loaded(cid)) > target_cap(run,target):
        raise ValueError("Das Kopienlimit würde überschritten.")
    # The copy goes into the pool, not automatically into the selected Deck.
    run["pool"] = new_pool
    run["selected"] = [remap[i] for i in selected]
    if run.get("card_mods"):
        run["card_mods"] = {str(remap[int(k)]):v for k,v in run["card_mods"].items()}
    if run.get("deck_slots") is not None:
        run["deck_slots"] = [None if slot is None else [[remap[i],cid] for i,cid in slot] for slot in run["deck_slots"]]
    if type(run.get("new_cards_from")) is int:
        mark = max(0,min(len(pool),run["new_cards_from"]))
        run["new_cards_from"] = mark - sum(i < mark for i in indexes)
    if [new_pool[i] for i in run["selected"]] != old_deck:
        raise ValueError("Das aktuelle Deck wurde verändert; der Tausch wird abgebrochen.")
    # All copies of an identity (including alternative artwork) become
    # excluded from auto-selection for the rest of the run. Manual trade
    # protections and eligibility remain unchanged.
    forged.add(target_group)
    run[FORGED_FIELD] = sorted(forged)
    return {"card":row(target),"paid":required,"quantity":quantity,"pool":len(new_pool)}

def dispatch(name,value,save,run,data):
    if name == "card-forge-view":
        return view(run,value)
    if name != "card-forge-trade":
        raise ValueError("Unbekannter Befehl für die Kartenschmiede.")
    # Nothing on the real run changes unless all checks and saving succeed.
    trial = deepcopy(run)
    result = exchange(trial,value)
    save.write(data)  # unchanged ModSave; flag persistence for mod transport
    game.save(trial)
    run.clear()
    run.update(trial)
    return result
