"""Original, local, effect-aware ranking for the player's actual card pool.

Native reference modes prioritize template copies; theme and endless optimization use separate objectives. This is a conservative
deck construction heuristic, not a simulator or an implementation of card
effects. Unknown card texts remain usable as ordinary cards.
"""
import re
from collections import Counter
from functools import lru_cache
import campaign as game
from . import legacy

def norm(s):
    return str(s or "").casefold().replace("’", "'").replace("‐", "-").strip()

def num(v, default=0):
    try:return int(v)
    except (ValueError,TypeError,OverflowError):return default

def raw_text(c):
    for d in (c,c.get("strings"),c.get("data")):
        if isinstance(d,dict):
            for k in ("desc","description","text"):
                if isinstance(d.get(k),str) and d[k].strip():return d[k]
    return ""

def text(c):return norm(raw_text(c))

def name(cid):return norm(game.BY_ID[cid].get("name"))
def tokens(s):return re.findall(r'"([^"]+)"',s)

# Small original tactical rules for notoriously misleading individual cards.
# These are card-name references, not copied deck lists or card artwork.
TRAP_BODIES = set(map(norm,(
    "Embodiment of Apophis","Apophis the Swamp Deity","Apophis the Serpent",
    "Tiki Curse","Tiki Soul","Swamp Mirrorer","Metal Reflect Slime","Zoma the Spirit",
    "Stronghold the Moving Fortress","The First Monarch","Quantum Cat",
    "Shapesister","Statue of Anguish Pattern","Abyss Stungray","Cyber Shadow Gardna",
    "Machine King - 3000 B.C.","Paleozoic Canadia","Paleozoic Dinomischus",
    "Paleozoic Olenoides","Paleozoic Marrella","Paleozoic Pikaia","Paleozoic Hallucigenia",
    "Paleozoic Leanchoilia","Paleozoic Eldonia","Conquistador of the Golden Land",
    "Huaquero of the Golden Land","Guardian of the Golden Land",
)))
# Paleozoics need a trap activated after being sent to the GY. They are
# conditional bodies rather than reliable first-turn starters.
CONDITIONAL_TRAPS = {n for n in TRAP_BODIES if n.startswith("paleozoic ")}
PREMIUM = {
    # broadly useful, independent interaction / consistency (if legal)
    "pot of greed":24,"graceful charity":23,"painful choice":18,"upstart goblin":13,
    "reinforcement of the army":8,"monster reborn":17,"change of heart":21,
    "raigeki":23,"dark hole":17,"harpie's feather duster":20,"heavy storm":15,
    "mystical space typhoon":13,"cosmic cyclone":14,"twin twisters":13,
    "mirror force":19,"torrential tribute":17,"compulsory evacuation device":17,
    "bottomless trap hole":16,"trap hole":12,"solemn judgment":16,"solemn warning":16,
    "solemn strike":16,"dimensional prison":15,"book of moon":15,
    "call of the haunted":12,"premature burial":12,"snatch steal":18,
    "infinite impermanence":20,"ash blossom & joyous spring":20,"effect veiler":15,
    "forbidden chalice":12,"lightning vortex":11,"swords of revealing light":8,
    "waboku":7,"threatening roar":8,"jar of greed":9,"reckless greed":7,
    "a cat of ill omen":12,"mask of darkness":11,
    "temple of the kings":12,"trap trick":13,"metaverse":8,
}
# Strict dependencies only where the card is effectively dead without them.
HARD = {
    "mystical beast of serket":("temple of the kings",),
    "dark magic curtain":("dark magician",),
    "thousand knives":("dark magician",),
    "dark magic attack":("dark magician",),
    "burst stream of destruction":("blue-eyes white dragon",),
    "inferno fire blast":("red-eyes black dragon",),
    "elegant egotist":("harpie lady",),
    "amplifier":("jinzo",),
    "toon world":(), # Potential support, not a useful monster in itself.
    "toon rollback":("toon",),
    "toon table of contents":("toon",),
    "toon bookmark":("toon",),
    "imperial tombs of necrovalley":("necrovalley","gravekeeper"),
    "royal tribute":("necrovalley",),
    "necrovalley temple":("gravekeeper",),
    "gravekeeper's stele":("gravekeeper",),
    "polymerization":("@fusion",),
    "fusion sage":("@fusion",),
    "fusion recovery":("@fusion",),
    "preparation of rites":("@ritual",),
    "kaibaman":("blue-eyes white dragon",),
    "dark magician girl the dragon knight":("dark magician girl",),
    "dark magic expanded":("dark magician",),
    "red-eyes spirit":("red-eyes",),
    "hero signal":("elemental hero",),
    "fake hero":("elemental hero",),
    "hero mask":("elemental hero",),
}
EXODIA = {"exodia the forbidden one","right arm of the forbidden one","left arm of the forbidden one",
          "right leg of the forbidden one","left leg of the forbidden one"}
