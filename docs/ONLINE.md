# Online play

Online matches are played on an **Ignaris online server**. It is the same match server the desktop app runs for solo play
and bot battles, started in online-only mode. It deals the cards, runs the rules engine for both players, and sends each
player only what their seat may see. Players send nothing but the index of one of the options the engine offered them, so a
modified client can't make an illegal move or see hidden cards.

## What players get

- **Profile:** a guest profile with a name and number tag (`Name#1234`). The app keeps the profile's secret token; the
  server stores only a hash of it. There is no password, so the profile lives on that PC.
- **Ranked match:** matchmaking pairs players near each other's rating. The search widens the longer you wait. The
  rating is Elo, starting at 1000 (K = 32).
- **Play a friend:** create a private room and send the 6-character code. Friendly matches don't change ratings.
- **Lobby:** your rating, win/loss record, last 30 matches, a leaderboard, and how many players are online, searching
  and playing.
- **During a match:** 90 seconds per decision. When the time runs out, the server makes the safe choice for you (end the
  phase, pass, keep the hand). Three timeouts in a row forfeit the match, which covers a player who leaves. You can concede
  at any time. If the connection drops, the app reconnects on its own, and you can return to a match in progress from the
  lobby.

## Hosting the server

The repository's `Dockerfile` builds the server image: the rules engine and server only, nothing else.

```bash
docker build -t ignaris-online .
docker run -p 8080:8080 -v ignaris-data:/data ignaris-online
```

- **Persistent storage:** profiles, ratings and history are one file, `/data/profiles.json`. Mount a persistent volume
  at `/data`, or profiles are lost when the server restarts.
- **HTTPS:** serve it over HTTPS. Most hosts terminate TLS for you; on your own server, put it behind a reverse proxy.
- **Settings:** `PORT` (default 8080). `IGNARIS_MAX_MATCHES` caps simultaneous matches (default 200). Matches are kept in
  memory, so a restart ends the matches in progress.
- **Where:** any host that builds from a Dockerfile and offers a persistent volume works, such as Fly.io (with a volume),
  Railway, or a small VPS. A host without persistent disk would reset everyone's profile on each deploy.

Then set the repository variable **`IGNARIS_ONLINE_URL`** (Settings → Secrets and variables → Actions → Variables) to the
server's `https://` address. The next installer build connects to it by default. Players can also enter any server
address in Play Online → Server.

## Trying it without a host

Every copy of the desktop app's own server also answers online play on `127.0.0.1`, for this PC only. To try it, open
Play Online → Server → **This computer (testing)**, then connect a second player to the same address (from source:
`npm run dev`, and a browser window on the address the app uses).

## Limits of this first version

- Guest profiles only: no sign-in, so a profile can't move between PCs yet.
- One server process keeps the queue, rooms and matches in memory: fine for a community, not for thousands at once.
- No spectating, chat or friends list yet.
