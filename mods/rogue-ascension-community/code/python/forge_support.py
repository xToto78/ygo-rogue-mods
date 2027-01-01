"""Broader, deck-aware support recommendations for the Card Forge.

The original high-confidence rank remains the first tier. This tier uses
the selected deck's attributes, monster types, roles and own source packs.
A separate opt-in list exposes remaining legal source cards without claiming
they fit. No external card definitions or deck lists are bundled.
"""
from collections import Counter
import re
import campaign as game
from . import legacy, deck_strategy as S, forge_strategy as F, forge_checks as C

AFFINITY="Passender Monstertyp / Attribut"
TYPE_SUPPORT="Unterstützt Monstertyp / Attribut"
BACKUP="Flexibler Deckausbau"
EXTRA_SUPPORT="Mögliche Beschwörung"
OTHER="Weitere Charakterkarte – keine Deckempfehlung"
STANDARD="Standard-Zauber / Falle"
CONFLICT="Kann Deckstrategie stören"
AQUATIC={"aqua","fish","sea serpent"}
RACES=dict(enumerate(("warrior","spellcaster","fairy","fiend","zombie","machine","aqua","pyro","rock","winged beast","plant","insect","thunder","dragon","beast","beast-warrior","dinosaur","fish","sea serpent","reptile","psychic","divine-beast","creator god","wyrm","cyberse","illusion")))
ATTRS={1:"earth",2:"water",4:"fire",8:"wind",16:"light",32:"dark",64:"divine"}
# Independent staples: the name list is used only as scoring evidence.
# Actual loaded availability and limits are still authoritative.
STAPLES=set(S.PREMIUM)-{"reinforcement of the army","a cat of ill omen","mask of darkness","temple of the kings","trap trick","metaverse"}
STAPLES.update({
    "sakuretsu armor","widespread ruin","dust tornado","nobleman of crossout",
    "fissure","smashing ground","hammer shot","shield crush","lightning storm",
    "book of eclipse","enemy controller","shrink","rush recklessly","axe of despair",
    "united we stand","mage power","scapegoat","battle fader","swift scarecrow",
    "negate attack","draining shield","magic cylinder","ceasefire","ring of destruction",
    "jar of avarice","pot of avarice","pot of duality","cardcar d","sangan",
    "witch of the black forest","d.d. warrior lady","exiled force","breaker the magical warrior",
    "penguin soldier","morphing jar","magic jammer","seven tools of the bandit"
})

# Independently usable, well-known options, if actually installed and legal.
# These are names only; card effects remain the game's own definitions.
STANDARD_SPELL_TRAPS={
    "pot of greed","graceful charity","upstart goblin","pot of avarice",
    "pot of duality","pot of desires","pot of extravagance","pot of prosperity",
    "card destruction","hand destruction","reload","magical mallet",
    "jar of greed","reckless greed","jar of avarice",
    "monster reborn","call of the haunted","premature burial",
    "change of heart","snatch steal","brain control","enemy controller",
    "raigeki","dark hole","lightning vortex","lightning storm",
    "fissure","smashing ground","hammer shot","shield crush",
    "harpie's feather duster","heavy storm","mystical space typhoon","dust tornado",
    "cosmic cyclone","twin twisters","nobleman of crossout",
    "book of moon","book of eclipse","forbidden chalice","forbidden lance",
    "swords of revealing light","scapegoat","shrink","rush recklessly",
    "united we stand","mage power","axe of despair",
    "mirror force","storming mirror force","drowning mirror force","quaking mirror force",
    "blazing mirror force","radiant mirror force",
    "torrential tribute","bottomless trap hole","trap hole","floodgate trap hole",
    "compulsory evacuation device","dimensional prison","sakuretsu armor","widespread ruin",
    "solemn judgment","solemn warning","solemn strike","magic jammer","seven tools of the bandit",
    "divine wrath","infinite impermanence","breakthrough skill","fiendish chain",
    "waboku","threatening roar","negate attack","draining shield",
    "magic cylinder","ceasefire","ring of destruction",
}
# Standalone standard Spell/Trap definition only, not similarly named monsters.
def is_standard(cid):
    c=game.BY_ID.get(cid) or {}
    return S.norm(c.get("name")) in STANDARD_SPELL_TRAPS and legacy.card_kind(cid) in {"Zauber","Falle"}

