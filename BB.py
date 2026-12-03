"""BB: map-learning multi-target garbage collector for Garbage Collectors v4.

Install: pip install 'websockets>=14,<17'
Run:     python BB.py wss://garbage-collectors-aox7.onrender.com/play "BB"

The server never reveals walls. BB maintains an explicit map of FREE, WALL and
UNKNOWN squares based on observations, and keeps it during brief reconnects.
It confirms failed moves before declaring a wall, preferring familiar safe
routes when multiple options are available. It plans a multi-target tour by
nearest-neighbor with 2-opt improvements. A new competition round resets the
learned map because the teacher may have edited the walls.
"""

from __future__ import annotations

import asyncio
from collections import deque
import json
import heapq
from pathlib import Path
import sys
from typing import Optional

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

Point = tuple[int, int]
DIRECTIONS: dict[str, Point] = {
    'up': (0, -1), 'down': (0, 1), 'left': (-1, 0), 'right': (1, 0)
}
DELTA_TO_DIRECTION = {delta: name for name, delta in DIRECTIONS.items()}
SERVER_URL = 'wss://garbage-collectors-aox7.onrender.com/play'
INF = 1000000


class CollectorBot:
    """A multi-target route planner with incremental obstacle discovery."""

    def __init__(self) -> None:
        self.game_id = None
        self.reset_map(20, 20)

    def reset_map(self, width: int, height: int) -> None:
        self.width, self.height = width, height
        self.blocked: set[Point] = set()
        self.known_free: set[Point] = set()
        self.failed_moves: dict[Point, int] = {}
        self.retry: Optional[tuple[Point, Point, str]] = None
        self.world_version = 0
        self.previous_attempt: Optional[tuple[int, Point, Point, str]] = None
        self.last_tick: Optional[int] = None
        self.last_position: Optional[Point] = None
        self.route: list[Point] = []
        self.route_signature: Optional[frozenset[Point]] = None
        self.route_walls: Optional[frozenset[Point]] = None

    def inside(self, cell: Point) -> bool:
        return 0 <= cell[0] < self.width and 0 <= cell[1] < self.height

    def neighbors(self, point: Point):
        for direction, (dx, dy) in DIRECTIONS.items():
            cell = (point[0] + dx, point[1] + dy)
            if self.inside(cell) and cell not in self.blocked:
                yield cell, direction

    def mark_free(self, cell: Point) -> bool:
        """Record confirmed traversable terrain; it cannot be a wall."""
        if not self.inside(cell):
            return False
        changed = cell not in self.known_free or cell in self.blocked
        self.known_free.add(cell)
        self.blocked.discard(cell)
        self.failed_moves.pop(cell, None)
        if changed:
            self.world_version += 1
        return changed

    def mark_wall(self, cell: Point) -> bool:
        """Block a cell only if no observation already proves it is free."""
        if not self.inside(cell) or cell in self.known_free or cell in self.blocked:
            return False
        self.blocked.add(cell)
        self.world_version += 1
        print(f'Learned WALL at {cell} | {len(self.blocked)} walls, '
              f'{len(self.known_free)} free squares')
        return True

    def preferred_path(self, source: Point, dest: Point) -> Optional[list[str]]:
        """Find a short path; favor known-free squares over unexplored ones.

        Known walls are forbidden. An unknown square costs 1.25 instead of 1,
        encouraging safe detours without completely discouraging exploration.
        """
        if source == dest:
            return []
        queue = [(0.0, 0, source)]
        costs = {source: 0.0}
        prev: dict[Point, tuple[Point, str]] = {}
        counter = 0
        while queue:
            cost, _, cell = heapq.heappop(queue)
            if cost > costs[cell] + 1e-8:
                continue
            if cell == dest:
                result = []
                while cell != source:
                    parent, direction = prev[cell]
                    result.append(direction)
                    cell = parent
                return list(reversed(result))
            for nxt, direction in self.neighbors(cell):
                new_cost = cost + (1.0 if nxt in self.known_free else 1.25)
                if new_cost < costs.get(nxt, float('inf')) - 1e-8:
                    costs[nxt] = new_cost
                    prev[nxt] = (cell, direction)
                    counter += 1
                    heapq.heappush(queue, (new_cost, counter, nxt))
        return None

    def distances(self, source: Point) -> dict[Point, int]:
        """BFS distances through known free OR unexplored squares."""
        dist = {source: 0}
        queue = deque([source])
        while queue:
            p = queue.popleft()
            for nxt, _ in self.neighbors(p):
                if nxt not in dist:
                    dist[nxt] = dist[p] + 1
                    queue.append(nxt)
        return dist

    def shortest_path(self, source: Point, dest: Point) -> Optional[list[str]]:
        """Find an actual shortest path on the current inferred map."""
        if source == dest:
            return []
        queue = deque([source])
        previous: dict[Point, tuple[Point, str]] = {}
        seen = {source}
        while queue:
            p = queue.popleft()
            for nxt, direction in self.neighbors(p):
                if nxt in seen:
                    continue
                seen.add(nxt)
                previous[nxt] = (p, direction)
                if nxt == dest:
                    path: list[str] = []
                    cursor = dest
                    while cursor != source:
                        parent, step = previous[cursor]
                        path.append(step)
                        cursor = parent
                    path.reverse()
                    return path
                queue.append(nxt)
        return None

    def plan_tour(self, start: Point, garbage: set[Point]) -> list[Point]:
        """Build a short open tour: multiple greedy seeds plus 2-opt.

        This solves an *approximation* of traveling salesperson on the currently
        inferred map. Unreachable garbage is omitted until the map changes.
        """
        if not garbage:
            return []
        nodes = [start] + sorted(garbage)
        n = len(nodes)
        distances = []
        for node in nodes:
            found = self.distances(node)
            distances.append([found.get(other, INF) for other in nodes])

        # Nodes not reachable from the current position are excluded.
        valid = [j for j in range(1, n) if distances[0][j] < INF]
        if not valid:
            return []

        def cost(route: list[int]) -> int:
            return sum(distances[a][b] for a, b in zip([0] + route, route))

        def two_opt(route: list[int]) -> list[int]:
            """Reverse subsequences when doing so shortens an open route."""
            while True:
                best_delta = 0
                best_segment = None
                for i in range(len(route) - 1):
                    a = 0 if i == 0 else route[i - 1]
                    b = route[i]
                    for j in range(i + 1, len(route)):
                        c = route[j]
                        old = distances[a][b]
                        new = distances[a][c]
                        if j + 1 < len(route):
                            d = route[j + 1]
                            old += distances[c][d]
                            new += distances[b][d]
                        delta = new - old
                        if delta < best_delta:
                            best_delta = delta
                            best_segment = (i, j)
                if best_segment is None:
                    break
                i, j = best_segment
                route[i:j + 1] = reversed(route[i:j + 1])
            return route

        # Starting with several nearby garbage pieces avoids a poor first
        # decision, especially when targets form clusters.
        nearest = sorted(valid, key=lambda j: (distances[0][j], j))[:6]
        best_route: list[int] = []
        best_cost = INF
        for first in nearest:
            unused = set(valid)
            unused.remove(first)
            route = [first]
            while unused:
                current = route[-1]
                nxt = min(unused, key=lambda j: (distances[current][j], j))
                route.append(nxt)
                unused.remove(nxt)
            route = two_opt(route)
            tour_cost = cost(route)
            if tour_cost < best_cost:
                best_cost, best_route = tour_cost, route
        return [nodes[j] for j in best_route]

    def observe_attempt(self, tick: int, position: Point) -> bool:
        """Learn from a move only when the next consecutive tick is observed.

        A failed step may also indicate delayed network delivery. Retry the
        same move twice before marking its destination as a wall. Importantly,
        this repeat happens *before* any route can redirect us elsewhere.
        """
        if self.previous_attempt is None:
            return False
        sent_tick, origin, intended, direction = self.previous_attempt
        self.previous_attempt = None
        if tick != sent_tick + 1:
            self.retry = None
            return False
        if position == intended:
            self.retry = None
            return self.mark_free(intended)
        if position != origin:
            # Position changed unexpectedly. Don't infer an obstacle.
            self.retry = None
            return False
        if intended in self.known_free:
            # Known-free cells cannot become walls because of a lost packet.
            self.retry = (origin, intended, direction)
            return False
        failures = self.failed_moves.get(intended, 0) + 1
        self.failed_moves[intended] = failures
        if failures >= 3:
            self.retry = None
            return self.mark_wall(intended)
        self.retry = (origin, intended, direction)
        return False

    def attempt(self, tick: int, position: Point, direction: str) -> str:
        dx, dy = DIRECTIONS[direction]
        self.previous_attempt = (tick, position,
                                 (position[0] + dx, position[1] + dy), direction)
        return direction

    def discovered_map(self) -> str:
        """ASCII map for debugging: # wall, . free, ? unknown."""
        return '\n'.join(''.join('#' if (x, y) in self.blocked else
                                 '.' if (x, y) in self.known_free else '?'
                                 for x in range(self.width))
                         for y in range(self.height))

    def choose_move(self, state: dict, player_id: int) -> str:
        me = next((p for p in state.get('players', []) if p.get('id') == player_id), None)
        if me is None or int(me.get('x', -1)) < 0:
            self.previous_attempt = None
            return 'none'

        tick = int(state['tick'])
        position = (int(me['x']), int(me['y']))
        if state.get('game_id') != self.game_id:
            self.game_id = state.get('game_id')
            self.reset_map(int(state.get('width', self.width)), int(state.get('height', self.height)))
        if self.last_tick is not None and tick < self.last_tick:
            # A new round (or server restart) resets learned information.
            self.reset_map(int(state.get('width', self.width)), int(state.get('height', self.height)))
        if (int(state.get('width', self.width)), int(state.get('height', self.height))) != (self.width, self.height):
            self.reset_map(int(state['width']), int(state['height']))

        map_changed = self.observe_attempt(tick, position)
        # Other players and garbage prove that these squares are traversable.
        for other in state.get('players', []):
            if int(other.get('x', -1)) >= 0 and int(other.get('y', -1)) >= 0:
                self.mark_free((int(other['x']), int(other['y'])))
        for garbage_pos in state.get('garbage', []):
            self.mark_free(tuple(map(int, garbage_pos)))
        self.last_tick = tick
        self.last_position = position
        self.mark_free(position)

        # Complete a confirmation retry before choosing a new route.
        if self.retry is not None:
            origin, dest, direction = self.retry
            self.retry = None
            if position == origin and dest not in self.blocked:
                return self.attempt(tick, position, direction)

        garbage = {tuple(map(int, g)) for g in state.get('garbage', [])}
        if not garbage:
            self.route = []
            self.route_signature = frozenset()
            self.previous_attempt = None
            return 'none'

        signature = frozenset(garbage)
        if (signature != self.route_signature or map_changed or
                self.route_walls != frozenset(self.blocked) or
                not self.route or self.route[0] not in garbage):
            self.route = self.plan_tour(position, garbage)
            self.route_signature = signature
            self.route_walls = frozenset(self.blocked)

        # A garbage piece under our feet may be claimed by this tick; don't
        # get stuck if the broadcast hasn't reflected the collection yet.
        while self.route and self.route[0] == position:
            self.route.pop(0)

        # If a target was unreachable, refresh and try other visible pieces.
        while self.route:
            path = self.preferred_path(position, self.route[0])
            if path:
                direction = path[0]
                return self.attempt(tick, position, direction)
            self.route.pop(0)

        self.previous_attempt = None
        return 'none'


