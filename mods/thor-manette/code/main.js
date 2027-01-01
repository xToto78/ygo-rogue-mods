// Mode Thor : commandes à la manette et double écran.
//
// Le jeu sait déjà jouer à la manette (src/platform/gamepad.js) : il déplace une sélection et rejoue les clics. Ce mod se
// place entre la manette et lui. navigator.getGamepads rend une copie de la manette où les boutons dont le rôle change sont
// retirés ; le mod les traite lui-même, ou les rend au jeu sous un autre numéro. Rien ne touche au moteur de duel.

const A = 0, B = 1, X = 2, Y = 3, L1 = 4, R1 = 5, L2 = 6, R2 = 7, SELECT = 8, START = 9, L3 = 10, R3 = 11, UP = 12, DOWN = 13, LEFT = 14, RIGHT = 15;
const DUEL = new Set(["duel", "online-duel"]);
const SONY = /054c|sony|dualshock|dualsense/i;
const root = document.documentElement;
const fr = () => /^fr/i.test(root.lang || "");
const say = (french, english) => (fr() ? french : english);
const $ = (selector, from = document) => from.querySelector(selector);
const $$ = (selector, from = document) => [...from.querySelectorAll(selector)];

// À l'écran, actif et cliquable.
function usable(el) {
  if (!el?.isConnected || el.disabled || el.getAttribute("aria-disabled") === "true") return false;
  const r = el.getBoundingClientRect();
  return r.width > 1 && r.height > 1 && getComputedStyle(el).visibility !== "hidden";
}

