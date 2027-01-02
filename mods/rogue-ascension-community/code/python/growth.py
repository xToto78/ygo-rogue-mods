"""What one run brings to the next: points to place, each duelist's own mastery, themed collections.

Nothing here changes a card, a duel or an opponent. Every bonus is given once, when a run starts, and written in the run
("ra_growth"), so that points moved during a run only count for the next one. All of it can be switched off.
"""
from collections import Counter
from copy import deepcopy
import campaign as game
from . import legacy, ascension

FIELD="growth"
RUN="ra_growth"
# id: (ranks, points per rank, what one rank gives). All of them together cost the 49 points of level 50.
TALENTS={
    "coins":(5,1,15),   # coins at the start of a run
    "lp":(5,1,300),     # LP at the start of a run
    "rerolls":(3,2,1),  # shops whose first reroll is free
    "start":(5,2,2),    # more archived cards taken along
    "keep":(3,3,1),     # more cards archived after a run
    "forge":(2,4,1),    # cards less for a forged copy
    "relic":(1,6,1),    # one more archived relic taken along
}
# XP of one duelist: the same as for the player's level. About twelve won runs to the last level.
MASTERY=(0,150,350,600,900,1250,1650,2100,2600,3150,3750)
MASTERY_BONUS=(None,("coins",10),("cards",2),("lp",200),("coins",15),("cards",2),("lp",300),("coins",20),("cards",2),("lp",500),("relic",1))
COLLECTION_TIERS=(5,10,15) # different archived cards of one theme
COLLECTION_BONUS=((10,0),(20,200),(30,400)) # coins, LP
COLLECTION_PLAYED=5 # cards of the theme a run must hold to play it

# --- The save -------------------------------------------------------------------------------------------------------
def state(data):
    """The stored part, repaired where needed."""
    store=data.get(FIELD) if isinstance(data,dict) and isinstance(data.get(FIELD),dict) else {}
    raw=store.get("talents") if isinstance(store.get("talents"),dict) else {}
    talents={key:min(ranks,max(0,raw.get(key) if type(raw.get(key)) is int else 0)) for key,(ranks,_,_) in TALENTS.items()}
    raw=store.get("mastery") if isinstance(store.get("mastery"),dict) else {}
    mastery={str(k):v for k,v in raw.items() if type(v) is int and v>=0}
    return {"off":store.get("off") is True,"talents":talents,"mastery":mastery,"seeded":store.get("seeded") is True}

def spent(talents):
    return sum(talents[key]*cost for key,(_,cost,_) in TALENTS.items())

def points(data):
    return max(0,legacy.player_level(data)-1)

def active(data):
    """Talents that count now: none when switched off, or when a damaged level no longer covers them."""
    s=state(data)
    return {key:0 for key in TALENTS} if s["off"] or spent(s["talents"])>points(data) else s["talents"]

def bonus(data,key):
    return active(data)[key]*TALENTS[key][2]

def mastery_level(xp):
    return next(n for n in range(len(MASTERY)-1,-1,-1) if xp>=MASTERY[n])

def character_name(index):
    import content
    if type(index) is not int or not 0<=index<len(content.CHARACTERS):return None
    return str(content.CHARACTERS[index].get("name") or "") or None

def seed(data):
    """Runs finished before this version count too, once: the game keeps their duelist and how far they went."""
    import storage
    from . import progression
    s=state(data)
    if s["seeded"]:return s
    for row in storage.run_history():
        if not isinstance(row,dict) or row.get("mode")=="tag" or row.get("secret_challenge"):continue
        name=character_name(row.get("character"));wins=row.get("round")
        if not name:continue
        wins=max(0,min(9,wins)) if type(wins) is int else 0
        xp=wins*progression.WIN_XP+(progression.CLEAR_XP if row.get("result")=="complete" else 0)
        s["mastery"][name]=s["mastery"].get(name,0)+xp
    s["seeded"]=True
    data[FIELD]=s
    return s

def add_mastery(data,run,earned):
    """Called where the player's level gets the same XP. The save is written there."""
    name=character_name(run.get("character"))
    if not name:return None
    s=seed(data)
    before=s["mastery"].get(name,0)
    s["mastery"][name]=before+earned
    data[FIELD]=s
    return {"name":name,"level":mastery_level(before+earned),"previous":mastery_level(before)}

