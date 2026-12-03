# Garbage Collectors — Tournament Guide

## What tournament mode does

Build a queue of up to 30 games using the manager dashboard (`/admin`). Every queued game stores its own:

- Name, mode (`ffa`, `2v2`, or `time_attack`), and time limit.
- 5–20 cell width and 5–20 cell height map, including walls and initial garbage.
- Four distinct starting coordinates (only participating slots are used).
- Tick rate (1–50), garbage regeneration interval, and cap (1–50).
- Participating **player numbers**, not names: select exactly two or all four for FFA / Time Attack, and exactly four for 2v2.
- For 2v2, the two player numbers on **Red**; the other two are **Blue**.

A tournament starts **only with four connected student bots** (not built-in random bots). Games start automatically in queue order, with a **30-second break after every game except the last**. The public website announces the next game, mode, participating players, time limit, and live intermission countdown. The manager can pause or resume play and the countdown, or cancel the tournament.

**The four students connect once.** Their WebSocket connections, player IDs, bot names and cumulative tournament points remain in place between games. Students not selected for a particular game stay connected and watch; their bot positions are `(-1, -1)` and their idle-tick counts do not rise. Time Attack runs the chosen bots sequentially in randomly shuffled order. For tournament Time Attack only, each bot has the configured per-run time limit and automatically times out if it cannot clear the garbage. There is no garbage respawn in Time Attack.

A transient disconnect can be recovered using the existing `resume_token`, preserving the player's original number. Do not reveal a student's resume token to another student.

## Set up on an iPad

1. Deploy the ZIP to the **existing** Render Web Service via GitHub. Keep `ADMIN_PASSWORD` configured privately in Render's Environment section.
2. Visit `https://garbage-collectors-aox7.onrender.com/admin` and log in.
3. **Before anyone connects**, set **Built-in random bots = 0** and save the normal settings. Otherwise the random bots may occupy player slots.
4. In the tournament organizer, choose a game name, FFA/2v2/Time Attack, game duration, and players. For 2v2 tick the two **Red** players; the other two will be blue.
5. Use the existing **map editor** to paint a map, select spawns or generate a new map, and adjust tick rate, garbage cap, and spawn interval.
6. Click **Add game from editor**. Repeat steps 4–6 for as many games as desired. Each entry stores an independent map and settings. **Load** and **Update selected game** let you revise an existing entry; **↑** and **↓** change the order.
7. Click **Save queue to server**. The manager can prepare the schedule before students arrive.
8. Students connect their code to `wss://garbage-collectors-aox7.onrender.com/play` using their chosen bot names. Their assigned numbers appear on the manager dashboard. When all four appear, select **Start tournament**.
9. The public game website has the regular leaderboard on the left of the board and **Tournament standings**, game schedule, and game results beside the board. Connected bots automatically receive each next game state.

> **Important:** The normal **Save settings and reset round** and **Reset round** controls belong to standalone games and disconnect clients. During a tournament, use the tournament controls and the **Save queue to server** button instead. Saving a tournament queue does not disconnect bots.

## Tournament points

| Contest | Winners | Losers / other ranks | Draw |
|---|---|---|---|
| 4-player FFA or Time Attack | 1st: 3, 2nd: 2, 3rd: 1, 4th: 0 | As ranked | Rank ties are broken using idle ticks and then player number |
| 1v1 FFA or Time Attack | 3 | 0 | 1 each |
| 2v2 | 3 **per member** of winning team | 0 **per member** of losing team | 1 **per member** on both teams |

FFA ranks by collected garbage (higher is better); idle ticks break four-player ties. For 1v1 an equal garbage count is a draw regardless of idle ticks. Time Attack ranks successful finishes by elapsed simulation ticks (lower is better); an unfinished attempt ranks behind a finished one, and two equal finish times (including two timeouts) draw in 1v1. In 2v2 team totals decide the winner.

The overall tournament table sorts by **total points**, then number of 3-point results, then cumulative collected garbage, then player number.

## WebSocket protocol for student clients

Join once:

```json
{"type":"join","role":"bot","name":"Explorer"}
```

On `welcome`, save your assigned `player_id`, `uid` and secret `resume_token` safely. Each `state` message contains (among other fields):

```json
{
  "type": "state",
  "tick": 235,
  "game_tick": 2,
  "game_id": 4,
  "running": true,
  "mode": "ffa",
  "width": 12,
  "height": 8,
  "players": [{"id": 1, "name": "Explorer", "x": 2, "y": 1, "score": 3}],
  "garbage": [[4, 4]],
  "tournament": {
    "phase": "playing",
    "game_number": 2,
    "total_games": 5,
    "intermission_seconds": 0,
    "selected_players": [1, 3],
    "standings": [{"player_id": 1, "name": "Explorer", "points": 3}]
  }
}
```

The shortened example omits many real fields. **`tick` never resets between tournament games; `game_tick` does.** The `game_id` changes when a new map starts: use it to clear any wall-learning memory if the board can change. Wall locations and the full map are **never included** in public student messages. The player may move once per server tick by sending:

```json
{"type":"move","direction":"up"}
```

Allowed directions are `up`, `down`, `left`, `right`, `none`. During an intermission or a game in which the bot is not selected, stay connected and wait; don't rejoin. In sequential Time Attack, the bot acts only when `active_turn` equals its `uid`. No movement is applied to a nonparticipating bot. Bots may occupy the same map square, but cannot cross walls.

The bundled `student_bot.py` and `BB.py` include compatibility changes for tournament games.

## Hosting caveats

- The free Render service can sleep or restart. The queue, scores, logins, and game state are currently **in memory** and will be lost on restart. For an official tournament, use an always-on deployment and persistent storage.
- Tourney participants must keep the bots' processes running; **the server preserves WebSocket connections but cannot keep a student's script running if their tablet suspends the app or closes the browser**. Use a cloud development environment such as Codespaces for long tournaments.
- The server manager is password protected via `ADMIN_PASSWORD`, but student bot slots are not individually authenticated. Use private resume tokens and supervise join order if player numbers matter.
