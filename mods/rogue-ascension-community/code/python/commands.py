"""Commands called only through the game's trusted-mod API."""
from . import legacy, ascension, card_forge, progression, deck_helper, wishlist_markers, decklists, growth, workshop

def dispatch(name, value, save):
    import mobile_backend
    import storage
    value = value if isinstance(value, dict) else {}
    if name == "card-detail":
        return legacy.card_detail(value.get("id"))
    if name.startswith("growth-"):
        return growth.dispatch(name, value, save)
    if name.startswith("workshop-"):
        return workshop.dispatch(name, value, save)
    if name.startswith("decklist"):
        return decklists.dispatch(name, value, save)
    if name.startswith(("deck-helper-", "card-forge-")):
        decklists.use(save)
    if name == "deck-helper-markers":
        return wishlist_markers.view(mobile_backend.run, value)
    # Run-local views and streaks do not depend on permanent archive data.
    # Run-local writes preserve the raw ModSave object byte-for-value; the
    # host's transport needs a write marker, never a reconstructed archive.
    if name == "ascension-view":
        return ascension.view(mobile_backend.run)
    if name.startswith(("deck-helper-","card-forge-")):
        data=None
        if name not in ("deck-helper-view","card-forge-view"):
            data=save.read(None)
            if data is None:data=legacy.empty()
        module=deck_helper if name.startswith("deck-helper-") else card_forge
        return module.dispatch(name,value,save,mobile_backend.run,data)
    if name == "view":
        data,issues=legacy.view_data(save)
        wanted=value.get("set")
        if value.get("character"):wanted=legacy.set_for(data,value["character"])["id"]
        out=legacy.view(data,legacy.sources(mobile_backend.run,storage.run_history()),value.get("source"),wanted)
        out["archiveErrors"]=issues
        return out
    if name in ("progression-view","progression-title"):
        data=legacy.read_raw(save)
    elif name in ("loadout","claim"):
        data=legacy.read(save,"cards")
    elif name in ("relic-loadout","relic-claim"):
        data=legacy.read(save,"relics")
    elif name in ("sets","set-new","set-rename","set-delete","set-default","set-character"):
        data=legacy.read(save)
    else:
        raise ValueError("Unbekannter Deck-Legacy-Befehl.")
    if name == "progression-view":
        return progression.view(data)
    if name == "progression-title":
        progression.select_title(data, value.get("level"))
        save.write(data)
        return progression.view(data)
    if name == "sets":
        return {"ok": True, "sets": legacy.sets_view(data)}
    if name.startswith("set-"):
        sid, made = value.get("id"), None
        if name == "set-new": made = legacy.new_set(data, value.get("name"), value.get("copy"))
        elif name == "set-rename": legacy.rename_set(data, sid, value.get("name"))
        elif name == "set-delete": legacy.delete_set(data, sid)
        elif name == "set-default": legacy.activate_set(data, sid)
        else: legacy.link_character(data, value.get("character"), sid)
        save.write(data)
        return {"ok": True, "id": made, "sets": legacy.sets_view(data)}
    if name == "loadout":
        legacy.set_loadout(data, value.get("cards"), value.get("set"))
        save.write(data)
        return {"ok": True, "count": len(value["cards"])}
    if name == "relic-loadout":
        legacy.set_relic_loadout(data, value.get("relics"), value.get("set"))
        save.write(data)
        return {"ok": True, "count": len(value["relics"])}
    all_sources = legacy.sources(mobile_backend.run, storage.run_history())
    key = value.get("source")
    if name == "view":
        return legacy.view(data, all_sources, key)
    if name == "claim":
        source = all_sources.get(key)
        if source is None:
            raise ValueError("Dieser abgeschlossene Run ist nicht mehr verfügbar.")
        n = legacy.claim(data, source, value.get("cards"))
        save.write(data)
        return {"ok": True, "count": n}
    if name == "relic-claim":
        source = all_sources.get(key)
        if source is None:
            raise ValueError("Dieser abgeschlossene Run ist nicht mehr verfügbar.")
        n = legacy.claim_relics(data, source, value.get("relics"))
        save.write(data)
        return {"ok": True, "count": n}
    raise ValueError("Unbekannter Deck-Legacy-Befehl.")
