"""Deck-first crafting recommendations, independent of the selected Free Duel recipe.

Only loaded cards with a concrete relationship to the active selection enter
the list. Source packs provide context, never unconditional eligibility.
This is a heuristic, not a simulator of Lua card effects.
"""
from collections import Counter
import re
import campaign as game
from . import deck_strategy as S, legacy, forge_checks as C

# A card may have several setcodes; the low 12 bits identify its family and high bits distinguish subfamilies.
# Read both the current list schema and older packed integer forms.
def families(card):
    data=card.get("data") or {}
    raw=data.get("setcodes",data.get("setcode",[]))
    parts=raw if isinstance(raw,(list,tuple)) else [raw]
    out=set()
    for part in parts:
        value=S.num(part)
        while value>0:
            code=value&0xffff
            if code:out.add(code)
            value >>=16
    return out

GENERIC={"monster","monsters","spell","trap","card","cards","token","effect","normal","fusion","synchro","xyz","link","ritual","pendulum","tuner","dragon","warrior","dark","light","field spell","counter trap","spell/trap","normal monster","effect monster","trap monster","spell card","trap card","fusion monster"}
def significant(q):
    return len(q)>=3 and q not in GENERIC and not q.endswith(" token")

def family_match(fs,core):
    # HERO, Cyber and other broad parent groups have distinct sub-engines.
    # A parent support card can serve its children; a different child does not.
    return {f for f in core if any((f&0xfff)==(g&0xfff) and
             (f==g or not (g&0xf000)) for g in fs)}

def phrase(q,n):
    # "HERO" matches Elemental HERO, never Heroic or Phospheroglacier.
    return bool(re.search(r"(?<![a-z0-9])"+re.escape(q)+r"(?![a-z0-9])",n))

def facts(cid):
    c=game.BY_ID[cid]
    n=S.name(cid)
    return n,families(c),{q for q in S.tokens(S.text(c)) if q!=n and significant(q)}

_facts_cache={}
def index():
    # Keep only currently loaded IDs; exact text/name/setcode keys handle
    # replaced definitions and in-place mod edits without a stale registry.
    global _facts_cache
    current={};out={}
    for cid,card in game.BY_ID.items():
        if type(cid) is not int or not isinstance(card,dict):continue
        try:
            raw=(card.get("data") or {}).get("setcodes",(card.get("data") or {}).get("setcode",[]))
            # The cache uses the raw definition, so unchanged text is not
            # normalized/tokenized again. repr handles old packed schemas.
            stamp=(card.get("name"),S.raw_text(card),repr(raw))
            cached=_facts_cache.get(cid)
            result=cached[1] if cached and cached[0]==stamp else facts(cid)
            current[cid]=(stamp,result);out[cid]=result
        except (ValueError,TypeError,AttributeError):continue
    _facts_cache=current
    return out

STYLE_LABEL="Passend zur Deckstrategie"
FAMILY_LABEL="Gleiches Kartenthema"
LINK_LABEL="Direkte Kartensynergie"
ROUTE_LABEL="Passende Beschwörung"
COVER_LABEL="Sinnvolle Unterstützung"
START_LABEL="Startdeck-Synergie"
SOURCE_LABEL="Passend zum aktuellen Deck"
EXODIA_NAMES=S.EXODIA

def style_fit(m,style,mains):
    """Style evidence must be specific, not just a generic positive score."""
    n=m["name"]; names={x["name"] for x in mains}
    if style=="trap":
        return m["trapbody"] or n in S.TRAP_SUPPORT or n=="mystical beast of serket" or (
            m["kind"]=="Falle" and (m["interaction"] or m["defense"]))
    if style=="gravekeeper":return "gravekeeper" in n or "necrovalley" in n
    if style=="toon": return "toon" in n
    if style=="exodia":return n in EXODIA_NAMES or (m["draw"] and n in S.PREMIUM) or (m["defense"] and n in S.PREMIUM)
    if style=="burn":return m["burn"] or (m["defense"] and n in S.PREMIUM)
    if style in S.ENGINE_TERMS:
        return S.engine_member(m,style) or (style=="blueeyes" and S.style_bonus(m,style)>=12)
    if style=="ritual":
        return (m["ritual"] and any(S.ritual_match(m,x) for x in mains)) or (m["ritual_route"] and any(x["ritual"] and S.ritual_match(x,m) for x in mains))
    if style=="pendulum":return m["pendulum"] and any(x["pendulum"] and x["name"]!=n for x in mains)
    return False