TRAP_SUPPORT = {"temple of the kings","a cat of ill omen","mask of darkness","statue of anguish pattern",
                "trap trick","magical hats","the first monarch","argostars - lightning tyde",
                "anguish pattern","magician of faith","trap of darkness"}
STRATEGIES = {
    "trap":("Fallenmonster-Kontrolle","Spiele Fallenmonster als Angreifer und Verteidiger. Sichere das Feld mit weiteren Fallen; wenige normale Monster reichen."),
    "gravekeeper":("Grabwächter-Kontrolle","Baue auf Grabwächter, Tal der Toten und passende Kontrolle. Vermeide Karten, die zu stark auf den Friedhof angewiesen sind."),
    "exodia":("Exodia-Strategie","Sammle die fünf Exodia-Teile mit Zieh- und Suchkarten. Nutze Schutz, um Zeit zu gewinnen."),
    "toon":("Toon-Strategie","Baue auf Toon-Welt oder Toon-Königreich, Toon-Monster und passende Suchkarten. Ohne die nötige Toon-Unterstützung sind viele Monster schwer spielbar."),
    "burn":("Effektschaden-Kontrolle","Verursache Effektschaden und halte gegnerische Angriffe auf. Karten, die nur im Kampf stark sind, haben weniger Priorität."),
    "ritual":("Ritual-Strategie","Kombiniere Ritualmonster mit passenden Ritualzaubern, Suchkarten und ausreichend Material."),
    "fusion":("Fusions-Strategie","Nutze passende Materialien und verfügbare Fusionswege, statt unbeschwörbare Extra-Deck-Monster einzuplanen."),
    "synchro":("Synchro-Strategie","Kombiniere Empfänger mit anderen Monstern und passenden Stufen. Sichere auch einfache Startzüge."),
    "xyz":("Xyz-Strategie","Sammle Monster gleicher Stufe und Möglichkeiten, mehrere Monster zu beschwören."),
    "pendulum":("Pendel-Strategie","Kombiniere passende Pendelskalen, Startmonster und Suchkarten."),
    "link":("Link-Strategie","Spiele leicht beschwörbare Monster und Extender, die zu den Link-Materialien passen."),
    "blueeyes":("Blauäugig-Drachen","Kombiniere hochstufige Drachen mit Suchern, Wiederbelebung und Karten, die sie ohne zwei Tribute aufs Feld bringen."),
    "hero":("HERO-Fusionsstrategie","Spiele HERO-Sucher und Material, das zu tatsächlich verfügbaren Fusionen passt. Bevorzuge einen vollständigen Beschwörungsweg."),
    "darkmagician":("Dunkler-Magier-Strategie","Verbinde den Dunklen Magier mit Such-, Beschwörungs- und Kontrollkarten, die ihn ausdrücklich unterstützen."),
    "theme":("Charakter-Strategie","Nutze zusammenpassende Charakterkarten, verlässliche Startzüge und Karten gegen gegnerische Bedrohungen."),
}
def describe(cid):
    c=game.BY_ID[cid]; d=c.get("data") or {}
    # Cache only immutable card-definition facts, never run-specific scores,
    # legal limits, ownership or recommendations. All inputs are re-read.
    stamp=(name(cid),text(c),num(d.get("type")),legacy.card_kind(cid),bool(game.is_extra(cid)),
           num(c.get("level",d.get("level",0)))&255,num(c.get("atk",d.get("attack",0))),
           num(c.get("defense",d.get("defense",0))),norm(c.get("race")),norm(c.get("attribute")))
    return dict(_describe(*stamp))

