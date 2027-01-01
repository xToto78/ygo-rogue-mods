"""Run-local features. The original Deck Legacy archive stays independent."""
from copy import deepcopy
from random import Random
import campaign as game
import storage
from . import legacy

FIELD = "ra_community_streak"
STREAKS = {3: (100, 0), 5: (250, 0), 10: (0, 1),
           15: (500, 1), 20: (0, 2)}
FALLBACK = 250

def solo(run):
    return bool(isinstance(run, dict) and not run.get("secret_challenge")
                and run.get("history_mode") != "tag"
                and getattr(storage.write, "__module__", None) != "tag_campaign")

def pending_rewards(run):
    if (run.get("reward_slots") or {}).get("pending") or any(run.get(k) for k in (
            "cursed_offer","choice_offer","card_picks","name_change_picks","weight_picks")):
        return True
    if (run.get("relic_offer") or {}).get("options"):
        return True
    import cursed_relics
    if cursed_relics.pending(run):
        return True
    try:
        import choice_relics
        return bool(choice_relics.pending(run))
    except (ImportError,AttributeError):
        return False

def state(run):
    return run.setdefault(FIELD, {"streak": 0, "last_duel": None, "milestones": []})

def duel_id(run, info):
    return str((run.get("duel") or {}).get("id") or
               f"{run.get('loop', 0)}:{info.get('duel', run.get('round', 0))}:{info.get('opponent')}")

def seeded(run, purpose):
    return Random(f"{run.get('started_at')}:{run.get('character')}:{purpose}")

def reward_for(wins):
    return STREAKS.get(wins, (500, 1) if wins > 20 and wins % 5 == 0 else (0, 0))

def relic_pool(run):
    import content, approved_relics, cursed_relics
    if run.get("challenge_level") == -1:
        return []
    # Official shop eligibility applies, including other active mods and banishes.
    owned = set(run.get("artifacts", []))
    cursed = set(cursed_relics.approved()) | set(run.get("cursed_artifacts", []))
    return sorted(k for k in game.shop_relic_pool(run)
                  if k in content.ARTIFACTS and k not in owned and k not in cursed
                  and legacy.relic_metadata(k)["available"] and approved_relics.eligible(run,k))

def give_relic(run, key, rng):
    """Use normal acquisition effects, possible fusions and granted cards."""
    obtained = game.acquire_relic(run, key, rng) or []
    run["pool"].extend(c for c in obtained if c in game.BY_ID)

def milestone(run, wins):
    coins, number = reward_for(wins)
    if not (coins or number):
        return
    rng = seeded(run, f"streak:{wins}")
    relics, missing = [], 0
    for _ in range(number):
        success = False
        try:
            pool = relic_pool(run)
        except Exception as exc:
            import mod_hooks
            mod_hooks.problems.append(f"Rogue Ascension: Reliktpool nicht verfügbar ({exc}).")
            pool = []
        for key in rng.sample(pool, k=len(pool)):
            trial = deepcopy(run)
            try:
                give_relic(trial, key, rng)
            except Exception:
                # A third-party relic must not interrupt duel completion.
                continue
            run.clear(); run.update(trial)
            relics.append(legacy.relic_metadata(key))
            success = True
            break
        if not success:
            missing += 1
    coins += missing * FALLBACK
    run["gold"] += coins
    s = state(run)
    s["milestones"].append({"wins": wins, "coins": coins,
         "relics": [{"id": r["id"], "name": r["name"]} for r in relics], "fallback": missing})
    s["milestones"] = s["milestones"][-60:]

def moment(run, info):
    if not solo(run):
        return
    when = info.get("when")
    if when not in ("duel_won", "duel_lost"):
        return
    s = state(run)
    key = duel_id(run, info)
    # Monotonic encounter coordinates are primary; IDs alone can repeat in
    # endless loops or a different encounter. Encore is after regular rounds.
    n = info.get("duel")
    explicit = type(n) is int and n >= 1
    loop = int(run.get("loop", 0) or 0)
    encore = int(bool(run.get("encore_active")))
    pos = [loop, encore, n if explicit else int(run.get("round",0) or 0)+1]
    last = s.get("last_event")
    if explicit and isinstance(last,list) and len(last)==3 and pos <= last:
        return
    seen = s.setdefault("seen_duels", [])
    token = [loop,encore,key]
    # Explicit coordinates allow distinct encounters even with recycled IDs.
    if not explicit and (token in seen or s.get("last_duel")==key and not last):
        return
    # An existing pre-1.7.3 save has only its latest ID. Do not repay it.
    if last is None and s.get("last_duel")==key:
        return
    if isinstance(last,list) and len(last)==3 and pos < last:
        return
    if token not in seen:
        seen.append(token)
    # Older loops are covered by the monotonic cursor.
    s["seen_duels"] = [x for x in seen if isinstance(x,list) and len(x)==3 and x[0]==loop]
    s["last_event"] = pos
    s["last_duel"] = key
    if when == "duel_lost":
        s["streak"] = 0
    else:
        s["streak"] += 1
        milestone(run, s["streak"])
def view(run):
    if not solo(run):
        return {"active": False}
    s = run.get(FIELD, {})
    return {"active": True, "stage": run.get("stage"), "streak": s.get("streak", 0), "milestones": s.get("milestones", [])}
