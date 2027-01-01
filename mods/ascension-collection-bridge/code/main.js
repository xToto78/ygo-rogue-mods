// Pont Rogue Ascension + Complete Collection.
//
// Rogue Ascension demande ses images avec api.asset("assets/cards/<id>.jpg"). Pour les cartes de Complete Collection, il
// reçoit l'adresse d'un fichier vide : les vraies images sont dans cardImages, la table d'images interne du jeu. L'image
// échoue donc et Rogue Ascension affiche un losange. Ce mod prend l'image dans cardImages, et en dernier recours chez le
// relais d'images officiel du jeu. Il ne touche qu'aux <img> des écrans de Rogue Ascension.

const SCREENS = ".legacy-picture, .legacy-detail-art, .helper-card-art";
const CARD = /(?:^|\/)assets\/cards\/(\d+)\.jpg(?:[?#].*)?$/;
const RELAY = "https://mod-maker.ygo-rogue.pages.dev/card-pic/";
const LOG = "[Pont Ascension]";

// cardImages est la seule Map du jeu dont la méthode get est redéfinie sur l'objet lui-même. On la reconnaît à cela
// plutôt qu'à son nom d'export, qui change à chaque version compilée.
const isCardImages = (value) =>
  value instanceof Map &&
  Object.hasOwn(value, "get") &&
  [...value.keys()].slice(0, 5).every((key) => Number.isInteger(key));

async function findCardImages() {
  const base = document.baseURI;
  const urls = [];
  // Jeu compilé : le module mod-loader dont le nom est écrit dans mobile.js.
  try {
    const entry =
      [...document.scripts].find((s) => /\/mobile\.js(?:[?#]|$)/.test(s.src))?.src ||
      new URL("mobile.js", base).href;
    const response = await fetch(entry);
    const file = (response.ok ? await response.text() : "").match(
      /\.\/(client-mod-loader-[\w-]+?\.js)/,
    )?.[1];
    if (file) urls.push(new URL(file, base).href);
  } catch {}
  // Jeu non compilé.
  if (!urls.length)
    urls.push(
      new URL("src/core/card-assets.js", base).href,
      new URL("card-assets.js", base).href,
    );
  for (const url of urls) {
    try {
      const found = Object.values(await import(url)).find(isCardImages);
      if (found) return found;
    } catch {}
  }
  console.warn(LOG, "table d'images du jeu introuvable, relais en ligne utilisé.");
  return null;
}

export default function (api) {
  let table = null;
  const ready = findCardImages().then((found) => (table = found));
  const tried = new WeakMap(); // <img> -> {id, step}
  const downloads = new Map(); // id -> Promise<adresse blob: ou null>

  // L'image d'une carte de mod dans la table du jeu. Une carte du jeu de base y a son chemin ordinaire : rien à changer.
  function known(id) {
    try {
      const url = table?.get(id);
      return typeof url === "string" && /^(blob:|data:image\/)/.test(url) ? url : null;
    } catch {
      return null;
    }
  }
  function download(id) {
    if (id >= 191000000) return Promise.resolve(null); // cartes inventées : pas d'image officielle
    if (!downloads.has(id))
      downloads.set(
        id,
        fetch(RELAY + id + ".jpg", { credentials: "omit" })
          .then(async (r) => {
            if (!r.ok || !(r.headers.get("content-type") || "").startsWith("image/"))
              throw Error(String(r.status));
            return URL.createObjectURL(await r.blob());
          })
          .catch(() => {
            downloads.delete(id); // nouvel essai au prochain affichage
            return null;
          }),
      );
    return downloads.get(id);
  }
  // Numéro de carte d'une image : lu dans son chemin, ou retrouvé d'après l'adresse blob: que api.asset donne pour elle.
  const byAddress = new Map();
  let builtAt = -Infinity;
  function idOf(img) {
    const src = img.getAttribute("src") || "";
    const id = Number(CARD.exec(src)?.[1]);
    if (id) return id;
    if (!byAddress.has(src) && performance.now() - builtAt > 2000) {
      const content = api.content?.() || {};
      for (const card of [
        ...Object.values(content.cards || {}),
        ...Object.values(content.tokenCards || {}),
      ]) {
        const path = `assets/cards/${card?.id}.jpg`;
        const address = api.asset(path);
        if (address !== path) byAddress.set(address, Number(card.id));
      }
      builtAt = performance.now();
    }
    return byAddress.get(src) || 0;
  }

  // Dès qu'une image apparaît dans un écran de Rogue Ascension.
  function prepare(img) {
    if (tried.has(img) || !img.closest(SCREENS)) return;
    const id = idOf(img);
    if (!id) return;
    const url = known(id);
    if (!url || url === img.getAttribute("src")) return;
    tried.set(img, { id, step: 1 });
    img.src = url;
  }
  // Image introuvable : on passe avant Rogue Ascension, qui la remplacerait par le losange.
  async function repair(img, row) {
    if (row.step < 1) {
      row.step = 1;
      await ready;
      const url = known(row.id);
      if (url) {
        img.src = url;
        return;
      }
    }
    row.step = 2;
    const url = await download(row.id);
    if (url) img.src = url;
    else {
      row.step = 3;
      img.dispatchEvent(new Event("error")); // rien trouvé : Rogue Ascension affiche son losange
    }
  }
  window.addEventListener(
    "error",
    (event) => {
      const img = event.target;
      if (!(img instanceof HTMLImageElement) || !img.closest(SCREENS)) return;
      let row = tried.get(img);
      if (!row) {
        const id = idOf(img);
        if (!id) return;
        tried.set(img, (row = { id, step: 0 }));
      }
      if (row.step >= 2) return;
      event.stopImmediatePropagation();
      void repair(img, row);
    },
    true,
  );
  const scan = (root) => {
    if (root.nodeType !== 1) return;
    if (root.tagName === "IMG") prepare(root);
    else for (const img of root.querySelectorAll("img")) prepare(img);
  };
  new MutationObserver((records) => {
    if (table) for (const r of records) for (const node of r.addedNodes) scan(node);
  }).observe(document.body, { subtree: true, childList: true });
  ready.then(() => scan(document.body));
}
