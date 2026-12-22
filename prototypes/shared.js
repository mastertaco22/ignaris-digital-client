// Shared helpers for the Ignaris Digital prototypes.
(() => {
  const CAT = window.IGNARIS_CATALOG || { sets: [], cards: [] };
  // Cards are looked up by printed name (master sheet spelling) or by the engine's name for them (rulesName)
  const byName = new Map();
  for (const c of CAT.cards) { byName.set((c.rulesName || c.name).toLowerCase(), c); byName.set(c.name.toLowerCase(), c); }
  const A = '../assets/';
  const TYPES = ['BEAST', 'WARRIOR', 'LORD', 'RUNE', 'SYMBIOTE', 'SPARR'];
  const ENTITY = ['BEAST', 'WARRIOR', 'LORD'];
  const RARITY_LIMIT = { COMMON: 3, PRIME: 3, GOLDEN: 2, ANCIENT: 1 };   // the playtester's decks.LIMIT

  const card = (name) => byName.get(String(name).toLowerCase());
  const img = (c, small) => (c && (small ? c.thumb : c.image) ? A + (small ? c.thumb : c.image) : null);
  const icon = (type) => `${A}icons/${String(type).toLowerCase()}.png`;
  const cap = (s) => String(s).charAt(0) + String(s).slice(1).toLowerCase();

  /** A card face: the official card image, or (for a card added in Card Studio without art yet) a framed card drawn from its data. */
  function face(c, small = true) {
    const el = document.createElement('div');
    el.className = `card t-${c.type}`;
    const src = img(c, small);
    if (src) { const i = new Image(); i.src = src; i.alt = c.name; i.draggable = false; i.loading = 'lazy'; el.append(i); }
    else {
      el.classList.add('card-drawn');
      el.innerHTML = `<div class="cd-top"><span class="hex ring"><span>${c.level ?? ''}</span></span><b>${c.name}</b><img src="${icon(c.type)}"></div>
        <div class="cd-art"></div><div class="cd-text">${c.effect || ''}</div>
        ${c.hp != null ? `<div class="cd-stats"><span>HP ${c.hp}</span><span>ATK ${c.atk}</span></div>` : ''}`;
    }
    return el;
  }

  /** Sparr shards drifting upward. */
  function shards(host, n = 40) {
    const box = document.createElement('div'); box.className = 'shards';
    for (let k = 0; k < n; k++) {
      const i = document.createElement('i');
      i.style.left = Math.random() * 100 + '%'; i.style.top = 40 + Math.random() * 70 + '%';
      i.style.setProperty('--d', 6 + Math.random() * 9 + 's'); i.style.setProperty('--delay', -Math.random() * 12 + 's');
      i.style.setProperty('--dx', (Math.random() * 120 - 60).toFixed(0) + 'px');
      const s = 1.5 + Math.random() * 3; i.style.width = i.style.height = s + 'px';
      box.append(i);
    }
    host.append(box);
  }

  window.IG = { CAT, card, img, icon, face, shards, cap, TYPES, ENTITY, RARITY_LIMIT, A };
})();