@lru_cache(maxsize=16384)
def _describe(n,txt,typ,kind,extra,lv,atk,defense,race,attribute):
    mon=kind=="Monster"; trap=kind=="Falle"; spell=kind=="Zauber"
    ritual=mon and not extra and bool(typ&0x80)
    tuner=mon and bool(typ&0x1000)
    pendulum=mon and bool(typ&0x1000000)
    # "cannot be normal summoned/set" and equivalent German localization.
    locked=bool(re.search(r"cannot be normal summoned|cannot normal summon this card|kann nicht als normalbeschwörung|kann nicht als normalbeschwörung beschworen",txt))
    ordinary=mon and not extra and not ritual and not locked and 1<=lv<=4
    self_summon=bool(re.search(r"(?:special summon this card|special summon itself|beschwöre diese karte als spezialbeschwörung)",txt))
    trapbody=trap and (n in TRAP_BODIES or bool(re.search(r"special summon this card as (?:a|an) |(?:this card becomes|treat this card as) (?:a|an) .*monster|beschwöre diese karte als spezialbeschwörung als",txt)))
    late_trap=trapbody and (n in CONDITIONAL_TRAPS or "from your gy" in txt and "when a trap card is activated" in txt)
    if trapbody and not lv:
        match=re.search(r"(?:level|stufe)\s*(\d+)",txt)
        if match:lv=num(match.group(1))
        elif n in {"tiki soul","tiki curse","embodiment of apophis","swamp mirrorer","quantum cat","zoma the spirit"}:lv=4
        elif n=="statue of anguish pattern":lv=7
        elif n=="metal reflect slime":lv=10
    # A basic searcher is not equivalent to a starter if it cannot be played.
    search=bool(re.search(r"(?:add|take) .{0,120}(?:from your deck to your hand|from your deck.{0,30}to your hand)|(?:deinem deck.{0,90}deiner hand hinzu)",txt))
    draw=bool(re.search(r"draw (?:a|1|2|3|cards)|draw cards|ziehe (?:1|2|3|eine) karte",txt))
    summon_deck=bool(re.search(r"special summon .{0,125}from your (?:hand or )?deck|beschwöre .{0,100}deinem deck.{0,30}spezialbeschwörung",txt))
    interaction=bool(re.search(r"negate (?:the|that|its|a|an)|destroy (?:all|that|target|it|1|2)|banish (?:that|target|1)|return (?:that|target|1) .{0,50}(?:hand|deck)|neg(iere|iert)|zerstöre (?:alle|jene|1)|annulliere",txt))
    defense_role=bool(re.search(r"cannot attack|negate the attack|end the battle phase|battle damage.{0,40}(?:0|zero)|cannot be destroyed by battle|kann nicht angreifen|kampfschaden",txt))
    burn=bool(re.search(r"inflict .{0,55}damage to your opponent|füge deinem gegner .{0,50}schaden",txt))
    fusion_route=not extra and bool(re.search(r"fusion summon|fusionsbeschwörung",txt)) and (spell or trap or mon)
    ritual_route=not extra and not ritual and bool(typ&0x80 or re.search(r"ritual summon|ritualbeschwörung",txt)) and (spell or trap or mon)
    starter=ordinary or (trapbody and not late_trap) or (spell and (search or summon_deck))
    tribute=mon and not extra and lv>=5 and not self_summon and not ritual
    # Surface only explicit, high-confidence named prerequisites; ordinary
    # quoted archetype targets remain positive synergy, not hard requirements.
    quoted=set(tokens(txt))
    deps=list(HARD.get(n,()))
    if n not in HARD:
        match=re.search(r'(?:if you do not control|you must control|activate (?:this card )?only if you control|only activate (?:this card )?if you control)\s+(?:a |an |1 )?"([^"]+)"',txt)
        if match and match.group(1)!=n:deps.append(match.group(1))
    # Generic effects and attack values give a sensible fallback even when
    # a mod does not ship a readable effect text.
    strength=0
    if ordinary:
        strength+=5 + max(0,min(9,(max(atk,defense*.65)-1000)/140))
        if lv==1 and max(atk,defense)<800 and not any((search,draw,summon_deck,interaction,defense_role)):strength-=8
    if mon and not extra and locked and not self_summon:strength-=20
    if tribute:strength-=8 if lv<=6 else 15
    if self_summon:strength+=7
    if trapbody:strength+=9 if not late_trap else 5
    strength+=9*interaction+7*defense_role+8*search+9*draw+8*summon_deck+5*burn
    if spell or trap:
        if not any((search,draw,summon_deck,interaction,defense_role,burn,trapbody,fusion_route,ritual_route)) and n not in PREMIUM:strength-=7
    strength+=PREMIUM.get(n,0)
    # One weak vanilla / battle trick should never score like a core engine.
    return dict(name=n,txt=txt,kind=kind,typ=typ,extra=extra,lv=lv,atk=atk,
                normal=ordinary,tuner=tuner,pendulum=pendulum,ritual=ritual,
                locked=locked,tribute=tribute,self_summon=self_summon,trapbody=trapbody,
                late_trap=late_trap,starter=starter,search=search,draw=draw,interaction=interaction,
                defense=defense_role,burn=burn,summon_deck=summon_deck,fusion_route=fusion_route,
                ritual_route=ritual_route,quoted=frozenset(quoted),deps=tuple(deps),strength=strength,
                race=race,attribute=attribute)

