# Ignaris Digital: Phase 1 audit, architecture and visual direction

## 1. What exists today

| Repository | What it is | Value for Ignaris Digital |
|---|---|---|
| `affinity-card-automator`, branch `claude/relaxed-einstein-mdk22r` | **Ignaris Card Studio** (Electron + React + TypeScript + Vite). Its `playtester/` folder holds the newest Ignaris playtester (Python). `main` holds only a README: this branch has not been merged. | **The foundation.** Rules engine, card effects, bots, deck rules, live card editing. |
| `ignaris-playtester` | The older standalone playtester (same engine, `app/` folder, pywebview window). | Superseded by the Card Studio copy (which adds `textfx.py`, `custom.py`, newer rulings). Not used. |
| `ignaristcg.com` | Astro rebuild of the website. | **Brand source:** official card scans for all 124 cards (FM + ES), logos, set logos, Sparr Core key art, creature art, playmats, rulebook pages, fonts, colour tokens. |

### The playtester engine (reused unchanged)

| File | Role | Lines |
|---|---|---|
| `engine.py` | Core rules: setup and mulligans, the turn (Resurge, Draw, Main, Strike, Discard), Sparr level and exerting, summon and revive, the 4-Entity field, weakness and Seals, combat, Life Cards and shattering, the Ancient loop, card-count invariant | 519 |
| `fx.py` | Every programmed card effect, Rune and Counter Summon window | 969 |
| `textfx.py`, `custom.py` | Effects played straight from card wording, and effects programmed on the user's PC (Card Studio's "Program with Claude") | 1,384 |
| `bots.py` | Random, Greedy, Careful, Planner and **Spike** (looks ahead in copies of the game with your hidden cards re-dealt, so it cannot peek) | 489 |
| `decks.py`, `decklib.py` | Deck legality (50 cards, 1 to 25 Sparr, Common 3 / Prime 3 / Golden 2 / Ancient 1, one Ancient), decklist parsing, saved decks | 202 |
| `cardlib.py`, `sheetsync.py` | Card list = built-in `cards.json` + `card_edits.json` from Card Studio, plus sync with the master Google Sheet | 465 |
| `balance.py`, `evolve.py`, `builder.py`, `sim.py`, `tests.py` | Meta Lab: balance reports, deck breeding, batch simulation, rules tests | 2,300 |

I checked that it runs here: `sim.py` played 20 Spike vs Careful games with no errors (about 2 s a game).

### The key finding: the engine can already be played by a person

`Game` never talks to a player directly. It asks each seat for decisions through six callbacks, the bot interface:
`mulligan`, `main(acts)`, `strike(acts)`, `discard`, `pick(kind, options)`, `respond(opts)` and `counter(opts)`.
The engine works out the legal options; the seat only chooses one.

