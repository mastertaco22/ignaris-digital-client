# Playing with friends

**Play a Friend** works like Tabletop Simulator. One player hosts and gets a code, sends it to a friend, and the friend
types it in. It is free: no account, no server to rent, no router settings.

## How it works

1. **Host a game.** Your PC runs the match. The app starts a second copy of its game server (online-only, reachable only
   from your PC) and opens a free, temporary [Cloudflare Quick Tunnel](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/)
   to it. The tunnel's random name (`fancy-moon-river-cat`) is the code. The app ships Cloudflare's `cloudflared` program
   for this.
2. **Join a friend.** Type the code in. The app connects to `https://<code>.trycloudflare.com`, which reaches the host's
   game server. If the host hasn't opened the game yet, the app keeps trying for two minutes.
3. **Play.** The host's game server deals the cards and runs the rules for both seats, and sends each player only what
   their seat may see. 90 seconds per decision (the safe choice is made when time runs out; three timeouts in a row
   forfeit), concession, and automatic reconnection.
4. **Play again.** The code stays the same until the host clicks Stop hosting or closes the app, so after a game both
   click Play again and the guest joins the same code.

## Limits

- **Friendly games only.** The host's PC runs the match, so a technical host could look at hidden cards. Play with people
  you trust. A fair ranked ladder needs a neutral server (below).
- **Cloudflare's free tunnels are a testing service** with no uptime guarantee, at most 200 requests in flight per
  tunnel, and no live streams. The app follows a friend's game by polling (asking for new events, waiting up to 20 s per
  ask), which the tunnel supports.
- **The code changes each time you host.**
- **A firewall or antivirus** can block `cloudflared`. The app then says it couldn't reach Cloudflare.

## Later: ranked play on a hosted server

The same program also runs as a public online server (`IGNARIS_PUBLIC=1`) with guest profiles, Elo-rated matchmaking,
private rooms, history and a leaderboard (`server/ignaris_server/online.py`, tested by `server/tests/test_online.py`).
The app doesn't show it for now. Turning it back on needs a hosted server:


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
