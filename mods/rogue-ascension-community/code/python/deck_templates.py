"""Read the game's actual Free Duel catalog. No deck lists are bundled."""
from collections import Counter
from hashlib import sha256
import json
import campaign as game
from . import legacy

FIELD="ra_community_deck_template"
_cache_key=None
_cache=[]
def loaded(cid):return legacy.deck_card(cid)

def print_key(cid):
    try:return str(game.print_identity(cid))
    except (AttributeError,KeyError,ValueError,TypeError):return str(game.BY_ID[cid].get("name",cid))

def catalog():
    """The player's own lists first, then the game's."""
    from . import decklists
    return decklists.templates()+game_catalog()

def game_catalog():
    """The native watch catalog is the authoritative Free Duel list.
    Older builds fall back to registered opponents, not arbitrary client data."""
    global _cache_key,_cache
    import content
    fixed=getattr(content,"FIXED_OPPONENTS",{}) or {}
    # Mod registrations are rebuilt on reload, and older hosts can replace
    # their maps in-place. Include row identities, not the current run.
    stamp=(id(content.CHARACTERS),len(content.CHARACTERS),id(game.BY_ID),len(game.BY_ID),id(fixed),
           tuple((str(k),id(v),len(v) if isinstance(v,(list,tuple)) else 0) for k,v in fixed.items()))
    if _cache_key==stamp:return _cache
    decks={};opponents={}
    try:
        import campaign_catalog
        native=campaign_catalog.watch_catalog()
        decks=native.get("cpuWatchDecks",{}) or {}
        opponents=native.get("cpuWatchOpponents",{}) or {}
        if not isinstance(decks,dict):decks={}
    except (ImportError,AttributeError,KeyError,ValueError,TypeError,OSError,IndexError):
        decks={}
    if not decks:
        try:
            import deck_files
            from .deck_helper import read_reference
            for key,rows in fixed.items():
                if not isinstance(rows,(list,tuple)):continue
                for row in rows:
                    if not isinstance(row,dict):continue
                    try:
                        tier=int(row.get("tier",0))
                        if tier not in (1,2,3,4):continue
                        rec=read_reference(deck_files,row)
                        decks.setdefault(str(key),[]).append(dict(rec,label="Endless" if tier==4 else "Tier "+str(tier)))
                    except (OSError,ValueError,KeyError,TypeError,AttributeError,IndexError):continue
        except ImportError:pass
    output=[]
    for key,rows in decks.items():
        try:idx=int(key)
        except (ValueError,TypeError):continue
        if idx < -1 or idx>=len(content.CHARACTERS) or not isinstance(rows,(list,tuple)):continue
        char=opponents.get(str(idx),opponents.get(idx,{})) or (content.CHARACTERS[idx] if idx>=0 else {})
        name=str(char.get("name") or ("World Championship" if idx==-1 else "Duelist"))
        combined={}
        for d in rows:
            if not isinstance(d,dict):continue
            main,extra=d.get("main"),d.get("extra",[])
            if not isinstance(main,(tuple,list)) or not isinstance(extra,(tuple,list)) or len(main)>100 or len(extra)>50:continue
            # Unloaded cards cannot be instantiated; flag partial source.
            m=[x for x in main if loaded(x) and not game.is_extra(x)]
            e=[x for x in extra if loaded(x) and game.is_extra(x)]
            if not m:continue
            signature=(tuple(sorted(m)),tuple(sorted(e)))
            label=str(d.get("label") or d.get("name") or "Deck")[:200]
            if signature in combined:
                other=combined[signature]
                if label not in other["label"].split(" / "):other["label"]+=" / "+label
                continue
            template_id=sha256(json.dumps([idx,signature],separators=(",",":")).encode()).hexdigest()[:24]
            combined[signature]={"key":template_id,"character":idx,"name":name,"label":label,
                "main":m,"extra":e,"unloaded":len(main)+len(extra)-len(m)-len(e)}
        output.extend(combined.values())
    output.sort(key=lambda r:(r["name"].casefold(),r["character"],r["label"]))
    _cache_key=stamp;_cache=output
    return output

def summary(t):
    return {k:t[k] for k in ("key","character","name","label","unloaded")}|{"main":len(t["main"]),"extra":len(t["extra"]),"own":t.get("own")}

def selected(value):
    mode=value.get("reference")
    if not isinstance(mode,str) or not mode.startswith("template:"):return None
    key=mode[9:]
    if len(key)!=24:return None
    template=next((t for t in catalog() if t["key"]==key),None)
    if template is None:return None
    # Recheck even a cached recipe if the installed definition changed.
    main=[cid for cid in template["main"] if loaded(cid)]
    extra=[cid for cid in template["extra"] if loaded(cid)]
    if not main:return None
    skipped=len(template["main"])+len(template["extra"])-len(main)-len(extra)
    return dict(template,main=main,extra=extra,unloaded=template["unloaded"]+skipped) if skipped else template

def requirements(run,t):
    """Complete printed-identity checklist, including unavailable copies.
    Ownership and permissions come from the live run, not the client."""
    import approved_relics
    from . import card_forge
    exact=Counter(print_key(cid) for cid in run.get("pool",[]) if loaded(cid))
    groups=Counter(legacy.card_key(cid) for cid in run.get("pool",[]) if loaded(cid))
    current=Counter(print_key(run["pool"][i]) for i in run.get("selected",[]) if type(i) is int and 0<=i<len(run.get("pool",[])) and loaded(run["pool"][i]))
    refs={}
    for cid in t["main"]+t["extra"]:
        if not loaded(cid):continue
        k=print_key(cid)
        if k not in refs:refs[k]=[cid,0]
        refs[k][1]+=1
    profile=legacy.profile_snapshot()
    import random_cards
    randomized=bool(random_cards.has_pool(run))
    out=[]
    for k,(cid,n) in refs.items():
        group=legacy.card_key(cid)
        owned=exact[k];missing=max(0,n-owned)
        try:legal=not legacy.random_cards.is_random(cid) and legacy.card_permission(cid,profile)
        except Exception:legal=False
        cap=card_forge.target_cap(run,cid) if legal else 0
        craftable=0 if randomized else max(0,min(missing,cap-groups[group]))
        out.append({**legacy.metadata(cid),"kind":legacy.card_kind(cid),"group":group,
            "owned":owned,"current":current[k],"reference":n,"missing":missing,"craftable":craftable,
            "count":groups[group],"copyLimit":groups[group]+craftable,
            "available":legal and cap>0,"sources":[t["label"] if t.get("own") else t["name"]+" · "+t["label"]]})
    return sorted(out,key=lambda r:(r["extra"],r["name"].casefold(),r["id"]))
