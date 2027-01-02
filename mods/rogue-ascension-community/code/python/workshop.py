"""The workshop: between runs, archived cards one no longer needs become one exact card."""
from collections import Counter
import campaign as game
from . import legacy, decklists

COST=3

def reserved(data):
    """Copies a starting selection uses are never offered as payment."""
    need=Counter()
    for row in legacy.sets(data)["list"]:
        for cid,n in Counter(row["cards"]).items():need[cid]=max(need[cid],n)
    return need

def spare(data):
    need=reserved(data);rows=[]
    for key,row in data["archive"].items():
        if not str(key).isdigit() or not isinstance(row,dict) or type(row.get("count")) is not int:continue
        cid=int(key);left=row["count"]-need[cid]
        if left<1:continue
        info=legacy.metadata(cid)
        # A card whose mod is off can still be given away; the archive knows its name.
        rows.append({**info,"name":info["name"] if info["available"] else str(row.get("name") or info["name"]),"kind":legacy.card_kind(cid),"count":left})
    return sorted(rows,key=lambda r:(r["extra"],r["name"].casefold(),r["id"]))

def craftable(data):
    """{card id: copies still possible}: every card the player has unlocked, three copies at most."""
    import unlocks
    profile=legacy.profile_snapshot()
    if profile is None:raise ValueError("Kartenfreigabe nicht prüfbar")
    owned=legacy.owned_counts(data);out={}
    for cid,card in game.BY_ID.items():
        if not legacy.valid_id(cid):continue
        left=legacy.COPY_LIMIT-owned[legacy.card_key(cid)]
        if left>0 and unlocks.card_allowed(card,profile):out[cid]=left
    return out

def view(data,targets=True):
    can=craftable(data);owned=legacy.owned_counts(data)
    rows,_=decklists.lists(data);plans=[]
    for row in rows:
        want=Counter(cid for cid in map(decklists.resolve,row["main"]+row["extra"]) if cid is not None);missing={}
        for cid,n in want.items():
            left=min(n-owned[legacy.card_key(cid)],can.get(cid,0))
            if left>0:missing[str(cid)]=left
        plans.append({"key":decklists.key_of(row),"name":row["name"],"missing":missing})
    return {"ok":True,"cost":COST,"spare":spare(data),"targets":[[cid,n] for cid,n in can.items()] if targets else None,"lists":plans}

def trade(data,value):
    target,quantity,picks=value.get("target"),value.get("quantity",1),value.get("cards")
    if type(quantity) is not int or not 1<=quantity<=legacy.COPY_LIMIT:raise ValueError("Wähle eine Menge zwischen eins und drei.")
    if not isinstance(picks,list) or len(picks)!=COST*quantity or not all(type(cid) is int for cid in picks):
        raise ValueError("Wähle genau die geforderte Anzahl Archivkarten.")
    if type(target) is not int or craftable(data).get(target,0)<quantity:raise ValueError("Diese Karte kann nicht hergestellt werden.")
    left={row["id"]:row["count"] for row in spare(data)}
    for cid,n in Counter(picks).items():
        if n>left.get(cid,0):raise ValueError("Mindestens eine Karte ist nicht mehr im Archiv oder wird in einer Startauswahl benutzt.")
        if legacy.card_key(cid)==legacy.card_key(target):raise ValueError("Opfere keine Kopie deiner gewählten Wunschkarte.")
    for cid,n in Counter(picks).items():
        row=data["archive"][str(cid)];row["count"]-=n
        if row["count"]<1:del data["archive"][str(cid)]
    old=data["archive"].get(str(target),{})
    data["archive"][str(target)]={**legacy.metadata(target),"count":int(old.get("count",0))+quantity}
    return {"card":dict(legacy.metadata(target),kind=legacy.card_kind(target)),"quantity":quantity,"paid":len(picks)}

def dispatch(name,value,save):
    data=legacy.read(save)
    if name=="workshop-view":return view(data)
    if name!="workshop-trade":raise ValueError("Unbekannter Deck-Legacy-Befehl.")
    done=trade(data,value)
    save.write(data)
    return {**view(data),"made":done}
