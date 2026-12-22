# Ignaris Digital

The official digital client for **Ignaris TCG**: collect, build decks, play against AI or other people, and watch bots battle.

It is built on the rules engine and bots of the Ignaris playtester inside **Ignaris Card Studio**
(`affinity-card-automator`), used unchanged, and it shares the Studio's card list, including your card edits.

Start with **[docs/AUDIT.md](docs/AUDIT.md)**: the repository audit, the architecture, the visual direction and the open rules questions.

## What's here (Phase 1 and 2)

| Path | What |
|---|---|
| `prototypes/` | The three UI prototypes (main menu, battlefield, deck builder) and the shared design system `ignaris.css`. Open `prototypes/index.html` in a browser. No build or server needed. |
| `server/ignaris_server/` | The start of the match server: `engine.py` loads the Card Studio playtester and its card data, `view.py` builds what each seat may see, and `seat.py` lets a person or a remote player take a seat. |
| `server/tests/test_seat.py` | Proof that full games run through the remote-seat protocol, with no hidden-information leaks. |
| `tools/import_assets.py` | Builds `assets/catalog.json` from the live Card Studio card list and copies official card images and brand assets from `ignaristcg.com`. |
| `tools/demo_snapshot.py` | Captures a real mid-game position from the engine for the battlefield prototype. |
| `assets/` | Generated: card catalogue, card images, logos, key art, type emblems and fonts. |

## Setup

Check out the sibling repositories next to this one:

```
affinity-card-automator/   (branch claude/relaxed-einstein-mdk22r: Card Studio and its playtester)
ignaristcg.com/            (official card images and brand assets)
ignaris-digital-client/    (this repo)
```

Rebuild the catalogue after adding cards in Card Studio, or after a new set:

```bash
python tools/import_assets.py
```

Run the engine integration test:

```bash
python server/tests/test_seat.py
```

`IGNARIS_ENGINE` points at another playtester folder. `IGNARIS_DATA` points at another Card Studio data folder (the default is
`%APPDATA%\Ignaris Card Studio\playtester`, where the Studio saves `card_edits.json`).

Fonts: Oswald and Instrument Sans are under the SIL Open Font License. Chinese Rocks comes from ignaristcg.com: check that its license covers app use.
