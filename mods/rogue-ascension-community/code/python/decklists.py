"""The player's own deck lists (.ydk files), kept in the archive and offered as deck templates.

Only card numbers are stored. Which of them exist is asked again at every use: a card added by another mod counts while
that mod is on, and comes back with it. The Side Deck is kept, but the campaign has none, so no template uses it.
"""
from hashlib import sha256
import json
from . import legacy

FIELD="decklists"
OWNER=-2 # no duelist: the lists are the player's
OWNER_NAME="My deck lists"
MAX_LISTS=30
NAME=40
LIMITS={"main":60,"extra":15,"side":15}
NEAR=20 # other artworks of a card are numbered right after the first one
_rows=[]

def clean_cards(value,limit):
    if not isinstance(value,(list,tuple)):return []
    return [cid for cid in value if type(cid) is int and 0<cid<2**31][:limit]

def clean_title(value,fallback):
    return " ".join(str(value or "").split())[:NAME].strip() or fallback

def key_of(row):
    return sha256(json.dumps(["own",row["id"]],separators=(",",":")).encode()).hexdigest()[:24]

def lists(data):
    """The stored lists, damaged rows left out, and the id of the favourite one."""
    store=data.get(FIELD) if isinstance(data,dict) else None
    if not isinstance(store,dict):store={}
    rows=[];seen=set()
    for row in store.get("list") if isinstance(store.get("list"),list) else []:
        if not isinstance(row,dict) or type(row.get("id")) is not int or row["id"] in seen:continue
        cards={zone:clean_cards(row.get(zone),limit) for zone,limit in LIMITS.items()}
        if not cards["main"]:continue
        seen.add(row["id"])
        rows.append({"id":row["id"],"name":clean_title(row.get("name"),str(row["id"])),**cards})
    favourite=store.get("favourite")
    return rows,favourite if favourite in seen else None

def use(save):
    """Called before a command that reads templates. An unreadable archive only hides the lists."""
    global _rows
    try:_rows=lists(save.read(None) or {})[0]
    except Exception:_rows=[]

def resolve(cid):
    """This card, or the same card under the number of its first artwork."""
    if legacy.deck_card(cid):return cid
    return next((cid-step for step in range(1,NEAR+1) if legacy.deck_card(cid-step)),None)

def templates():
    import campaign as game
    out=[]
    for row in _rows:
        known=[resolve(cid) for cid in row["main"]+row["extra"]]
        cards=[cid for cid in known if cid is not None]
        # The game decides which cards belong to the Extra Deck.
        main=[cid for cid in cards if not game.is_extra(cid)]
        extra=[cid for cid in cards if game.is_extra(cid)]
        if main:
            out.append({"key":key_of(row),"own":row["id"],"character":OWNER,"name":OWNER_NAME,"label":row["name"],
                "main":main,"extra":extra,"unloaded":len(known)-len(cards)})
    return out

def view(data):
    rows,favourite=lists(data)
    return {"ok":True,"max":MAX_LISTS,"favourite":next((key_of(r) for r in rows if r["id"]==favourite),None),
        "lists":[{"id":r["id"],"key":key_of(r),"name":r["name"],**{zone:len(r[zone]) for zone in LIMITS},
                  "missing":[cid for cid in r["main"]+r["extra"] if resolve(cid) is None]} for r in rows]}

def dispatch(name,value,save):
    data=legacy.read_raw(save)
    if name=="decklists":return view(data)
    rows,favourite=lists(data)
    old=data.get(FIELD) if isinstance(data.get(FIELD),dict) else {}
    last=max([old["last"] if type(old.get("last")) is int else 0]+[r["id"] for r in rows])
    made=None
    if name=="decklist-add":
        cards={zone:clean_cards(value.get(zone),1000) for zone in LIMITS}
        if not cards["main"]:raise ValueError("Keine Karten in dieser Deckliste gefunden.")
        if any(len(cards[zone])>limit for zone,limit in LIMITS.items()):raise ValueError("Diese Deckliste ist zu groß (höchstens 60 + 15 Karten).")
        title=clean_title(value.get("name"),"Deck "+str(len(rows)+1))
        # The same list again is an update of its name, not a second copy.
        same=next((r for r in rows if all(sorted(r[z])==sorted(cards[z]) for z in LIMITS)),None)
        if same:
            same["name"]=title;made=same["id"]
        else:
            if len(rows)>=MAX_LISTS:raise ValueError("Zu viele Decklisten. Lösche zuerst eine.")
            last+=1;made=last # the number of a deleted list is never given again
            rows.append({"id":made,"name":title,**cards})
    else:
        row=next((r for r in rows if r["id"]==value.get("id")),None)
        if row is None:raise ValueError("Diese Deckliste gibt es nicht mehr.")
        if name=="decklist-rename":row["name"]=clean_title(value.get("name"),row["name"])
        elif name=="decklist-delete":
            rows.remove(row)
            if favourite==row["id"]:favourite=None
        elif name=="decklist-favourite":favourite=None if favourite==row["id"] else row["id"]
        else:raise ValueError("Unbekannter Deck-Legacy-Befehl.")
    data[FIELD]={"list":rows,"favourite":favourite,"last":last}
    save.write(data)
    out=view(data)
    if made is not None:out["made"]=next(r for r in out["lists"] if r["id"]==made)
    return out