def traits(c):
    data=c.get("data") or {}
    attr=S.norm(c.get("attribute"))
    race=S.norm(c.get("race")).replace("-type","").replace("_"," ")
    if attr not in ATTRS.values():attr=ATTRS.get(S.num(data.get("attribute")),"")
    if race not in RACES.values():
        raw=S.num(data.get("race"))
        race=RACES.get(raw.bit_length()-1,"") if raw>0 and not(raw&(raw-1)) else ""
    return attr,race

def mention(txt,kind):
    # Positive own-monster support, rather than a card whose effect destroys
    # or banishes the player's matching monsters indiscriminately.
    if kind not in txt or C.typed_hostility(txt,kind):return False
    expr=r"(?<![a-z0-9])"+re.escape(kind)+r"(?:-type)?\s+monsters?\b"
    if not re.search(expr,txt):return False
    if re.search(r"(?:destroy|banish|negate the effects of) (?:all |each )(?:face-up )?"+re.escape(kind)+r"(?:-type)? monsters?",txt) and "your opponent controls" not in txt:
        return False
    return bool(re.search(r"add |special summon|normal summon|gain|increase|reduce|protect|cannot be destroyed|tribute|draw|equip|send|return|target|level|atk|def",txt))

def extend(run,selected,sources,ranked,eligible):
    """Expand high-confidence choices, with no total recommendation quota.
    Only the *additional off-source* options are limited for usability.
    Eligible is applied before selection so fully owned cards don't consume
    the extra suggestion budget.
    """
    ids=[c for c in selected if legacy.deck_card(c)]
    if not any(not game.is_extra(c) for c in ids):
        ids=[c for c in run.get("guaranteed",[]) if legacy.deck_card(c)]
    if not ids:return ranked
    desc={c:S.describe(c) for c in set(ids)}
    mains=[desc[c] for c in ids if not desc[c]["extra"]]
    extras=[desc[c] for c in ids if desc[c]["extra"]]
    if not mains:return ranked
    names={m["name"] for m in mains+extras}
    cyber=C.cyber_profile(mains)
    monster_only=C.monster_only_strategy(mains)
    mon=[c for c in ids if not desc[c]["extra"] and desc[c]["kind"]=="Monster"]
    as_,rs=Counter(),Counter()
    for c in mon:
        a,r=traits(game.BY_ID[c])
        if a:as_[a]+=1
        if r:rs[r]+=1
    attrs={a for a,n in as_.items() if n>=max(2,len(mon)*.50)}
    races={r for r,n in rs.items() if n>=max(2,len(mon)*.40)}
    if "water" in attrs and sum(rs[r] for r in AQUATIC)>=max(2,len(mon)*.40):
        races|=AQUATIC
    style=S.reference_style(mains+extras,"theme")
    if sum(m["trapbody"] for m in mains)>=2 and len({m["name"] for m in mains if m["trapbody"]})>=2 and style=="theme":style="trap"
    if len(names&S.EXODIA)>=2 and style=="theme":style="exodia"
    if style in {"trap","exodia","burn"}:
        # A trap/burn/stall deck's small number of normal monsters is not
        # evidence that every monster of their attribute is relevant.
        attrs=set();races=set()
    counts=Counter()
    for c in mon:
        for f in F.families(game.BY_ID[c]):counts[f]+=1
    core={f for f,n in counts.items() if n>=max(2,len(mon)*.25)}
    role=Counter()
    for m in mains:role.update(S.roles(m))
    legal=[]
    for cid,c in game.BY_ID.items():
        if not isinstance(c,dict) or not legacy.valid_id(cid):continue
        standard=is_standard(cid)
        if cid in ranked:
            if standard and STANDARD not in ranked[cid]["reasons"]:
                ranked[cid]["reasons"]=[*ranked[cid]["reasons"][:1],STANDARD,*ranked[cid]["reasons"][1:2]]
            continue
        if cid in ids and not standard:continue
        n=S.norm(c.get("name"));a,r=traits(c)
        source=cid in sources
        same_a=a in attrs; same_r=r in races
        staple=standard or n in STAPLES
        # Preselect without expensive descriptions. All actual source cards
        # may be examined; off-source cards need clear trait/effect evidence.
        txt=S.text(c)
        typed=any(mention(txt,k) for k in attrs|races)
        if not typed and not staple and any(C.typed_hostility(txt,k) for k in attrs|races):continue
        if not (source or staple or typed or same_a or same_r):continue
        if not eligible(cid):continue
        m=S.describe(cid)
        fs=F.families(c)
        if C.incompatible_cyber(m,cyber,families=fs) or C.prerequisites(m,mains,extras):continue
        if monster_only and m["kind"]!="Monster":
            # Keep requested universal standard cards available, but don't
            # label them as improvements to a monster-only strategy.
            if standard:ranked[cid]={"score":-20,"reasons":[STANDARD,CONFLICT],"sources":sources.get(cid,[F.SOURCE_LABEL])}
            continue
        if F.conflict(m,style,mains) or n in {"royal decree","jinzo","denko sekka","trap stun"}:continue
        if fs and core and any((f&0xfff)==(g&0xfff) and f&0xf000 and g&0xf000 and f!=g for f in fs for g in core) and not F.family_match(fs,core):continue
        # Unknown/named archetype-specific terms are not generic support.
        qs={q for q in m["quoted"] if q!=n and F.significant(q)}
        other_quotes={q for q in qs if not any(F.phrase(q,x) for x in names)}
        # A matching attribute/race is not sufficient for a completely
        # unrelated named engine, even if its monster type is suitable.
        if other_quotes and not F.family_match(fs,core):continue
        trial=mains if m["extra"] else mains+[m]
        if S.missing_conditions(m,trial,extras,style):continue
        score=0;why=[]
        if m["extra"]:
            if not (source or same_a or same_r or typed) or not m["txt"] or not S.possible_extra(m,mains):continue
            if re.search(r'must (?:first )?be special summoned (?:with|by)',m["txt"]):continue
            why=[EXTRA_SUPPORT];score=13+(6 if same_a or same_r else 0)
        elif typed:
            why=[TYPE_SUPPORT];score=28
        elif m["kind"]=="Monster" and (same_a or same_r):
            # Main-deck bodies, useful effects, and suitably supported
            # tribute monsters rather than whole unrelated archetypes.
            if m["locked"] and not m["self_summon"]:continue
            if fs and not source and not F.family_match(fs,core):continue
            if not (m["normal"] or m["self_summon"] or (source and m["tribute"] and (m["lv"]<=6 or m["interaction"] or m["search"]))):continue
            if not source and not (same_a and same_r or m["search"] or m["summon_deck"] or m["interaction"] or m["self_summon"] or m["atk"]>=1700):continue
            why=[AFFINITY];score=17+6*same_a+7*same_r
        elif standard:
            why=[STANDARD];score=17
            if m["interaction"] and role["disrupt"]<len(mains)*.25:score+=5
            if (m["draw"] or m["search"]) and role["access"]<len(mains)*.25:score+=5
        elif staple or (source and m["kind"] in {"Zauber","Falle"} and not other_quotes and (
                m["interaction"] or m["draw"] or m["defense"] or (m["search"] and not qs) or m["trapbody"] and style=="trap")):
            # Legal standalone protection, interaction and consistency
            # remain useful even if that role is not currently a deck gap.
            if m["kind"]=="Monster" and style in {"trap","exodia","burn"} and not (m["defense"] or m["draw"] or m["interaction"] or m["search"]):continue
            why=[F.COVER_LABEL];score=10
            if m["interaction"] and role["disrupt"]<len(mains)*.25:score+=5
            if (m["draw"] or m["search"]) and role["access"]<len(mains)*.25:score+=5
        elif source and not attrs and not races and not core and style=="theme" and m["normal"] and (m["atk"]>=1600 or m["interaction"] or m["search"] or m["summon_deck"]):
            why=[BACKUP];score=11
        if not why:continue
        score+=min(9,max(-4,m["strength"]*.18))+(4 if source else 0)
        record={"score":round(min(34,score),2),"reasons":why,"sources":sources.get(cid,[F.SOURCE_LABEL])}
        if source or standard:ranked[cid]=record
        else:legal.append((cid,record))
    # Do not let hundreds of unrelated generic cards dominate. The cap only
    # affects the extra off-source tier; near-limit cards do not count.
    # Prioritize trait matches; reserve useful standalone staples as a group.
    typed=[x for x in legal if x[1]["reasons"][0]!=F.COVER_LABEL]
    generic=[x for x in legal if x[1]["reasons"][0]==F.COVER_LABEL]
    for group,cap in ((typed,48),(generic,24)):
        for cid,record in sorted(group,key=lambda x:(-x[1]["score"],x[0]))[:cap]:
            ranked[cid]=record
    return ranked