So a person, local or online, is just another kind of seat. `server/ignaris_server/seat.py` (`RemoteSeat`) implements that
interface by sending each decision out as JSON (the legal options plus that seat's view of the table) and waiting for an option
index. **No engine change is needed for interactive play.** Proof, `server/tests/test_seat.py`: 60 complete games with seats
answering through the JSON round trip. Every decision type was exercised (1,459 main, 1,098 strike, 277 effect choices,
136 mulligans, 111 discards, 20 attack responses and 14 Counter Summons). The engine's card-count invariant held after every
game, and no decision ever contained the opponent's hand or a face-down Life Card.

### Card data is linked to Card Studio

`server/ignaris_server/engine.py` loads the playtester from the Card Studio checkout and points it at Card Studio's data folder
(`%APPDATA%\Ignaris Card Studio\playtester` on Windows). The client therefore uses exactly the cards the Studio uses: the built-in
list, your `card_edits.json`, cards on trial, and effects programmed on your PC. `refresh_cards()` picks up a Studio edit between
matches without a restart. We only read that folder, never write to it.
`tools/import_assets.py` builds the client catalogue from that live list and matches each card to its official image.
A card you add in the Studio before it has art is drawn from its data (`.card-drawn` in the design system).

## 2. Recommended architecture

```
 ┌───────────── Ignaris Digital (Electron + React + TS, the Card Studio stack) ─────────────┐
 │ Main menu · Battlefield · Deck builder · Collection · Bot battles · Lobby                  │
 │   renders views, animates the changes between them, sends option indices                 │
 └───────────────▲──────────────────────────────────────────────────▲─────────────────────────┘
                 │ WebSocket (JSON: decision + view + log)          │ same protocol
   ┌─────────────┴──────────────┐                     ┌─────────────┴──────────────────────────┐
   │ Local match server         │                     │ Online match server (hosted)            │
   │ (sidecar, like Card Studio │                     │ lobby · matchmaking · private rooms     │
   │  runs its playtester)      │                     │ with invite codes · results            │
   └─────────────┬──────────────┘                     └─────────────┬──────────────────────────┘
                 └──────────────────── ignaris_server ──────────────┘
                       MatchSession: Game in a thread, seats = RemoteSeat | Spike | Careful | Greedy
                       view.py: per-seat projection (hidden info never leaves the server)
                                         │ imports, unchanged
                       Card Studio playtester: engine · fx · textfx · custom · bots · decks
```

* **One rules implementation.** Solo vs AI, bot vs bot and online all run the playtester's `Game`. Only the seats differ: AI vs AI is two bots, solo is one `RemoteSeat` and one bot, online is two `RemoteSeat`s on different connections.
* **Server-authoritative.** The client never holds the game. It receives a filtered view and the legal options, and can only answer with an option index, so it cannot cheat or drift out of sync. Locally the server is a sidecar on localhost. Online it is the same code on a host.
* **Hidden information.** `view.py` hides the opponent's hand and deck order and every face-down Life Card (your own too, as in the physical game). Spike already re-deals unseen cards before it simulates; see question 5 for one small leak in the Greedy and Careful bots.
* **Why not port the engine to TypeScript:** that would fork the rules into two copies that drift apart. You asked that the playtester stay the source of truth, and it is the only engine your Card Studio edits and programmed effects reach.
* **Persistence.** Decks and profile live in local JSON in the app's data folder, and the deck format is the playtester's decklist text, so decks move freely between Studio, playtester and client. Online accounts and match history go in a small database on the server (Phase 7).
* **Expansions.** Add a set to the Card Studio list (or the master sheet) and its images to the site's `sets.json`, then re-run `tools/import_assets.py`. No client code changes.
* **Packaging.** Card Studio's CI already builds the playtester into a PyInstaller sidecar for Windows. The client reuses that recipe.

## 3. Visual direction (the three prototypes in `prototypes/`)

The interface is built from the physical product, not a generic TCG skin:

* **Type:** Chinese Rocks italic caps with the site's thick black comic outline and hard offset shadow for every title, Oswald for labels and Instrument Sans for text, the same three fonts as ignaristcg.com.
* **Colour:** a pitch-black ground lit by **Sparr**, the icy cyan crystal energy of the Sparr Core key art. Card types keep their frame colours (Beast red, Warrior blue, Lord purple, Rune teal, Symbiote green) and rarities keep the guide's (Common white, Prime cyan, Golden gold, Ancient green).
* **Iconography:** the real type emblems, cut from the card scans; hexagon level badges like the cards; Sparr diamonds for Life Cards; comic speed-line bursts; and torn brush edges from the site.
* **Cards:** shown exactly as printed (official scans, original proportions). Live values (ATK and HP after Symbiotes, weakened HP) appear as chips beneath a card and never over its art. **Exerted cards turn sideways**, as at the table.
* **Battlefield = the official playmat:** Field, four Life Cards, Charge Zone with a big Sparr Level hex (as in the rulebook), Deck and Graveyard, with the same zone outlines and labels. Each player's half carries their own playmat art. The phase track uses the rulebook's five phases.

| Prototype | What works in it |
|---|---|
| `main-menu.html` | Animated Sparr Core key art, parallax, Sparr particles, the five modes, profile, settings, active deck, featured Echospawn set |
| `battlefield.html` | A **real engine position** (turn 12 of a Careful vs Spike game, captured with `tools/demo_snapshot.py`, which also records the legal actions the engine offered at that moment). Hover any card to inspect it with live stats. *End Main Phase* moves to Strike: choose attackers, aim at a Life Card, read the battle preview, then attack: lunge, impact, counter-attack losses, crystal shatter, Victory. `?watch` shows the Bot Battle layout with playback controls and a replay of the engine's log. |
| `deck-builder.html` | All 124 cards, search across names and effects, filters by type, rarity, level and set, 6 sorts, click to add and right-click to remove, copy pips, the playtester's deck rules checked live, composition bar, level curve, decklist grouped by type, 3 starter decks built by the engine, import and export in the playtester's decklist format, saved locally. `#collection` is the collection view. |

Open the files directly in a browser (no server needed). Screenshots are in `docs/screenshots/`.

## 4. Inconsistencies and questions (nothing below has been changed)

1. **Which repository is canonical?** The newest playtester is on the **unmerged** Card Studio branch `claude/relaxed-einstein-mdk22r` (`main` is empty), and an older copy lives in `ignaris-playtester`. I am treating the Card Studio branch as the source of truth. Should it be merged to `main`?
2. **Printed wording vs engine wording.** The card scans show older text for cards whose rules were later reworded in the master sheet. Example: printed Wendimort replaces the Life Card with "the top card of your deck", while the engine (and the sheet) uses "an unexerted charged Sparr card". Others reworded in the engine's history: Paralysis, Reflect, Watunga, Groak, Ignar and Amalgamation. The client plays the engine's rules. Should the card display also show the current wording when it differs from the print?
3. **Name spellings.** The engine and the website spell 3 cards differently: Keligrin / **Kelegrin**, Geckune / **Gekune**, Rotblok / **Rotsblok**. Keligrin's own effect text says "Kelegrin". The importer maps them for now. Which spellings are correct?
4. **Charging Sparr.** The guide says you *may* charge as many Sparr as you have, but the engine charges every Sparr in hand automatically. For a person playing, is charging optional (for example, holding Sparr back), or should it stay automatic?
5. **Choices the engine makes for the player.** For bots these are fine, but a person should choose: Flick as a Counter Summon (the engine bounces the highest-ATK attacker), Swap (it brings in the highest-HP Entity), Reflect (it picks the new target), and Vertunos (it picks a random Life Card, including face-up ones). The fix routes each through the engine's existing `g.pick()`, which leaves the bots' choices unchanged. It would be a small change in the Card Studio playtester. May I make it?
6. **One bot peeks.** The Greedy and Careful bots score Grimly's ability by looking at the levels of the cards in the opponent's hand (`bots.py`, `ab_score`, `grimly`). Spike does not peek. May I fix this, also in the Card Studio playtester?
7. **Card images.** The website scans carry a large "IGNARIS TRADING CARD GAME" watermark across the art. For the game we need clean exports: Card Studio can export print PNGs. Where is the Studio project folder, or can you export the set without the watermark?
8. **Card back.** There is no card-back file in the repositories, so the prototypes recreate it from the rulebook pages. Please send the official card back.

## 5. Next steps (Phase 3, Core Integration)

1. `MatchSession` plus a WebSocket server around the engine and `RemoteSeat`; local sidecar start-up as in Card Studio.
2. Scaffold the Electron + React app from the prototypes' design system (`prototypes/ignaris.css` becomes the theme).
3. A card component and board renderer driven by `view.py` JSON; animations from the differences between consecutive views plus the engine log.
4. Solo vs AI end to end (Spike, Careful and Greedy as difficulty levels), then bot battles with the same board (Phases 4 and 5).
