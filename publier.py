#!/usr/bin/env python3
"""Fabrique le ZIP et le fichier de mise à jour de chaque mod de mods/.

Pour publier une nouvelle version : changer "version" et "changelog" dans mods/<id>/mod.json, lancer ce script, puis
pousser. Le nom du ZIP contient la version : GitHub garde les fichiers quelques minutes en mémoire, et un ZIP remplacé sous
le même nom ne correspondrait plus à son empreinte.
"""
import hashlib, json, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RAW = "https://raw.githubusercontent.com/xToto78/ygo-rogue-mods/main/"

for folder in sorted((ROOT / "mods").iterdir()):
    manifest = json.loads((folder / "mod.json").read_text("utf8"))
    name, version = manifest["id"], manifest["version"]
    target = ROOT / "downloads" / f"{name}-{version}.zip"
    target.parent.mkdir(exist_ok=True)
    if target.exists():
        print("déjà publié :", target.name)
        continue
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as pack:
        for file in sorted(p for p in folder.rglob("*") if p.is_file()):
            entry = zipfile.ZipInfo(file.relative_to(folder).as_posix(), (2027, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            pack.writestr(entry, file.read_bytes())
    update = {
        "version": version,
        "url": RAW + "downloads/" + target.name,
        "notes": manifest["changelog"][0]["notes"],
        "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
    }
    out = ROOT / "updates" / f"{name}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(update, ensure_ascii=False, indent=2) + "\n", "utf8")
    print("prêt :", target.name, target.stat().st_size)
