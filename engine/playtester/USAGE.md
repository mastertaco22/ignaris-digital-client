# Using Ignaris Playtester

## Importing decklists
On the home screen, paste a 50-card list into a player's "decklist" box (one card per line: `3 Vectunia`, `3x Vectunia`, or `Vectunia x3`; include Sparr, e.g. `14 Sparr`). Card names match cards.json, not case-sensitive. Give it a name and it appears in the matchup table. Leave blank for random decks. Lists over the rarity limits run anyway but show a warning.

## Dominant cards
In Results, the "Dominant cards" section lists cards that win clearly more than 50% in the run, in most batches, and from both seats. Tick cards and press "Test selected for brokenness": each card is added (up to its rarity limit) to a deck that plays the identical deck without it, and you get a verdict (Broken / Very strong / Strong / Balanced / Weak).

## Meta Lab (fourth tab)
- **Card tester and balance report**: tests every card the way a player would use it.
  - **Every card**: for each card in turn, the computer builds a deck around it and tunes it, then plays that deck against the identical deck without the card, so any difference comes from the card. It also tests the card together with its best partner in that deck. When every card is done you get the balance report.
  - **How a deck is built around a card**: it starts from the card at full copies plus its partners: cards that name it, search cards that can fetch it (or that it fetches), cards of its type and cards whose text cares about its type. It fills the rest with the strongest cards that fit, by learned rating. It then improves the deck over several rounds (keeping the card locked in) by playing against a set of strong opponent decks bred at the start of the run. Nothing is saved: the decks exist only for the test, and each card's deck is shown in its details.
  - **"Without" the card**: every copy is swapped for a solid card of the same kind (and type) by learned rating, which is what a player would play instead.
  - **The report**: for each card, a tier (Broken, Overpowered, Strong, Balanced, Weak), a power score (50 = average), the evidence behind it and an abuse-risk note. The evidence:
    - the with-vs-without result, both in the card's own deck and in random decks (the main signals). A tuned deck is already full of strong cards, so one card usually changes less there: a card that only dominates average decks matters for casual play, one that shines in its own deck matters for tournaments. The tier is the more severe of the two;
    - card advantage per play (repeatable sources count for more);
    - what search cards can fetch, how much of the pool that is, and what the bots actually fetched;
    - stats per level against a baseline fitted on the vanilla Entities, and effects that skip the Sparr curve;
    - win rates in the opening hand, when drawn and when played, from a field of random decks;
    - combos with the best partner;
    - how often the card was chosen for decks built around other cards (an auto-include shows up everywhere).

    It also covers the whole game: first-player advantage, game length, how often the leader goes on to win (snowball), games lost before the loser made a play, and stalled games. A loop guard stops runaway games and turns and records them.
  - **Choose cards**: tests only the cards you pick, one at a time or together as a combo (one deck built around all of them). Spike can be used here: decks are built with Careful, then the final games use Spike.
  - **Effort**: Quick, Standard or Deep (more games and a longer deck search). Decks are built on all but one CPU core at once. On a 4-core computer with Careful, every card takes about 8 minutes on Quick, 15 on Standard and 35 on Deep (less with more cores). The page shows an estimate for your machine.
  - **The bots learn from it.** Each card's rating is saved (card_power.json, next to your results) and the bots add it to how they value cards: what to fetch with search effects, which hands to keep, what to summon or revive first, and what to discard, and what goes into the decks built for tests. "Forget them" resets this.
  - From the command line: `python app/balance.py --effort quick` prints a text summary (`--out report.json` saves everything).
- **Deck tester**: paste one decklist. The computer breeds the strongest decks it can find to beat it, then plays your deck many times against those counters and a field of random decks. You get a verdict (Broken, Very strong, Strong, Balanced or Weak), your matchups, what the counters run, how each of your cards performs, and loophole warnings. "Play it in Set up" loads your deck and a counter so you can watch them play.
- **Deck builder**: breeds the strongest legal decks it can, then checks them against random decks and each other, and for crashes, stalls and very fast wins. "Use as Player 1" loads a deck into Set up.
A yellow bar under the tabs shows progress for long jobs and has a Stop button. Results are saved in lab.json beside the app.

## Cards (fifth tab)
Add new cards, change stats or wording, or take cards out of the game. Changes apply straight away to every test (no restart, no rebuild).
- **Linked Google Sheet**: the box at the top links the tab to The Ultimate Ignaris Master Sheet (already filled in; paste another link to use a different sheet). Change a stat or wording in the sheet, click **Check for changes** to see what differs (new cards, changed fields old → new, cards taken out, rows that could not be read), then **Apply**. Tick **Sync automatically when the app starts** to skip the clicks. Details:
  - The sheet must be shared as *Anyone with the link can view* (Share → General access). The app needs internet for this; everything else works offline.
  - Every tab with a NAME column is read, so a new tab for a new set is picked up by itself. Columns are found by header: NAME, TYPE, RARITY (or RARITY colors), LEVEL, SUMMON, GRAVEYARD COST, SEALS, HP, HP (WEAK), ATK, CARD EFFECT; others are ignored. "N/A" and "[No Effect]" count as blank. The set code comes from the tab name ("Set#1: Fierce Mutations" → FM).
  - Names are matched ignoring capitals, and a near spelling of a card of the same type (Kelegrin / Keligrin) counts as the same card, so its programmed effect keeps working.
  - The sheet becomes the card list: applying it replaces changes made by hand in this tab. A sheet with fewer than half the built-in cards is refused, in case a tab was deleted by mistake.
  - Wording differences that are only capitals, spacing, curly quotes or a final full stop do not mark a card as "needs programming".
- **Where changes go**: `card_edits.json` beside the app. Only your changes are saved, on top of the card list built into the app, so a newer version of the app keeps them. A change that a newer version already contains stops counting as a change.
- **What works straight away**: names, sets, types, rarity, levels, costs, Seals, ATK and HP, removing cards, and Symbiote bonuses written in the standard wording ("Mutated Entity gains 200 ATK.", "Add 2 Beast Phantom Seals to an Entity.", "...takes 300 less ATK when weakened.", "...stays on the field with 100 HP.").
- **What needs programming**: an Entity or Rune effect is rules code. A new card's effect, or a reworded effect, is marked "Needs programming". Until it is programmed, the Entity plays with its stats only and the Rune cannot be played. "Copy a programming request" writes the request for you: paste it to Claude together with your `card_edits.json` (Download my changes). The effects get programmed, the cards are added to the built-in list, and the new exe is built automatically.
- **Importing a new set**: paste rows from your spreadsheet (with a header row: Name, Set, Type, Rarity, Level, Summon, GY Cost, Seals, HP, Weak HP, ATK, Effect) or JSON. Cards with an existing name are updated.
- **Downloads**: the full card list as CSV or JSON, or just your changes.

## Bots
Spike (default) plays to win as fast as possible: before every move it tries the promising options in copies of the game (with your hidden cards re-dealt at random three times, so it cannot peek), plays out its own turn and your reply, and picks the line that leaves it closest to taking your last Life Card. It knows the main combo lines (Flick the lone defender, Reflect an attack into a Life Card, Conjure back the best card, loop Gogi for Sparr). It takes about 1-2 seconds per game, so use 100-300 games.
Careful keeps a defender back instead of attacking with everything, so games last about twice as long and defensive cards like Flick, Reflect and Paralysis matter more. Greedy attacks with everything. Random plays randomly (useful only as a sanity check).

## House rule test
Set up > Advanced settings has a checkbox that stops Entities attacking on the turn they are summoned, so you can compare balance with and without it.
