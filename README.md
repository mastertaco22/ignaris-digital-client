# Ignaris Digital

The official digital client for **Ignaris TCG**: collect, build decks, play against AI or other people, and watch bots battle.

It is built on the rules engine and bots of the Ignaris playtester inside **Ignaris Card Studio**
(`affinity-card-automator`), and it shares the Studio's cards: stats, wording and spelling from The Ultimate Ignaris Master Sheet,
your card edits, and card images exported from the Studio.

Start with **[docs/AUDIT.md](docs/AUDIT.md)**: the repository audit, the architecture, the visual direction and the open rules questions.

## What's here (Phase 1 and 2)

| Path | What |
|---|---|
| `prototypes/` | The three UI prototypes (main menu, battlefield, deck builder) and the shared design system `ignaris.css`. Open `prototypes/index.html` in a browser. No build or server needed. |
| `server/ignaris_server/` | The start of the match server: `engine.py` loads the Card Studio playtester and its card data, `view.py` builds what each seat may see, and `seat.py` lets a person or a remote player take a seat. |
| `server/tests/test_seat.py` | Proof that full games run through the remote-seat protocol, with no hidden-information leaks. |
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

Run the engine integration test:

```bash
python server/tests/test_seat.py
```

`IGNARIS_ENGINE` points at another playtester folder. `IGNARIS_DATA` points at another Card Studio data folder (the default is
`%APPDATA%\Ignaris Card Studio\playtester`, where the Studio saves `card_edits.json`). Without Card Studio, the client keeps its
own card folder (`IGNARIS_CLIENT_DATA`, default `%APPDATA%\Ignaris Digital\cards`) built from the master-sheet snapshot.

Fonts: Oswald and Instrument Sans are under the SIL Open Font License. Chinese Rocks comes from ignaristcg.com: check that its license covers app use.