# Names and effect references identify engines even when a mod has no setcode.
# Do not choose an engine solely from the duelist's displayed name.
ENGINE_TERMS = {"blueeyes": ("blue-eyes", "blue eyes"), "hero": ("elemental hero", "destiny hero", "vision hero", "masked hero", "evil hero"),
                "darkmagician": ("dark magician",)}
def engine_member(m, style):
    terms=ENGINE_TERMS.get(style, ())
    if not terms:return False
    return any(t in m["name"] or any(t in q for q in m["quoted"]) for t in terms)

def reference_style(refd, fallback):
    """Infer a coherent game plan from the actual template, not the current
    character's default. No strong evidence -> use its playable strategy."""
    mains=[m for m in refd if not m["extra"]]
    if not mains:return fallback
    n=len(mains)
    # Counts refer to actual registered copies; unique evidence prevents one
    # repeated incidental card from defining a whole archetype.
    distinct={m["name"]:m for m in mains}
    for st in ("blueeyes","darkmagician","hero"):
        if sum(engine_member(m,st) for m in mains)>=max(4,n*.23) and sum(engine_member(m,st) for m in distinct.values())>=2:
            return st
    if sum(m["name"] in EXODIA for m in distinct.values())>=4:return "exodia"
    if sum("gravekeeper" in m["name"] for m in mains)>=max(4,n*.20):return "gravekeeper"
    if sum("toon" in m["name"] for m in mains)>=max(4,n*.20):return "toon"
    if sum(m["trapbody"] for m in mains)>=max(3,n*.15):return "trap"
    if sum(m["burn"] for m in mains)>=max(4,n*.20):return "burn"
    if sum(m["ritual"] for m in mains)>=2 and any(m["ritual_route"] for m in mains):return "ritual"
    if sum(m["pendulum"] for m in mains)>=max(4,n*.22):return "pendulum"
    counts=Counter()
    for m in refd:
        if m["extra"]:
            for bit,k in ((0x40,"fusion"),(0x2000,"synchro"),(0x800000,"xyz"),(0x4000000,"link")):
                if m["typ"]&bit:counts[k]+=1
    if counts:
        st=max(counts,key=lambda k:(counts[k],k))
        if counts[st]>=2 and (st!="fusion" or any(m["fusion_route"] for m in mains)) and (st!="synchro" or any(m["tuner"] for m in mains)):
            return st
    # A template of generic monsters should not erase a recognizable trap
    # engine. This protects sparse/missing-card references from false cues.
    return fallback

