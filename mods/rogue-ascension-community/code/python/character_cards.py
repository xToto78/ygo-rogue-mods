"""Resolve a duelist's live card sources without a fixed card/archetype list."""
from collections import defaultdict
import campaign as game
from . import legacy


def sequences(value):
    return value if isinstance(value,(list,tuple)) else []

def loaded_card(cid):
    return legacy.deck_card(cid)

def active_loadout(run,content,profile):
    index=run["character"]
    base=content.CHARACTERS[index]
    variant=run.get("variant",0) or 0
    if not variant:
        return base
    # The game's public loadout resolver applies alternate and mod loadouts,
    # including cards, starter core and starting packs.
    try:
        import character_variants
        return character_variants.loadout(content.CHARACTERS,index,variant,profile)
    except (ImportError,AttributeError,KeyError,IndexError,TypeError,ValueError):
        # Old/incompatible definitions can still use the actual saved run
        # pack_ids and guaranteed cards, not the wrong standard loadout.
        return None

def catalog(run):
    """Return card ID -> human-readable source(s) for this active run only."""
    import content, storage, unlocks, mod_shop, random_cards
    profile=storage.profile()
    base=content.CHARACTERS[run["character"]]
    loadout=active_loadout(run,content,profile)
    name=str(base.get("name","Duellant"))
    if run.get("variant_name") and run["variant_name"]!="Standard":
        name+=" · "+str(run["variant_name"])
    # A randomized card pool has bespoke effects and bundles. Do not mix
    # ordinary booster cards into it; existing Deck duplication still works.
    if random_cards.has_pool(run) or (loadout or {}).get("randomized"):
        return {},name,"Bei diesem Zufalls-Kartenpool gibt es keine normale Charakterkarten-Liste."

    packs=getattr(content,"PACK_BY_ID",{}) or {p["id"]:p for p in getattr(content,"PACKS",[]) if isinstance(p,dict) and p.get("id")}
    sources=defaultdict(list)
    def add(cid,label):
        if loaded_card(cid) and unlocks.card_allowed(game.BY_ID[cid],profile):
            if label not in sources[cid]:
                sources[cid].append(label)

    signatures=run.get("guaranteed")
    if not isinstance(signatures,list):
        signatures=[]
        # Fallback only for a known active loadout on old saves.
        if loadout:
            by_name=getattr(game,"BY_NAME",{})
            for ref in list(sequences(loadout.get("cards")))+list(sequences(loadout.get("starter_core"))):
                if loaded_card(ref):
                    signatures.append(ref)
                elif isinstance(ref,str):
                    c=by_name.get(ref)
                    if isinstance(c,dict):
                        signatures.append(c.get("id"))
    for cid in signatures:
        add(cid,"Signatur / Startdeck")

    # Actual pack IDs are persisted at run creation, including mod loadout
    # variants and one-character/random pack rolls. Their full contents,
    # not merely the cards that happened to be drawn, are the relevant pool.
    chosen=[pid for pid in sequences(run.get("pack_ids")) if isinstance(pid,str) and pid in packs]
    if not chosen and loadout and not loadout.get("random_packs") and not loadout.get("one_character_packs"):
        chosen=list(sequences(loadout.get("starting_packs")))
        if not chosen and not run.get("variant"):
            # Native default DRAFTS contains the two supporting packs.
            starting=getattr(content,"starting_packs",None)
            if callable(starting):
                chosen=list(sequences(starting(run["character"])))
        if not chosen and isinstance(loadout.get("pack"),str):
            chosen=[loadout["pack"]]
    # Explicit character-restricted boosters supplied by the game/mods.
    # This map is populated by the game's own content loader, resolving
    # character keys to their current numeric ID.
    for pid, allowed in (getattr(mod_shop,"PACK_CHARACTERS",{}) or {}).items():
        if isinstance(pid,str) and run["character"] in (allowed or ()):
            chosen.append(pid)

    seen=set()
    def read_pack(pid,follow_reward=True):
        if pid=="character" and loadout:
            pid=loadout.get("pack")
        if not isinstance(pid,str) or pid in seen:
            return
        seen.add(pid)
        pack=packs.get(pid)
        if not isinstance(pack,dict):
            return
        if not mod_shop.pack_for([run],pack) or not unlocks.available("pack",pid,profile):
            return
        label=str(pack.get("name") or pid)
        for key in ("common","rare","starter_support"):
            for cid in sequences(pack.get(key)):
                add(cid,label)
        for slot in sequences(pack.get("slots")):
            if isinstance(slot,dict):
                for cid in sequences(slot.get("from")):
                    add(cid,label)
        # A character draft pack may link to its normal reward edition.
        if follow_reward and isinstance(pack.get("reward_pack"),str):
            read_pack(pack["reward_pack"],False)
    for pid in chosen:
        read_pack(pid)
    reason="" if sources else "Für diesen Run wurden keine passenden freigegebenen Charakterkarten gefunden."
    return dict(sources),name,reason
