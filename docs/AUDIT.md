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
index. Proof, `server/tests/test_seat.py`: 60 complete games with seats answering through the JSON round trip, every decision type
exercised, the engine's card-count invariant held after every game, and no decision ever contained the opponent's hand or a
face-down Life Card.

Ignaris Digital is its own desktop app: the engine ships inside it (`engine/playtester/`, copied from Card Studio), so it installs
and plays without Card Studio. One small engine change was needed (answers 4 to 6 below), so that a person makes the choices the
rules give a player. It is applied to the client's copy and also kept as `engine-patches/0001-...patch`, should you later want
Card Studio's playtester to have it too. Card Studio itself is untouched.

### Card data is linked to Card Studio and The Ultimate Ignaris Master Sheet

`server/ignaris_server/engine.py` loads the playtester from the Card Studio checkout and points it at Card Studio's data folder
(`%APPDATA%\Ignaris Card Studio\playtester` on Windows). The client therefore uses exactly the cards the Studio uses: its cards as
synced from the master sheet (`card_edits.json`), cards on trial, and effects programmed on your PC. `refresh_cards()` picks up a
Studio edit between matches without a restart. We only read that folder, never write to it.

On a computer without Card Studio, the client applies its own snapshot of the master sheet (`server/data/master_sheet.json`, read on
2026-12-22) with the Studio's own sheet-sync code, into a folder of its own. Either way the stats and wording are the sheet's.

**Names are printed with the master sheet's spelling** (Kelegrin, Gekune, Rotsblok, Dispel). The Studio's sync deliberately keeps
its internal names for these (Keligrin, Geckune, Rotblok, Dispell) so their programmed effects stay attached, so the server
translates every name it sends (`printed()`, `printed_text()`; `rulesName` is the engine's name). Decklists in either spelling work.

I compared the whole sheet with the engine using the Studio's own code: all 123 cards match by name, and **every current
wording is already played correctly**: 79 programmed, 20 Symbiotes read from their wording, 24 with no effect. The sheet differs
from the playtester's built-in list in 59 places (wording updates, plus Grackle ATK 220, Vorlakk ATK 280 and Entaloon now Prime).
A Studio that has synced already has these; the client's snapshot has them too.

**Card images come from Card Studio.** Its Export view writes print PNGs (default file names `{Set}_{Number}_{Name}.png`);
`python tools/import_assets.py --studio-images <export folder>` matches each to its card and converts it to 750x1050 and 360px
WebP in `assets/cards/studio/`. Until that export is added, the website scans stand in, marked `imageSource: "website-standin"` in
`assets/catalog.json`. Phase 3 can go one step further: the Studio's renderer (`src/render/renderCard.ts`) needs only file reads
from its platform layer, so the Electron client can render cards live from your Studio project (found through the Studio's
`recent.json`) and pick up art changes without an export.

**The card back** is the official one you sent (`assets/brand/card-back.webp`).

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

## 4. Inconsistencies and questions: your answers and what was done

1. **Canonical repository:** Card Studio (`affinity-card-automator`); the old `ignaris-playtester` is discontinued. The Studio code
   is still only on branch `claude/relaxed-einstein-mdk22r` (`main` holds a README), which the client uses.
2. **Wording and 3. spelling:** taken from Card Studio and The Ultimate Ignaris Master Sheet, as described above.
4. **Charging Sparr is optional (but highly recommended).** A person's seat can now charge one Sparr at a time
   (`('charge', i)` in the Main Phase, "Charge a Sparr card" in the client) when `manual_charge` is on. The client default stays
   automatic. Bots always charge everything, as before.
5. **The player picks, not random.** New `Game.choose()` in the engine: a person picks which face-down Life Card an attack hits,
   which attacker Flick returns, which hand Entity Swap brings in, where Reflect redirects (another Entity, or which face-down Life
   Card), which Life Card Vertunos switches, and which Life Card Wendimort and Furyko reveal. Bots keep the engine's own choice:
   120 seeded games of every bot pairing gave identical results and logs before and after.
6. **Grimly peek fixed.** GreedyBot (and Careful, which inherits it) now scores Grimly from the opponent's hand size, which is
   public, instead of the levels of the cards in it.
7. **Card images from Card Studio:** see above (Studio export import now; live rendering in Phase 3).
8. **Card back:** installed.

Tests: the Studio's `tests.py` passes (65 checks, including a new check 65 for all of the above), and `server/tests/test_seat.py`
passes with charging and the new choices.

## 5. Progress

Phases 3 to 6 are built as a first playable desktop app (`app/`), installed on Windows from the **Latest build** release:

1. **Match server** (`server/ignaris_server/match.py`, `app.py`): HTTP and server-sent events on 127.0.0.1 in place of a
   WebSocket. Server-sent events need no extra library in the packaged server, and the same messages carry over to online
   play. One thread per match runs `engine.Game.play()`. A person's seat waits for answers to the engine's own choices; bot
   seats are paced so each action can be shown, with pause, resume and four speeds. The server starts like the Studio's
   sidecar (it prints `IGNARIS_PORT <port>`).
2. **Desktop app**: Electron and React. `prototypes/ignaris.css` is the theme, and each prototype page became a screen.
   The battlefield draws only what the server sends for your seat (`view.py`). Clicks on the board map onto the engine's
   options: a hand card, attackers then a target, a Symbiote then the Entity to mutate. Anything else the rules let you
   choose comes up as a choice with card pictures.
3. **Solo vs AI** (Easy = Greedy, Normal = Careful, Hard = Spike) and **Watch Bots Battle** run through the same match
   server and engine: one gameplay system.
4. **Deck Builder and Collection** use the engine's deck rules. Decks are saved in the player's profile folder.
5. **Packaging**: the server and engine become `ignaris-server.exe` (PyInstaller, `app/build/ignaris-server.spec`), and
   electron-builder makes the NSIS installer. CI runs the engine's 65 rule checks, the seat and server tests, and the server
   tests again against the packaged server before it builds the installer.

6. **Online play (Phase 7)**: `Match(mode='online')` seats two people, and each player's message stream carries only their
   own seat's view and decisions. Guest profiles, ranked matchmaking (Elo), private rooms with invite codes, a lobby with
   history and a leaderboard, 90-second decisions with a safe default and forfeit after three timeouts, concession,
   reconnection. The online server is the same program in online-only mode, packaged as a container image (`Dockerfile`).
   See `docs/ONLINE.md`.
7. **Play a Friend**: for now, online play is host-and-share-a-code. The host's PC runs the game server and a free
   Cloudflare Quick Tunnel gives it an address; the tunnel's name is the code. Ranked matchmaking is switched off until
   there is a hosted server.

Next:

- **Online, step 2**: a hosted server for ranked play, sign-in so a profile can move between PCs, a friends list, spectating.
- **Polish (Phase 8)**: card images rendered by Card Studio in place of the website stand-ins, more animation (attacks,
  shatters, Symbiote mutation), sound, and code signing for the installer.