def detect(run, char, loadout, descriptors, pool, signatures, primary, ref):
    # Strong evidence from current loadout and relic, not a character's
    # opponent name alone. Alternate variants can be completely different.
    sig={descriptors[c]["name"] for c in signatures if c in descriptors}
    personal=[descriptors[c] for c in primary if c in descriptors]
    actual=[descriptors[c] for c in pool if c in descriptors]
    refd=[descriptors[c] for c in ref if c in descriptors]
    hint=norm(" ".join(str(x or "") for x in (run.get("variant_name"),loadout.get("name") if run.get("variant") else "",
        loadout.get("loadout_name"),loadout.get("theme")," ".join(map(str,run.get("artifacts",[]))))))
    base_name=norm(char.get("name"))
    if ("gravekeeper" in hint or "necrovalley" in hint or any("gravekeeper" in n for n in sig)) and any("gravekeeper" in m["name"] for m in actual):return "gravekeeper"
    if "exodia" in hint or sig & EXODIA or (base_name=="solomon muto" and not run.get("variant")):return "exodia"
    trap_count=sum(m["trapbody"] for m in actual)
    pack_traps=sum(m["trapbody"] for m in personal)
    if ("living trap" in hint or "trap monster" in hint or "living_traps" in hint or
        "serket" in hint or "temple of the kings" in sig or "mystical beast of serket" in sig or
        (base_name in ("odion","rishid") and not run.get("variant")) or
        pack_traps>=5 or (trap_count>=5 and sum(m["trapbody"] for m in refd)>=3)):
        return "trap"
    if "toon" in hint or any("toon" in n for n in sig):return "toon"
    for st in ("blueeyes","darkmagician","hero"):
        if any(engine_member(descriptors[c],st) for c in signatures if c in descriptors) or (
                sum(engine_member(m,st) for m in personal)>=4 and sum(engine_member(m,st) for m in actual)>=3):
            return st
    if any(v in hint for v in ("burn","effektschaden","chain strike","lava golem","bad reaction")) or (sum(m["burn"] for m in personal)>=6 and sum(m["burn"] for m in actual)>=4):return "burn"
    if any(descriptors[c]["ritual"] for c in signatures if c in descriptors) or "ritual" in hint or sum(m["ritual"] for m in refd)>=2:return "ritual"
    # Count useful signatures and current personal booster instead of
    # treating the series/era itself as a summoning method.
    counts=Counter()
    for c in set(signatures)|set(primary)|set(ref):
        m=descriptors.get(c)
        if not m:continue
        w=5 if c in signatures else 1
        for bit,k in ((0x40,"fusion"),(0x2000,"synchro"),(0x800000,"xyz"),(0x4000000,"link")):
            if m["extra"] and m["typ"]&bit:counts[k]+=w
        if m["pendulum"]:counts["pendulum"]+=w
    if any(m["pendulum"] for m in actual) and "pendulum" in hint:counts["pendulum"]+=8
    if counts and max(counts.values())>=2:return max(counts,key=lambda k:(counts[k],k))
    return "theme"

def matches(req, names):
    if req=="toon world":return "toon world" in names or "toon kingdom" in names
    if req=="toon":return any("toon" in n and n!="toon world" for n in names)
    if req=="gravekeeper":return any("gravekeeper" in n for n in names)
    if req=="harpie lady":return any("harpie lady" in n for n in names)
    if req in ("red-eyes","elemental hero"):return any(req in n for n in names)
    return req in names