async def run(url: str, name: str) -> None:
    bot = CollectorBot()
    token_path = Path('bot_token_' + ''.join(c for c in name if c.isalnum()) + '.txt')
    while True:
        try:
            async with connect(url, ping_interval=20, ping_timeout=20) as ws:
                join: dict = {'type': 'join', 'role': 'bot', 'name': name}
                if token_path.exists():
                    join['resume_token'] = token_path.read_text(encoding='utf-8').strip()
                await ws.send(json.dumps(join))
                bot_id: Optional[int] = None
                uid: Optional[str] = None
                last_processed: Optional[int] = None
                async for raw in ws:
                    msg = json.loads(raw)
                    if msg.get('type') == 'welcome':
                        bot_id = int(msg['player_id'])
                        uid = msg.get('uid')
                        # A reconnect is not a new round: retain learned walls.
                        if (bot.width, bot.height) != (int(msg['width']), int(msg['height'])):
                            bot.reset_map(int(msg['width']), int(msg['height']))
                        bot.previous_attempt = None
                        bot.retry = None
                        if msg.get('resume_token'):
                            token_path.write_text(msg['resume_token'], encoding='utf-8')
                        print(f'Connected: {name} (Player {bot_id}); '
                              f'remembered {len(bot.blocked)} walls and '
                              f'{len(bot.known_free)} free cells')
                    elif msg.get('type') == 'state' and bot_id is not None:
                        tick = int(msg['tick'])
                        if not msg.get('running') or tick == last_processed:
                            continue
                        if msg.get('mode') == 'time_attack' and msg.get('active_turn') != uid:
                            continue
                        last_processed = tick
                        move = bot.choose_move(msg, bot_id)
                        await ws.send(json.dumps({'type': 'move', 'direction': move}))
                        if tick % 10 == 0:
                            me = next((p for p in msg['players'] if p['id'] == bot_id), None)
                            if me:
                                print(f'tick={tick:5} pos=({me["x"]:2},{me["y"]:2}) '
                                      f'move={move:5} score={me["score"]} '
                                      f'target={bot.route[0] if bot.route else None} '
                                      f'known_free={len(bot.known_free)} walls={len(bot.blocked)}')
                    elif msg.get('type') == 'error':
                        error = msg.get('message', 'Unknown server error')
                        print('Server error:', error)
                        if 'resume_token' in error and token_path.exists():
                            token_path.unlink()
                        break
        except (OSError, ConnectionError, ConnectionClosed) as exc:
            print('Connection interrupted:', exc)
        except (json.JSONDecodeError, ValueError) as exc:
            print('Protocol error:', exc)
        print('Reconnecting in 3 seconds...')
        await asyncio.sleep(3)


if __name__ == '__main__':
    url = sys.argv[1] if len(sys.argv) > 1 else SERVER_URL
    name = sys.argv[2] if len(sys.argv) > 2 else 'BB'
    try:
        asyncio.run(run(url, name))
    except KeyboardInterrupt:
        print('Bot stopped')
