# Trusted Python run rule. The game calls apply before it pays normal rewards.
def apply(run, info):
    from mods.m_rogue_ascension_community.ascension import moment
    moment(run, info)