def ritual_match(mon, spell):
    # Specific Ritual Spells may name their ritual monster. Some general
    # methods (e.g. Advanced Ritual Art) do not name a target.
    if not spell["ritual_route"]:return False
    if mon["name"] in spell["quoted"] or spell["name"] in mon["quoted"]:return True
    if spell["name"] in {"advanced ritual art","high ritual art","earth chant","contract with the abyss",
                         "earth chant","renewal of the world","ritual sanctuary"}:return True
    # An archetype-specific name/quoted archetype is a softer positive cue.
    return any(len(q)>3 and q in mon["name"] for q in spell["quoted"]) or (
        not spell["quoted"] and ("ritual monster" in spell["txt"] or "ritualmonster" in spell["txt"]))

def fusion_materials(m):
    # Printed material line precedes the effect. Do not interpret every
    # card named in the effect as a material. Unknown text is unsupported.
    line=m["txt"].split("\n",1)[0].split(".",1)[0]
    if "+" in line:
        parts=[p.strip() for p in line.split("+")]
        if 2<=len(parts)<=6 and all(len(p)<110 for p in parts):
            return parts
    return []

def possible_extra(m, mains, temple=False):
    """Conservative summary of available material/route, not legality proof."""
    typ=m["typ"]; names={x["name"] for x in mains}; monsters=[x for x in mains if x["kind"]=="Monster" and not x["ritual"]]
    bodies=[x for x in monsters if x["normal"] or x["self_summon"] or x["pendulum"]]
    bodies += [x for x in mains if x["trapbody"] and not x["late_trap"]]
    if typ&0x40:
        if temple and not ("must first be" in m["txt"] or "must be fusion summoned" in m["txt"]):return True
        routes=[x for x in mains if x["fusion_route"]]
        contact=bool(re.search(r"must first be special summoned.{0,120}(?:by|by shuffling)|without (?:using )?polymerization",m["txt"]))
        if not routes and not contact:return False
        parts=fusion_materials(m)
        if not parts:return False
        def eligible(p,x):
            qs=tokens(p)
            if qs:return any(q==x["name"] or (len(q)>3 and q in x["name"]) for q in qs)
            if "dragon" in p:return x["race"]=="dragon" or "dragon" in x["name"]
            if "machine" in p:return x["race"]=="machine"
            if "warrior" in p:return x["race"]=="warrior"
            if "spellcaster" in p:return x["race"]=="spellcaster"
            for race in ("fiend","fairy","zombie","rock","aqua","thunder","beast","insect","cyberse","plant","dinosaur","psychic"):
                if race in p:return x["race"]==race
            for attr in ("dark","light","earth","water","fire","wind"):
                if attr in p:return x["attribute"]==attr
            return "monster" in p
        # Assign distinct copies to named and generic material slots.
        slots=[]
        for p in parts:
            count=re.match(r"^(\d+)\s",p)
            slots.extend([p]*(min(4,int(count.group(1))) if count else 1))
        slots.sort(key=lambda p:sum(eligible(p,x) for x in monsters))
        def fit(i,used):
            if i==len(slots):return True
            return any(fit(i+1,used|{j}) for j,x in enumerate(monsters) if j not in used and eligible(slots[i],x))
        return len(slots)<=5 and fit(0,set())
    if typ&0x2000:
        tun=[x for x in bodies if x["tuner"]]; non=[x for x in bodies if not x["tuner"] and x["lv"]>0]
        line=m["txt"].split("\n",1)[0].split(".",1)[0]
        if "+" in line:
            parts=line.split("+",1)
            named=tokens(parts[0])
            if named:tun=[x for x in tun if any(q==x["name"] or (len(q)>3 and q in x["name"]) for q in named)]
            named_non=tokens(parts[1])
            if named_non:non=[x for x in non if any(q==x["name"] or (len(q)>3 and q in x["name"]) for q in named_non)]
            for attr in ("dark","light","earth","water","fire","wind"):
                if attr+" non-tuner" in parts[1] or "non-tuner "+attr in parts[1]:non=[x for x in non if x["attribute"]==attr]
            for race in ("dragon","warrior","machine","spellcaster","fiend","winged beast"):
                if race+" non-tuner" in parts[1] or "non-tuner "+race in parts[1]:non=[x for x in non if x["race"]==race]
        if not tun or not non:return False
        if any(t["lv"]+n["lv"]==m["lv"] for t in tun for n in non):return True
        return any(t["lv"]+a["lv"]+b["lv"]==m["lv"] for t in tun for i,a in enumerate(non) for b in non[i+1:])
    if typ&0x800000:
        line=m["txt"].split("\n",1)[0].split(".",1)[0]
        count=re.match(r"^(\d+)\+?\s+level",line)
        need=int(count.group(1)) if count else 2
        named=tokens(line)
        if named:bodies=[x for x in bodies if any(q in x["name"] for q in named)]
        for race in ("dragon","warrior","machine","spellcaster","fiend","cyberse","winged beast"):
            if race+" monster" in line:bodies=[x for x in bodies if x["race"]==race]
        for attr in ("dark","light","earth","water","fire","wind"):
            if attr+" monster" in line:bodies=[x for x in bodies if x["attribute"]==attr]
        return sum(x["lv"]==m["lv"] for x in bodies)>=need
    if typ&0x4000000:
        line=m["txt"].split("\n",1)[0]
        need=re.match(r"(\d+)\+?\s",line)
        required=int(need.group(1)) if need else 2
        if "effect monster" in line:bodies=[x for x in bodies if x["typ"]&0x20]
        qs=tokens(line)
        if qs and "monster" in line:bodies=[x for x in bodies if any(q in x["name"] for q in qs)]
        for race in ("cyberse","machine","dragon","warrior","spellcaster","fiend"):
            if race+" monster" in line:bodies=[x for x in bodies if x["race"]==race]
        return len(bodies)>=max(1,required)
    return False

