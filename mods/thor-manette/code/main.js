// Mode Thor : commandes à la manette et double écran.
//
// Le jeu sait déjà jouer à la manette (src/platform/gamepad.js) : il déplace une sélection et rejoue les clics. Ce mod se
// place entre la manette et lui. navigator.getGamepads rend une copie de la manette où les boutons dont le rôle change sont
// retirés ; le mod les traite lui-même, ou les rend au jeu sous un autre numéro. Rien ne touche au moteur de duel.

const A = 0, B = 1, X = 2, Y = 3, L1 = 4, R1 = 5, L2 = 6, R2 = 7, SELECT = 8, START = 9, UP = 12, DOWN = 13, LEFT = 14, RIGHT = 15;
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
  const options = { buttons: true, swap: false, always_hide: false, help: true, prompts: true, keyboard: true, pages: true, ...(api.options || {}) };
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
    el.setAttribute("data-pad-hold", "");
    travel = { el, frames: 0 };
    return true;
  }
  function travelStep() {
    if (!travel) return false;
    const done = travel.el.hasAttribute("data-pad-focus") || !travel.el.isConnected || ++travel.frames > 14;
    if (done) {
      travel.el.removeAttribute("data-pad-hold");
      travel = null;
    }
    return !done;
  }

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

  // ---- Choix de l'adversaire : chaque ligne est un duel ; Start le lance depuis n'importe où sur la ligne. ----
  const opponentRow = () => focused()?.closest(".opponent") || $("#app .routes .opponent");
  const fightButton = () => $$('[data-do="start"]', opponentRow() || app()).find(usable);
  function jumpOpponent(way) {
    const list = $$("#app .routes .opponent"), at = list.indexOf(focused()?.closest(".opponent"));
    if (!list.length) return false;
    return goTo($$('[data-do="start"]', list[at < 0 ? 0 : (at + way + list.length) % list.length]).find(usable));
  }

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
    shop: () => ({
      [L1]: () => jumpShelf(-1),
      [R1]: () => jumpShelf(1),
      [Y]: () => tap(R1), // acheter
      [L2]: () => tap(L1), // relancer
      [R2]: () => tap(SELECT), // modifier le deck
      [SELECT]: settings,
    }),
    routes: () => ({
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
    if (!options.buttons || dialog()) return null;
    if (popButtons().length) return popScheme();
    if ($(".lesson-coach")) return null;
    if (options.pages && inModPage()) return pageScheme();
    const name = inDuel() ? "duel" : screen();
    return schemes[name]?.() || null;
  }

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
  const FIRST = { collection: ".scroll [data-inspect],[data-inspect]", draft: "[data-pick]" };
  let entered = "", fresh = false;
  function cardStart() {
    const name = screen();
    if (name !== entered) {
      entered = name;
      fresh = name in FIRST;
    }
    if (!fresh || travel || dialog() || $(".lesson-coach") || !root.classList.contains("pad-active")) return;
    const first = $$("#app :is(" + FIRST[name] + ")").find((el) => usable(el) && el.checkVisibility());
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
  function inList(way) {
    const from = focused(), dy = way[1], list = dy && scrollerOf(from);
    if (!list) return false;
    const room = dy > 0 ? list.scrollHeight - list.clientHeight - list.scrollTop : list.scrollTop;
    if (room < 4) return false;
    const all = $$(STOPS, list).filter((el) => usable(el) && !el.closest('[inert],[aria-hidden="true"]') && el.checkVisibility());
    const set = new Set(all), outer = all.filter((el) => {
      for (let up = el.parentElement; up && up !== list; up = up.parentElement) if (set.has(up)) return false;
      return true;
    });
    const mine = outer.find((el) => el === from || el.contains(from)) || from;
    const to = along(outer.filter((el) => el !== mine), mine, dy, (column ??= middle(from)));
    const edge = box(list);
    // Encore visible : le jeu s'en charge très bien.
    if (!to || (box(to).top >= edge.top && box(to).bottom <= edge.bottom)) return false;
    if (!goTo(to)) return false;
    to.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "instant" });
    return true;
  }
  // La sélection ne reste jamais hors de l'écran après un déplacement.
  function keepVisible() {
    const el = focused();
    if (!el || travel || performance.now() - repeatAt > 1500 || inDuel() || (screen() === "title" && !dialog())) return;
    const list = scrollerOf(el);
    if (!list) return;
    const a = box(el), b = box(list);
    if (a.height < b.height && (a.bottom > b.bottom + 2 || a.top < b.top - 2)) el.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "instant" });
  }
  const OWN_WAY = new Set(["title", "characters"]); // carrousel et galerie : le jeu s'en occupe entièrement
  function steerStep(way) {
    if ($(".lesson-coach")) return false;
    if (inDuel() && !dialog()) return duelMove(...way);
    if (options.pages && inModPage() && !dialog()) return pageMove(...way);
    if (OWN_WAY.has(screen()) && !dialog()) return false;
    return stepBack(way) || inList(way);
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
  let stamp = -1, cached = [], before = [], owned = new Set(), sending = null, settled = null;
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
    let now = scheme();
    if (writing && (!writing.isConnected || (focused() && focused() !== writing))) stopWriting();
    if (options.keyboard && writing) now = { ...now, [B]: stopWriting, [A]: () => {} };
    else if (options.keyboard && isText(focused())) now = { ...now, [A]: () => startWriting(focused()) };
    down.forEach((value, i) => {
      if (!value) {
        owned.delete(i);
        return;
      }
      if (before[i] || !now || !(i in now)) return;
      owned.add(i); // jusqu'à ce qu'il soit relâché, même si l'écran change
      if (awake) now[i]?.();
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
  const NAMES = { a: "A", b: "B", x: "X", y: "Y", lb: "L1", rb: "R1", lt: "L2", rt: "R2", start: "START", select: "SELECT", dpad: "✚" };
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
  const shopHelp = () => [
    ["a", say("Cocher", "Pick")], ["y", say("Acheter", "Buy")], ["x", say("Détails", "Details")],
    [["lb", "rb"], say("Changer de rayon", "Change shelf")], ["lt", say("Relancer", "Reroll")], ["rt", say("Mon deck", "My deck")],
    ["start", say("Duel suivant", "Next duel")], ["select", "Options"],
  ];
  const routesHelp = () => [
    ["a", say("Choisir", "Select")], ["b", say("Retour", "Back")], [["lb", "rb"], say("Adversaire", "Opponent")],
    ["start", say("Combattre", "Fight")], ["select", "Options"],
  ];
  // Ailleurs : l'aide du jeu, redessinée dans la même barre.
  function gameHelp() {
    const box = $$(".pad-legend.on").at(-1);
    if (!box) return [];
    return $$("span", box).map((span) => [
      $$("img", span).map((img) => img.src.match(/-([a-z]+)\.svg/)?.[1]).filter(Boolean),
      span.textContent.trim(),
    ]);
  }
  function help() {
    const on = options.help && root.classList.contains("pad-active") && !!$(".pad-legend.on");
    let entries = [];
    if (on) {
      const own = scheme() && { duel: duelHelp, shop: shopHelp, routes: routesHelp, "mod-page": pageHelp }[inDuel() ? "duel" : screen()];
      entries = own ? own() : gameHelp();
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
  root.classList.toggle("thor-ask", options.prompts);
  root.classList.toggle("thor-fr", fr());
  root.classList.toggle("thor-own-help", options.help);
  setInterval(() => {
    if (document.hidden) return;
    try {
      layout();
      if (options.buttons && root.classList.contains("pad-active")) keepVisible();
      help();
      askName();
    } catch (error) {
      console.warn("[Mode Thor]", error);
    }
  }, 120);
}