export default function (api) {
  const options = { buttons: true, swap: false, always_hide: false, help: true, prompts: true, hide_tips: true, bottom_follow: true, bottom_question: true, bottom_button: true, split_deck: true, piles: true, tidy_relics: true, keyboard: true, pages: true, ...(api.options || {}) };
  const app = () => $("#app");
  const screen = () => {
    try {
      const value = typeof api.screen === "function" ? api.screen() : api.screen;
      return typeof value === "string" ? value : "";
    } catch {
      return "";
    }
  };
  const inDuel = () => DUEL.has(screen()) && !!$("#app .duel:not(.cpu-watch)");
  const dialog = () => $$("dialog[open]").at(-1) || null;
  const focused = () => $("[data-pad-focus]");

  // ---- Double écran : la carte en double disparaît de l'écran du haut pendant les duels. ----
  const secondScreen = () => {
    try {
      return !!window.RogueDualScreen?.active;
    } catch {
      return false;
    }
  };
  function layout() {
    const duel = inDuel();
    const hide = duel && (options.always_hide || secondScreen());
    if (root.classList.contains("thor-duel") !== hide) {
      root.classList.toggle("thor-duel", hide);
      window.dispatchEvent(new Event("resize")); // le terrain reprend ses mesures
    }
  }

  // ---- Déplacer la sélection du jeu sur un élément précis. ----
  // [data-pad-hold] est la marque que le jeu utilise pour dire « la manette va ici » ; posée un instant, elle y amène la
  // sélection, puis on l'enlève et le joueur reprend la main.
  let travel = null;
  function goTo(el) {
    if (!usable(el)) return false;
    if (travel) travel.el.removeAttribute("data-pad-hold");
    if (el === focused()) return true;
    // Aller d'un élément à celui qui le contient : le jeu trouve que la sélection y est déjà et ne bouge pas. Un relais
    // minuscule, posé au milieu de la destination, la fait sortir d'abord.
    travel?.relay?.remove();
    let relay = null;
    if (focused() && el.contains(focused())) {
      const r = el.getBoundingClientRect();
      relay = document.createElement("button");
      relay.type = "button";
      relay.className = "thor-relay";
      relay.tabIndex = -1;
      relay.style.left = r.left + r.width / 2 + "px";
      relay.style.top = r.top + r.height / 2 + "px";
      (dialog() || document.body).append(relay);
    }
    (relay || el).setAttribute("data-pad-hold", "");
    travel = { el, relay, frames: 0 };
    return true;
  }
  function travelStep() {
    if (!travel) return false;
    if (travel.relay && (travel.relay.hasAttribute("data-pad-focus") || !focused() || travel.frames > 8)) {
      travel.el.setAttribute("data-pad-hold", "");
      travel.relay.removeAttribute("data-pad-hold");
      travel.gone = travel.relay;
      travel.relay = null;
    }
    const done = travel.el.hasAttribute("data-pad-focus") || !travel.el.isConnected || ++travel.frames > 18;
    if (done) {
      travel.el.removeAttribute("data-pad-hold");
      travel.relay?.remove();
      travel.gone?.remove();
      travel = null;
    }
    return !done;
  }

  // Le jeu ferme et recrée la fenêtre du bas quand on éteint puis rallume les écrans doubles : elle repart à la bonne taille.
  const REOPEN = "thor-reopen-bottom";
  function reopenBottom() {
    const native = window.RogueDualNative;
    try {
      if (!native?.enabled?.()) return;
      localStorage.setItem(REOPEN, "1"); // si le jeu se ferme entre les deux, l'écran se rallume au prochain lancement
      native.setEnabled(false);
      setTimeout(finishReopen, 700);
      api.toast?.(say("Écran du bas réaffiché", "Bottom screen reopened"));
    } catch (error) {
      console.warn("[Mode Thor]", error);
    }
  }
  function finishReopen() {
    try {
      if (localStorage.getItem(REOPEN) !== "1") return;
      window.RogueDualNative?.setEnabled(true);
      localStorage.removeItem(REOPEN);
    } catch {}
  }
  finishReopen();

  // ---- Duel ----
  const cards = (selector) => $$("#app .duel " + selector).filter(usable);
  const filled = (el) => !el.classList.contains("empty");
  const zones = (player, place) => cards(`.zone[data-zone^="${player},${place},"]`).filter(filled);
  // Les rangées entre lesquelles L1 / R1 sautent, de bas en haut ; une rangée vide est passée.
  const rows = () =>
    [
      { id: "hand", list: cards(".hand [data-hand]") },
      { id: "monsters", list: zones(0, 4) },
      { id: "spells", list: zones(0, 8) },
      { id: "enemy-monsters", list: zones(1, 4) },
      { id: "enemy-spells", list: zones(1, 8) },
    ].filter((row) => row.list.length);
  // Les choix demandés par le jeu en ce moment : cibles, zones, cartes activables.
  const choices = () =>
    cards(".reaction-available:not(.reaction-orb),.zone.selectable,.hand [data-field-target],.prompt [data-target],.prompt [data-response]");
  const middle = (el) => {
    const r = el.getBoundingClientRect();
    return r.left + r.width / 2;
  };
  const closest = (list, x) => list.reduce((a, b) => (Math.abs(middle(b) - x) < Math.abs(middle(a) - x) ? b : a));
  function cycle(list, way) {
    if (!list.length) return false;
    const at = list.indexOf(focused());
    return goTo(list[at < 0 ? (way > 0 ? 0 : list.length - 1) : (at + way + list.length) % list.length]);
  }
  const lastInRow = new Map();
  function jumpRow(way) {
    const picks = choices();
    if (picks.length > 1) return cycle(picks, way);
    const list = rows(), here = focused();
    if (!list.length) return false;
    const at = list.findIndex((row) => row.list.some((el) => el === here || el.contains(here)));
    if (at >= 0) lastInRow.set(list[at].id, here);
    const next = list[at < 0 ? 0 : (at + way + list.length) % list.length];
    const before = lastInRow.get(next.id);
    return goTo(next.list.includes(before) ? before : closest(next.list, here ? middle(here) : innerWidth / 2));
  }
  // ---- Questions posées en duel : « activer cet effet ? », « oui ou non ? », « choisis une carte ». ----
  // react : une ou plusieurs cartes peuvent s'activer. yesno : une seule question. pick : des cartes dans une fenêtre.
  // options : une liste de choix (position, effet...). back : la fenêtre a été cachée pour regarder le terrain.
  const duelAll = (selector) => $$("#app .duel " + selector);
  function question() {
    if (!options.prompts || !inDuel()) return null;
    const back = duelAll(".return-prompt button").find(usable);
    if (back) return { kind: "back", list: [back], back };
    const pick = duelAll(".off-field-options [data-target],.duel-main .prompt [data-target]").filter(usable);
    if (pick.length)
      return { kind: "pick", list: pick, box: pick[0].closest(".field-selection,.selection-dialog,.prompt") };
    const answers = duelAll(".prompt [data-response]").filter(usable);
    if (answers.length) {
      const box = answers[0].closest(".prompt");
      const yes = answers.filter((el) => el.matches(".duel-confirm")), no = answers.filter((el) => el.matches(".duel-cancel"));
      if (yes.length === 1 && no.length === 1 && answers.length === 2) return { kind: "yesno", list: answers, box, yes: yes[0], no: no[0] };
      return { kind: "options", list: answers, box };
    }
    const bar = $("#app .duel .field-reaction .reaction-buttons");
    if (bar && usable(bar)) {
      const list = duelAll(".reaction-available:not(.reaction-orb),.rd-launch,.reaction-orb:not([hidden])").filter(usable);
      return {
        kind: "react", list, box: bar, yes: $(".reaction-confirm", bar), no: $(".reaction-decline", bar),
        forced: !!$("#app .duel [data-reaction-forced]"),
      };
    }
    return null;
  }
  // La même question, redessinée par le jeu, garde la même clé ; une nouvelle attend un court instant avant de répondre,
  // pour qu'un appui donné juste avant ne réponde pas à une question que l'on n'a pas encore vue.
  const ASK_DELAY = 300;
  let asked = { key: "", since: 0, last: null }, current = null;
  function watchQuestion() {
    const ask = question();
    current = ask;
    const key = ask ? ask.kind + "|" + ask.list.map((el) => el.dataset.target ?? el.dataset.response ?? el.dataset.zone ?? el.dataset.pile ?? "c" + el.dataset.hand).join() : "";
    if (key !== asked.key) asked = { key, since: performance.now(), last: null };
    if (!ask) return;
    const here = focused();
    if (ask.list.includes(here) && here !== asked.last) {
      asked.last = here;
      if (ask.kind === "pick") here.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
    if (travel || !root.classList.contains("pad-active") || $(".action-pop")) return;
    // La sélection entre dans la fenêtre et y reste : le jeu la laissait sur les cartes cachées derrière.
    const inside = here && (ask.list.includes(here) || ask.box?.contains(here));
    if (ask.kind !== "react") {
      if (!inside) goTo(ask.list.includes(asked.last) ? asked.last : ask.yes || ask.list[0]);
    } else if (!asked.placed && ask.list.length) {
      asked.placed = true;
      if (!ask.list.includes(here)) goTo(ask.list.find((el) => el.dataset.reactionForced !== undefined) || ask.list[0]);
    }
  }
  // À chaque question, le jeu cherche les choix possibles et y ramène la sélection, même quand elle vient d'aller ailleurs.
  // Une fois la question ouverte, on lui répond « le choix, c'est l'endroit où est la sélection » : elle ne bouge plus seule.
  let snapSeen = "";
  function keepSelection() {
    const host = app();
    if (!host || Object.hasOwn(host, "querySelectorAll")) return;
    const native = host.querySelectorAll;
    host.querySelectorAll = function (selector) {
      const found = native.call(this, selector);
      try {
        const field = selector.includes(".zone.selectable") && selector.includes("[data-field-target]");
        if ((!field && selector !== ".duel .prompt [data-response]") || !found.length || !options.buttons || dialog() || !inDuel()) return found;
        if (travel && usable(travel.el)) return [travel.el];
        const ask = question(), here = focused();
        if (ask && ask.kind !== "react") return [ask.list.includes(here) || ask.box?.contains(here) ? here : ask.yes || ask.list[0]];
        const seen = [...found].map((el) => Object.values(el.dataset).join(":").replace(/::?$/, "")).join("|");
        if (seen === snapSeen && here && usable(here)) return [here];
        snapSeen = seen;
      } catch (error) {
        console.warn("[Mode Thor]", error);
      }
      return found;
    };
  }
  const ready = () => performance.now() - asked.since > ASK_DELAY;
  const press = (el) => el && !el.disabled && el.click();

  // Activer en un seul appui. Le jeu en demande deux : choisir la carte, puis ✓. Si la carte a plusieurs effets, son menu
  // s'ouvre d'abord ; l'effet choisi part alors sans autre confirmation.
  let activating = 0;
  const staged = () => $('#app .duel .field-reaction [data-do="choice-back"]');
  function activate() {
    const ask = question();
    if (ask?.kind !== "react") return;
    if (staged() && !ask.yes?.disabled) return press(ask.yes);
    const el = focused();
    if (!ask.list.includes(el) || !el.matches(".reaction-available")) return tap(A);
    activating = performance.now();
    tap(A);
  }
  function finishActivation() {
    if (!activating) return;
    if ($(".action-pop")) return void (activating = performance.now());
    const ask = question();
    if (ask?.kind === "react" && staged() && !ask.yes?.disabled) {
      activating = 0;
      press(ask.yes);
    } else if (performance.now() - activating > 700) activating = 0;
  }
  const muteButton = () => duelAll("button.rd-mute").find(usable);
  const viewButton = (ask) => ask?.box && $$('[data-do="view-field"]', ask.box).at(0);
  function questionScheme(ask) {
    const none = () => {}, step = (way) => () => cycle(ask.list, way), safe = (act) => () => ready() && act();
    const base = { [L1]: step(-1), [R1]: step(1) };
    // Avec Rogue Duelist Expanded, Y coupe l'effet et Y maintenu les coupe tous : son propre code s'en charge.
    if (!muteButton()) base[Y] = none;
    const view = () => press(viewButton(question()));
    if (ask.kind === "back") return { [A]: () => press(ask.back), [B]: () => press(ask.back), [Y]: none };
    if (ask.kind === "react")
      return {
        ...base,
        [A]: safe(activate),
        [B]: safe(() => (ask.forced && !staged() ? null : press(ask.no))),
        [START]: safe(activate),
        [L2]: () => tap(R1),
        [R2]: () => cycle(piles(), 1),
      };
    if (ask.kind === "yesno")
      return {
        ...base,
        [A]: safe(() => press(focused() === ask.no ? ask.no : ask.yes)),
        [B]: safe(() => press(ask.no)),
        [START]: safe(() => press(ask.yes)),
        [X]: view,
        [L2]: none,
        [R2]: () => press($('[data-rd-inspect="grave"]', ask.box)),
      };
    return { ...base, [A]: safe(() => tap(A)), [L2]: none, [R2]: view };
  }

  // Piles utiles, celles qui ont des cartes : mon Extra Deck, mon Cimetière, le Cimetière adverse, les bannies.
  const piles = () =>
    ["0,extra", "0,grave", "1,grave", "0,banished", "1,banished"]
      .map((id) => cards(`[data-pile="${id}"]`)[0])
      .filter((el) => el && (el.matches("[data-code]") || Number(el.textContent.match(/\d+/)?.[0]) > 0));
  function nextPhase() {
    const list = $$("#app .duel .phases [data-phase]"), at = list.findIndex((el) => el.classList.contains("active"));
    return list.slice(at + 1).find((el) => usable(el) && !el.disabled) || null;
  }
  const confirmButton = () => $$("button.duel-confirm,button.reaction-confirm", dialog() || app()).find(usable);

  // ---- Boutique ----
  const shopRows = () =>
    [".singles-featured", ".singles-general", ".packs", "aside .shelf,aside .relics,.shop-relics"]
      .map((selector) => $$("#app .shop-layout " + selector.split(",").join(",#app .shop-layout ") ).flatMap((box) => $$("[data-shop-item]", box)).filter(usable))
      .filter((list) => list.length);
  function jumpShelf(way) {
    let list = shopRows();
    const known = new Set(list.flat()), rest = $$("#app .shop-layout [data-shop-item]").filter((el) => usable(el) && !known.has(el));
    if (rest.length) list = [...list, rest];
    if (!list.length) return false;
    const here = focused(), at = list.findIndex((row) => row.some((el) => el === here || el.contains(here)));
    return goTo(list[at < 0 ? 0 : (at + way + list.length) % list.length][0]);
  }

  // L'article choisi et ses boutons : verrou ou favori, bannir, et la confirmation quand « bannir » est armé.
  const article = (el) => el?.closest?.("#app .shop-product") || null;
  function goods() {
    const box = article(focused());
    if (!box) return null;
    const find = (selector) => $$(selector, box).find(usable) || null;
    return { lock: find(".relic-lock"), fav: find(".pack-fav"), keep: find(".relic-lock,.pack-fav"), ban: find(".relic-banish"), sure: find(".relic-banish-confirm"), armed: !!find(".relic-banish.armed,.relic-banish-confirm") };
  }
  // La boutique est redessinée après l'appui : la sélection revient sur le même article.
  function shopPress(el) {
    const index = $("[data-shop-item]", article(el))?.dataset.shopItem, list = $$("#app .shop-layout .shop-product"), at = list.indexOf(article(el));
    el.click();
    let tries = 0;
    const back = setInterval(() => {
      const to = $(`#app .shop-layout [data-shop-item="${index}"]`) || $("[data-shop-item]", $$("#app .shop-layout .shop-product")[at]);
      if (++tries > 8 || screen() !== "shop" || dialog()) return clearInterval(back);
      if (to && !article(to).contains(focused())) goTo(to);
    }, 90);
  }
  const gap = (a, b) => Math.hypot(middle(a) - middle(b), midY(a) - midY(b));
  const closestTo = (list, from) => list.reduce((a, b) => (!a || gap(b, from) < gap(a, from) ? b : a), null);
  // Rien sur la même ligne : le plus proche dans cette direction, même un peu plus haut ou plus bas.
  const toward = (list, from, dx) => closestTo(list.filter((el) => (middle(el) - middle(from)) * dx > box(from).width / 2), from);
  // Un article = un seul arrêt. Le reste de la boutique (barre du haut, comptoir, boutons du bas) se parcourt autour.
  function shopMove(dx, dy) {
    let from = here();
    if (!from) return false;
    const tile = article(from);
    from = (tile && $("[data-shop-item]", tile)) || from;
    const items = $$("#app .shop-layout [data-shop-item]").filter(usable);
    const others = $$("#app :is(button,[role='button'],a[href],select,input)").filter((el) => usable(el) && !article(el) && !el.closest(".keeper,.thor-help"));
    const inner = (el) => others.some((other) => other !== el && other.contains(el));
    const all = [...items, ...others.filter((el) => !inner(el))];
    // Trois parties : la barre du haut, les rayons à gauche, le comptoir et les reliques à droite. Haut et bas restent
    // dans la partie ; gauche et droite passent à la voisine quand la rangée est finie.
    const part = (el) => (el.closest("header") ? "head" : el.closest("#app .shop-layout aside") ? "side" : "stock");
    const where = part(from), same = all.filter((el) => part(el) === where), rest = all.filter((el) => part(el) !== "head");
    let to;
    if (dx) {
      column = null;
      to = across(same, from, dx) || (where !== "head" && (across(rest, from, dx) || toward(rest, from, dx)));
    } else {
      if (column === null) column = middle(from);
      const head = all.filter((el) => part(el) === "head");
      to = where === "head" ? dy > 0 && closestTo(rest, from) : along(same, from, dy, column) || (dy < 0 && head.length ? closest(head, column) : null);
    }
    if (to) goTo(to);
    return true;
  }

  // ---- Choix de l'adversaire : chaque ligne est un duel ; Start le lance depuis n'importe où sur la ligne. ----
  const opponentRow = () => focused()?.closest(".opponent") || $("#app .routes .opponent");
  const fightButton = () => $$('[data-do="start"]', opponentRow() || app()).find(usable);
  function jumpOpponent(way) {
    const list = $$("#app .routes .opponent"), at = list.indexOf(focused()?.closest(".opponent"));
    if (!list.length) return false;
    const row = list[at < 0 ? 0 : (at + way + list.length) % list.length], el = $$('[data-do="start"]', row).find(usable);
    row.scrollIntoView({ block: "nearest", inline: "center" });
    return goTo(el);
  }

  // Chaque ligne a les mêmes colonnes : révéler (ou le duelliste), bonus, relique, booster, combat. Haut et bas gardent la
  // colonne ; gauche et droite passent par toutes, la relique comprise (elle est dessinée dans le bonus).
  const COLUMNS = [["hero", ".encounter-hero"], ["relic", ".route-relic-chip"], ["bonus", ".shop-category"], ["pack", ".encounter-pack"], ["fight", '[data-do="start"]']];
  const columnOf = (el) => COLUMNS.find(([, selector]) => el.closest(selector))?.[0] || "other";
  const routeRows = () => $$("#app .routes .opponent").filter(usable);
  const routeCells = (row) =>
    $$("button,a[href],[role='button'],[data-do]", row).filter((el) => usable(el) && getComputedStyle(el).pointerEvents !== "none")
      .filter((el, i, all) => !all.some((other) => other !== el && other.contains(el) && !other.matches(".shop-category")))
      .sort((a, b) => routeX(a) - routeX(b));
  // Le bonus compte par son côté gauche : son milieu tombe sous la relique qu'il contient.
  const routeX = (el) => (el.matches(".shop-category") ? box(el).left : middle(el));
  // « Révéler pour 10 pièces ? » : la réponse se donne aux boutons.
  function revealing() {
    const yes = $$("#app .routes .reveal-answers .reveal-yes").find(usable);
    return yes ? { yes, no: $(".reveal-no", yes.parentElement), row: yes.closest(".opponent") } : null;
  }
  function answerReveal(el) {
    const index = routeRows().indexOf(el.closest(".opponent"));
    el.click();
    let tries = 0;
    const back = setInterval(() => {
      if (++tries > 12 || screen() !== "routes" || dialog()) return clearInterval(back);
      const row = routeRows()[index];
      if (!row || revealing()) return;
      // « Révéler » après une annulation, le bonus de boutique une fois l'adversaire connu.
      const first = routeCells(row)[0];
      if (first === focused()) clearInterval(back);
      else if (!travel) goTo(first);
    }, 120);
  }
  function routesMove(dx, dy) {
    const from = here(), ask = revealing();
    if (!from) return false;
    if (ask) return goTo(from === ask.yes ? ask.no : ask.yes) || true;
    const list = routeRows(), row = from.closest(".opponent"), at = list.indexOf(row);
    if (!list.length) return false;
    // Trois étages : la barre du haut et la progression, les adversaires, puis ce qui est dessous (Relancer).
    const boss = !!$("#app .route-page.boss"), edge = box(list[0]).top;
    const out = $$(STOPS, app()).filter((el) => usable(el) && !el.closest(".opponent,.thor-help,dialog") && !out1(el));
    const show = (el) => {
      if (!el) return true;
      goTo(el);
      (boss && el.closest(".opponent") || el).scrollIntoView({ block: "nearest", inline: boss ? "center" : "nearest" });
      return true;
    };
    const entry = (dy, x) => {
      const near = list.includes(lastRoute) ? lastRoute : boss ? closest(list, innerWidth / 2) : dy > 0 ? list[0] : list.at(-1);
      const cells = routeCells(near);
      if (!boss) return closest(cells, x);
      return cells.find((el) => columnOf(el) === "fight") || cells[0];
    };
    if (at < 0) {
      if (dx) return show(across(out, from, dx));
      const next = along(out, from, dy, (column ??= middle(from))), above = midY(from) < edge;
      const crosses = next ? (midY(next) < edge) !== above : above === dy > 0;
      return show(crosses ? entry(dy, middle(from)) : next);
    }
    lastRoute = row;
    const cells = routeCells(row), cell = cells.includes(from) ? from : cells.filter((el) => el.contains(from)).at(-1) || from;
    const kind = columnOf(cell);
    const same = (other) => {
      const next = routeCells(other);
      return next.find((el) => columnOf(el) === kind) || next.reduce((a, b) => (Math.abs(routeX(b) - routeX(cell)) < Math.abs(routeX(a) - routeX(cell)) ? b : a));
    };
    const leave = () => {
      const side = out.filter((el) => midY(el) < edge === dy < 0);
      return side.length ? along(side, cell, dy, middle(cell)) : null;
    };
    if (boss) {
      // Un boss est une fiche : ses boutons sont les uns sous les autres, et les autres boss sont à gauche et à droite.
      if (dx) return show(bossSide(cells, cell, dx) || (list[at + dx] && same(list[at + dx])));
      return show(along(cells.filter((el) => !el.contains(cell) && !cell.contains(el)), cell, dy, (column ??= middle(cell))) || leave());
    }
    if (dx) return show(cells[cells.indexOf(cell) + dx]);
    return show(list[at + dy] ? same(list[at + dy]) : leave());
  }
  let lastRoute = null;
  const out1 = (el) => !!el.parentElement.closest("button,a[href],[role='button']");
  // Dans la fiche d'un boss, le bonus et sa relique sont sur la même ligne.
  const bossSide = (cells, cell, dx) => {
    const relic = cells.find((el) => columnOf(el) === "relic"), bonus = cells.find((el) => columnOf(el) === "bonus");
    return dx > 0 ? cell === bonus && relic : cell === relic && bonus;
  };

  // ---- Traduction des boutons. Rend la liste des boutons que le jeu doit voir appuyés. ----
  let queue = []; // boutons à rendre au jeu, un appui par élément
  const tap = (button) => queue.push(button);
  const settings = () => $$('[data-do="settings"]', app()).find(usable)?.click();

  // Pour chaque écran : bouton -> action. Un bouton absent garde son rôle d'origine. null : ne fait rien.
  const schemes = {
    duel: () => {
      const ask = question();
      if (ask) return questionScheme(ask);
      const phase = nextPhase();
      return {
        [L1]: () => jumpRow(-1),
        [R1]: () => jumpRow(1),
        [Y]: () => (phase && phase === focused() ? tap(A) : phase && goTo(phase)),
        [L2]: () => tap(R1), // mode de chaîne suivant
        [R2]: () => cycle(piles(), 1),
      };
    },
    shop: () => {
      const map = {
        [L1]: () => jumpShelf(-1),
        [R1]: () => jumpShelf(1),
        [Y]: () => tap(R1), // acheter
        [L2]: () => tap(L1), // relancer
        [R2]: () => tap(SELECT), // modifier le deck
        [SELECT]: settings,
      };
      const own = goods();
      if (!own) return map;
      // Les petits boutons d'un article ont chacun leur touche ; X maintenu garde le rôle de X, les détails.
      if (own.keep) map[X] = { tap: () => shopPress(own.keep), hold: () => tap(X) };
      if (own.ban) map[R3] = () => shopPress(own.sure || own.ban);
      if (own.sure) map[B] = () => shopPress(own.ban);
      return map;
    },
    routes: () => revealing() ? {
      [A]: () => { const ask = revealing(); if (ask) answerReveal(focused() === ask.no ? ask.no : ask.yes); },
      [B]: () => { const ask = revealing(); if (ask) answerReveal(ask.no); },
      [X]: () => {}, [Y]: () => {}, [L1]: () => {}, [R1]: () => {}, [START]: () => {},
    } : ({
      [L1]: () => jumpOpponent(-1),
      [R1]: () => jumpOpponent(1),
      [START]: () => {
        const el = fightButton();
        if (el && el === focused()) tap(A);
        else if (el) goTo(el);
      },
    }),
  };
  // Menu d'une carte (Invoquer, Poser, Activer) : L1 / R1 passent d'un choix à l'autre, le reste attend.
  const popButtons = () => $$(".action-pop button").filter(usable);
  const popScheme = () => {
    const step = (way) => () => cycle(popButtons(), way), none = () => {};
    return { [L1]: step(-1), [R1]: step(1), [Y]: none, [L2]: none, [R2]: none };
  };
  function scheme() {
    if (options.buttons && pileOpen()) return pileScheme();
    if (options.buttons && pileBack && inDuel() && dialog() && $(".inspect", dialog())) return { [B]: backToPile };
    if (!options.buttons || dialog()) return null;
    if (popButtons().length) return popScheme();
    if ($(".lesson-coach")) return null;
    if (options.pages && inModPage()) return pageScheme();
    const name = inDuel() ? "duel" : screen();
    // La relique de l'ombre et les étapes sans boutique s'affichent sous le nom « shop » : elles gardent les touches du jeu.
    if (name === "shop" && !$("#app .shop-layout")) return null;
    if (schemes[name]) return schemes[name]() || null;
    if (name !== "draft" && badge()) return { [Y]: () => badge()?.click() };
    return null;
  }

  // ---- Extra Deck, Cimetières, cartes bannies : une seule grande fenêtre. ----
  // Des onglets pour passer d'une pile à l'autre (L1 / R1), plus de cartes par ligne, et les cartes jouables d'abord, avec
  // ce que A va faire écrit dessus. Les données et les actions restent celles du jeu.
  const PILES = [["0,extra", "Extra Deck", "Extra Deck", "0,64"], ["0,grave", "Cimetière", "Graveyard", "0,16"], ["0,banished", "Bannies", "Banished", "0,32"],
    ["1,grave", "Cimetière adverse", "Enemy Graveyard", "1,16"], ["1,banished", "Bannies adverses", "Enemy banished", "1,32"]];
  let pileAsked = "";
  document.addEventListener("click", (event) => {
    const pile = event.target.closest?.("#app .duel [data-pile]");
    if (pile) pileAsked = pile.dataset.pile;
  }, true);
  const pileOpen = () => (inDuel() && options.piles && dialog() ? $(".pile-inspection.thor-piles", dialog()) : null);
  const pileCount = (id) => {
    const el = $(`#app .duel [data-pile="${id}"]`);
    return el ? Number(el.textContent.match(/\d+/)?.[0]) || 0 : 0;
  };
  const pileDoes = (tile) => $$('[data-do="pile-action"]', tile?.closest?.(".thor-piles > *") || document.createElement("i"));
  const pileList = () => PILES.filter(([id]) => $(`#app .duel [data-pile="${id}"]`));
  function dressPile() {
    const box = dialog(), grid = box && inDuel() && options.piles ? $(":scope .pile-inspection", box) : null;
    if (box && !grid) box.classList.remove("thor-pile-window");
    if (!grid || grid.classList.contains("thor-piles") || $(".inspect", box)) return;
    const place = $("[data-location]", grid)?.dataset.location?.split(",").slice(0, 2).join(",");
    const now = PILES.find(([, , , where]) => where === place) || (!place && PILES.find(([id]) => id === pileAsked));
    if (!now) return;
    box.classList.add("thor-pile-window");
    grid.classList.add("thor-piles");
    const tiles = [...grid.children];
    grid.dataset.size = tiles.length <= 5 ? "few" : tiles.length <= 14 ? "some" : "many";
    // Jouables d'abord, sans changer l'ordre du reste.
    for (const tile of tiles) if ($('[data-do="pile-action"]', tile)) tile.classList.add("thor-can");
    grid.prepend(...tiles.filter((tile) => tile.classList.contains("thor-can")));
    const tabs = document.createElement("div");
    tabs.className = "thor-pile-tabs";
    tabs.dataset.noI18n = "";
    for (const [id, french, english] of pileList()) {
      const tab = document.createElement("button"), count = document.createElement("b");
      tab.type = "button";
      tab.dataset.thorPile = id;
      tab.append(say(french, english), count);
      count.textContent = id === now[0] ? tiles.length : pileCount(id);
      tab.classList.toggle("on", id === now[0]);
      tab.disabled = id !== now[0] && !pileCount(id);
      tab.onclick = () => openPile(id);
      tabs.append(tab);
    }
    const head = $(".modal-head", box);
    if (head) head.prepend(tabs);
    else grid.before(tabs);
    // Le jeu part du bouton Fermer : la sélection commence sur la première carte.
    if (root.classList.contains("pad-active")) {
      const first = $(".cardbtn", grid) || $(".on", tabs);
      if (first) setTimeout(() => first.isConnected && goTo(first), 60);
    }
  }
  function openPile(id) {
    const pile = $(`#app .duel [data-pile="${id}"]`), box = dialog();
    if (!pile) return;
    $('.modal-head [data-do="close"]', box)?.click();
    if (box?.open) box.close();
    pile.click();
    // Le Cimetière et le Deck passent d'abord par un petit menu : « Examiner » est son dernier bouton.
    $$(".action-pop button").at(-1)?.click();
    dressPile();
  }
  function turnPile(way) {
    const list = pileList().filter(([id]) => pileCount(id) || $(`.thor-pile-tabs .on[data-thor-pile="${id}"]`));
    const at = list.findIndex(([id]) => $(`.thor-pile-tabs .on[data-thor-pile="${id}"]`));
    if (list.length > 1 && at >= 0) openPile(list[(at + way + list.length) % list.length][0]);
  }
  function pileScheme() {
    const map = { [L1]: () => turnPile(-1), [R1]: () => turnPile(1), [START]: () => {} }, does = pileDoes(focused());
    if (does.length === 1) map[A] = () => pileDoes(focused())[0]?.click();
    return map;
  }
  function pileHelp() {
    const el = focused(), does = pileDoes(el), card = el?.closest(".thor-piles");
    return [
      card && ["a", does.length === 1 ? does[0].textContent.trim() : does.length ? say("Choisir l'action", "Choose action") : say("Examiner", "View")],
      !card && ["a", say("Choisir", "Select")],
      card && does.length > 0 && ["x", say("Examiner", "View")],
      [["lb", "rb"], say("Autre pile", "Other pile")], ["b", say("Fermer", "Close")],
    ].filter(Boolean);
  }
  // ---- Reliques en duel : rangées à gauche du terrain, sans le recouvrir (thor.css). Au-delà de 24, « +N » ouvre la liste. ----
  const RELICS = 24;
  function tidyRelics() {
    root.classList.toggle("thor-relics", inDuel() && options.tidy_relics);
    const strip = inDuel() && options.tidy_relics && $("#app .duel > .portrait-relics > .active-relic-strip");
    if (!strip) return;
    const count = $$(":scope > button:not(.thor-more)", strip).length, more = $(":scope > .thor-more", strip);
    strip.dataset.thorCount = count > RELICS ? "full" : count > 12 ? "three" : "two";
    if (count <= RELICS) return more?.remove();
    const label = "+" + (count - RELICS + 1);
    if (more) return void (more.textContent === label || (more.textContent = label));
    const button = document.createElement("button");
    button.type = "button";
    button.className = "thor-more";
    button.dataset.do = "relic-ledger";
    button.dataset.noI18n = "";
    button.setAttribute("aria-label", say("Toutes les reliques", "All relics"));
    button.textContent = label;
    strip.append(button);
  }
  // Une carte examinée depuis une pile : B revient à la pile, sur la même carte.
  let pileNow = null, pileBack = null;
  function watchPile() {
    const grid = pileOpen(), box = dialog();
    if (grid) {
      const el = focused()?.closest(".thor-piles") ? focused() : null;
      pileNow = { id: $(".thor-pile-tabs .on", box)?.dataset.thorPile, spot: el?.dataset.location || pileNow?.spot };
      pileBack = null;
    } else if (box && $(".inspect", box)) {
      if (pileNow) [pileBack, pileNow] = [pileNow, null];
    } else pileNow = pileBack = null;
  }
  function backToPile() {
    const { id, spot } = pileBack;
    pileBack = null;
    openPile(id);
    const el = spot && $(`.thor-piles [data-location="${spot}"]`);
    if (el) setTimeout(() => el.isConnected && goTo(el), 90);
  }
  const dress = () => {
    watchPile();
    dressPile();
    tidyRelics();
  };
  new MutationObserver(dress).observe($("#modal") || document.body, { childList: true });
  setInterval(dress, 200);

  // ---- Déplacements haut / bas / gauche / droite ----
  // En duel : des rangées, comme on les voit. Haut et bas passent à la rangée voisine qui contient quelque chose, dans la
  // même colonne ; gauche et droite restent dans la rangée. Les zones vides ne comptent que si le jeu demande d'en choisir
  // une. La barre des phases est sautée (Y y mène). S'il n'y a rien dans la direction, la sélection ne bouge pas.
  // Ailleurs : le jeu se déplace lui-même, mais revenir sur ses pas ramène exactement d'où l'on vient.
  const box = (el) => el.getBoundingClientRect();
  const midY = (el) => {
    const r = box(el);
    return r.top + r.height / 2;
  };
  const here = () => (travel ? travel.el : focused());
  let column = null; // colonne suivie pendant une suite de haut / bas
  function boardTargets() {
    const picks = choices();
    const waiting = !current && picks.length ? picks : null;
    if (waiting) return { rows: waiting, side: [] };
    return {
      rows: [
        ...cards(".hand [data-hand]"),
        ...cards(".mat .zone[data-zone]").filter(filled),
        ...cards('.mat [data-pile]:not([data-pile$=",deck"])').filter((el) => el.matches("[data-code]") || Number(el.textContent.match(/\d+/)?.[0]) > 0),
        ...duelAll(".rd-launch").filter(usable),
      ],
      // Le journal et les paramètres n'en font pas partie : SELECT ouvre les options.
      side: duelAll(".active-relic-strip :is(button,[data-relic])").filter(usable).filter((el) => !el.parentElement.closest("button,[data-relic]")),
    };
  }
  function across(list, from, dx) {
    const a = box(from);
    let best = null, score = Infinity;
    for (const el of list) {
      if (el === from || el.contains(from) || from.contains(el)) continue;
      const r = box(el), gap = (middle(el) - middle(from)) * dx;
      const overlap = Math.min(r.bottom, a.bottom) - Math.max(r.top, a.top);
      if (gap <= 2 || overlap < Math.min(r.height, a.height) * 0.35) continue;
      if (gap < score) [best, score] = [el, gap];
    }
    return best;
  }
  function along(list, from, dy, x) {
    const a = box(from), y = midY(from);
    const beyond = list.filter((el) => el !== from && (midY(el) - y) * dy > Math.min(a.height, box(el).height) * 0.45);
    if (!beyond.length) return null;
    let left = beyond, first = null;
    while (left.length) {
      const near = left.reduce((p, q) => ((midY(q) - midY(p)) * dy < 0 ? q : p)), limit = box(near).height * 0.45;
      const row = left.filter((el) => Math.abs(midY(el) - midY(near)) <= limit), to = closest(row, x);
      first ??= to;
      // Une rangée où il n'y a qu'une pile, loin sur le côté (Deck, Extra Deck) : on passe à la suivante.
      if (!row.every((el) => el.matches("[data-pile]")) || Math.abs(middle(to) - x) < box(to).width * 1.5) return to;
      left = left.filter((el) => !row.includes(el));
    }
    return first;
  }
  // Ma première rangée, en partant de mes monstres : là où l'on revient quand la sélection n'a plus de place.
  const homeRow = () => [zones(0, 4), zones(0, 8), cards(".hand [data-hand]")].find((list) => list.length) || [];
  // Une carte garde son adresse (zone, pile, carte en main) même quand le jeu redessine le terrain.
  const address = (el) =>
    el.dataset.zone ? `[data-zone="${el.dataset.zone}"]` : el.dataset.pile ? `[data-pile="${el.dataset.pile}"]` : el.dataset.hand != null ? `.hand [data-hand="${el.dataset.hand}"]` : "";
  let lastSpot = "", lostSince = 0;
  // Après une fenêtre, le jeu pose la sélection sur l'élément le plus proche, souvent une zone vide. On la ramène sur la
  // dernière carte choisie, sinon sur mes monstres, sinon sur ma main.
  function keepOnCards() {
    if (travel || (current && current.kind !== "react") || popButtons().length || $(".lesson-coach") || !root.classList.contains("pad-active")) return;
    const el = focused(), { rows: list, side } = boardTargets();
    if (!el || !list.length) return;
    if (list.includes(el) || side.includes(el) || piles().includes(el) || el.matches(".phases *")) {
      if (list.includes(el)) lastSpot = address(el);
      lostSince = 0;
      return;
    }
    const now = performance.now();
    lostSince ||= now;
    if (now - lostSince < 120) return; // le temps que le jeu finisse de redessiner
    lostSince = 0;
    const back = lastSpot && list.find((card) => card.matches(lastSpot));
    const home = homeRow().filter((card) => list.includes(card));
    goTo(current?.list[0] || back || (home.length ? closest(home, middle(el)) : closest(list, middle(el))));
  }
  let lastStep = null; // dernier haut / bas : { from, to, dy }, pour revenir exactement d'où l'on vient
  function duelMove(dx, dy) {
    const from = here();
    if (!from) return false;
    const pop = popButtons();
    const inWindow = current && current.kind !== "react" ? current.list : null;
    const small = pop.length ? pop : inWindow;
    if (small) {
      if (!small.includes(from)) return goTo(small[0]);
      const to = dx ? across(small, from, dx) : along(small, from, dy, middle(from));
      if (to) goTo(to);
      // Une seule file de boutons : toutes les directions la parcourent.
      else if (dx ? !small.some((el) => across([el], from, -dx)) : !along(small, from, -dy, middle(from))) {
        const next = small[small.indexOf(from) + (dx || dy)];
        if (next) goTo(next);
      }
      return true;
    }
    const { rows: list, side } = boardTargets();
    const onSide = side.includes(from), onPhase = from.matches(".phases *");
    if (!list.length) return true;
    if (!onSide && !onPhase && !list.includes(from)) {
      const home = homeRow().filter((card) => list.includes(card));
      return goTo(closest(home.length ? home : list, middle(from)));
    }
    if (dx) {
      column = null;
      if (onSide) {
        // Depuis les reliques : la relique voisine, sinon retour sur mes cartes.
        const to = across(side, from, dx) || (dx > 0 && homeRow()[0]);
        if (to) goTo(to);
        return true;
      }
      const row = onPhase ? cards(".phases [data-phase]").filter((el) => !el.disabled) : list;
      let to = across(row, from, dx);
      // Les reliques sont tout à gauche, au bout des rangées du haut.
      if (!to && dx < 0 && side.length && !onPhase && midY(from) < innerHeight / 2)
        to = side.reduce((p, q) => (Math.abs(midY(q) - midY(from)) < Math.abs(midY(p) - midY(from)) ? q : p));
      if (to) goTo(to);
      return true;
    }
    const x = middle(from), back = lastStep?.to === from && lastStep.dy === -dy && list.includes(lastStep.from) ? lastStep.from : null;
    const to = onSide
      ? along(side.filter((el) => Math.abs(middle(el) - x) < box(from).width), from, dy, x) || (dy > 0 && homeRow()[0])
      : back || along(list.filter((el) => !el.matches("[data-pile]") || Math.abs(middle(el) - x) < box(el).width * 0.8), from, dy, x) || along(list, from, dy, x);
    if (to) {
      lastStep = { from, to, dy };
      goTo(to);
    }
    return true;
  }
  // ---- Pages de Rogue Ascension (Deck Héritage, Relic Legacy, Forge...) ----
  // Une carte comptait jusqu'à quatre arrêts et la page entière est redessinée à chaque + ou −. Ici une carte est un seul
  // arrêt, avec un nom fixe (data-pad-id) grâce auquel le jeu la retrouve après le dessin.
  const TILE = "#app .mod-page-screen :is(.legacy-card,.legacy-relic)";
  const inModPage = () => screen() === "mod-page" && !!$("#app .mod-page-screen");
  const tileOf = (el) => el?.closest?.(".legacy-card,.legacy-relic") || null;
  function tileButtons(tile) {
    const all = $$("button", tile), look = all.filter((el) => el.matches(".legacy-picture,.legacy-detail-button"));
    const rest = all.filter((el) => !look.includes(el)), counter = $$(".legacy-counter button", tile);
    const simple = counter.length === 2 ? rest.length === 2 : rest.length <= 1;
    const picked = rest[0]?.getAttribute("aria-pressed") === "true";
    return {
      simple, counter: counter.length === 2, look: look.at(-1) || null,
      plus: counter.length === 2 ? counter[1] : picked ? null : rest[0] || null,
      minus: counter.length === 2 ? counter[0] : picked ? rest[0] : null,
    };
  }
  function tagTiles() {
    if (!options.pages || !inModPage()) return;
    const seen = new Map();
    for (const tile of $$(TILE)) {
      if (tile.hasAttribute("data-pad-id") || !tileButtons(tile).simple) continue;
      const name = $(".legacy-name,.legacy-relic-info strong,strong", tile)?.textContent.trim() || "carte";
      const n = (seen.get(name) || 0) + 1;
      seen.set(name, n);
      tile.dataset.padId = "thor:" + name + ":" + n;
      tile.tabIndex = 0;
    }
  }
  new MutationObserver(tagTiles).observe(document.getElementById("app") || document.body, { childList: true, subtree: true });
  const CONTROLS = "button,select,input,textarea,a[href],summary,[tabindex='0']";
  function pageTargets() {
    const all = $$("#app .mod-page-screen :is(" + CONTROLS + ")").filter((el) => {
      const tile = tileOf(el);
      return usable(el) && !(tile && tile !== el && tile.dataset.padId);
    });
    const top = all.filter((el) => el.closest("header"));
    return { top, list: all.filter((el) => !top.includes(el)) };
  }
  function reveal(el) {
    const { list } = pageTargets();
    if (!list.some((other) => midY(other) < midY(el) - box(el).height * 0.45)) el.closest(".scroll")?.scrollTo({ top: 0 });
    else el.scrollIntoView({ block: "nearest", inline: "nearest" });
  }
  function pageMove(dx, dy) {
    untouched = false;
    let from = here();
    if (!from) return false;
    if (tileOf(from)?.dataset.padId) from = tileOf(from);
    if (dx && from.matches('input[type="range"]')) return false;
    const { top, list } = pageTargets();
    let to;
    if (dx) {
      column = null;
      to = across(top.includes(from) ? top : list, from, dx);
    } else {
      if (column === null) column = middle(from);
      // L'en-tête reste à l'écran quand la liste défile : on n'y monte que depuis le tout début.
      to = top.includes(from) ? (dy > 0 ? along(list, from, dy, column) : null) : along(list, from, dy, column) || (dy < 0 && top.length ? closest(top, column) : null);
    }
    if (to) {
      goTo(to);
      if (!top.includes(to)) reveal(to);
    } else if (dy) {
      // Plus rien à choisir dans ce sens : la page défile, pour lire le texte.
      const page = $("#app .mod-page-screen .scroll");
      page?.scrollBy({ top: dy * Math.round(page.clientHeight * 0.3), behavior: "smooth" });
    }
    return true;
  }
  // À l'ouverture, et après un changement d'onglet ou de filtre : la première carte, pas « Menu principal ».
  // La liste peut se retrier juste après (noms traduits) : on suit la première carte tant que le joueur n'a rien touché.
  let openPage = null, untouched = false;
  function pageStart() {
    const page = $("#app .mod-page-screen");
    if (page !== openPage) {
      openPage = page;
      untouched = true;
    }
    if (!page || !untouched || travel || !root.classList.contains("pad-active")) return;
    const { list } = pageTargets(), first = list.find((el) => el.dataset.padId) || list.find((el) => el.matches(".legacy-tabs .legacy-active"));
    if (!first || first === focused()) return;
    column = null;
    if (goTo(first) && first.dataset.padId) reveal(first);
  }
  const turn = (selector, way) => {
    const list = $$("#app .mod-page-screen " + selector).filter(usable);
    const next = list[list.findIndex((el) => el.matches(".legacy-active")) + way];
    if (!next) return;
    next.click();
    tagTiles();
    untouched = true;
  };
  // Le clic redessine la page tout de suite : les cartes doivent retrouver leur nom avant que le jeu cherche la sélection.
  const pressTile = (el) => {
    untouched = false;
    const before = $$(TILE), at = before.indexOf(tileOf(focused())), id = before[at]?.dataset.padId;
    press(el);
    tagTiles();
    // Même place, même carte : son nom peut avoir été traduit entre-temps.
    const after = $$(TILE);
    if (id && after.length === before.length && after[at] !== before[at] && after[at].dataset.padId) after[at].dataset.padId = id;
    // Un choix qui change d'étape (Forge) montre d'autres cartes : on repart de la première.
    else if (after.length !== before.length) untouched = true;
  };
  const primary = () => $$("#app .mod-page-screen .legacy-primary").find((el) => usable(el) && !tileOf(el));
  function pageScheme() {
    const tile = tileOf(focused()), own = tile?.dataset.padId ? tileButtons(tile) : null, map = {};
    if ($$("#app .mod-page-screen .legacy-chip").length > 1) Object.assign(map, { [L1]: () => turn(".legacy-chip", -1), [R1]: () => turn(".legacy-chip", 1) });
    if ($$("#app .mod-page-screen .legacy-tabs button").length > 1)
      Object.assign(map, { [L2]: () => turn(".legacy-tabs button", -1), [R2]: () => turn(".legacy-tabs button", 1) });
    // B : le bouton « Retour » de la page, qui revient à l'écran d'où l'on vient (le jeu allait au menu principal).
    const leave = $$("#app .mod-page-screen .legacy-head button").find(usable);
    if (leave) map[B] = () => leave.click();
    if (primary()) map[START] = () => void (untouched = false) || (focused() === primary() ? tap(A) : (goTo(primary()), reveal(primary())));
    if (own)
      Object.assign(map, {
        [A]: () => pressTile(own.plus || (own.minus ? null : own.look)),
        [Y]: () => pressTile(own.minus),
        [X]: () => pressTile(own.look),
      });
    return map;
  }
  function pageHelp() {
    const tile = tileOf(focused()), own = tile?.dataset.padId ? tileButtons(tile) : null, el = focused();
    const many = (selector) => $$("#app .mod-page-screen " + selector).length > 1;
    return [
      own ? (own.plus ? ["a", own.plus.disabled ? say("Maximum atteint", "Maximum reached") : own.counter ? say("Ajouter", "Add") : say("Choisir", "Choose")] : !own.minus && own.look && ["a", say("Détails", "Details")]) : ["a", say("Choisir", "Select")],
      own?.minus && !own.minus.disabled && ["y", say("Retirer", "Remove")],
      own?.look && (own.plus || own.minus) && ["x", say("Détails", "Details")],
      many(".legacy-chip") && [["lb", "rb"], say("Filtre", "Filter")],
      many(".legacy-tabs button") && [["lt", "rt"], say("Onglet", "Tab")],
      primary() && ["start", primary() === el ? say("Confirmer", "Confirm") : say("Valider", "Done")],
      ["b", say("Retour", "Back")],
    ].filter(Boolean);
  }

  // Écrans à cartes du jeu : la sélection part de la première carte, pas de la barre de recherche ou des filtres.
  const FIRST = { collection: ".scroll [data-inspect],[data-inspect]", draft: "[data-pick]", ombre: '.cursed-options [data-do="cursed-choose"]', boss: '.opponent [data-do="start"]' };
  const place = () => ($("#app .cursed-options") ? "ombre" : $("#app .route-page.boss .opponent") ? "boss" : screen());
  let entered = "", fresh = false;
  function cardStart() {
    const name = place();
    if (name !== entered) {
      entered = name;
      fresh = name in FIRST;
    }
    if (!fresh || travel || dialog() || $(".lesson-coach") || !root.classList.contains("pad-active")) return;
    const first = $$("#app :is(" + FIRST[name] + ")").filter((el) => usable(el) && el.checkVisibility())
      .reduce((a, b) => (!a || (name === "boss" && Math.abs(middle(b) - innerWidth / 2) < Math.abs(middle(a) - innerWidth / 2)) ? b : a), null);
    if (!first) return;
    fresh = false;
    if (first !== focused()) goTo(first);
  }

  const KEYS = { [UP]: [0, -1], [DOWN]: [0, 1], [LEFT]: [-1, 0], [RIGHT]: [1, 0] };
  // Chemin parcouru, pour revenir sur ses pas sur les autres écrans.
  let trail = [], lastFocus = null, lastWay = null;
  function follow(way) {
    const el = focused();
    if (el === lastFocus) return;
    // Le jeu ou un écran a posé la sélection lui-même : ce n'est pas un chemin à reprendre.
    if (!travel && $("[data-pad-hold]")) way = column = null;
    if (way && lastFocus?.isConnected && el && !travel) {
      trail.push({ from: lastFocus, to: el, way });
      if (trail.length > 40) trail.shift();
    } else if (!travel) trail = [];
    lastFocus = el;
  }
  function stepBack(way) {
    const last = trail.at(-1);
    if (!last || last.to !== focused() || last.way[0] !== -way[0] || last.way[1] !== -way[1]) return false;
    if (way[0] && last.to.matches('input[type="range"]')) return false;
    if (!usable(last.from) || !goTo(last.from)) return false;
    trail.pop();
    last.from.scrollIntoView({ block: "nearest", inline: "nearest" });
    return true;
  }
  // Listes qui défilent : ce qui est caché juste au-dessus ou en dessous passe avant les boutons fixes de l'écran.
  const STOPS =
    'button,a[href],input,select,textarea,summary,[role="button"],[data-do],[data-inspect],[data-pick],[data-shop-item],[data-preview],[data-reveal],[data-tag],[data-relic],[data-pack],[tabindex]:not([tabindex="-1"])';
  function scrollerOf(el) {
    for (let node = el?.parentElement; node && node !== document.body; node = node.parentElement)
      if (node.scrollHeight > node.clientHeight + 4 && /auto|scroll/.test(getComputedStyle(node).overflowY)) return node;
    return null;
  }
  // ---- Déplacement commun à tous les menus et toutes les fenêtres. ----
  // Le jeu va « au plus proche », éléments cachés compris : la sélection finissait sur un réglage défilé sous la barre du
  // bas, ou sautait d'un panneau à l'autre. Ici, on ne va que vers ce qui se voit, ou vers la suite de la liste où l'on est.
  const ANY = STOPS + ',[data-hand],[data-zone],[data-pile],[data-enemy-relic],[data-curse],label:has(input[type="radio"]),label:has(input[type="checkbox"])';
  const INNER = ".route-relic-chip,.relic-lock,.relic-banish,.relic-banish-confirm,.relic-banish-yes,.relic-banish-no";
  const shown = (el) =>
    usable(el) && !el.closest("[inert],.pad-cursor,.thor-help,.thor-relay") && (el.dataset.do || !el.closest('[aria-hidden="true"]')) &&
    box(el).width > 2 && box(el).height > 2 && el.checkVisibility({ opacityProperty: true, visibilityProperty: true }) && getComputedStyle(el).pointerEvents !== "none";
  function stopsIn(scope) {
    const all = $$(ANY, scope).filter((el) => {
      if (!shown(el) || (scope.tagName !== "DIALOG" && el.closest("dialog"))) return false;
      const input = el.tagName === "LABEL" && $('input[type="radio"],input[type="checkbox"]', el);
      return !input || (!input.disabled && !shown(input));
    });
    const set = new Set(all);
    return all.filter((el) => {
      if (el.matches(INNER)) return true;
      if (ownerOf(el, all) || (el.matches('[data-do="pile-action"]') && el.closest(".thor-piles"))) return false;
      for (let up = el.parentElement; up && up !== scope; up = up.parentElement) if (set.has(up)) return false;
      return true;
    });
  }
  // Petit bouton posé sur une vignette (étoile d'un booster, partage d'un replay) : pas un arrêt de plus, il a sa touche, Y.
  function ownerOf(el, all) {
    const a = box(el);
    if (a.width > 60 || a.height > 60) return null;
    return [...(el.parentElement?.children || [])].find((other) => {
      if (other === el || !all.includes(other)) return false;
      const b = box(other), wide = Math.min(a.right, b.right) - Math.max(a.left, b.left), tall = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      return b.width * b.height > a.width * a.height * 6 && wide > a.width * 0.6 && tall > a.height * 0.6;
    }) || null;
  }
  function badge() {
    const el = focused(), near = el && [...(el.parentElement?.children || [])].filter((other) => other !== el && other.matches("button,[data-do]") && shown(other));
    return (near?.length && near.find((other) => ownerOf(other, [el]) === el)) || null;
  }
  const badgeName = (el) =>
    el.matches('[data-do="pack-favourite"]') ? say("Favori", "Favourite") : el.matches('[data-do="share-replay"]') ? say("Partager", "Share") : (el.title || el.getAttribute("aria-label") || el.textContent).trim().slice(0, 22);
  function clipsOf(el) {
    const list = [];
    for (let node = el.parentElement; node && node !== document.body && node.tagName !== "DIALOG"; node = node.parentElement) {
      const style = getComputedStyle(node);
      if (/auto|scroll|hidden|clip/.test(style.overflowX + " " + style.overflowY)) list.push(node);
    }
    return list;
  }
// Un bord qui dépasse à peine ne compte pas comme visible.
  const outOf = (a, b) =>
    Math.min(a.right, b.right) - Math.max(a.left, b.left) < Math.min(a.width, b.width) * 0.25 + 2 ||
    Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) < Math.min(a.height, b.height) * 0.25 + 2;
  const hiddenIn = (el) => {
    const a = box(el);
    return clipsOf(el).find((node) => outOf(a, box(node))) || null;
  };
  const CHOSEN = '[aria-selected="true"],[aria-pressed="true"],[aria-current="true"],[aria-current="page"],.active,.selected,.primary';
  function flow([dx, dy]) {
    const from = focused(), scope = dialog() || app();
    if (!from || !scope?.contains(from) || writing) return false;
    if (dx && from.matches('input[type="range"],input[type="number"]')) return false;
    const a = box(from), x = dy ? (column ??= middle(from)) : middle(from), y = midY(from), homes = clipsOf(from);
    const list = [];
    for (const el of stopsIn(scope)) {
      if (el === from) continue;
      const nested = el.contains(from) || from.contains(el), hid = hiddenIn(el);
      if (hid && !homes.includes(hid)) continue;
      const r = box(el);
      list.push({ el, r, hid, nested, kin: el.parentElement === from.parentElement, home: homes[0] && homes[0].contains(el) });
    }
    const inner = (it) => it.nested && (it.el.matches(INNER) || from.matches(INNER));
    const open = list.filter((it) => !it.nested || inner(it));
    const gap = ({ r }) => (dx > 0 ? r.left - a.right : dx < 0 ? a.left - r.right : dy > 0 ? r.top - a.bottom : a.top - r.bottom);
    const lead = ({ r }) => (dx ? ((r.left + r.right) / 2 - (a.left + a.right) / 2) * dx : ((r.top + r.bottom) / 2 - y) * dy);
    const size = ({ r }) => (dx ? Math.min(r.width, a.width) : Math.min(r.height, a.height));
    const ahead = open.filter((it) => lead(it) > 2 && (gap(it) >= -size(it) * 0.35 || inner(it) || (it.kin && lead(it) > 4 && it.el.matches("[data-hand],[data-pack],.pack-card,.booster"))));
    const cross = ({ r }) => (dx ? Math.min(r.bottom, a.bottom) - Math.max(r.top, a.top) : Math.min(r.right, a.right) - Math.max(r.left, a.left));
    const pick = (items, score) => items.reduce((best, it) => { const n = score(it); return !best || n < best.n ? { it, n } : best; }, null)?.it;
    let to = null;
    if (dx) {
      // 1. Sur la même ligne. 2. Dans une grille, la ligne suivante ou précédente. 3. Le panneau d'à côté.
      const row = ahead.filter((it) => cross(it) >= Math.min(it.r.height, a.height) * 0.35);
      to = pick(row, (it) => Math.max(gap(it), 0) + Math.abs(midY(it.el) - y) * 0.35);
      if (!to) {
        const kin = open.filter((it) => it.kin), index = [...from.parentElement.children];
        const grid = kin.some((it) => Math.abs(it.r.top - a.top) < a.height * 0.4) && kin.some((it) => Math.abs(it.r.top - a.top) >= a.height * 0.6);
        if (grid && new Set([a.left, ...kin.map((it) => it.r.left)].map(Math.round)).size >= 3) {
          const at = index.indexOf(from), next = kin.filter((it) => (index.indexOf(it.el) - at) * dx > 0);
          to = pick(next, (it) => Math.abs(index.indexOf(it.el) - at));
        }
      }
      if (!to) {
        const beside = ahead.filter((it) => !it.hid && gap(it) >= -4 && !(dx > 0 ? it.r.top < a.top - innerHeight * 0.45 : false));
        to = pick(beside, (it) => Math.max(gap(it), 0) + Math.max(it.r.top - a.bottom, a.top - it.r.bottom, 0) * 2);
      }
      // D'un panneau vers sa liste d'onglets : on revient sur l'onglet ouvert.
      if (to && !to.kin && to.el.matches('[role="tab"],[data-do="settings-tab"],[data-do="collection-kind"],[data-do="stats-kind"]')) {
        const tab = ahead.find((it) => it.el.parentElement === to.el.parentElement && it.el.matches(CHOSEN));
        if (tab && !tab.hid) to = tab;
      }
    } else {
      const away = ({ r }) => Math.max(r.left - x, x - r.right, 0);
      const score = (it) => Math.max(gap(it), 0) + away(it) * (cross(it) > 0 ? 0.6 : 2) + Math.abs(middle(it.el) - x) * 0.02;
      // D'abord la suite de la liste où l'on est, même défilée hors de vue ; ensuite le reste de l'écran.
      const home = scrollerOf(from);
      if (home && scope.contains(home)) to = pick(ahead.filter((it) => home.contains(it.el)), score);
      to ||= pick(ahead.filter((it) => !it.hid), score);
    }
    if (to) {
      goTo(to.el);
      if (to.hid || homes.length || clipsOf(to.el).length) to.el.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "instant" });
      return true;
    }
    if (dy) {
      // Plus rien à sélectionner de ce côté : la suite du texte défile.
      const pane = scrollerOf(from) || scope.tagName === "DIALOG" && [scope, ...$$("*", scope)].find((node) => node.scrollHeight > node.clientHeight + 8 && node.clientHeight > 80 && /auto|scroll/.test(getComputedStyle(node).overflowY));
      const room = pane && (dy > 0 ? pane.scrollHeight - pane.clientHeight - pane.scrollTop : pane.scrollTop);
      if (room > 2) pane.scrollBy({ top: dy * Math.min(room, pane.clientHeight * 0.4), behavior: "smooth" });
    }
    return true;
  }
  // La sélection ne reste jamais hors de l'écran : après un déplacement, et quand un écran la pose lui-même.
  let kept = null;
  function keepVisible() {
    const el = focused();
    if (!el || travel || inDuel() || (screen() === "title" && !dialog())) return;
    if (el === kept && performance.now() - repeatAt > 1500) return;
    kept = el;
    const list = scrollerOf(el);
    if (!list) return;
    const a = box(el), b = box(list);
    if (a.height < b.height && (a.bottom > b.bottom + 2 || a.top < b.top - 2)) el.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "instant" });
  }
  const OWN_WAY = new Set(["title"]); // le carrousel : le jeu s'en occupe entièrement
  function steerStep(way) {
    if ($(".lesson-coach")) return false;
    if (inDuel() && !dialog()) return duelMove(...way);
    if (options.pages && inModPage() && !dialog()) return pageMove(...way);
    if (screen() === "shop" && !dialog() && $("#app .shop-layout")) return shopMove(...way);
    if (screen() === "routes" && !dialog() && $("#app .routes .opponent")) return routesMove(...way);
    if (OWN_WAY.has(screen()) && !dialog()) return false;
    return stepBack(way) || flow(way);
  }
  let steering = false, wayKey = "", repeatAt = 0;
  // Une seule direction à la fois : celle où le stick penche le plus. Le jeu faisait toujours passer haut et bas avant
  // gauche et droite, et une poussée un peu en diagonale partait de travers.
  function direction(down, [x, y]) {
    const held = [UP, DOWN, LEFT, RIGHT].filter((i) => down[i]);
    if (held.length) return held.includes(wayKey) ? wayKey : held.at(-1);
    const ax = Math.abs(x), ay = Math.abs(y), flat = x < 0 ? LEFT : RIGHT, tall = y < 0 ? UP : DOWN;
    const same = wayKey === flat ? ax : wayKey === tall ? ay : 0, other = wayKey === flat ? ay : ax;
    // Déjà engagé : la direction tient jusqu'au relâchement, sauf si l'autre domine nettement.
    if (same > 0.35 && other < same * 1.5) return wayKey;
    if (Math.max(ax, ay) < 0.55 || Math.max(ax, ay) < Math.min(ax, ay) * 1.25) return "";
    return ax > ay ? flat : tall;
  }
  // Rend vrai tant que le mod s'occupe de la direction tenue ; le jeu ne la voit alors pas.
  function steer(down, axes, awake) {
    const key = direction(down, axes);
    const way = KEYS[key] || null, now = performance.now();
    follow(way || (now - repeatAt < 400 ? lastWay : null));
    if (!way) {
      wayKey = "";
      return (steering = false);
    }
    if (key !== wayKey) {
      wayKey = key;
      lastWay = way;
      repeatAt = now + 380;
      if (way[0]) column = null;
      steering = awake && steerStep(way);
    } else if (steering && now >= repeatAt) {
      repeatAt = now + 150;
      steering = steerStep(way);
    }
    return steering;
  }

  // ---- Champs de texte : le clavier d'Android ne s'ouvre que sur A. ----
  // Le jeu donne le focus au champ dès que la sélection passe dessus, et Android ouvre alors son clavier.
  // Un champ actif suffit pour qu'Android ouvre son clavier, même avec inputmode="none" (vu sur une vraie Thor). Le champ
  // n'est donc jamais activé tant qu'on n'a pas appuyé sur A ou touché l'écran ; inputmode="none" sert de seconde barrière.
  const TEXT = 'textarea,input:is(:not([type]),[type="text"],[type="search"],[type="number"],[type="email"],[type="url"],[type="tel"],[type="password"])';
  const isText = (el) => !!el?.matches?.(TEXT);
  const modes = new WeakMap(); // champ -> inputmode d'origine
  let writing = null;
  const nativeFocus = HTMLElement.prototype.focus;
  function keyboardOff(el) {
    if (modes.has(el)) return;
    modes.set(el, el.getAttribute("inputmode"));
    el.setAttribute("inputmode", "none");
  }
  function keyboardOn(el) {
    if (!modes.has(el)) return;
    const mode = modes.get(el);
    modes.delete(el);
    if (mode === null) el.removeAttribute("inputmode");
    else el.setAttribute("inputmode", mode);
  }
  const android = /Android/i.test(navigator.userAgent);
  let touched = null, touchedAt = -Infinity; // dernier champ touché du doigt
  const allowed = (el) => el === writing || (el === touched && (document.activeElement === el || performance.now() - touchedAt < 1500));
  const refuse = (el) => options.keyboard && isText(el) && !allowed(el) && (android || root.classList.contains("pad-active"));
  HTMLElement.prototype.focus = function (...args) {
    if (!refuse(this)) return nativeFocus.apply(this, args);
    keyboardOff(this);
    if (isText(document.activeElement)) document.activeElement.blur();
  };
  // Le navigateur active aussi tout seul le premier champ d'une fenêtre qui s'ouvre.
  document.addEventListener("focusin", (event) => {
    if (!refuse(event.target) || performance.now() - touchedAt < 300) return;
    keyboardOff(event.target);
    event.target.blur();
  }, true);
  function startWriting(el) {
    writing = el;
    keyboardOn(el);
    el.blur();
    requestAnimationFrame(() => el.isConnected && writing === el && nativeFocus.call(el));
  }
  function stopWriting() {
    const el = writing;
    writing = null;
    if (!el?.isConnected) return;
    keyboardOff(el);
    el.blur();
  }
  // Un vrai toucher ouvre le clavier comme d'habitude.
  document.addEventListener("pointerdown", (event) => {
    const el = event.isTrusted && event.target.closest?.(TEXT);
    touched = el || null;
    touchedAt = el ? performance.now() : -Infinity;
    if (el) keyboardOn(el);
  }, true);
  document.addEventListener("keydown", (event) => {
    if (event.isTrusted && event.key === "Enter" && writing && writing.tagName === "INPUT") setTimeout(stopWriting);
  }, true);

  // ---- Lecture de la manette ----
  const original = navigator.getGamepads.bind(navigator);
  let l3Since = 0, holding = null, stamp = -1, cached = [], before = [], owned = new Set(), sending = null, settled = null;
  const isOn = (button) => !!button && (button.pressed || button.value > 0.5);
  function read() {
    const list = [...original()];
    const at = list.findIndex((pad) => pad?.connected && (pad.mapping === "standard" || !SONY.test(pad.id)) && pad.buttons.length >= 10);
    const pad = list[at];
    if (!pad || !(options.buttons || options.swap)) return list;
    let down = Array.from({ length: Math.max(17, pad.buttons.length) }, (_, i) => isOn(pad.buttons[i]));
    if (options.swap) [down[A], down[B], down[X], down[Y]] = [down[B], down[A], down[Y], down[X]];
    // Un bouton déjà enfoncé quand la manette apparaît ne compte qu'une fois relâché.
    settled ??= down.map(() => false);
    down = down.map((value, i) => {
      if (!value) settled[i] = true;
      return value && settled[i];
    });
    // L3 maintenu : rouvrir l'écran du bas, quand Android l'affiche zoomé ou coupé.
    if (!down[L3]) l3Since = 0;
    else if (!l3Since) l3Since = performance.now();
    else if (l3Since > 0 && performance.now() - l3Since > 900) {
      l3Since = -1;
      reopenBottom();
    }
    const out = [...down];
    const stick = [0, 1].map((i) => pad.axes[i] || 0);
    let wake = false;
    const awake = root.classList.contains("pad-active");
    keepSelection();
    if (inDuel() && !dialog()) {
      watchQuestion();
      finishActivation();
      if (options.buttons) keepOnCards();
    } else current = null;
    if (options.pages && inModPage() && !dialog()) pageStart();
    if (options.buttons) cardStart();
    const reveal = options.buttons && awake && screen() === "routes" && !dialog() && revealing();
    if (reveal && !travel && focused() !== reveal.yes && focused() !== reveal.no) goTo(reveal.yes);
    let now = scheme();
    if (writing && (!writing.isConnected || (focused() && focused() !== writing))) stopWriting();
    if (options.keyboard && writing) now = { ...now, [B]: stopWriting, [A]: () => {} };
    else if (options.keyboard && isText(focused())) now = { ...now, [A]: () => startWriting(focused()) };
    // Un bouton à deux rôles : bref au relâchement, long après une demi-seconde.
    if (holding && (!down[holding.i] || performance.now() - holding.since > 480)) {
      const act = down[holding.i] ? holding.hold : holding.tap;
      holding = null;
      act();
    }
    down.forEach((value, i) => {
      if (!value) {
        owned.delete(i);
        return;
      }
      if (before[i] || !now || !(i in now)) return;
      owned.add(i); // jusqu'à ce qu'il soit relâché, même si l'écran change
      if (awake && now[i]?.tap) holding = { ...now[i], i, since: performance.now() };
      else if (awake) now[i]?.();
      else wake = true; // le premier appui réveille seulement la sélection
    });
    for (const i of owned) out[i] = false;
    if (options.buttons && steer(down, stick, awake)) for (const i of [UP, DOWN, LEFT, RIGHT]) out[i] = false;
    before = down;
    // Un appui rendu au jeu dure une image, suivie d'une image relâchée.
    if (sending !== null) {
      out[sending] = false;
      sending = null;
    } else if (queue.length) {
      sending = queue.shift();
      out[sending] = true;
    }
    const moving = travelStep();
    const axes = [0, 1, 2, 3].map((i) => pad.axes[i] || 0);
    if (steering) axes[0] = axes[1] = 0;
    else if (awake && options.buttons) [axes[0], axes[1]] = Math.max(Math.abs(axes[0]), Math.abs(axes[1])) > 0.35 ? KEYS[wayKey] || [0, 0] : [0, 0];
    // Une poussée minuscule du stick droit : le jeu relit tout de suite où va la sélection.
    if (moving || wake) axes[2] = 0.51;
    list[at] = {
      id: pad.id, index: pad.index, connected: true, mapping: "standard", timestamp: pad.timestamp, axes,
      vibrationActuator: pad.vibrationActuator,
      buttons: out.map((value) => ({ pressed: value, touched: value, value: value ? 1 : 0 })),
    };
    return list;
  }
  function getGamepads() {
    // Plusieurs lectures dans la même image rendent la même chose.
    const frame = document.timeline?.currentTime ?? performance.now();
    if (frame !== stamp) {
      stamp = frame;
      try {
        cached = read();
      } catch (error) {
        console.warn("[Mode Thor]", error);
        cached = [...original()];
      }
    }
    return cached;
  }
  try {
    Object.defineProperty(navigator, "getGamepads", { configurable: true, writable: true, value: getGamepads });
  } catch (error) {
    console.warn("[Mode Thor] manette non modifiable", error);
  }

  // ---- Barre d'aide : une seule ligne, avec ce que chaque bouton fait ici et maintenant. ----
  const NAMES = { a: "A", b: "B", x: "X", y: "Y", lb: "L1", rb: "R1", lt: "L2", rt: "R2", rs: "R3", start: "START", select: "SELECT", dpad: "✚" };
  const bar = document.createElement("div");
  bar.className = "thor-help";
  bar.setAttribute("aria-hidden", "true");
  let barKey = "";

  const PHASES = { 8: () => say("Combat", "Battle"), 256: () => "Main 2", 512: () => say("Finir le tour", "End turn") };
  function questionHelp(ask) {
    const on = ask.list.includes(focused()), many = ask.list.length > 1;
    const chain = $("#chain-toggle") && ["lt", say("Chaîne", "Chain")], mute = muteButton() && ["y", say("Ne plus demander", "Stop asking")];
    const next = many && [["lb", "rb"], say("Carte suivante", "Next card")];
    if (ask.kind === "back") return [["a", say("Revenir au choix", "Back to the choice")]];
    if (ask.kind === "react")
      return [
        ["a", on ? say("Activer", "Activate") : say("Choisir", "Select")],
        (staged() || !ask.forced) && ["b", staged() ? say("Annuler", "Cancel") : say("Passer", "Pass")],
        mute, ["x", say("Détails", "Details")], next, piles().length && ["rt", say("Cimetières", "Piles")], chain,
      ].filter(Boolean);
    const no = ask.box?.matches(".rd-ask") ? say("Passer", "Pass") : say("Non", "No");
    if (ask.kind === "yesno")
      return [
        ["a", focused() === ask.no ? no : ask.box.matches(".rd-ask") ? say("Activer", "Activate") : say("Oui", "Yes")], ["b", no], mute,
        viewButton(ask) && ["x", say("Voir le terrain", "View field")],
        $('[data-rd-inspect="grave"]', ask.box) && ["rt", say("Cimetière", "Graveyard")],
      ].filter(Boolean);
    const cancel = $$("button.duel-cancel", ask.box).find(usable);
    return [
      ["a", say("Choisir", "Choose")],
      confirmButton() && ["start", say("Valider", "Confirm")],
      cancel && ["b", say("Annuler", "Cancel")],
      ask.kind === "pick" && ["x", say("Détails", "Details")],
      many && [["lb", "rb"], ask.kind === "pick" ? say("Carte suivante", "Next card") : say("Choix suivant", "Next choice")],
      viewButton(ask) && ["rt", say("Voir le terrain", "View field")],
    ].filter(Boolean);
  }
  // Le nom de la carte visée, dans la barre des effets. Le panneau de détails du jeu le donne déjà traduit.
  let nameShown = null;
  function askName() {
    if (current?.kind === "yesno") {
      const title = $(".rd-source strong", current.box)?.textContent.trim();
      for (const el of $$(":scope>h3,:scope>.notice", current.box)) el.classList.toggle("thor-same", el.textContent.trim() === title);
    }
    const ask = current?.kind === "react" ? current : null;
    let text = "";
    if (ask) {
      const el = focused(), title = $("#app .duel .inspection :is(h1,h2,h3)")?.textContent.trim();
      text = ask.list.includes(el)
        ? (el.matches(".rd-launch") ? el.title : title) || say("Activer un effet ?", "Activate an effect?")
        : say("Choisis une carte qui brille", "Pick a glowing card");
      const context = $(".reaction-context", ask.box.parentElement)?.textContent.trim();
      if (context) text += "\n" + context;
    }
    if (text === nameShown) return;
    nameShown = text;
    root.style.setProperty("--thor-ask", JSON.stringify(text).replace(/\\n/g, "\\a "));
  }
  function duelHelp() {
    const ask = question();
    if (ask && !popButtons().length) return questionHelp(ask);
    if (popButtons().length)
      return [["a", say("Choisir", "Choose")], ["b", say("Annuler", "Cancel")], [["lb", "rb"], say("Choix suivant", "Next choice")]];
    const el = focused(), phase = nextPhase(), picks = choices();
    const chain = $("#chain-toggle")?.textContent.trim();
    const act = !el ? say("Choisir", "Select")
      : el.matches(".phases *") ? (el === phase ? say("Confirmer", "Confirm") : say("Choisir", "Select"))
      : picks.includes(el) ? say("Choisir", "Choose")
      : el.matches("[data-hand]") ? say("Jouer la carte", "Play card")
      : el.matches("[data-pile]") ? say("Ouvrir", "Open")
      : el.matches('.zone[data-zone^="0,4,"]') && filled(el) && $('#app .duel .phases .active[data-phase="8"]') ? say("Attaquer", "Attack")
      : el.matches(".zone.enemy") && filled(el) ? say("Voir", "View")
      : el.matches(".zone") && filled(el) ? "Actions" : say("Choisir", "Select");
    return [
      ["a", act],
      ["b", say("Annuler", "Cancel")],
      ["x", say("Détails", "Details")],
      phase && ["y", (phase === el ? say("Confirmer : ", "Confirm: ") : "") + (PHASES[phase.dataset.phase]?.() || say("Phase suivante", "Next phase"))],
      [["lb", "rb"], picks.length > 1 ? say("Choix suivant", "Next choice") : say("Changer de zone", "Change zone")],
      piles().length && ["rt", say("Cimetières", "Piles")],
      chain && ["lt", say("Chaîne", "Chain")],
      confirmButton() && ["start", say("Confirmer", "Confirm")],
      ["select", say("Options", "Options")],
    ].filter(Boolean);
  }
  function shopHelp() {
    const own = goods(), on = own?.keep?.getAttribute("aria-pressed") === "true";
    if (own?.sure) return [["rs", say("Confirmer le bannissement", "Confirm banish")], ["b", say("Annuler", "Cancel")]];
    return [
      ["a", say("Cocher", "Pick")], ["y", say("Acheter", "Buy")],
      own?.lock ? ["x", on ? say("Déverrouiller", "Unlock") : say("Verrouiller", "Lock")] : own?.fav ? ["x", on ? say("Retirer des favoris", "Unfavourite") : say("Favori", "Favourite")] : ["x", say("Détails", "Details")],
      own?.ban && ["rs", say("Bannir", "Banish")],
      own?.keep && !own.ban && ["x", say("Détails (maintenir)", "Details (hold)")],
      [["lb", "rb"], say("Rayon", "Shelf")], ["lt", say("Relancer", "Reroll")], ["rt", say("Mon deck", "My deck")],
      ["start", say("Duel suivant", "Next duel")], !own?.keep && ["select", "Options"],
    ].filter(Boolean);
  }
  const routesHelp = () => revealing() ? [["a", focused() === revealing().no ? say("Annuler", "Cancel") : say("Révéler", "Reveal")], ["b", say("Annuler", "Cancel")]] : [
    ["a", say("Choisir", "Select")], ["b", say("Retour", "Back")], [["lb", "rb"], say("Adversaire", "Opponent")],
    ["start", say("Combattre", "Fight")], ["select", "Options"],
  ];
  // Ailleurs : l'aide du jeu, redessinée dans la même barre.
  function gameHelp() {
    const box = $$(".pad-legend.on").at(-1);
    if (!box) return [];
    const extra = !dialog() && options.buttons && !schemes[screen()] && screen() !== "draft" && badge();
    return [...$$("span", box).map((span) => [
      $$("img", span).map((img) => img.src.match(/-([a-z]+)\.svg/)?.[1]).filter(Boolean),
      span.textContent.trim(),
    ]), ...(extra ? [["y", badgeName(extra)]] : [])];
  }
  function help() {
    const on = options.help && root.classList.contains("pad-active") && !!$(".pad-legend.on");
    let entries = [];
    if (on) {
      const own = scheme() && { duel: duelHelp, shop: shopHelp, routes: routesHelp, "mod-page": pageHelp }[inDuel() ? "duel" : screen()];
      const plain = screen() === "shop" && !dialog() && !$("#app .shop-layout"); // l'aide du jeu décrit la boutique
      entries = scheme() && pileOpen() ? pileHelp() : own ? own() : plain ? [["a", say("Sélectionner", "Select")]] : gameHelp();
      if (options.keyboard && isText(focused())) {
        entries = entries.filter(([keys]) => !["a", ...(writing ? ["b"] : [])].includes([].concat(keys)[0]));
        entries.unshift(writing ? ["b", say("Fermer le clavier", "Close keyboard")] : ["a", say("Écrire", "Type")]);
      }
    }
    // Une fenêtre du jeu passe au-dessus de tout : la barre doit y entrer pour rester visible.
    const host = dialog() || document.body;
    if (bar.parentElement !== host) host.append(bar);
    const key = JSON.stringify(entries);
    root.classList.toggle("thor-help-on", entries.length > 0);
    if (key === barKey) return;
    barKey = key;
    bar.replaceChildren(
      ...entries.map(([keys, label]) => {
        const item = document.createElement("span");
        for (const name of [].concat(keys)) {
          const mark = document.createElement("b");
          mark.dataset.key = name;
          mark.dataset.name = NAMES[name] || name.toUpperCase(); // dessiné en CSS : le jeu traduirait « START »
          item.append(mark);
        }
        item.dataset.label = label; // dessiné en CSS, pour que le traducteur du jeu n'y touche pas
        return item;
      }),
    );
  }

  root.classList.add("thor-mode");
  // ---- Écran du deck : Deck, Extra Deck et Collection côte à côte, sans baisser l'échelle de toute l'interface. ----
  // Le jeu sépare à partir de 10 cartes par ligne ; un petit écran en montre 9. Ici : 10, dont 4 pour le deck et 6 pour la
  // collection (thor.css).
  const DECK_WIDTH = 1371, DECK_COLUMNS = "10";
  let deckSplitOn = false, deckWasSplit = false;
  function splitDeck() {
    const scale = parseFloat(root.style.getPropertyValue("--ui-scale")) || 1, wide = innerWidth / scale;
    const ours = deckSplitOn && root.style.getPropertyValue("--deck-columns") === DECK_COLUMNS;
    // Un nombre de cartes par ligne choisi dans les paramètres reste celui du joueur.
    const chosen = root.hasAttribute("data-deck-columns") && !ours;
    const on = options.split_deck && screen() === "draft" && innerWidth > innerHeight && wide < DECK_WIDTH + 30 && !chosen;
    if (on && (!ours || !root.hasAttribute("data-deck-split") || !root.hasAttribute("data-deck-columns"))) {
      if (!deckSplitOn) deckWasSplit = root.hasAttribute("data-deck-split");
      deckSplitOn = true;
      root.setAttribute("data-deck-columns", "");
      root.setAttribute("data-deck-split", "");
      root.style.setProperty("--deck-columns", DECK_COLUMNS);
      root.classList.add("thor-deck-split");
      dispatchEvent(new Event("resize"));
    } else if (!on && deckSplitOn) {
      deckSplitOn = false;
      root.classList.remove("thor-deck-split");
      if (ours) {
        root.removeAttribute("data-deck-columns");
        root.style.setProperty("--deck-columns", "");
        root.toggleAttribute("data-deck-split", deckWasSplit);
      }
      if (screen() === "draft") dispatchEvent(new Event("resize"));
    }
  }
  new MutationObserver(splitDeck).observe($("#app") || document.body, { childList: true });
  addEventListener("resize", splitDeck);
  setInterval(splitDeck, 300);
  splitDeck();

  root.classList.toggle("thor-ask", options.prompts);
  root.classList.toggle("thor-fr", fr());
  root.classList.toggle("thor-own-help", options.help);
  const bottom = bottomScreen({ api, options, active: secondScreen, screen, focused, inDuel, getQuestion: () => question(), ready, press, nextPhase, tileButtons, pressTile });
  setInterval(() => {
    if (document.hidden) return;
    try {
      layout();
      bottom();
      if (options.buttons && root.classList.contains("pad-active")) keepVisible();
      help();
      askName();
    } catch (error) {
      console.warn("[Mode Thor]", error);
    }
  }, 120);
}

