# The Ignaris rules engine, inside Ignaris Digital

`playtester/` is the rules engine, effects and bots from **Ignaris Card Studio** (`affinity-card-automator`, folder
`playtester/`), copied in so that Ignaris Digital installs and runs as its own desktop app, without Card Studio.
It is the same engine as the Studio's: the client does not have rules of its own.

Copied from Card Studio branch `claude/relaxed-einstein-mdk22r` at `45c21be`, plus one change for the client
(`../engine-patches/0001-...patch`): a person makes the choices the rules give a player, charging Sparr is optional for a
person, and the Grimly bot no longer looks at the opponent's hand. Bot games play exactly as in the Studio.

When the Studio's engine changes, copy the folder again (and re-apply the patch until it is part of the Studio).
Card data is not frozen here: with Card Studio installed, the client reads the Studio's current cards and edits.