def targets(style,size,refd):
    # These are role targets, never legality constraints. Trap monsters count
    # as bodies even though the actual kind breakdown is "Trap".
    ratios={
        "trap":(.36,.36,.15,.22,.52), "gravekeeper":(.47,.33,.15,.15,.23),
        "exodia":(.15,.22,.38,.16,.28),"toon":(.43,.25,.24,.14,.12), "burn":(.23,.30,.15,.24,.31),
        "ritual":(.46,.22,.25,.13,.12), "fusion":(.52,.23,.22,.12,.12),
        "synchro":(.57,.24,.18,.12,.10),"xyz":(.57,.24,.18,.12,.10),
        "pendulum":(.61,.20,.18,.10,.10),"link":(.60,.24,.18,.10,.10),
        "blueeyes":(.43,.25,.25,.12,.12), "hero":(.51,.25,.25,.10,.10),
        "darkmagician":(.43,.28,.25,.12,.15), "theme":(.48,.27,.15,.15,.18)
    }
    body,interaction,access,shield,traps=ratios[style]
    if refd:
        # Keep unusual native styles within sensible limits; never force
        # arbitrary fixed monster ratios if the template is spell-heavy.
        rb=sum(m["normal"] or m["trapbody"] or m["self_summon"] for m in refd)/len(refd)
        # Blend rather than overwrite tactical minima, using the reference's
        # type and role distribution when we have a recognizable template.
        observed=Counter()
        for m in refd:observed.update(roles(m))
        b=.45
        body=max(.20,min(.70,(1-b)*body+b*(rb+.05)))
        interaction=max(.10,min(.55,(1-b)*interaction+b*observed["disrupt"]/len(refd)))
        access=max(.08,min(.55,(1-b)*access+b*observed["access"]/len(refd)))
        traps=max(.04,min(.8,(1-b)*traps+b*observed["trap"]/len(refd)))
    return {"body":round(size*body),"disrupt":round(size*interaction),
            "access":round(size*access),"shield":round(size*shield),"trap":round(size*traps)}