# --- Collections ----------------------------------------------------------------------------------------------------
_themes_key=None
_themes={}
def codes(cid):
    d=(game.BY_ID.get(cid) or {}).get("data") or {}
    values=d.get("setcodes") if isinstance(d,dict) else None
    return {int(c)&0xFFF for c in values or [] if type(c) is int and int(c)&0xFFF}

def theme_names():
    try:
        import pure_chaos
        names=pure_chaos.archetype_names()
    except Exception:return {}
    out={}
    # The plain code is the archetype; the higher bits name a part of it.
    for code,name in sorted(names.items()):
        if type(code) is int and isinstance(name,str):out.setdefault(code&0xFFF,name.strip(" -"))
    return out

def themes():
    """{code: (name, {card identity: first card id})} of every archetype with enough cards in the loaded game."""
    global _themes_key,_themes
    stamp=(id(game.BY_ID),len(game.BY_ID))
    if _themes_key==stamp:return _themes
    names=theme_names();members={}
    for cid in game.BY_ID:
        if not legacy.valid_id(cid):continue
        for code in codes(cid):
            if code in names:members.setdefault(code,{}).setdefault(legacy.card_key(cid),cid)
    _themes={code:(names[code],cards) for code,cards in members.items() if len(cards)>=COLLECTION_TIERS[0]}
    _themes_key=stamp
    return _themes

def archived(data):
    return {legacy.card_key(int(k)) for k,row in data["archive"].items()
            if str(k).isdigit() and isinstance(row,dict) and type(row.get("count")) is int and row["count"]>0}

def tier_of(n):
    return sum(n>=need for need in COLLECTION_TIERS)

def collections(data):
    have=archived(data);out=[]
    for code,(name,cards) in themes().items():
        owned=sum(key in have for key in cards)
        if owned:out.append({"code":code,"name":name,"owned":owned,"total":len(cards),"tier":tier_of(owned),
            "next":next((need for need in COLLECTION_TIERS if owned<need<=len(cards)),None)})
    return sorted(out,key=lambda r:(-r["tier"],-r["owned"],r["name"].casefold()))

def collection_cards(data,code):
    if code not in themes():raise ValueError("Diese Sammlung gibt es nicht.")
    name,cards=themes()[code];have=archived(data)
    rows=[dict(legacy.metadata(cid),kind=legacy.card_kind(cid),owned=key in have) for key,cid in cards.items()]
    return {"code":code,"name":name,"cards":sorted(rows,key=lambda r:(not r["owned"],r["name"].casefold()))[:300]}

def played_collection(data,run):
    """The best collection among the themes this run really holds."""
    have=archived(data);held=Counter(code for cid in run.get("pool",[]) for code in codes(cid))
    best=None
    for code,n in held.items():
        if n<COLLECTION_PLAYED or code not in themes():continue
        name,cards=themes()[code];tier=tier_of(sum(key in have for key in cards))
        if tier and (best is None or (tier,n)>(best["tier"],best["held"])):best={"code":code,"name":name,"tier":tier,"held":n}
    return best

# --- A new run ------------------------------------------------------------------------------------------------------
def theme_cards(run,number):
    """Cards from the duelist's own packs, his archetypes first. They go to the collection, not into the deck."""
    from . import character_cards
    import approved_relics
    sources,_,_=character_cards.catalog(run)
    signature={code for cid in run.get("guaranteed") or [] for code in codes(cid)}
    counts=Counter(legacy.card_key(cid) for cid in run["pool"])
    rows=[]
    for cid in sorted(sources):
        cap=approved_relics.card_limit(run,cid)
        if legacy.valid_id(cid) and counts[legacy.card_key(cid)]<(legacy.COPY_LIMIT if cap is None else cap):rows.append(cid)
    fitting=[cid for cid in rows if codes(cid)&signature]
    rng=ascension.seeded(run,"mastery-cards")
    picked=rng.sample(fitting,min(number,len(fitting)))
    rest=[cid for cid in rows if cid not in picked]
    return picked+rng.sample(rest,min(number-len(picked),len(rest)))