// ---- Écran du bas ----
// Le jeu envoie à son panneau (dual-screen-panel.html) une description de la partie en JSON, et le panneau ne sait
// qu'afficher ces données. Le mod complète cette description juste avant l'envoi : la sélection sur tous les écrans, la
// question posée en duel, un dos de carte quand l'image n'est pas livrée avec le jeu, et un bouton utile à la place de
// « Copier l'état ». Le jeu garde le reste : deck, boutique, Cimetières, historique.
function bottomScreen({ api, options, active, screen, focused, inDuel, getQuestion, ready, press, nextPhase, tileButtons, pressTile }) {
  const KEYS = new Set("screen selected duelIdentity turn player lp enemyLp phase hand ownField enemyField enemyFacedown ownGrave enemyGrave activeEffects duelLog runKey character gold relics deck inventory inventoryTruncated minimum maximum extraLimit copyRules readOnlyDeck offers rewards lang labels".split(" "));
  const isSnapshot = (v) => !!v && typeof v === "object" && typeof v.screen === "string" && v.screen !== "unavailable" && Object.keys(v).every((key) => KEYS.has(key));
  const content = () => api.content?.() || {};
  const clean = (text) => String(text || "").replace(/[ \t\u00a0]+/g, " ").replace(/ ?\n ?/g, "\n").replace(/\n{3,}/g, "\n\n").trim();

  // Le jeu relit la sélection quand une page reçoit le focus ou change : lui signaler nos propres changements.
  const refresh = () => document.dispatchEvent(new Event("focusin"));

  // Traduire un texte du jeu : il le fait pour tout ce qui entre dans la page, alors on l'y pose et on relit.
  const known = new Map();
  let probe = null;
  function tr(text) {
    text = String(text || "");
    if (!text || /^en/i.test(root.lang || "en")) return text;
    const key = root.lang + "|" + text, hit = known.get(key);
    if (hit) return hit.textContent ?? hit;
    if (!probe?.isConnected) {
      probe = document.createElement("div");
      probe.setAttribute("aria-hidden", "true");
      probe.style.cssText = "position:fixed;left:-9999px;top:0;width:1px;height:1px;overflow:hidden";
      document.body.append(probe);
    }
    const line = document.createElement("div");
    line.textContent = text;
    probe.append(line);
    known.set(key, line); // lisible tout de suite, et traduit dès que le jeu y est passé
    setTimeout(refresh, 250);
    setTimeout(() => {
      known.set(key, line.textContent);
      line.remove();
      refresh();
    }, 1500);
    return text;
  }

  // Images : le panneau n'a que celles livrées avec le jeu. Une image absente (cartes d'Expanded) laissait un trou.
  const BACK = "/assets/card-back.jpg", pictures = new Map();
  function picture(path) {
    if (!path) return "";
    const src = path.replace(/^\//, "");
    if (!pictures.has(src)) {
      pictures.set(src, null);
      const test = new Image();
      test.onload = () => pictures.set(src, true);
      test.onerror = () => {
        pictures.set(src, false);
        refresh();
      };
      test.src = src;
    }
    return pictures.get(src) === false ? "" : "/" + src;
  }
  const withBack = (row) => {
    // Le panneau refuse les noms encodés (« Twin%20Banner.png ») que le jeu lui envoie pour les reliques.
    if (row?.art?.includes("%")) { try { row = { ...row, art: decodeURIComponent(row.art) }; } catch {} }
    if (!row?.id) return row;
    const art = picture(row.art);
    return art ? row : { ...row, art: BACK };
  };

  // ---- Ce qui est choisi en haut ----
  const catalog = { source: null, map: null };
  function card(id) {
    const cards = content().cards || {};
    if (!Array.isArray(cards)) return cards[id];
    if (catalog.source !== cards) Object.assign(catalog, { source: cards, map: new Map(cards.map((c) => [Number(c.id), c])) });
    return catalog.map.get(Number(id));
  }
  function cardRow(id) {
    const c = card(id);
    if (!c) return null;
    const monster = !!(c.data?.type & 1);
    return {
      id: Number(id), name: tr(c.name), type: tr(c.type), text: tr(c.desc), art: `/assets/cards/${id}.jpg`, count: 1,
      ...(monster ? { race: tr(c.race), attribute: tr(c.attribute), level: c.level, atk: c.atk, def: c.defense } : {}),
    };
  }
  const lines = (text) => text.split(/\n+|(?<=[.!])\s+(?=\S)/).reduce((out, part) => {
    const last = out.at(-1);
    const open = last !== undefined && ((last.match(/"/g) || []).length % 2 || (last.match(/[(«]/g) || []).length > (last.match(/[)»]/g) || []).length || /(?:^|[\s(])(?:\p{L}|max|min|no|ex)\.$/iu.test(last));
    if (open) out[out.length - 1] = last + " " + part;
    else if (part.trim()) out.push(part.trim().replace(/^●\s*/, ""));
    return out;
  }, []);
  const bullets = (text) => { const list = lines(text); return list.length > 1 ? list.map((line) => "• " + line).join("\n") : text; };
  function relicRow(id, el) {
    const row = content().artifacts?.[id];
    if (!row) return null;
    const info = content().artifactInfo?.[id] || {}, recipe = content().fusionMaterials?.[id], found = api.state?.()?.profile?.fused_relics || [];
    const name = (key) => tr(content().artifacts?.[key]?.[0] || key);
    let parts = info.parts;
    if (parts?.length !== 2 && /^cursed_/.test(id)) {
      const at = row[2].search(/\.\s+(?=[A-Z])/), but = row[2].indexOf(", but ");
      parts = but >= 0 ? [row[2].slice(0, but) + ".", row[2].slice(but + 6)] : at >= 0 ? [row[2].slice(0, at + 1), row[2].slice(at + 2)] : null;
    }
    const text = [parts?.length === 2 ? `✚ ${tr(parts[0])}\n\n▬ ${tr(parts[1])}` : bullets(tr(row[2]))];
    const tile = el?.closest?.(".legacy-relic");
    if (recipe && (tile || found.includes(id))) text.push(say("MATÉRIEL FUSION", "FUSION MATERIAL") + "\n" + recipe.pieces.map(name).join(" + "));
    const into = Object.entries(content().fusionMaterials || {}).filter(([, entry]) => entry?.pieces?.includes(id));
    if (into.length) text.push(say("MATÉRIEL FUSION POUR", "FUSION MATERIAL FOR") + "\n" + into.slice(0, 4).map(([key]) => (found.includes(key) ? name(key) : "???")).join(", "));
    const art = info.art == null ? "" : "/assets/relics/" + (/[.](png|svg|jpe?g|webp|gif)$/i.test(info.art) ? info.art : info.art + ".jpg");
    const use = clean(tile?.querySelector(".legacy-tag")?.textContent), deck = clean(tile?.querySelector(".legacy-relic-deck")?.textContent);
    return {
      name: tr(row[0]), type: parts?.length === 2 ? say("Relique obscure", "Shadow relic") : recipe ? say("Relique fusionnée", "Fused relic") : say("Relique", "Relic"),
      race: use, attribute: deck, text: text.join("\n\n"), art: picture(art), count: 1,
    };
  }
  // À la souris ou au doigt, la sélection est le dernier élément visé.
  let pointed = null;
  for (const type of ["pointerover", "pointerdown"])
    document.addEventListener(type, (event) => { pointed = event.target; }, { capture: true, passive: true });
  const target = () => (root.classList.contains("pad-active") ? focused() : pointed?.isConnected ? pointed : null);
  function chosen() {
    const el = target();
    if (!el) return null;
    const relic = el.closest("[data-ra-relic],[data-relic],[data-enemy-relic],[data-relic-pick],[data-fusion-piece],[data-do='collection-item'][data-id]");
    if (relic) {
      const d = relic.dataset, row = relicRow(d.raRelic || d.relic || d.enemyRelic || d.relicPick || d.fusionPiece || d.id, relic);
      if (row) return row;
    }
    const offer = screen() === "shop" && el.closest("[data-shop-item]"), sold = offer && api.state?.()?.run?.shop?.[Number(offer.dataset.shopItem)];
    if (sold?.kind === "artifact") return relicRow(sold.id, offer);
    const own = el.closest("[data-ra-card]");
    return own ? cardRow(own.dataset.raCard) : null;
  }
  // Le texte d'un élément, avec un retour à la ligne après chaque bloc.
  function textOf(node, skip = null) {
    const parts = [];
    const walk = (from) => {
      for (const child of from.childNodes) {
        if (child === skip) continue;
        if (child.nodeType === 3) { if (child.data.trim()) parts.push(child.data.trim()); }
        else if (child.nodeType === 1) { walk(child); if (/^(P|DIV|LI|SECTION|HEADER|H\d|BR|SMALL|STRONG|OUTPUT)$/.test(child.tagName)) parts.push("\n"); }
      }
    };
    walk(node);
    return clean(parts.join(" "));
  }
  // Une bulle du jeu (booster, malédiction...) : son texte, déjà traduit, part en bas.
  function bubble() {
    const tip = $$(".mouse-details,.route-relic-hover").find((el) => !el.hidden && el.textContent.trim());
    if (!tip) return null;
    const title = $("h2,h3,h4,b,strong", tip), name = clean(title?.textContent);
    if (!name) return null;
    const img = $("img", tip)?.getAttribute("src") || "";
    return { name, type: "", text: textOf(tip, title), art: /^\/?assets\//.test(img) ? picture(img) : "", count: 1 };
  }

  // ---- Duel : la question posée ----
  function asking(c) {
    const ask = inDuel() ? getQuestion() : null;
    if (!ask || ask.kind === "back") return null;
    const title = {
      react: $("#app .duel [data-reaction-forced]") ? say("EFFET OBLIGATOIRE", "MANDATORY EFFECT") : say("TU PEUX ACTIVER CETTE CARTE", "YOU CAN ACTIVATE THIS CARD"),
      yesno: say("OUI OU NON ?", "YES OR NO?"), options: say("FAIS UN CHOIX", "MAKE A CHOICE"), pick: say("CHOISIS UNE CARTE", "CHOOSE A CARD"),
    }[ask.kind];
    const copy = ask.box?.cloneNode(true);
    for (const el of copy?.querySelectorAll("button,[data-target],[data-response],img,svg,.thor-help") || []) el.remove();
    const prompt = copy ? textOf(copy).replace(/\n?\s*\b\d+ ?\/ ?\d+\b\s*$/, "").slice(0, 260) : "";
    const recent = (c.duelLog || []).slice(-2).map((entry) => clean(entry?.text)).filter(Boolean);
    const answers = ask.kind === "options" ? ask.list.map((el) => (el === focused() ? "▶ " : "• ") + clean(el.textContent)).filter((line) => line.length > 2) : [];
    return { ask, title, prompt, recent, answers, subject: subject(ask, c, copy) };
  }
  // De quoi parle la question : la carte visée, sinon celle (ou la relique) que nomme la fenêtre.
  function subject(ask, c, copy) {
    const el = focused(), id = ask.list.includes(el) && (el.dataset.code || el.dataset.preview || $("[data-code]", el)?.dataset.code);
    const seen = ["hand", "ownField", "enemyField", "ownGrave", "enemyGrave"].flatMap((key) => c[key] || []);
    if (id && Number(id)) {
      // Jamais une carte que l'écran du haut garde cachée : elle est connue du panneau, ou son nom est écrit dessous.
      const row = seen.find((x) => x.id === Number(id)) || cardRow(id);
      if (row && (seen.includes(row) || clean(el.textContent).includes(row.name))) return row;
      if (ask.kind === "pick") return null;
    }
    const name = clean(copy && $("h2,h3,h4,strong,b", copy)?.textContent);
    if (!name) return ask.kind === "react" ? c.selected : null;
    const relic = (api.state?.()?.run?.artifacts || []).find((key) => tr(content().artifacts?.[key]?.[0]) === name);
    return relic ? relicRow(relic) : seen.find((row) => row.name === name) || null;
  }

  // ---- Le bouton du bas : le jeu l'appelle « Copier l'état » et ne transmet que son appui. ----
  let sure = 0;
  const confirmEnd = () => performance.now() - sure < 3000;
  function action() {
    if (!options.bottom_button) return null;
    if (inDuel()) {
      const ask = getQuestion();
      if (ask?.kind === "pick" || ask?.kind === "options") {
        const done = ask.kind === "pick" && $$("button.duel-confirm", ask.box || document).find((el) => usable(el) && !el.disabled), el = focused();
        if (done) return { label: say("Valider", "Confirm"), run: () => ready() && done.click() };
        return ask.list.includes(el) ? { label: say("Choisir", "Choose"), run: () => ready() && el.click() } : null;
      }
      if (ask) return (ask.kind === "react" || ask.kind === "yesno") && ask.no && !ask.no.disabled
        ? { label: ask.kind === "react" ? say("Passer", "Pass") : say("Non", "No"), run: () => ready() && press(ask.no) } : null;
      const end = $('#app .duel .phases [data-phase="512"]');
      if (end && usable(end) && nextPhase())
        return { label: confirmEnd() ? say("Confirmer ?", "Confirm?") : say("Fin du tour", "End turn"), run: () => { if (confirmEnd()) { sure = 0; end.click(); } else { sure = performance.now(); setTimeout(refresh, 3100); } } };
      return null;
    }
    const tile = target()?.closest?.(".legacy-card,.legacy-relic");
    if (tile) {
      const own = tileButtons(tile), use = own.plus && !own.plus.disabled ? own.plus : own.minus;
      if (!use || use.disabled) return { label: say("Maximum atteint", "Maximum reached"), run: () => {} };
      return { label: use === own.plus ? (own.counter ? say("Ajouter", "Add") : say("Choisir", "Choose")) : say("Retirer", "Remove"), run: () => pressTile(use) };
    }
    if (screen() === "draft") {
      const pick = target()?.closest?.("[data-pick]");
      return pick ? { label: say("Ajouter / retirer", "Add / remove"), run: () => pick.click() } : null;
    }
    if (screen() === "shop") {
      const item = target()?.closest?.("[data-shop-item]");
      return item ? { label: say("Cocher", "Select"), run: () => item.click() } : null;
    }
    return null;
  }

  function complete(c) {
    const out = { ...c, lang: c.lang || (root.lang || "en").slice(0, 2), labels: { ...(c.labels || {}) } }, L = out.labels;
    for (const key of ["hand", "ownField", "enemyField", "ownGrave", "enemyGrave", "deck", "offers"])
      if (Array.isArray(out[key])) out[key] = out[key].map(withBack);
    const pick = options.bottom_follow ? chosen() || (c.selected && !/^(mod-page)$/.test(c.screen) ? c.selected : null) || bubble() : c.selected;
    out.selected = withBack(pick) || null;
    // Le prix, que notre fiche de relique n'a pas.
    if (out.selected && c.selected?.price != null && out.selected.price == null && out.selected.name === c.selected.name) out.selected = { ...out.selected, price: c.selected.price, currency: c.selected.currency };
    if (out.selected && !out.selected.id && /^(Relique|.*relic)/i.test(out.selected.type || "")) L["Card details"] = say("Relique", "Relic");
    const own = options.bottom_question ? asking(c) : null;
    if (own) {
      const recent = own.recent.length ? say("JUSTE AVANT", "JUST BEFORE") + "\n" + own.recent.join("\n") : "";
      // La fenêtre répète souvent l'effet : on ne l'écrit qu'une fois.
      const told = own.subject && clean(own.subject.text).replace(/[•✚▬]/g, "").slice(0, 40).trim(), same = told && own.prompt.replace(/\s+/g, " ").includes(told.replace(/\s+/g, " "));
      const head = own.subject ? "" : own.prompt.split("\n")[0].slice(0, 90);
      const body = [own.answers.join("\n"), own.subject?.text, same || own.ask.kind === "pick" ? "" : own.prompt.slice(head.length).trim(), recent].filter(Boolean).join("\n\n");
      L["Card details"] = (own.ask.kind === "pick" && own.prompt.split("\n")[0].slice(0, 70)) || own.title;
      out.selected = withBack({ ...(own.subject || { name: head || own.title, art: "", count: 1 }), text: body });
    }
    const button = action();
    if (button) L["Copy snapshot"] = button.label;
    // Les pages des mods n'ont pas de nom pour le panneau : il les affiche comme l'écran du deck, sous leur vrai titre.
    if (c.screen === "mod-page") {
      out.screen = "draft";
      L.Deck = clean($("#app .mod-page-screen h2")?.textContent) || L.Deck || "Deck";
      L["Open a deck, shop, or duel to get started."] = say("Choisis une carte ou une relique en haut.", "Pick a card or a relic on the main screen.");
    }
    return out;
  }

  const stringify = JSON.stringify;
  JSON.stringify = function (value, ...rest) {
    if (rest.length === 0 && isSnapshot(value) && active()) {
      try {
        return stringify(complete(value));
      } catch (error) {
        console.warn("[Mode Thor] écran du bas :", error);
      }
    }
    return stringify.call(JSON, value, ...rest);
  };

  // L'appui sur le bouton arrive par window.RogueDualScreen.openExport().
  let wrapped = null;
  function takeButton() {
    const game = window.RogueDualScreen;
    if (!game || game === wrapped) return;
    wrapped = {
      setActive: (on) => game.setActive(on), setMode: (mode) => game.setMode(mode), displaysChanged: () => game.displaysChanged(),
      openExport() {
        const button = action();
        if (button) button.run();
        else game.openExport();
        setTimeout(refresh, 60);
      },
      get active() { return game.active; },
    };
    window.RogueDualScreen = wrapped;
  }

  // La sélection peut changer sans que le jeu prévienne le panneau : on compare à chaque battement.
  let before = "", beforeEl = null;
  return () => {
    takeButton();
    const on = active();
    root.classList.toggle("thor-no-tips", on && options.hide_tips);
    if (!on) return;
    const el = target(), ask = inDuel() ? getQuestion()?.kind : "", key = ask + "|" + !!$(".mouse-details,.route-relic-hover:not([hidden])");
    if (el !== beforeEl || key !== before) {
      beforeEl = el;
      before = key;
      refresh();
    }
  };
}