def roles(m):
    return {"body":int(m["normal"] or (m["trapbody"] and not m["late_trap"]) or (m["self_summon"] and not m["locked"])),
            "disrupt":int(m["interaction"]),"access":int(m["search"] or m["draw"] or m["summon_deck"]),
            "shield":int(m["defense"]),"trap":int(m["kind"]=="Falle")}

def style_bonus(m, style):
    n=m["name"]; b=0
    if style=="trap":
        b+=24*m["trapbody"]+11*(n in TRAP_SUPPORT)+7*(m["kind"]=="Falle" and m["interaction"])
        b+=6*(m["kind"]=="Falle" and m["defense"])
        if m["kind"]=="Monster" and m["tribute"] and n!="mystical beast of serket":b-=15
        if n=="mystical beast of serket":b+=13
        if n=="jinzo" or n=="royal decree":b-=65
    elif style=="gravekeeper":
        b+=24*("gravekeeper" in n)+30*(n=="necrovalley")+15*("necrovalley" in n and n!="necrovalley")
        if "special summon" in m["txt"] and ("from your gy" in m["txt"] or "from your graveyard" in m["txt"]) and "gravekeeper" not in n:b-=9
    elif style=="exodia":
        b+=25*(n in EXODIA)+14*m["draw"]+9*m["search"]+12*m["defense"]
        if m["tribute"]:b-=18
    elif style=="toon":
        b+=24*("toon" in n)+10*(n in {"toon world","toon kingdom","toon bookmark","toon table of contents"})
        if m["tribute"] and "toon" not in n:b-=12
    elif style=="burn":
        b+=19*m["burn"]+11*m["defense"]+4*m["draw"]
        if m["tribute"] and not m["burn"]:b-=18
    elif style in ENGINE_TERMS:
        b+=25*engine_member(m,style)
        if style=="blueeyes":
            b+=12*(n in {"ancient rules","dragon shrine","silver's cry","trade-in","the melody of awakening dragon","kaibaman","return of the dragon lords"})
            if m["tribute"] and not engine_member(m,style):b-=15
        elif style=="hero":
            b+=12*m["fusion_route"]+9*(m["search"] and engine_member(m,style))
        elif style=="darkmagician":
            b+=9*(m["search"] or m["summon_deck"])
    elif style=="ritual":
        b+=10*m["ritual"]+13*m["ritual_route"]+5*m["search"]
    elif style=="fusion":
        b+=12*m["fusion_route"]+5*m["summon_deck"]
    elif style=="synchro":b+=12*m["tuner"]+7*m["self_summon"]+5*m["summon_deck"]
    elif style=="xyz":b+=8*m["self_summon"]+6*m["summon_deck"]
    elif style=="pendulum":b+=10*m["pendulum"]+8*m["search"]
    elif style=="link":b+=10*m["self_summon"]+7*m["summon_deck"]
    return b

def missing_conditions(m,mains,extras=(),style="theme"):
    names={x["name"] for x in mains}; n=m["name"]
    missing=[]
    for req in m["deps"]:
        if req=="@fusion":
            if not any(e["typ"]&0x40 and possible_extra(e,mains) for e in extras):missing.append("Fusionsziel / Material")
        elif req=="@ritual":
            if not any(x["ritual"] and any(ritual_match(x,s) for s in mains) for x in mains):missing.append("Ritualmonster und Ritualzauber")
        elif not matches(req,names):missing.append(req)
    if m["ritual"] and not any(ritual_match(m,s) for s in mains):missing.append("Passender Ritualzauber")
    if m["ritual_route"] and not any(x["ritual"] and ritual_match(x,m) for x in mains):missing.append("Passendes Ritualmonster")
    if n=="mystical beast of serket" and not any(x["normal"] or x["trapbody"] or x["self_summon"] for x in mains if x["name"]!=n):
        missing.append("Tributmaterial")
    if n=="temple of the kings" and sum(x["kind"]=="Falle" for x in mains)<3 and "mystical beast of serket" not in names:missing.append("Ausreichend Fallen")
    return list(dict.fromkeys(missing))
