# Ignaris TCG Digital

The official digital client for **Ignaris TCG**: collect, build decks, play against AI or other people, and watch bots battle.

It is built on the rules engine and bots of the Ignaris playtester inside **Ignaris Card Studio**
(`affinity-card-automator`), and it shares the Studio's cards: stats, wording and spelling from The Ultimate Ignaris Master Sheet,
your card edits, and card images exported from the Studio.

Start with **[docs/AUDIT.md](docs/AUDIT.md)**: the repository audit, the architecture, the visual direction and the open rules questions.

## The desktop app

**Ignaris TCG Digital** is a Windows desktop app, installed like MTG Arena. Each push builds the installer on GitHub
(`.github/workflows/build-windows.yml`) and publishes it as the **Latest build** release: download
`IgnarisDigital-…-setup.exe` and run it. It is not code-signed yet, so if Windows SmartScreen appears, click More info → Run anyway.

What you can do in it now:

- **Player vs Bot** at Easy, Normal or Hard (the playtester's Greedy, Careful and Spike bots). The bots see only what a player
  at the table would see. You pick your deck, the opponent's deck (or a random starter) and who goes first.
  You play on the board: click a hand card to play it; in the Strike Phase, click your attackers and then a target. Every
  choice the rules give you (which Life Card, which card to take, responses and Counter Summons) comes up as a choice.
- **Bot vs Bot**: two decks, two bot levels, pause and resume, four speeds, restart, the action shown as it happens,
  and the full log.
- **Deck Builder and Collection**: all 124 cards with filters, live deck rules, import and export in the playtester's
  decklist format. Your decks are saved in `%APPDATA%\Ignaris Digital\decks.json` (the folder keeps the app's first name).
- **Play a Friend**: like Tabletop Simulator. Host a game and send the code, or type in a friend's code. The host's PC runs
  the match and a free Cloudflare tunnel connects the two players: no account, no server, no router settings. See
  **[docs/ONLINE.md](docs/ONLINE.md)**. Ranked play on a hosted server is built (`Dockerfile`) but switched off for now.

How it fits together: the window (`app/electron/main.ts`) starts the match server (`server/`, packaged with PyInstaller as
`ignaris-server.exe`, with the rules engine inside) on `127.0.0.1` and shows the app's screens (`app/src`, React). The server
runs every game, so solo, bot battles and later online play share one gameplay system, and the screens only ever see what
that seat may see.

### Running it from source

Needs Node 22 and Python 3.12.

```bash
cd app
npm install
npm run dev
```

`npm run dev` starts the match server from source, the screens with live reload, and the Electron window. Other scripts:
`npm run build` (typecheck and build), `npm run dist:win` (the Windows installer; run on Windows after building the server
with `pyinstaller build/ignaris-server.spec --distpath build/server-dist --workpath build/pyi-work --noconfirm`).

## The Android app

The same game on Android phones (64-bit, Android 7 or newer), landscape. The APK carries the match server and the Card
Studio rules engine (run on the phone by [Chaquopy](https://chaquo.com/chaquopy/)) and the same screens, so Player vs Bot,
Bot vs Bot, the collection and the deck builder work offline with exactly the PC app's rules. Joining a friend's game by
code works; hosting one still needs the PC app.

* Download: the **Latest Android build** release (`IgnarisDigital-android.apk`), rebuilt by
  `.github/workflows/build-android.yml` on every push. On the phone, open the APK and allow installing from your browser
  or files app when asked. Each new APK installs over the last and keeps your decks.
* Build it yourself: `cd app && npm ci && npx vite build`, `cd engine/playtester && python build_assets.py`, then
  `cd android && ./gradlew assembleRelease` (needs the Android SDK and JDK 17).
* On small screens the screens lay out 1180 pixels wide and scale to fit; drag cards with a finger.
* `android/debug.keystore` signs every build alike (password `android`, as any Android debug key). A Play Store
  release would need a private key instead.

## What's here

| Path | What |
|---|---|
| `app/` | The desktop app: Electron window (`electron/`), screens (`src/`: main menu, match setup, battlefield, deck builder, collection), and the packaging recipes (`build/`). |
| `server/ignaris_server/online.py` | Online play: profiles and rooms (Play a Friend), and matchmaking, ratings and history for a future hosted server. |
| `app/electron/host.ts` | Hosting a friend's game: a second game server on this PC plus a Cloudflare Quick Tunnel (`cloudflared`, fetched by `scripts/get-cloudflared.mjs`). |
| `Dockerfile` | The online server image (online play only, profiles on a `/data` volume). |
| `server/ignaris_server/app.py`, `match.py` | The match server: HTTP + server-sent events on 127.0.0.1. One match thread per game runs the engine; people answer the engine's choices, bots are paced for watching. |
| `prototypes/` | The Phase 2 UI prototypes (main menu, battlefield, deck builder) and the shared design system `ignaris.css`. Open `prototypes/index.html` in a browser. No build or server needed. |
| `server/ignaris_server/` | `engine.py` loads the Card Studio playtester and its card data, `view.py` builds what each seat may see, and `seat.py` lets a person or a remote player take a seat. |
| `server/tests/` | `test_seat.py`: full games through the seat protocol with no hidden-information leaks. `test_server.py`: full games over HTTP against every difficulty, and a bot battle with pause and resume (`IGNARIS_SERVER_EXE` runs it against the packaged server). `test_online.py`: two players over HTTP through matchmaking, a private room, a concession and a player who leaves, with ratings, and that neither ever receives the other's hidden cards. |
| `server/data/master_sheet.json` | Snapshot of The Ultimate Ignaris Master Sheet, used only on a computer without Card Studio. |
| `engine/playtester/` | The rules engine, effects and bots from Card Studio, shipped inside the client so it runs as its own app (see `engine/README.md`). |
| `engine-patches/` | The engine change the client needs (a person makes the choices the rules give a player; optional Sparr charging; Grimly fix), for the Card Studio playtester. |
| `tools/import_assets.py` | Builds `assets/catalog.json` from the Card Studio card list, takes card images from a Card Studio export (website scans stand in until then), and copies brand assets from `ignaristcg.com`. |
| `tools/demo_snapshot.py` | Captures a real mid-game position from the engine for the battlefield prototype. |
| `assets/` | Generated: card catalogue, card images, logos, key art, type emblems and fonts. |

## Setup

The rules engine ships in this repo. Only the brand-asset import needs the website repository next to this one:

```
ignaristcg.com/            (logos, key art, fonts)
ignaris-digital-client/    (this repo)
```

Rebuild the catalogue after adding cards in Card Studio, or after a new set. To use the Studio's card images, export the cards
from Card Studio's Export view as PNG (without bleed) and pass the folder:

```bash
python tools/import_assets.py --studio-images "path/to/export folder"
```

Run the tests:

```bash
python server/tests/test_seat.py
python server/tests/test_server.py
python server/tests/test_online.py
```

`IGNARIS_ENGINE` points at another playtester folder. `IGNARIS_DATA` points at another Card Studio data folder (the default is
`%APPDATA%\Ignaris Card Studio\playtester`, where the Studio saves `card_edits.json`). Without Card Studio, the client keeps its
own card folder (`IGNARIS_CLIENT_DATA`, default `%APPDATA%\Ignaris Digital\cards`) built from the master-sheet snapshot.

Fonts: Oswald and Instrument Sans are under the SIL Open Font License. Chinese Rocks comes from ignaristcg.com: check that its license covers app use.
