# Independent start grants; neither damaged archive section blocks the other.
def apply(run, info):
    from mods.m_rogue_ascension_community.legacy import apply_start, apply_relic_start
    import mod_hooks
    from copy import deepcopy
    for fn,label in ((apply_start,"Deck Legacy"),(apply_relic_start,"Relic Legacy")):
        trial=deepcopy(run)
        try:
            fn(trial)
        except Exception as exc:
            mod_hooks.problems.append(f"{label}: Startbonus übersprungen ({exc}).")
            continue
        run.clear()
        run.update(trial)
