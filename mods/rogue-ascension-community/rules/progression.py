def apply(run, info):
    from mods.m_rogue_ascension_community.progression import award
    import mod_hooks
    try:
        award(run, info)
    except Exception as exc:
        mod_hooks.problems.append(f"Duelist Progression: XP nicht gespeichert ({exc}).")