def conflict(m,style,mains):
    n=m["name"]; txt=m["txt"]
    # Obvious self-lockouts, not all cards affecting the opponent.
    if (style=="trap" or sum(x["kind"]=="Falle" for x in mains)>=max(5,len(mains)*.35)) and (
        n in {"jinzo","royal decree","trap stun","denko sekka"} or
        "trap cards cannot be activated" in txt or "negate all trap effects on the field" in txt):
        return True
    if style=="gravekeeper" and n not in {"necrovalley","gravekeeper's stele"} and "gravekeeper" not in n and (
        "from your graveyard" in txt or "from your gy" in txt) and m["kind"]!="Monster":
        return True
    return False

def recommend(run,selected,sources):
    indexed=index()
    ids=[cid for cid in selected if legacy.deck_card(cid)]
    # Only use the start signature when there is no actual Main Deck to analyse.
    # A pivoted deck must never be dragged back to the character's original theme.
    fallback=not any(not game.is_extra(cid) for cid in ids)
    if fallback:ids=[cid for cid in run.get("guaranteed",[]) if legacy.deck_card(cid)]
    if not ids:return {}
    desc={cid:S.describe(cid) for cid in set(ids)}
    mains=[desc[cid] for cid in ids if not desc[cid]["extra"]]
    extras=[desc[cid] for cid in ids if desc[cid]["extra"]]
    names={m["name"] for m in mains+extras}
    cyber=C.cyber_profile(mains)
    monster_only=C.monster_only_strategy(mains)
    main_names={m["name"] for m in mains}
    style=S.reference_style(mains+extras,"theme")
    if style=="theme":
        # Smaller engines in imperfect early-run decks do not need a full
        # forty-card recipe to be recognized.
        if len(main_names&EXODIA_NAMES)>=2:style="exodia"
        elif sum(m["trapbody"] for m in mains)>=2 and len({m["name"] for m in mains if m["trapbody"]})>=2:style="trap"
    counts=Counter(); distinct={}
    wanted=set()
    for cid in ids:
        n,fs,qs=facts(cid)
        wanted.update(qs)
        if desc[cid]["extra"]:continue
        for f in fs:
            counts[f]+=1
            distinct.setdefault(f,set()).add(n)
    core={f for f,n in counts.items() if n>=2 and len(distinct[f])>=2 and n>=max(2,len(mains)*.10)}
    core={f for f in core if f&0xf000 or not any(g&0xf000 and (g&0xfff)==f for g in core)}
    # Quoted references to a real existing card or a family fragment used by
    # multiple current cards. Exclude generic quotes and self-references.
    known={n for n,_,_ in indexed.values()}
    fragments={q for q in wanted if q not in known and sum(phrase(q,n) for n in main_names)>=2}
    exact_wants=wanted & known
    # A known card may explicitly refer to a different card now missing.
    temple={"temple of the kings","mystical beast of serket"}<=main_names and sum(m["normal"] or m["trapbody"] for m in mains)>=2
    need_extra=[e for e in extras if not S.possible_extra(e,mains,temple)]
    missing_deps={d for m in mains+extras for d in m["deps"] if not d.startswith("@") and not S.matches(d,names)}
    roles=Counter()
    for m in mains:roles.update(S.roles(m))
    race_counts=Counter(m["race"] for m in mains if m["kind"]=="Monster" and m["race"])
    attr_counts=Counter(m["attribute"] for m in mains if m["kind"]=="Monster" and m["attribute"])
    monsters=sum(m["kind"]=="Monster" for m in mains)
    preferred_races={x for x,c in race_counts.items() if c>=max(4,monsters*.65)}
    preferred_attrs={x for x,c in attr_counts.items() if c>=max(5,monsters*.80)}
    generic=[]; ranked={}
    profile=legacy.profile_snapshot()
    existing=set(ids)
    for cid,(n,fs,qs) in indexed.items():
        if not legacy.valid_id(cid):continue
        # Very cheap preselection: all personal cards, relevant set families,
        # explicit mutual references and specific strategy terms. All other
        # cards remain available through the independent template mode.
        shared=family_match(fs,core)
        exact=(n in exact_wants or n in missing_deps or bool(qs&names))
        incompatible_branch=any(
            (f&0xfff)==(g&0xfff) and (f&0xf000) and (g&0xf000) and f!=g
            for f in fs for g in core) and not shared
        if incompatible_branch and not exact:continue
        direct=(exact or any(phrase(q,n) for q in fragments) or any(q in fragments for q in qs))
        style_hint=(
            style=="trap" and (n in S.TRAP_BODIES or n in S.TRAP_SUPPORT or n=="mystical beast of serket") or
            style=="exodia" and n in EXODIA_NAMES or
            style=="gravekeeper" and ("gravekeeper" in n or "necrovalley" in n) or
            style=="toon" and "toon" in n or
            style in S.ENGINE_TERMS and any(term in n or any(term in q for q in qs) for term in S.ENGINE_TERMS[style]))
        if not (cid in sources or cid in existing or shared or direct or style_hint):continue
        m=desc.get(cid) or S.describe(cid)
        if conflict(m,style,mains) or C.incompatible_cyber(m,cyber,exact,fs) or C.prerequisites(m,mains,extras):continue
        if monster_only and m["kind"]!="Monster":continue
        if not exact:
            # Printed "not treated as" declarations must never be treated
            # as a positive archetype-name reference.
            negatives=set(re.findall(r'not treated as (?:a |an )?"([^"]+)"',m["txt"]))
            if negatives and not (qs-negatives)&fragments and any(phrase(q,n) for q in negatives):
                direct=False
                shared=set()
            # Some loaded definitions have several setcodes simply because
            # a name overlaps another family (e.g. Shark Cannon). When the
            # card belongs to a different engine and has no explicit effect
            # link, a shared name alone is insufficient for a Spell/Trap.
            core_bases={f&0xfff for f in core}
            foreign={f&0xfff for f in fs}-core_bases
            if shared and foreign and not qs&fragments and m["kind"]!="Monster":
                shared=set();direct=False
        # A specific search/summon target must be present in the deck, not
        # merely another quoted word used in a cost or trigger condition.
        targets=re.findall(r'(?:add|special summon|fusion summon)\s+(?:1|2|one|a|an)\s+"([^"]+)"(?:\s+(?:fusion |ritual |effect |normal )?(?:monster|card))?',m["txt"])
        if targets and not any(any(phrase(q,x) for x in names) for q in targets):
            if not (n in exact_wants or n in missing_deps):continue
        if not shared and direct and n not in exact_wants and n not in missing_deps and qs&names and not (
            "your opponent" not in m["txt"] or "you control" in m["txt"] or "your hand" in m["txt"] or
            "your deck" in m["txt"] or "your gy" in m["txt"] or "your graveyard" in m["txt"] or
            m["extra"] or m["normal"]):
            direct=False
        if fallback and not (shared or direct or style_hint or cid in existing):continue
        why=[]; score=0
        if shared:
            why.append(FAMILY_LABEL);score+=38+min(12,max(counts[f] for f in shared)*2)
        if direct:
            why.append(LINK_LABEL);score+=50 if n in exact_wants or n in missing_deps else 35
        fit=style_fit(m,style,mains)
        # When concrete subfamily metadata is available, a broad "HERO"
        # playstyle is not proof that the other HERO branches fit this deck.
        if style in S.ENGINE_TERMS and fs and core and not shared and not direct:
            fit=False
        # Archetype-restricted interaction, searchers and extenders with no
        # matching targets are not generic goodstuff, even in a Trap deck.
        if not (shared or direct) and qs and not m["trapbody"] and n not in S.PREMIUM and n not in S.TRAP_SUPPORT:
            fit=False
        if fit:
            why.append(STYLE_LABEL);score+=26
        if not why and cid in sources and not qs and (m["search"] or m["summon_deck"] or m["interaction"]):
            # Targeted type/attribute support, not merely a same-type monster.
            txt=m["txt"]
            if any(re.search(r"(?<![a-z])"+re.escape(x)+r"(?:-type)? monsters? (?:from|you control|in your)",txt) for x in preferred_races|preferred_attrs):
                why.append(STYLE_LABEL);score+=25
        trial=mains if m["extra"] else mains+[m]
        if m["extra"]:
            # The existence of an Extra Deck card in a booster is not proof
            # that the present materials can summon it.
            temple_route=temple and bool(m["typ"]&0x40) and not re.search(r"must (?:first )?be (?:special|fusion) summoned",m["txt"])
            if not m["txt"] or not S.possible_extra(m,mains,temple_route):continue
            if temple_route and cid in sources and not why:
                why.append(STYLE_LABEL);score+=20
            # Explicit alternative summoning methods are not interchangeable
            # with ordinary Polymerization or generic materials.
            method=re.search(r'(?:must (?:first )?be special summoned (?:with|by (?:the effect of)?))\s*"([^"]+)"',m["txt"])
            if method and not any(method.group(1)==x["name"] or method.group(1) in x["quoted"] for x in mains):
                continue
            if not (why or cid in existing):continue
            why.append(ROUTE_LABEL);score+=15
        else:
            # Named/ritual prerequisites must exist in the active selection.
            # A card which completes a currently missing component is useful.
            if S.missing_conditions(m,trial,extras,style):continue
            if need_extra and any(S.possible_extra(e,trial) for e in need_extra):
                why.append(ROUTE_LABEL);score+=35
            if m["ritual_route"] and any(x["ritual"] and S.ritual_match(x,m) for x in mains):
                if ROUTE_LABEL not in why:why.append(ROUTE_LABEL);score+=20
        if cid in existing and not why:
            # Exact deck copies have their own tab; don't disguise them as
            # independent recommendations.
            continue
        if not why:
            # A limited group of independent staples can plug an actual gap,
            # but only from the active sources, never from the entire database.
            if cid not in sources or m["name"] not in S.PREMIUM or m["extra"]:continue
            if not ((m["interaction"] and roles["disrupt"]<len(mains)*.25) or
                    ((m["draw"] or m["search"]) and roles["access"]<len(mains)*.25) or
                    (m["defense"] and roles["shield"]<len(mains)*.15)):continue
            why=[COVER_LABEL];score=12
        try:
            if not legacy.card_permission(cid,profile):continue
        except Exception:
            # Unknown permissions must not create new craftable targets.
            continue
        if fallback:why.append(START_LABEL)
        score+=min(16,max(-8,m["strength"]*.25))+(3 if cid in sources else 0)
        # First help construct a stable engine; Extra Deck payoffs and cards
        # already selected usually come after missing starters/searchers.
        if m["extra"]:score-=22
        if not m["extra"] and (m["search"] or m["summon_deck"] or m["draw"]):score+=12
        if cid in existing:score-=12
        record={"score":round(score,2),"reasons":why[:3],"sources":sources.get(cid,[SOURCE_LABEL])}
        if why[0]==COVER_LABEL:generic.append((cid,record))
        else:ranked[cid]=record
    # Limit only off-theme staples. Strong engine matches are not truncated.
    for cid,r in sorted(generic,key=lambda pair:(-pair[1]["score"],pair[0]))[:6]:ranked[cid]=r
    return ranked
