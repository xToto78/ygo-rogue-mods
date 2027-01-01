"""Conservative deck-specific checks shared by the two Forge ranking tiers.

Only explicit, recognizable conditions are checked. Legal optional character
cards remain accessible; these checks are not a substitute for game rules.
"""
import re
from collections import Counter
import campaign as game
from . import deck_strategy as S

# Common broad Cyber family/subfamily metadata can also cover Cyber Girls,
# Cyber Dragons, Cyberdark, Cyber Angels and unrelated Cyberse cards.
# Identify the actual played lines from card names and monster type, not
# from the displayed character, so alternate loadouts and deck pivots work.
def cyber_branches(m):
    n=m["name"];r=m["race"]
    if m["kind"]!="Monster":return set()
    if r=="cyberse" or "cyberse" in n:return {"cyberse"}
    if "cyberdark" in n:return {"dark"}
    if "cyber angel" in n or n=="cyber petit angel":return {"angel"}
    if n=="cyber tutubon":return {"girl","angel"}
    if n in {"blade skater","etoile cyber","cyber tutu","cyber gymnast","cyber prima","cyber blader"} or r=="warrior" and n.startswith("cyber "):return {"girl"}
    if r=="machine" and ("cyber" in n or "chimeratech" in n):return {"dragon"}
    return set()

def cyber_profile(mains):
    counts=Counter(b for m in mains for b in cyber_branches(m))
    return {b for b,n in counts.items() if n>=2 and n>=max(2,sum(counts.values())*.20)}

def incompatible_cyber(m,branches,exact=False,families=()):
    if not branches or exact:return False
    own=cyber_branches(m)
    broad=any((f&0xfff)==0x93 for f in families)
    if own=={"cyberse"} and not broad and "cyberse" not in m["name"] and "cyberse" not in m["txt"]:
        own=set() # generic Cyberse bodies/Links are not a Cyberse engine
    if own and not own&branches:
        # Cyber Dragon and Cyberdark decks often mix their Machine/Dragon
        # engines; require actual evidence for that mix before labeling it.
        return True
    # Spells/traps that explicitly serve another branch are not generic
    # "Cyber" support just because the database gives them a parent setcode.
    n=m["name"];txt=m["txt"]
    if m["kind"]!="Monster":
        target=set()
        if re.search(r'\bcyberse (?:monster|card)s?\b',txt):target.add("cyberse")
        if '"cyberdark' in txt:target.add("dark")
        if '"cyber dragon' in txt or '"chimeratech' in txt or n in {"cyber emergency","cyber repair plant","cyber revsystem","cyberload fusion","cybernetic overflow","power bond"}:target.add("dragon")
        if '"cyber angel' in txt or '"machine angel ritual' in txt or n=="machine angel absolute ritual":target.add("angel")
        if broad and not target and re.search(r"machine(?:-type)? monsters?",txt):target.add("dragon")
        if broad and not target and re.search(r"warrior(?:-type)? monsters?",txt):target.add("girl")
        if target:return not bool(target&branches)
    # A mere Cyber name/setcode is not evidence that Stegocyber, Cyber Shark,
    # Cyber Shadow Gardna or a generic Cyberse spell supports the active line.
    return broad and not own

def prerequisites(m,mains,extras=()):
    """High-confidence requirements missed by short generic role regexes."""
    n=m["name"]
    # The activation requires a particular face-up card; if the card is
    # completely absent, do not recommend it merely because of its name.
    req=re.search(r'(?:activate (?:this card )?only if you control|during your (?:end|main|standby) phase, if you control)\s+(?:a |an |1 )?"([^"]+)"',m["txt"])
    if req and not S.matches(req.group(1),{x["name"] for x in mains+list(extras)}):return True
    monsters=[x for x in mains if x["kind"]=="Monster"]
    if n=="trade-in":return not any(x["lv"]==8 for x in monsters)
    if n=="advance draw":return not any(x["lv"]>=8 for x in monsters)
    if n=="seven star sword":return not any(x["lv"]==7 for x in monsters)
    if n=="cards of consonance":return not any(x["tuner"] and x["race"]=="dragon" and x["atk"]<=1000 for x in monsters)
    if n=="allure of darkness":return not any(x["attribute"]=="dark" for x in monsters)
    if n=="reinforcement of the army":return not any(x["race"]=="warrior" and 1<=x["lv"]<=4 for x in monsters)
    if n=="level modulation":return not any(re.search(r'\blv\s*\d',x["name"]) for x in monsters)
    if n=="terraforming":return not any(x["kind"]=="Zauber" and x["typ"]&0x80000 for x in mains)
    if n=="trap trick":return not any(count>=2 for count in Counter(x["name"] for x in mains if x["kind"]=="Falle" and not x["typ"]&(0x20000|0x100000) and x["name"]!=n).values())
    # A generic card tagged as draw/support can actually require a named
    # archetype or type/attribute. The existing named dependency checks
    # cover exact names; leave unidentified conditions to manual choice.
    return False

def monster_only_strategy(mains):
    # Repeated no-Spell/Trap-in-GY conditions matter much more than an
    # incidental single card with such an effect. Typical Superheavy engines
    # have a large group of these cards.
    distinct={m["name"] for m in mains if m["kind"]=="Monster" and
              ("superheavy samurai" in m["name"] or re.search(r'(?:no|do not have any) spell(?:s)?[/ ](?:and )?trap(?:s)? cards? in your (?:gy|graveyard)',m["txt"]))}
    return len(distinct)>=3 and sum(m["kind"]!="Monster" for m in mains)<=3

def typed_hostility(txt,kind):
    # A counter card targeting the opponent's monsters of the same type is
    # not a buff/search/summon for the player's archetype.
    if kind not in txt:return False
    term=re.escape(kind)+r"(?:-type)?\s+monsters?\b"
    return bool(re.search(r'(?:destroy|banish|negate|return|cannot attack|cannot be summoned).{0,85}'+term+r'.{0,50}(?:your opponent controls|your opponent.s field|your opponent.s gy|your opponent.s graveyard)',txt))
