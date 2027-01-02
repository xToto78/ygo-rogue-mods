"""Read-only run deck advice and explicit, validated selection-only application.

References are resolved from the active game registry: no third-party deck,
card, picture or character data is shipped with this module.
"""
from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
import json
import re
import campaign as game
from . import ascension, legacy, character_cards, deck_templates, deck_strategy as strategy

STAGES = {"draft", "shop", "routes"}
MODES = {"auto", "tier3", "endless", "theme"}
STALE = "Das Deck oder der Run wurde geändert. Bitte aktualisiere den Vorschlag."

def loaded(cid):
    return legacy.deck_card(cid)

def number(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default

def data(cid):
    card = game.BY_ID.get(cid) or {}
    return card.get("data") or {}

def identity(cid):
    return legacy.card_key(cid)

def print_key(cid):
    # Reference matching should not treat differently named cards with a
    # shared copy limit as interchangeable (e.g. conditional name aliases).
    try:
        return str(game.print_identity(cid))
    except (AttributeError, KeyError, TypeError, ValueError):
        return str(game.BY_ID[cid].get("name", cid))

def ready(run):
    if not ascension.solo(run) or run.get("stage") not in STAGES:
        return "Der Deck-Helfer ist nur zwischen Duellen eines aktiven Solo-Runs verfügbar."
    import content
    if ascension.pending_rewards(run):
        return "Schließe zuerst die ausstehenden Belohnungen ab."
    char = content.CHARACTERS[run["character"]]
    if content.fixed_deck(run) or content.copies_deck(run) or char.get("engine_deck"):
        return "Für feste oder geliehene Decks ist der Deck-Helfer nicht verfügbar."
    return ""

def inspect(run):
    pool, selected = run.get("pool"), run.get("selected")
    if (not isinstance(pool, list) or not isinstance(selected, list)
            or not all(type(cid) is int and cid in game.BY_ID for cid in pool)
            or not all(type(i) is int and 0 <= i < len(pool) for i in selected)
            or len(set(selected)) != len(selected)):
        raise ValueError("Der Kartenpool oder die aktuelle Deckauswahl konnte nicht geprüft werden.")
    return pool, selected

def clean_ref(row):
    if not isinstance(row, dict):
        return None
    main, extra = row.get("main"), row.get("extra", [])
    if not isinstance(main, (list, tuple)) or not isinstance(extra, (list, tuple)):
        return None
    if len(main) > 100 or len(extra) > 50:
        return None
    # Missing cards are not suggested or added. The deck must still have
    # at least one usable main-deck card to serve as a reference.
    main = [cid for cid in main if loaded(cid) and not game.is_extra(cid)]
    extra = [cid for cid in extra if loaded(cid) and game.is_extra(cid)]
    return {"main": main, "extra": extra} if main else None

def read_reference(deck_files, row):
    try:
        return deck_files.read(row["deck"], row)
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        # A registered deck can fail the collector's stricter list even when
        # its loaded cards are useful for advice. Read only the registered
        # YDK inside the game's deck directory, not arbitrary client paths.
        from pathlib import Path
        root = Path(deck_files.ROOT).resolve()
        name = row["deck"]
        index = root / "index.json"
        if index.is_file():
            name = json.loads(index.read_text(encoding="utf-8")).get(name,name)
        path = (root / (name+".ydk")).resolve()
        if root not in path.parents or path.stat().st_size > 64*1024:
            raise ValueError("Invalid reference deck.")
        out={"main":[],"extra":[]}
        zone="main"
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line=line.strip()
            if line=="#main":zone="main"
            elif line=="#extra":zone="extra"
            elif line=="!side":zone="side"
            elif line and line.isdecimal() and zone in out:
                out[zone].append(int(line))
        return out

def references(run, value):
    import content
    char = run["character"]
    out = {3: [], 4: []}
    def add(tier, row):
        ref = clean_ref(row)
        if tier in out and ref and ref not in out[tier]:
            out[tier].append(ref)

    # Exact same source the Free Duels menu uses; labels can combine tiers.
    for t in deck_templates.catalog():
        if t["character"] != char:continue
        if re.search(r"\btier\s*3\b",t["label"],re.I):add(3,t)
        if re.search(r"\b(?:endless|endlos|tier\s*4)\b",t["label"],re.I):add(4,t)
    # Read the installed game's normal opponent/Free Duel registrations.
    # Older installs and individual characters may lack one of the tiers.
    try:
        import deck_files
        fixed = getattr(content, "FIXED_OPPONENTS", {}) or {}
        rows = fixed.get(str(char), fixed.get(char, []))
        if not isinstance(rows, (list, tuple)):
            rows = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            tier = number(row.get("tier"))
            if tier not in out:
                continue
            try:
                add(tier, read_reference(deck_files, row))
            except (OSError, KeyError, ValueError, TypeError, AttributeError):
                pass
    except ImportError:
        pass
    for tier in (3, 4):
        if out[tier]:
            continue
        try:
            # The native endless catalog may not define a deck for an
            # additional character. Do not silently relabel a Tier 3 deck.
            record = content.opponent_record(0 if tier == 4 else 7, char, 1 if tier == 4 else 0)
            if isinstance(record, dict) and number(record.get("tier")) == tier:
                add(tier, record)
        except (OSError, KeyError, IndexError, ValueError, TypeError, AttributeError):
            pass
    # The game's client-side Free Duel catalog can include additional
    # variants of the same duelist. Limit input and never trust it for
    # authorization, legality or ownership: it supplies ranking cues only.
    client = value.get("references")
    if isinstance(client, dict) and client.get("character") == char:
        rows = client.get("rows", [])
        if isinstance(rows, list):
            for row in rows[:40]:
                if isinstance(row, dict):
                    add(number(row.get("tier")), row)
    # Several native catalogs label a reused Tier 3 list "Endless". A
    # different order or artwork is not a genuinely different reference.
    def signature(r):
        return tuple(tuple(sorted(Counter(print_key(c) for c in r[z]).items())) for z in ("main","extra"))
    tier3={signature(r) for r in out[3]}
    out[4]=[r for r in out[4] if signature(r) not in tier3]
    return out

def primary_cards(run):
    import content, storage
    signatures = {cid for cid in run.get("guaranteed", []) or [] if loaded(cid)}
    packs = getattr(content, "PACK_BY_ID", {}) or {}
    loadout = character_cards.active_loadout(run, content, storage.profile()) or {}
    if not signatures:
        by_name=getattr(game,"BY_NAME",{}) or {}
        for label in list(loadout.get("cards") or [])+list(loadout.get("starter_core") or []):
            c=by_name.get(label) if isinstance(label,str) else None
            if isinstance(c,dict) and loaded(c.get("id")):signatures.add(c["id"])
            elif loaded(label):signatures.add(label)
    pids = list(run.get("pack_ids") or loadout.get("starting_packs") or [])
    pid = pids[0] if pids else loadout.get("pack")
    if pid == "character":
        pid = loadout.get("pack")
    pack = packs.get(pid, {}) if isinstance(pid, str) else {}
    ids = set(signatures)
    for k in ("common", "rare", "starter_support"):
        ids.update(cid for cid in pack.get(k, []) or [] if loaded(cid))
    for slot in pack.get("slots", []) or []:
        if isinstance(slot, dict):
            ids.update(cid for cid in slot.get("from", []) or [] if loaded(cid))
    return signatures, ids

def sets(cid):
    codes = data(cid).get("setcodes") or []
    if not isinstance(codes, (list, tuple)):
        return set()
    return {number(c) & 0xFFF for c in codes if number(c) & 0xFFF}

def theme_codes(signatures, primary, ref):
    sig = Counter(code for cid in signatures for code in sets(cid))
    pack = Counter(code for cid in primary for code in sets(cid))
    refs = Counter(code for cid in set(ref) for code in sets(cid))
    # Pick a small group of dominant, supported archetype codes. Broad
    # generic packs must not drown out the active variant's signature cards.
    ranking = {code: 8*sig[code] + min(pack[code], 8) + min(refs[code], 5)
               for code in set(sig) | set(pack) | set(refs)}
    return {c for c in sorted(ranking, key=lambda x: (-ranking[x], x))[:4]
            if ranking[c] >= 3}

def select_reference(refs, mode, run, pool, signatures, primary):
    if mode == "theme":
        return "theme", {"main": [], "extra": []}
    tier = {"tier3": 3, "endless": 4}.get(mode)
    choices = [(t, r) for t in (3,4) for r in refs[t] if tier is None or t==tier]
    # Explicit modes must never silently use another mode's template.
    if not choices:
        return ("endless-opt" if mode=="endless" else "theme"), {"main": [], "extra": []}
    sig = {print_key(cid) for cid in signatures}
    personal = {print_key(cid) for cid in primary}
    owned = Counter(print_key(cid) for cid in pool)
    theme = theme_codes(signatures, primary, [])
    def fit(item):
        t,ref=item;ids=ref["main"]+ref["extra"]
        all_keys=Counter(print_key(cid) for cid in ids)
        total=max(1,len(ids))
        return (sum(10*n for k,n in all_keys.items() if k in sig)
                +sum(4*n for k,n in all_keys.items() if k in personal)
                +sum(2 for cid in ids if sets(cid)&theme)
                +sum(3*min(n,owned[k]) for k,n in all_keys.items()))/total + (.08 if t==4 else 0)
    tier,best=max(choices,key=fit)
    if mode=="auto" and run.get("variant") and primary:
        keys=[print_key(cid) for cid in best["main"]+best["extra"]]
        if not (set(keys)&sig) and sum(k in personal for k in keys)<max(2,len(keys)//6):
            return "theme", {"main": [], "extra": []}
    return ("endless" if tier==4 else "tier3"),best

def relic_tests(run):
    import content
    tests = []
    # Only use structured native affinity data. Never execute arbitrary
    # card or relic text, and don't guess that cursed relics are bonuses.
    for key in dict.fromkeys(run.get("artifacts") or []):
        if not isinstance(key, str) or key.startswith("cursed_"):
            continue
        test = None
        try:
            import archetype_relics
            test = archetype_relics.weight_test(key, run)
        except (ImportError, KeyError, AttributeError, TypeError, ValueError):
            pass
        if not callable(test):
            try:
                import relic_affinity
                ids = relic_affinity.theme_card_lists().get(key)
                if isinstance(ids, (list, tuple, set, frozenset)) and ids:
                    ids = set(ids)
                    test = lambda card, ids=ids: card["id"] in ids
            except (ImportError, KeyError, AttributeError, TypeError, ValueError):
                pass
        if callable(test):
            art = getattr(content, "ARTIFACTS", {}).get(key)
            name = art[0] if isinstance(art, (list, tuple)) and art else key
            tests.append((str(name), test))
    return tests

def relic_match(cid, test):
    try:
        return bool(test(game.BY_ID[cid]))
    except (KeyError, AttributeError, TypeError, ValueError):
        return False

def zones(ids):
    c = Counter(legacy.card_kind(cid) for cid in ids if not game.is_extra(cid))
    return dict(main=sum(c.values()),extra=sum(game.is_extra(cid) for cid in ids),
                monster=c["Monster"],spell=c["Zauber"],trap=c["Falle"])

def view(run, value):
    reason = ready(run)
    if reason:
        return {"open": False, "reason": reason}
    import content, approved_relics, mod_deck_rules
    pool, selected = inspect(run)
    # Keep physical indices intact. Tokens already in a legacy pool may be
    # inspected or deselected, but never count as candidates/material.
    usable_indices=[i for i,cid in enumerate(pool) if loaded(cid)]
    usable_pool=[pool[i] for i in usable_indices]
    mode = value.get("reference", run.get(deck_templates.FIELD,"auto"))
    value=dict(value,reference=mode)
    template=deck_templates.selected(value)
    if isinstance(mode,str) and mode.startswith("template:") and template is None:
        return {"open":False,"reason":"Diese Deckvorlage ist nicht mehr verfügbar. Wähle eine andere Vorlage.",
                "templates":[deck_templates.summary(t) for t in deck_templates.catalog()]}
    if not isinstance(mode, str) or (mode not in MODES and template is None):
        mode = "auto"
    refs = references(run, value) if not template else {3:[],4:[]}
    signatures, primary = primary_cards(run)
    try:
        sources, name, _ = character_cards.catalog(run)
    except Exception:
        sources = {}
        name = str(content.CHARACTERS[run["character"]].get("name", "Duellant"))
        if run.get("variant_name"):
            name += " · " + str(run["variant_name"])
    source, ref = ("template",template) if template else select_reference(refs, mode, run, usable_pool, signatures, primary)
    ref_ids = ref["main"] + ref["extra"]
    wanted = Counter(print_key(cid) for cid in ref_ids)
    focused=bool(template) or (mode in ("tier3","endless") and source in ("tier3","endless"))
    optimized=source=="endless-opt"
    thematic=mode=="theme" or (source=="theme" and not optimized)
    # Reference modes use the selected template's archetype signals;
    # character mode uses only the actual loadout. Automatic is hybrid.
    codes = theme_codes(set(),set(),ref_ids) if focused else theme_codes(signatures,primary,ref_ids)
    ref_weight=64 if focused and source=="tier3" else 61 if focused else 20 if ref_ids else 0
    strength_weight=1.65 if optimized else 1.10 if focused and source=="endless" else 1.0
    style_weight=.78 if focused else 1.05 if optimized else 1.25 if thematic else 1.0
    sig_weight,personal_weight,theme_weight=(5,2,11) if focused else (7,2,12) if optimized else (28,15,24) if thematic else (15,5,13)
    # Use exact template copy quotas, not a binary membership bonus.
    # A non-reference duplicate does not inherit the reference premium.
    duplicate_cost=4 if focused else 7 if optimized else 5
    owned = Counter(print_key(cid) for cid in usable_pool)
    owned_limits = Counter(identity(cid) for cid in usable_pool)
    caps = {}
    template_profile=legacy.profile_snapshot() if template else None
    def cap(cid):
        if cid not in caps:
            if not loaded(cid):
                caps[cid]=0
                return 0
            native = approved_relics.card_limit(run, cid)
            caps[cid] = max(len(pool), 100) if native is None else max(0, int(native))
            if template and not legacy.random_cards.is_random(cid):
                try:
                    if not legacy.card_permission(cid,template_profile):caps[cid]=0
                except Exception:caps[cid]=0
        return caps[cid]
    group_caps = {}
    for cid in set(usable_pool):
        k=identity(cid)
        group_caps[k] = min(group_caps.get(k, cap(cid)), cap(cid))
    minimum = max(0, int(approved_relics.minimum(run)))
    maximum = max(0, int(mod_deck_rules.main_max(run)))
    extra_max = max(0, int(mod_deck_rules.extra_max(run)))
    target = min(minimum, maximum)
    if template:
        # Gradually expand from the native minimum toward the full template
        # rather than forcing unrelated fillers into all 40 slots.
        available=Counter();groups=Counter()
        for cid in usable_pool:
            if game.is_extra(cid):continue
            k=print_key(cid);g=identity(cid)
            if available[k]<wanted[k] and groups[g]<group_caps[g]:
                available[k]+=1;groups[g]+=1
        target=min(maximum,max(minimum,min(len(ref["main"]),sum(available.values()))))
    tests = relic_tests(run)
    primary_keys = {print_key(cid) for cid in primary}
    signature_keys = {print_key(cid) for cid in signatures}
    source_keys = {print_key(cid) for cid in sources}
    import storage
    char=content.CHARACTERS[run["character"]]
    loadout=character_cards.active_loadout(run,content,storage.profile()) or {}
    relevant=set(usable_pool)|set(ref_ids)|set(signatures)|set(primary)
    descs={cid:strategy.describe(cid) for cid in relevant}
    style=strategy.detect(run,char,loadout,descs,usable_pool,signatures,primary,[] if focused else ref_ids)
    if template:
        owner=content.CHARACTERS[template["character"]] if template["character"]>=0 else {"name":template["name"]}
        # Cross-character recipes must not inherit the active character's
        # default strategy title. The chosen cards are the evidence.
        context=dict(run,variant=0,variant_name=None,artifacts=[])
        fallback=strategy.detect(context,owner,{},descs,ref_ids,set(),set(ref_ids),ref_ids)
        style=strategy.reference_style([descs[c] for c in ref_ids],fallback)
    elif focused:style=strategy.reference_style([descs[c] for c in ref_ids],style)
    style_title,style_tip=strategy.STRATEGIES[style]
    curated = strategy.TRAP_BODIES|strategy.TRAP_SUPPORT|{"mystical beast of serket"} if style=="trap" else (
        strategy.EXODIA if style=="exodia" else {"necrovalley","gravekeeper's commandant","gravekeeper's recruiter","gravekeeper's spy","gravekeeper's descendant","imperial tombs of necrovalley"} if style=="gravekeeper" else set())
    if style in strategy.ENGINE_TERMS:
        curated |= {m["name"] for m in descs.values() if strategy.engine_member(m,style)}
    # Resolve curated tactical supports only if present in the installed game.
    if curated or optimized:
        for cid,c in game.BY_ID.items():
            n=strategy.norm(c.get("name"))
            if cid not in descs and loaded(cid) and (n in curated or (optimized and strategy.PREMIUM.get(n,0)>=15)):
                descs[cid]=strategy.describe(cid)
    actual_main=[descs[c] for c in usable_pool if not descs[c]["extra"] and cap(c)>0]
    actual_extra=[descs[c] for c in dict.fromkeys(usable_pool) if descs[c]["extra"] and cap(c)>0]
    exodia_owned={m["name"] for m in actual_main}&strategy.EXODIA
    available_names={m["name"] for m in actual_main}
    core_names={descs[c]["name"] for c in signatures if c in descs}
    role_targets=strategy.targets(style,target,[descs[c] for c in ref["main"]] if focused else [])
    if optimized:
        role_targets["access"]=max(role_targets["access"],round(target*.22))
        role_targets["disrupt"]=max(role_targets["disrupt"],round(target*.32))
        if style not in ("exodia","burn"):role_targets["body"]=max(role_targets["body"],round(target*.42))
    # Pool-wide material checks keep unusable cards from winning just
    # because they are part of the template.
    fusion_available=any(strategy.possible_extra(e,actual_main) for e in actual_extra if e["typ"]&0x40) if any("@fusion" in m["deps"] for m in descs.values()) else False
    ritual_available=any(m["ritual"] and any(strategy.ritual_match(m,x) for x in actual_main) for m in actual_main)
    mods=run.get("card_mods") or {}
    selected_set=set(selected)
    meta={}
    for cid,m in descs.items():
        key=print_key(cid);theme=bool(sets(cid)&codes)
        personal=key in primary_keys;signature=key in signature_keys
        matching=[n for n,test in tests if relic_match(cid,test)]
        engine=strategy.engine_member(m,style)
        base=strength_weight*m["strength"]+style_weight*strategy.style_bonus(m,style)
        base+=(sig_weight if signature else 0)+(personal_weight if personal else 0)+(theme_weight if theme else 0)
        if focused and engine:base+=10
        if thematic and engine:base+=12
        if optimized:
            base+=10*(m["search"] or m["draw"] or m["summon_deck"])+9*m["interaction"]+5*m["self_summon"]
            base-=10*(m["tribute"] and not m["self_summon"] and not engine and m["name"]!="mystical beast of serket")
        base+=min(20 if optimized else 16, (9 if optimized else 5 if focused else 7)*len(matching))
        if m["quoted"] & core_names:base+=4 if focused else 18 if thematic else 10
        if key in source_keys:base+=1 if focused or optimized else 3
        if run.get("variant") and (signature or theme) and not focused:base+=7
        if style=="exodia" and m["name"] in strategy.EXODIA:
            base+=45 if len(exodia_owned)==5 else -36
        if not m["extra"] and any(m["name"] in x["quoted"] and x["typ"]&(0x40|0x2000|0x800000|0x4000000) for x in actual_extra):
            base+=9 if m["kind"]=="Monster" else 3
        if m["name"] in {"jinzo","royal decree"} and style=="trap":base-=15
        if not m["extra"]:
            unavailable=[]
            for req in m["deps"]:
                if req=="@fusion":
                    if not fusion_available:unavailable.append(req)
                elif req=="@ritual":
                    if not ritual_available:unavailable.append(req)
                elif not strategy.matches(req,available_names):unavailable.append(req)
            if m["ritual"] and not any(strategy.ritual_match(m,x) for x in actual_main):unavailable.append("ritual")
            if m["ritual_route"] and not any(x["ritual"] and strategy.ritual_match(x,m) for x in actual_main):unavailable.append("ritual")
            if m["name"]=="temple of the kings" and sum(x["kind"]=="Falle" for x in actual_main)<3 and "mystical beast of serket" not in available_names:unavailable.append("traps")
            base-=125*len(set(unavailable))
        else:unavailable=[]
        meta[cid]=dict(m,key=key,theme=theme,personal=personal,signature=signature,
                       matching=matching,base=base,dead=bool(unavailable),roles=strategy.roles(m))
    chosen=[];used=Counter();used_print=Counter();role_counts=Counter()
    remaining=set(usable_indices)
    identities={cid:identity(cid) for cid in set(usable_pool)}
    def allowed(i):return used[identities[pool[i]]] < group_caps[identities[pool[i]]]
    def increment(i):
        cid=pool[i];m=meta[cid];chosen.append(i);remaining.remove(i)
        used[identities[cid]]+=1;used_print[m["key"]]+=1;role_counts.update(m["roles"])
    def base_instance(i):
        m=meta[pool[i]]
        return m["base"]+(.25 if i in selected_set else 0)+(5 if str(i) in mods or i in mods else 0)
    def reference_bonus(key,count):
        return ref_weight*min(count,wanted[key])
    def copy_value(key,count):
        return reference_bonus(key,count)-duplicate_cost*count*(count-1)/2
    def marginal(key,count):
        return copy_value(key,count+1)-copy_value(key,count)
    def score(i):
        m=meta[pool[i]];key=m["key"]
        points=base_instance(i)+marginal(key,used_print[key])
        for role,n in m["roles"].items():
            if n and role_counts[role]<role_targets[role]:points+=13 if role=="body" else 7
        if m["kind"]=="Falle" and style not in ("trap","burn"):
            points-=max(0,role_counts["trap"]-role_targets["trap"])*2
        if m["tribute"] and not m["self_summon"] and role_counts["body"]<max(2,target//5):points-=9
        return (points,-i)
    for _ in range(target):
        candidates=[i for i in remaining if not meta[pool[i]]["extra"] and allowed(i)]
        if not candidates:break
        # Explicit Free Duel choice is a recipe, not an archetype guess.
        # Always use owned eligible template copies first; fillers only to
        # meet the run's minimum. Preserve advisory dependency warnings.
        if template:
            exact=[i for i in candidates if used_print[meta[pool[i]]["key"]]<wanted[meta[pool[i]]["key"]]]
            if exact:candidates=exact
        increment(max(candidates,key=score))
    main_chosen=len(chosen)
    # Whole-deck repair: bounded deterministic swap search. Cards with no
    # actual partners cannot win merely because of their reference rank.
    def evaluate(indices):
        ms=[meta[pool[i]] for i in indices]
        counts=Counter(x["key"] for x in ms);roles=Counter()
        for x in ms:roles.update(x["roles"])
        points=sum(base_instance(i) for i in indices)
        points+=sum(copy_value(k,n) for k,n in counts.items())
        points-=sum((17 if r=="body" else 8)*max(0,goal-roles[r]) for r,goal in role_targets.items())
        names={x["name"] for x in ms}
        fusion_ok=any(strategy.possible_extra(e,ms) for e in actual_extra if e["typ"]&0x40) if any("@fusion" in x["deps"] for x in ms) else False
        for x in ms:
            unmet=0
            for req in x["deps"]:
                if req=="@fusion":unmet+=not fusion_ok
                elif req=="@ritual":unmet+=not any(y["ritual"] and any(strategy.ritual_match(y,z) for z in ms) for y in ms)
                else:unmet+=not strategy.matches(req,names)
            if x["ritual"]:unmet+=not any(strategy.ritual_match(x,y) for y in ms)
            if x["ritual_route"]:unmet+=not any(y["ritual"] and strategy.ritual_match(y,x) for y in ms)
            if x["name"]=="temple of the kings" and roles["trap"]<3 and "mystical beast of serket" not in names:unmet+=1
            if x["name"]=="mystical beast of serket" and roles["body"]<2:unmet+=1
            points-=115*unmet
            if x["quoted"] & (names-{x["name"]}):points+=5
        if style=="trap":points-=12*max(0,role_targets["trap"]-roles["trap"])
        if style=="exodia" and len(exodia_owned)==5 and strategy.EXODIA<=names:points+=125
        # Small reward for building a real next step into the Main Deck,
        # without turning the entire deck into Extra Deck material.
        if style in ("synchro","xyz","link"):
            bit={"synchro":0x2000,"xyz":0x800000,"link":0x4000000}[style]
            points+=6*min(3,sum(strategy.possible_extra(e,ms) for e in actual_extra if e["typ"]&bit))
        return points
    if not template and main_chosen==target and target:
        current=evaluate(chosen)
        for _ in range(2):
            main_meta=[meta[pool[i]] for i in chosen]
            current_counts=Counter(meta[pool[i]]["key"] for i in chosen)
            # Repair candidates must respect the same mode objective, not
            # just the old general card score.
            def remove_value(i):
                key=meta[pool[i]]["key"]
                return base_instance(i)+marginal(key,current_counts[key]-1)-95*bool(strategy.missing_conditions(meta[pool[i]],main_meta,actual_extra,style))
            def add_value(i):
                key=meta[pool[i]]["key"]
                return base_instance(i)+marginal(key,current_counts[key])
            bad=sorted(chosen,key=lambda i:(remove_value(i),i))[:8]
            outside=sorted((i for i in remaining if not meta[pool[i]]["extra"]),key=lambda i:(-add_value(i),i))[:16]
            best=None;best_score=current
            for old in bad:
                old_key=identities[pool[old]]
                for new in outside:
                    new_key=identities[pool[new]]
                    if used[new_key]-(old_key==new_key)>=group_caps[new_key]:continue
                    trial_indices=[new if i==old else i for i in chosen]
                    val=evaluate(trial_indices)
                    if val>best_score+.01:best=(old,new);best_score=val
            if best is None:break
            old,new=best;chosen=[new if i==old else i for i in chosen]
            remaining.remove(new);remaining.add(old)
            used[identities[pool[old]]]-=1;used[identities[pool[new]]]+=1;current=best_score
    # Do not recommend unsupported Extra Deck monsters just to fill slots.
    mains=[meta[pool[i]] for i in chosen];main_names={m["name"] for m in mains}
    temple=style=="trap" and {"temple of the kings","mystical beast of serket"}<=main_names and sum(m["normal"] or m["trapbody"] for m in mains)>=2
    extra_counts=Counter()
    full_recipe=bool(template and main_chosen==len(ref["main"])
                     and Counter(print_key(pool[i]) for i in chosen)==Counter(print_key(cid) for cid in ref["main"])
                     and len(ref["extra"])<=extra_max
                     and all(owned[k]>=n for k,n in wanted.items())
                     and all(group_caps.get(group,0)>=n
                             for group,n in Counter(identity(cid) for cid in ref_ids).items()))
    deferred_extra=[]
    if template and not full_recipe:
        deferred_extra=[cid for cid in dict.fromkeys(usable_pool) if meta[cid]["extra"] and wanted[meta[cid]["key"]]
                        and not strategy.possible_extra(meta[cid],mains,temple)]
    for _ in range(extra_max):
        candidates=[i for i in remaining if meta[pool[i]]["extra"] and allowed(i)
                    and (extra_counts[meta[pool[i]]["key"]]<wanted[meta[pool[i]]["key"]] if template
                         else extra_counts[meta[pool[i]]["key"]]<max(1,min(3,wanted[meta[pool[i]]["key"]])))
                    and (full_recipe or strategy.possible_extra(meta[pool[i]],mains,temple))]
        if not candidates:break
        i=max(candidates,key=lambda i:(base_instance(i)+marginal(meta[pool[i]]["key"],extra_counts[meta[pool[i]]["key"]])+min(9,meta[pool[i]]["atk"]/400)-12*extra_counts[meta[pool[i]]["key"]],-i))
        chosen.append(i);remaining.remove(i);used[identities[pool[i]]]+=1;extra_counts[meta[pool[i]]["key"]]+=1
    chosen_extra=[meta[pool[i]] for i in chosen if meta[pool[i]]["extra"]]
    # Preserve the physical order of existing deck instances when possible.
    chosen = sorted(chosen, key=lambda i:(meta[pool[i]]["extra"], i))
    if set(chosen) == selected_set:
        chosen = list(selected)
    trial = deepcopy(run)
    trial["selected"] = chosen
    valid = game.validate(trial)
    can_apply = not valid and main_chosen >= minimum
    def row(cid):
        if legacy.is_token(cid):
            # A pre-existing invalid selection is shown only as a removal.
            return {**legacy.metadata(cid),"kind":legacy.card_kind(cid),"reasons":[legacy.TOKEN_REASON],
                    "relics":[],"sources":[],"dependency":True,"missingConditions":[legacy.TOKEN_REASON],
                    "priority":-999,"templateCopies":0}
        m=meta[cid];explanations=[]
        if focused and wanted[m["key"]]:explanations.append("Referenzdeck")
        if m["signature"]:explanations.append("Schlüsselkarte")
        elif m["theme"] or (style=="trap" and m["trapbody"]):explanations.append("Passt zur Strategie")
        if m["trapbody"]:explanations.append("Fallenmonster")
        elif m["normal"]:explanations.append("Einfacher Startzug")
        if m["search"] or m["draw"]:explanations.append("Suchen und Ziehen")
        if m["interaction"]:explanations.append("Gegnerische Karten stoppen")
        if m["defense"]:explanations.append("Schutz")
        if m["fusion_route"] or m["ritual_route"]:explanations.append("Beschwörungshilfe")
        if m["matching"]:explanations.append("Relikt-Synergie")
        if m["extra"] and strategy.possible_extra(m,mains,temple):explanations.append("Passendes Beschwörungsmaterial")
        if not explanations and wanted[m["key"]]:explanations.append("Referenzdeck")
        if not explanations:explanations.append("Verfügbare Ergänzung")
        missing=strategy.missing_conditions(m,mains,chosen_extra,style) if not m["extra"] else (
            [] if strategy.possible_extra(m,mains,temple) else ["Kein erkennbarer Beschwörungsweg"])
        return {**legacy.metadata(cid),"kind":m["kind"],"reasons":explanations[:3],
                "relics":m["matching"],"sources":sources.get(cid,[]),"dependency":bool(missing),"missingConditions":missing,
                "priority":round(m["base"]+reference_bonus(m["key"],1)),"templateCopies":wanted[m["key"]]}
    cur=Counter(pool[i] for i in selected);rec=Counter(pool[i] for i in chosen);exact_owned=Counter(pool)
    rows=[dict(row(cid),current=cur[cid],recommended=rec[cid],owned=exact_owned[cid]) for cid in set(cur)|set(rec)]
    rows.sort(key=lambda r:(r["extra"],-r["priority"],r["name"].casefold(),r["id"]))
    wishes=[];seen=set()
    try:
        import unlocks
        profile=storage.profile()
        allowed_card=lambda cid:loaded(cid) and unlocks.card_allowed(game.BY_ID[cid],profile)
    except ImportError:
        allowed_card=loaded
    required={req for x in actual_main if x["name"] in core_names or x["name"]=="mystical beast of serket"
              for req in x["deps"] if not req.startswith("@")}
    def wish_score(cid):
        m=meta[cid]
        # Prioritize the missing part of an owned engine and reachable
        # booster sources before exotic unrelated trap monsters.
        return (m["base"]+45*(m["name"] in required)+20*m["signature"]+
                20*(cid in sources)+reference_bonus(m["key"],1)+18*(optimized and strategy.PREMIUM.get(m["name"],0)>=15)+
                25*(style=="trap" and m["name"] in {"temple of the kings","embodiment of apophis","tiki curse","tiki soul","metal reflect slime","swamp mirrorer"})+
                40*(style=="exodia" and m["name"] in strategy.EXODIA))
    candidates=[] if template else sorted(meta,key=lambda cid:(-wish_score(cid),cid))
    for cid in candidates:
        m=meta[cid];key=m["key"]
        if key in seen or not allowed_card(cid):continue
        if not (m["signature"] or m["theme"] or wanted[key] or m["name"] in curated or m["name"] in required or (optimized and strategy.PREMIUM.get(m["name"],0)>=15)):continue
        if style=="trap" and (m["name"].startswith("paleozoic ") or m["name"] in {"conquistador of the golden land","huaquero of the golden land","guardian of the golden land"}) and not (cid in sources or wanted[key] or m["theme"]):continue
        if m["extra"] and not strategy.possible_extra(m,mains,temple):continue
        if m["base"]<12 and not m["signature"] and m["name"] not in curated and m["name"] not in required:continue
        desired=max(wanted[key] if focused else min(2,wanted[key]),int(m["signature"] or m["theme"] or m["name"] in curated or m["name"] in required or (optimized and strategy.PREMIUM.get(m["name"],0)>=15)))
        if (m["trapbody"] or m["name"] in ("temple of the kings","necrovalley")) and not (focused and wanted[key]):desired=max(2,desired)
        if m["name"] in strategy.EXODIA:desired=1
        missing=min(max(0,desired-owned[key]),max(0,cap(cid)-owned_limits[identity(cid)]))
        if missing:
            wishes.append(dict(row(cid),missing=missing,reference=desired,owned=owned[key]));seen.add(key)
    # For an explicit recipe the wishlist is the COMPLETE missing-card
    # checklist, not a heuristic top-18 of generic recommendations.
    template_rows=deck_templates.requirements(run,template) if template else []
    deferred_keys={print_key(cid) for cid in deferred_extra}
    for ref_row in template_rows:
        if print_key(ref_row["id"]) in deferred_keys:
            ref_row["dependency"]=True
            ref_row["missingConditions"]=["Kein erkennbarer Beschwörungsweg"]
    if template:
        wishes=[dict(row(x["id"]),**{k:x[k] for k in ("missing","reference","owned","craftable","available","sources")})
                for x in template_rows if x["missing"]]
    else:wishes=wishes[:18]
    role_summary=Counter()
    for m in mains:role_summary.update(m["roles"])
    warnings=[]
    if len(usable_pool)!=len(pool):warnings.append("Spielmarken werden nicht als Deckkarten empfohlen.")
    if role_summary["body"]<max(2,role_targets["body"]*0.65) and style!="exodia":warnings.append("Dir fehlen verlässliche Karten, mit denen du Monster aufs Feld bekommst.")
    if style=="trap" and sum(m["trapbody"] for m in mains)<max(2,target//5):warnings.append("Dir fehlen passende Fallenmonster. Suche zuerst nach diesen Karten in der Wunschliste.")
    if style=="exodia" and len(exodia_owned)<5:warnings.append("Es fehlen Exodia-Teile. Bis dahin brauchst du eine spielbare Ersatzstrategie.")
    if style=="ritual" and not any(x["ritual"] and any(strategy.ritual_match(x,y) for y in mains) for x in mains):warnings.append("Es fehlt ein zusammenpassendes Ritualmonster mit Ritualzauber.")
    if any(strategy.missing_conditions(m,mains,chosen_extra,style) for m in mains):warnings.append("Einige Karten benötigen noch Unterstützung. Der vorhandene Pool lässt nicht immer eine vollständige Strategie zu.")
    if not chosen_extra and extra_max and actual_extra and style in ("fusion","synchro","xyz","link"):warnings.append("Für deine Extra-Deck-Monster ist im Vorschlag kein sicher erkennbarer Beschwörungsweg vorhanden.")
    # Include complete relevant state and the actual proposal. This prevents
    # a stale preview from applying after another action changes the run.
    fingerprint = [run.get(k) for k in ("started_at","_save_slot","slot","character","variant",
        "stage","round","loop","artifacts","cursed_artifacts","card_mods","pack_ids",
        "guaranteed","challenge_level","deck_slots")]
    revision = sha256(json.dumps([fingerprint,pool,selected,mode,source,ref,chosen,
            minimum,maximum,extra_max,sorted(caps.items())],ensure_ascii=False,
            separators=(",",":"), default=str).encode()).hexdigest()
    before = zones([pool[i] for i in selected]); after = zones([pool[i] for i in chosen])
    # Report actual template overlap (copy counts, not mere card names).
    # If two sources converge because the pool is tiny, don't fake variety.
    proposed_keys=Counter(print_key(pool[i]) for i in chosen)
    legal_owned=Counter(print_key(cid) for cid in usable_pool if cap(cid)>0)
    ref_match=sum(min(n,proposed_keys[k]) for k,n in wanted.items())
    ref_available=sum(min(n,legal_owned[k]) for k,n in wanted.items())
    if template and (len(ref["main"])>maximum or len(ref["extra"])>extra_max):warnings.append("Die Vorlage ist größer als das aktuell erlaubte Deck.")
    if deferred_extra:warnings.append("Einige Extra-Deck-Karten der Vorlage fehlen im Vorschlag, weil passende Beschwörungswege noch nicht erkennbar sind. Die vollständige Vorlage bleibt erhalten.")
    if full_recipe and any(not strategy.possible_extra(m,mains,temple) for m in chosen_extra):
        warnings.append("Die vollständige Vorlage wird beibehalten; für einige Extra-Deck-Karten ist der Beschwörungsweg nicht sicher erkennbar.")
    if template and template["unloaded"]:warnings.append("Ein Teil der Vorlage ist nicht verfügbar oder keine Deckkarte.")
    if template and any(x["missing"]>x["craftable"] for x in template_rows):warnings.append("Einige Vorlagenkarten sind durch Freigaben oder Kopienlimits nicht vollständig erstellbar.")
    return {"open":True,"character":name,"source":source,"reference":mode,
            "deferredExtra":[legacy.metadata(cid) for cid in deferred_extra],
            "templates":[deck_templates.summary(t) for t in deck_templates.catalog()] if value.get("listTemplates") else [],
            "activeTemplate":deck_templates.summary(template) if template else None,
            "templateRows":template_rows, "templateOwned":sum(min(x["owned"],x["reference"]) for x in template_rows),
            "templateTotal":sum(x["reference"] for x in template_rows),
            "options":["auto"]+(["tier3"] if refs[3] else [])+["endless","theme"],
            "hasEndless":bool(refs[4]),"referenceMatched":ref_match,"referenceAvailable":ref_available,
            "referenceTotal":len(ref_ids),"optimized":optimized, "focused":focused,
            "strategy":style_title,"strategyTip":style_tip,"strategyKey":style,"warnings":warnings,
            "bodies":role_summary["body"],"trapMonsters":sum(m["trapbody"] for m in mains),
            "current":before,"proposed":after,"minimum":minimum,"maximum":maximum,"extraMax":extra_max,
            "poolSize":len(pool),"rows":rows,"wish":wishes,"referenceSize":zones(ref_ids),
            "added":len(set(chosen)-selected_set),"removed":len(selected_set-set(chosen)),
            "changed":set(chosen)!=selected_set,"canApply":can_apply,
            "validation":str(valid) if valid else ("Nicht genug legale Karten im Pool." if not can_apply else ""),
            "relics":list(dict.fromkeys(n for n,_ in tests)),"revision":revision,
            "_selection":chosen}

def dispatch(name, value, save, run, mod_data):
    if name=="deck-helper-template":
        reason=ready(run)
        if reason:raise ValueError(reason)
        mode=value.get("reference")
        if mode not in ("auto","theme") and deck_templates.selected(value) is None:
            raise ValueError("Diese Deckvorlage ist nicht mehr verfügbar. Wähle eine andere Vorlage.")
        trial=deepcopy(run)
        # "auto" is kept too: a choice made in this run comes before the favourite deck list.
        trial[deck_templates.FIELD]=mode
        # The choice is run-local only; no deck, archive or resource changes.
        save.write(mod_data)
        game.save(trial)
        run.clear();run.update(trial)
        return {"ok":True,"reference":mode}
    if name not in ("deck-helper-view", "deck-helper-apply"):
        raise ValueError("Unbekannter Deck-Helfer-Befehl.")
    result = view(run, value)
    if name == "deck-helper-view":
        result.pop("_selection", None)
        return result
    if not result.get("open"):
        raise ValueError(result.get("reason"))
    if value.get("confirmed") is not True:
        raise ValueError("Bestätige zuerst die Deckänderung.")
    if value.get("revision") != result["revision"]:
        raise ValueError(STALE)
    if not result["canApply"] or not result["changed"]:
        raise ValueError("Der Vorschlag kann nicht übernommen werden.")
    trial = deepcopy(run)
    trial["selected"] = result["_selection"]
    if any(not loaded(trial["pool"][i]) for i in trial["selected"]) or game.validate(trial):
        raise ValueError("Der Vorschlag kann nicht übernommen werden.")
    save.write(mod_data)  # transport marks persistence; archive data unchanged
    game.save(trial)
    run.clear()
    run.update(trial)
    return {"ok": True,"added":result["added"],"removed":result["removed"]}
