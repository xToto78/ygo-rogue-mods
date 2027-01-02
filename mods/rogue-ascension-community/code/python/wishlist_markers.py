"""Read-only shop, forge and native deck hints from the helper recommendation.

A direct card offer is a known match. A booster is only a possible source;
never inspect a future draw, random seed or hidden reward.
"""
from collections import Counter
import campaign as game
from . import deck_helper as helper

def pack_cards(pack):
    """Use only the loaded normal draw pools (not draft-only support).

    A slot can reference a named pool or an explicit list of IDs. Respect
    positive slot counts. Unrecognized slot forms simply yield no hint.
    """
    if not isinstance(pack, dict):
        return set()
    slots=pack.get("slots")
    out=set()
    if isinstance(slots,(list,tuple)) and slots:
        for slot in slots:
            if not isinstance(slot,dict):continue
            if helper.number(slot.get("count",1))<=0:continue
            src=slot.get("from")
            if src=="any":
                src=[cid for key in ("common","rare") if isinstance(pack.get(key),(list,tuple))
                     for cid in pack[key]]
            elif isinstance(src,str):
                src=pack.get(src,[])
            if isinstance(src,(list,tuple)):
                out.update(cid for cid in src if helper.loaded(cid))
    else:
        for key in ("common","rare"):
            src=pack.get(key,[])
            if isinstance(src,(list,tuple)):
                out.update(cid for cid in src if helper.loaded(cid))
    return out

def view(run,value):
    """Nothing is written here: one reading of the profile serves the whole calculation.

    Each reading goes through every active mod, and five of them made up most of the time.
    """
    import storage
    read=storage.profile
    profile=read()
    storage.profile=lambda *a,**k:profile
    try:
        return _view(run,value)
    finally:
        storage.profile=read

def _view(run,value):
    result=helper.view(run,value)
    if not result.get("open"):
        return {"open":False,"cards":[],"shop":[],"deck":None}
    # Exact pool indices matter for alternate art, individual modifications
    # and identical copies. No suggestion for an invalid/incomplete proposal.
    pool=run.get("pool",[])
    chosen=result.get("_selection",[])
    deck=None
    if (result.get("canApply") and isinstance(chosen,list)
            and all(type(i) is int and 0<=i<len(pool) and helper.loaded(pool[i]) for i in chosen)
            and len(set(chosen))==len(chosen)):
        deck=[{"index":i,"id":pool[i]} for i in chosen]
    import content, storage, unlocks, approved_relics
    wishes=result.get("wish",[])
    if not wishes:
        return {"open":True,"cards":[],"shop":[],"deck":deck}
    wanted={helper.print_key(w["id"]):w for w in wishes if helper.loaded(w.get("id")) and w.get("missing",0)>0 and w.get("available",True)}
    priority={k:i for i,k in enumerate(wanted)}
    profile=storage.profile()
    owned=Counter(helper.identity(cid) for cid in run.get("pool",[]) if helper.loaded(cid))
    def match(cid):
        if not helper.loaded(cid):return None
        w=wanted.get(helper.print_key(cid))
        if not w:return None
        if not unlocks.card_allowed(game.BY_ID[cid],profile):return None
        cap=approved_relics.card_limit(run,cid)
        if cap is not None and owned[helper.identity(cid)]>=cap:return None
        return {"id":cid,"name":w["name"],"missing":w["missing"]}
    # Match alternate artworks by the game's printed identity, not merely
    # a shared copy-limit alias. Return only actual registered IDs.
    cards=[hit for cid in game.BY_ID if (hit:=match(cid))]
    by_id={m["id"]:m for m in cards}
    packs=getattr(content,"PACK_BY_ID",{}) or {}
    marks=[]
    try:
        import random_cards
        random_pool=random_cards.has_pool(run)
    except (ImportError,AttributeError):
        random_pool=False
    for index,item in enumerate(run.get("shop") or []):
        if not isinstance(item,dict) or item.get("sold"):continue
        kind=item.get("kind");item_id=item.get("id")
        if kind=="single" and type(item_id) is int:
            hit=by_id.get(item_id)
            if hit:marks.append({"index":index,"kind":kind,"id":item_id,"matches":[hit]})
        elif kind=="pack" and isinstance(item_id,str) and not random_pool:
            pack=packs.get(item_id)
            if not isinstance(pack,dict) or pack.get("draft_only"):continue
            hits={}
            for cid in pack_cards(pack):
                hit=by_id.get(cid)
                if hit:
                    key=helper.print_key(cid)
                    # Multiple artworks are the same possible wish.
                    if key not in hits or cid<hits[key]["id"]:hits[key]=hit
            if hits:
                matches=[hits[k] for k in sorted(hits,key=lambda k:priority[k])]
                marks.append({"index":index,"kind":kind,"id":item_id,"matches":matches})
    return {"open":True,"cards":cards,"shop":marks,"deck":deck}
