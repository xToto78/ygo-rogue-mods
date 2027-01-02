"""Cross-character progression. Levels also raise the Deck/Relic Legacy starting limits (legacy.START_TIERS)."""
from . import legacy, ascension

FIELD = "duelist_progression"
MAX_LEVEL = 50
# Thresholds are total XP; the gap rises by 50 each level.
TITLE_LEVELS = (1, 5, 10, 20, 30, 40, 50)
WIN_XP = 15
BOSS_XP = 40
CLEAR_XP = 100

def threshold(level):
    n = level - 1
    return 150*n + 25*n*n

def level(xp):
    return next((l for l in range(MAX_LEVEL, 0, -1) if xp >= threshold(l)), 1)

def profile(data):
    p = data.setdefault(FIELD, {"xp": 0, "records": {}, "totals":{"wins":0,"bosses":0,"clears":0}, "title":1})
    if (not isinstance(p, dict) or type(p.get("xp")) is not int or p["xp"] < 0
            or not isinstance(p.get("records"), dict) or not isinstance(p.get("totals"), dict)
            or any(type(p["totals"].get(k)) is not int or p["totals"][k]<0 for k in ("wins","bosses","clears"))
            or any(not isinstance(rec,dict) or type(rec.get("loop")) is not int
                   or rec["loop"]<0 or type(rec.get("last_win")) is not int or rec["last_win"]<0
                   or type(rec.get("encore")) is not bool or type(rec.get("cleared")) is not bool
                   for rec in p["records"].values())):
        raise ValueError("Der Level-Spielstand ist beschädigt.")
    return p

def view(data):
    p=profile(data)
    xp=p["xp"]
    lvl=level(xp)
    active=p.get("title",1)
    if active not in TITLE_LEVELS or active > lvl:
        active=1
    return {"xp": xp, "level": lvl, "max_level": MAX_LEVEL,
            "into_level": xp-threshold(lvl) if lvl < MAX_LEVEL else 0,
            "needed": threshold(lvl+1)-threshold(lvl) if lvl < MAX_LEVEL else 0,
            "remaining": threshold(lvl+1)-xp if lvl < MAX_LEVEL else 0,
            "title":active, "totals":p["totals"],
            "titles":[{"level":l,"unlocked":l<=lvl,"cards":c,"relics":r} for l,c,r in legacy.START_TIERS]}

def select_title(data, chosen):
    p=profile(data)
    if type(chosen) is not int or chosen not in TITLE_LEVELS or chosen > level(p["xp"]):
        raise ValueError("Dieser Titel ist noch nicht freigeschaltet.")
    p["title"]=chosen

def award(run, info, save=None):
    if not ascension.solo(run):
        return
    when=info.get("when")
    if when not in ("duel_won","run_won"):
        return
    key=legacy.run_key(run)
    if not key:
        return
    from mod_hooks import ModSave
    own=save if save is not None else ModSave(legacy.MOD_ID)
    data=legacy.read_raw(own)
    p=profile(data)
    loop=run.get("loop",0) or 0
    # Stable original run key + monotonic loop and encounter, plus one clear
    # per loop. No repeat XP for duplicate callbacks or replay of older rounds.
    round_n=info.get("duel")
    if type(round_n) is not int or round_n < 1:
        round_n=int(run.get("round",0) or 0)+1
    rec=p["records"].get(key)
    if rec and rec.get("loop",-1)>loop:
        return
    if not rec or rec.get("loop")!=loop:
        rec={"loop":loop,"last_win":0,"encore":False,"cleared":False}
        p["records"][key]=rec
    if when=="run_won":
        if rec["cleared"]:
            return
        rec["cleared"]=True
        p["totals"]["clears"]+=1
        earned=CLEAR_XP
    else:
        encore=bool(run.get("encore_active"))
        if rec["encore"] if encore else round_n<=rec["last_win"]:
            return
        if encore:
            rec["encore"]=True
        else:
            rec["last_win"]=round_n
        boss=bool(info.get("boss"))
        earned=BOSS_XP if boss else WIN_XP
        p["totals"]["wins"]+=1
        if boss:
            p["totals"]["bosses"]+=1
    prev=level(p["xp"])
    p["xp"]+=earned
    from . import growth
    mastery=growth.add_mastery(data,run,earned)
    own.write(data)
    run["ra_community_xp_last"]={"earned":earned,"level":level(p["xp"]),"previous":prev,"xp":p["xp"],
                                  "loop":loop,"round":round_n,"when":when,"mastery":mastery}
