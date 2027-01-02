# After the archive's own grants: the cards taken along decide which theme this run plays.
def apply(run, info):
    from mods.m_rogue_ascension_community import growth
    import mod_hooks
    from copy import deepcopy
    trial=deepcopy(run)
    try:
        growth.apply(trial)
    except Exception as exc:
        mod_hooks.problems.append(f"Rogue Ascension: Startbonus übersprungen ({exc}).")
        return
    run.clear()
    run.update(trial)