def apply(run):
    """All bonuses of a new run, in one go; the caller works on a copy."""
    if not ascension.solo(run) or run.get(RUN):return
    from mod_hooks import ModSave
    data=legacy.read(ModSave(legacy.MOD_ID),"cards")
    if state(data)["off"]:return
    talents=active(data)
    got={"coins":bonus(data,"coins"),"lp":bonus(data,"lp"),"rerolls":talents["rerolls"],"forge":talents["forge"],"cards":[],"relic":None,"shops":[]}
    name=character_name(run.get("character"))
    level=mastery_level(seed(data)["mastery"].get(name,0)) if name else 0
    cards=0;relic=False
    for kind,n in MASTERY_BONUS[1:level+1]:
        if kind=="cards":cards+=n
        elif kind=="relic":relic=True
        else:got[kind]+=n
    got["mastery"]=level
    found=played_collection(data,run)
    if found:
        coins,lp=COLLECTION_BONUS[found["tier"]-1]
        got["coins"]+=coins;got["lp"]+=lp;got["collection"]={"name":found["name"],"tier":found["tier"]}
    if cards:
        got["cards"]=theme_cards(run,cards)
        run["pool"].extend(got["cards"])
    if relic:
        # The game's own weights: the more a relic suits this deck, the better its chance.
        import archetype_relics
        rng=ascension.seeded(run,"mastery-relic");options=ascension.relic_pool(run)
        if options:
            key=archetype_relics.sample(options,1,run,rng)[0]
            ascension.give_relic(run,key,rng);got["relic"]=legacy.relic_metadata(key)["name"]
    run["gold"]+=got["coins"]
    run["lp"]+=got["lp"]
    run[RUN]=got

def shop_opened(run):
    """The first reroll of the first shops is free: the game's own mark for it, which ends with this shop."""
    got=run.get(RUN)
    if not isinstance(got,dict) or not got.get("rerolls") or not ascension.solo(run):return
    import approved_relics
    here=approved_relics.encounter_key(run);shops=got.setdefault("shops",[])
    if here in shops or len(shops)>=got["rerolls"]:return
    shops.append(here)
    run["spin_free_reroll"]=here

def forge_cost(run,cost):
    got=run.get(RUN) if isinstance(run,dict) else None
    less=got.get("forge") if isinstance(got,dict) else 0
    return cost-min(2,less) if type(less) is int and less>0 else cost

# --- The pages ------------------------------------------------------------------------------------------------------
def view(data):
    s=seed(data)
    talents=s["talents"]
    import content
    faces={str(c.get("name")):i for i,c in enumerate(content.CHARACTERS)}
    return {"ok":True,"off":s["off"],"level":legacy.player_level(data),"points":points(data),"spent":spent(talents),
        "talents":[{"id":key,"rank":talents[key],"ranks":ranks,"cost":cost,"step":step} for key,(ranks,cost,step) in TALENTS.items()],
        "mastery":sorted(({"name":name,"xp":xp,"level":mastery_level(xp),"character":faces.get(name),
            "from":MASTERY[mastery_level(xp)],"to":MASTERY[mastery_level(xp)+1] if mastery_level(xp)<len(MASTERY)-1 else None}
            for name,xp in s["mastery"].items() if xp),key=lambda r:-r["xp"]),
        "bonuses":[{"level":n,"kind":b[0],"amount":b[1]} for n,b in enumerate(MASTERY_BONUS) if b],
        "collections":collections(data),"tiers":[{"cards":need,"coins":b[0],"lp":b[1]} for need,b in zip(COLLECTION_TIERS,COLLECTION_BONUS)]}

def dispatch(name,value,save):
    data=legacy.read(save)
    if name=="growth-view":return view(data)
    if name=="growth-collection":return collection_cards(data,value.get("code"))
    s=seed(data)
    if name=="growth-switch":s["off"]=not s["off"]
    elif name=="growth-reset":s["talents"]={key:0 for key in TALENTS}
    elif name=="growth-talent":
        key,way=value.get("id"),value.get("way")
        if key not in TALENTS or way not in (1,-1):raise ValueError("Unbekannter Bonus.")
        trial=dict(s["talents"]);trial[key]+=way
        if not 0<=trial[key]<=TALENTS[key][0]:raise ValueError("Dieser Bonus ist schon am Limit.")
        if way>0 and spent(trial)>points(data):raise ValueError("Nicht genug Punkte.")
        s["talents"]=trial
    else:raise ValueError("Unbekannter Deck-Legacy-Befehl.")
    data[FIELD]=s
    save.write(data)
    return view(data)
