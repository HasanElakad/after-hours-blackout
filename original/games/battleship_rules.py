"""Rules, AI, and game state extracted from the local AI project battleship.py at 8371968."""

from collections import deque, namedtuple


GRID = 10
FLEET = [
    ("CARRIER", 5),
    ("BATTLESHIP", 4),
    ("CRUISER", 3),
    ("SUBMARINE", 3),
    ("DESTROYER", 2),
]
COLS = "ABCDEFGHIJ"

# What a shooter knows about each cell of the opponent's board.
UNKNOWN, MISS, HIT, SUNK = 0, 1, 2, 3
DIRS = ((-1, 0), (1, 0), (0, -1), (0, 1))


def in_bounds(r, c):
    return 0 <= r < GRID and 0 <= c < GRID


def coord_name(r, c):
    return f"{COLS[c]}{r + 1}"


def ship_cells(r, c, length, horiz):
    return [(r, c + i) if horiz else (r + i, c) for i in range(length)]


# =============================================================================
# Board model
# =============================================================================

class Ship:
    def __init__(self, name, length, r, c, horiz):
        self.name, self.length = name, length
        self.r, self.c, self.horiz = r, c, horiz
        self.cells = ship_cells(r, c, length, horiz)
        self.hits = set()

    @property
    def sunk(self):
        return len(self.hits) == self.length


ShotResult = namedtuple("ShotResult", "kind ship")  # kind: miss | hit | sunk | repeat


class Board:
    """One player's ocean: their ships plus the shots received."""

    def __init__(self):
        self.ships = []
        self.occupied = {}  # (r, c) -> Ship
        self.shots = {}     # (r, c) -> "miss" | "hit"

    def can_place(self, length, r, c, horiz):
        return all(in_bounds(rr, cc) and (rr, cc) not in self.occupied
                   for rr, cc in ship_cells(r, c, length, horiz))

    def place(self, name, length, r, c, horiz):
        ship = Ship(name, length, r, c, horiz)
        self.ships.append(ship)
        for cell in ship.cells:
            self.occupied[cell] = ship
        return ship

    def remove_last(self):
        ship = self.ships.pop()
        for cell in ship.cells:
            del self.occupied[cell]
        return ship

    def fill_random(self, rng, fleet, attempts=100):
        """Randomly place `fleet` around the ships already on the board."""
        for _ in range(attempts):
            placed = 0
            for name, length in fleet:
                options = [(r, c, h) for h in (True, False)
                           for r in range(GRID) for c in range(GRID)
                           if self.can_place(length, r, c, h)]
                if not options:
                    break
                r, c, h = rng.choice(options)
                self.place(name, length, r, c, h)
                placed += 1
            if placed == len(fleet):
                return True
            for _ in range(placed):  # dead end: roll back and retry
                self.remove_last()
        return False

    def random_fleet(self, rng, fleet=FLEET):
        while True:
            self.ships, self.occupied = [], {}
            if self.fill_random(rng, fleet):
                return

    def receive_shot(self, r, c):
        if (r, c) in self.shots:
            return ShotResult("repeat", None)
        ship = self.occupied.get((r, c))
        if ship is None:
            self.shots[(r, c)] = "miss"
            return ShotResult("miss", None)
        ship.hits.add((r, c))
        self.shots[(r, c)] = "hit"
        return ShotResult("sunk" if ship.sunk else "hit", ship)

    @property
    def all_sunk(self):
        return bool(self.ships) and all(s.sunk for s in self.ships)

    @property
    def afloat(self):
        return sum(not s.sunk for s in self.ships)


# =============================================================================
# AI opponents
# =============================================================================

class BaseAI:
    """Common belief state: what the AI has observed about the hidden board."""

    name = "BASE"
    blurb = ("", "")

    def __init__(self, rng, fleet=FLEET):
        self.rng = rng
        self.state = [[UNKNOWN] * GRID for _ in range(GRID)]
        self.remaining = [length for _, length in fleet]  # un-sunk ship lengths
        self.heat = [[0.0] * GRID for _ in range(GRID)]   # for the overlay
        self.best = None                                  # next intended shot
        self.mode = "HUNT"
        self.shots = 0
        self.hits = 0

    # -- helpers ---------------------------------------------------------------
    def unknown_cells(self):
        return [(r, c) for r in range(GRID) for c in range(GRID)
                if self.state[r][c] == UNKNOWN]

    def hit_cells(self):
        """HITs that belong to a ship that has not been sunk yet."""
        return [(r, c) for r in range(GRID) for c in range(GRID)
                if self.state[r][c] == HIT]

    # -- interface -------------------------------------------------------------
    def choose(self):
        raise NotImplementedError

    def notify(self, r, c, result):
        """Update the belief state with the outcome of a shot at (r, c)."""
        if result.kind == "repeat":
            return
        self.shots += 1
        if result.kind == "miss":
            self.state[r][c] = MISS
        else:
            self.hits += 1
            self.state[r][c] = HIT
        if result.kind == "sunk":
            # Standard rules announce which ship sank, so its cells are known.
            for rr, cc in result.ship.cells:
                self.state[rr][cc] = SUNK
            self.remaining.remove(result.ship.length)
        self.on_result(r, c, result)
        self.refresh()

    def on_result(self, r, c, result):
        pass

    def refresh(self):
        """Recompute self.heat / self.best for the visual overlay."""
        pass


class RandomAI(BaseAI):
    name = "RANDOM"
    blurb = ("FIRES BLINDLY AT ANY UNTOUCHED CELL.",
             "A BASELINE TO MEASURE THE OTHER AIS AGAINST.")

    def __init__(self, rng, fleet=FLEET):
        super().__init__(rng, fleet)
        self.refresh()

    def choose(self):
        return self.rng.choice(self.unknown_cells())

    def refresh(self):
        self.heat = [[1.0 if self.state[r][c] == UNKNOWN else 0.0
                      for c in range(GRID)] for r in range(GRID)]


def line_extensions(state):
    """Unknown cells at either end of a straight run of 2+ un-sunk HITs.

    Once two hits are adjacent the ship's orientation is known, so these are
    the only cells worth trying (unless the run is capped at both ends, which
    means two different ships are touching)."""
    targets = set()
    for r in range(GRID):
        for c in range(GRID):
            if state[r][c] != HIT:
                continue
            for dr, dc in ((0, 1), (1, 0)):
                nr, nc = r + dr, c + dc
                if not (in_bounds(nr, nc) and state[nr][nc] == HIT):
                    continue
                for sign in (1, -1):
                    rr, cc = r, c
                    while in_bounds(rr, cc) and state[rr][cc] == HIT:
                        rr, cc = rr + dr * sign, cc + dc * sign
                    if in_bounds(rr, cc) and state[rr][cc] == UNKNOWN:
                        targets.add((rr, cc))
    return targets


class HuntTargetAI(BaseAI):
    """State machine: HUNT with checkerboard parity, TARGET with a DFS stack."""

    name = "HUNT & TARGET"
    blurb = ("HUNT: CHECKERBOARD PARITY SEARCH. TARGET: A HIT PUSHES",
             "ITS 4 NEIGHBOURS ON A STACK (DFS) UNTIL THE SHIP SINKS.")

    def __init__(self, rng, fleet=FLEET):
        super().__init__(rng, fleet)
        self.stack = []                 # LIFO of candidate cells (top = end)
        self.offset = rng.randrange(2)  # which colour of the checkerboard
        self.refresh()

    # -- HUNT ------------------------------------------------------------------
    def _parity_cells(self):
        # Every ship of length >= L covers all residues of (r + c) mod L, so
        # firing on one residue class can never miss a ship entirely. With the
        # destroyer (L = 2) alive this is the classic checkerboard; once only
        # bigger ships remain the lattice gets sparser automatically.
        step = min(self.remaining) if self.remaining else 1
        cells = [(r, c) for r, c in self.unknown_cells()
                 if (r + c) % step == self.offset % step]
        return cells or self.unknown_cells()

    # -- TARGET ----------------------------------------------------------------
    def _push(self, cell):
        if cell in self.stack:
            self.stack.remove(cell)   # move to top
        self.stack.append(cell)

    def _push_neighbours(self, r, c):
        nbrs = [(r + dr, c + dc) for dr, dc in DIRS
                if in_bounds(r + dr, c + dc) and self.state[r + dr][c + dc] == UNKNOWN]
        self.rng.shuffle(nbrs)
        for cell in nbrs:
            self._push(cell)

    def _peek(self):
        """Next TARGET-mode cell without consuming it, or None to HUNT."""
        hits = self.hit_cells()
        if not hits:
            return None
        self.stack = [cell for cell in self.stack
                      if self.state[cell[0]][cell[1]] == UNKNOWN]
        if not self.stack:  # e.g. leftover hits from a ship touching a sunk one
            for r, c in hits:
                self._push_neighbours(r, c)
        axis = line_extensions(self.state)
        if axis:  # orientation known: only extend the line
            for cell in reversed(self.stack):
                if cell in axis:
                    return cell
            return min(axis)
        return self.stack[-1] if self.stack else None

    def choose(self):
        cell = self._peek()
        if cell is None:
            self.mode = "HUNT"
            return self.rng.choice(self._parity_cells())
        self.mode = "TARGET"
        if cell in self.stack:
            self.stack.remove(cell)
        return cell

    def on_result(self, r, c, result):
        if result.kind == "hit":
            self._push_neighbours(r, c)
        elif result.kind == "sunk" and not self.hit_cells():
            self.stack.clear()  # nothing left to chase: back to HUNT

    def refresh(self):
        heat = [[0.0] * GRID for _ in range(GRID)]
        cell = self._peek()
        if cell is None:
            self.mode, self.best = "HUNT", None
            for r, c in self._parity_cells():
                heat[r][c] = 1.0
        else:
            self.mode, self.best = "TARGET", cell
            n = len(self.stack)
            for i, (r, c) in enumerate(self.stack):
                heat[r][c] = 0.3 + 0.5 * (i + 1) / n
            for r, c in line_extensions(self.state):
                heat[r][c] = 0.9
            heat[cell[0]][cell[1]] = 1.0
        self.heat = heat


class ProbabilityAI(BaseAI):
    """Constraint satisfaction + probability density heatmap."""

    name = "PROBABILITY HEATMAP"
    blurb = ("COUNTS EVERY LEGAL PLACEMENT OF EVERY UNSUNK SHIP",
             "AND ALWAYS FIRES AT THE DENSEST CELL ON THE HEATMAP.")

    HIT_WEIGHT = 30   # placements through un-sunk hits: weight 30 ** n_hits
    ADJ_MULT = 4      # extra boost for unknown cells touching an un-sunk hit

    def __init__(self, rng, fleet=FLEET):
        super().__init__(rng, fleet)
        self.refresh()

    def refresh(self):
        state = self.state
        heat = [[0.0] * GRID for _ in range(GRID)]

        # 1) Constraint satisfaction: enumerate every legal placement.
        for length in self.remaining:
            for horiz in (True, False):
                max_r = GRID if horiz else GRID - length + 1
                max_c = GRID - length + 1 if horiz else GRID
                for r in range(max_r):
                    for c in range(max_c):
                        cells = ship_cells(r, c, length, horiz)
                        n_hits = 0
                        for rr, cc in cells:
                            s = state[rr][cc]
                            if s == MISS or s == SUNK:
                                break       # violates a known constraint
                            if s == HIT:
                                n_hits += 1
                        else:
                            weight = self.HIT_WEIGHT ** n_hits
                            for rr, cc in cells:
                                if state[rr][cc] == UNKNOWN:
                                    heat[rr][cc] += weight

        # 2) Cells orthogonally adjacent to an un-sunk hit get a multiplier.
        hits = self.hit_cells()
        for r, c in hits:
            for dr, dc in DIRS:
                nr, nc = r + dr, c + dc
                if in_bounds(nr, nc) and state[nr][nc] == UNKNOWN:
                    heat[nr][nc] *= self.ADJ_MULT

        self.mode = "TARGET" if hits else "HUNT"
        self.heat = heat

        # 3) argmax (random tie-break).
        unknown = self.unknown_cells()
        if not unknown:
            self.best = None
            return
        top = max(heat[r][c] for r, c in unknown)
        if top <= 0:
            self.best = self.rng.choice(unknown)
        else:
            self.best = self.rng.choice(
                [(r, c) for r, c in unknown if heat[r][c] >= top * (1 - 1e-9)])

    def choose(self):
        if self.best is None or self.state[self.best[0]][self.best[1]] != UNKNOWN:
            self.refresh()
        return self.best


AI_TYPES = [ProbabilityAI, HuntTargetAI, RandomAI]
SPEEDS = [("SLOW", 1.1), ("NORMAL", 0.55), ("FAST", 0.15)]


MENU_ITEMS = ["START", "AI", "HEATMAP", "SPEED", "HELP", "QUIT"]
MOVES = {"UP": (-1, 0), "DOWN": (1, 0), "LEFT": (0, -1), "RIGHT": (0, 1)}

# Retro palette (PICO-8 style).
BLACK = (0, 0, 0)
NAVY = (29, 43, 83)
PURPLE = (126, 37, 83)
DGREEN = (0, 135, 81)
BROWN = (171, 82, 54)
DGRAY = (95, 87, 79)
LGRAY = (194, 195, 199)
WHITE = (255, 241, 232)
RED = (255, 0, 77)
ORANGE = (255, 163, 0)
YELLOW = (255, 236, 39)
GREEN = (0, 228, 54)
BLUE = (41, 173, 255)
LAVENDER = (131, 118, 156)
PINK = (255, 119, 168)
PEACH = (255, 204, 170)

BG = (10, 12, 28)
WATER = (24, 44, 96)
WAVE = (52, 110, 190)
GRIDLINE = (12, 20, 50)
FRAME = (70, 84, 130)
PANEL = (14, 18, 40)
HULL = (139, 155, 180)


class Game:
    def __init__(self, rng, ai_index=0, show_ai_heat=True, speed_index=1):
        self.rng = rng
        self.state = "MENU"          # MENU | HELP | PLACE | BATTLE | GAMEOVER
        self.running = True
        self.t = 0.0
        self.menu_sel = 0
        self.ai_index = ai_index
        self.show_ai_heat = show_ai_heat
        self.show_hint = False
        self.speed_index = speed_index
        self.crt = True
        self.messages = deque(maxlen=3)
        self.effects = []            # [board, r, c, age, kind]
        self.shake = 0.0
        self.player_board = Board()
        self.enemy_board = Board()
        self.ai = None
        self.advisor = None          # ProbabilityAI fed with *your* shots (T)
        self.cursor = [4, 4]
        self.place_index = 0
        self.place_horiz = True
        self.turn = "player"
        self.ai_timer = 0.0
        self.winner = None
        self.player_shots = 0
        self.player_hits = 0

    # -- helpers ---------------------------------------------------------------
    def add_msg(self, text, color=LGRAY):
        self.messages.appendleft((text, color))

    @property
    def placing_ready(self):
        return self.place_index >= len(FLEET)

    def dispatch(self, action):
        """Route an abstract input action to the handler for the current state."""
        if action == "CRT":
            self.crt = not self.crt
            return
        getattr(self, "_on_" + self.state.lower())(action)

    # -- MENU ------------------------------------------------------------------
    def _on_menu(self, action):
        item = MENU_ITEMS[self.menu_sel]
        if action == "UP":
            self.menu_sel = (self.menu_sel - 1) % len(MENU_ITEMS)
        elif action == "DOWN":
            self.menu_sel = (self.menu_sel + 1) % len(MENU_ITEMS)
        elif action in ("LEFT", "RIGHT", "FIRE") and item in ("AI", "HEATMAP", "SPEED"):
            step = -1 if action == "LEFT" else 1
            if item == "AI":
                self.ai_index = (self.ai_index + step) % len(AI_TYPES)
            elif item == "HEATMAP":
                self.show_ai_heat = not self.show_ai_heat
            else:
                self.speed_index = (self.speed_index + step) % len(SPEEDS)
        elif action == "FIRE":
            if item == "START":
                self.start_placement()
            elif item == "HELP":
                self.state = "HELP"
            elif item == "QUIT":
                self.running = False
        elif action == "BACK":
            self.running = False

    def _on_help(self, action):
        if action in ("FIRE", "BACK"):
            self.state = "MENU"

    # -- PLACE -----------------------------------------------------------------
    def start_placement(self):
        self.player_board = Board()
        self.enemy_board = Board()
        self.enemy_board.random_fleet(self.rng)
        self.place_index = 0
        self.place_horiz = True
        self.cursor = [0, 0]
        self.effects.clear()
        self.messages.clear()
        self.state = "PLACE"

    def _clamp_placement(self):
        length = 1 if self.placing_ready else FLEET[self.place_index][1]
        max_r = GRID - 1 if self.place_horiz else GRID - length
        max_c = GRID - length if self.place_horiz else GRID - 1
        self.cursor[0] = min(max(self.cursor[0], 0), max_r)
        self.cursor[1] = min(max(self.cursor[1], 0), max_c)

    def _on_place(self, action):
        if action in MOVES and not self.placing_ready:
            dr, dc = MOVES[action]
            self.cursor[0] += dr
            self.cursor[1] += dc
            self._clamp_placement()
        elif action == "ROTATE" and not self.placing_ready:
            self.place_horiz = not self.place_horiz
            self._clamp_placement()
        elif action == "FIRE":
            if self.placing_ready:
                self.start_battle()
                return
            name, length = FLEET[self.place_index]
            r, c = self.cursor
            if self.player_board.can_place(length, r, c, self.place_horiz):
                self.player_board.place(name, length, r, c, self.place_horiz)
                self.place_index += 1
                self._clamp_placement()
        elif action == "AUTO":
            if self.placing_ready:
                self.player_board.random_fleet(self.rng)
            elif not self.player_board.fill_random(self.rng, FLEET[self.place_index:]):
                self.player_board.random_fleet(self.rng)
            self.place_index = len(FLEET)
        elif action == "UNDO" and self.place_index > 0:
            ship = self.player_board.remove_last()
            self.place_index -= 1
            self.cursor = [ship.r, ship.c]
            self.place_horiz = ship.horiz
        elif action == "BACK":
            self.state = "MENU"

    # -- BATTLE ----------------------------------------------------------------
    def start_battle(self):
        self.ai = AI_TYPES[self.ai_index](self.rng)
        self.advisor = ProbabilityAI(self.rng)
        self.turn = "player"
        self.cursor = [4, 4]
        self.player_shots = self.player_hits = 0
        self.winner = None
        self.messages.clear()
        self.add_msg("FLEET DEPLOYED. FIRE WHEN READY, ADMIRAL!", YELLOW)
        self.state = "BATTLE"

    def _on_battle(self, action):
        if action in MOVES:
            dr, dc = MOVES[action]
            self.cursor[0] = min(max(self.cursor[0] + dr, 0), GRID - 1)
            self.cursor[1] = min(max(self.cursor[1] + dc, 0), GRID - 1)
        elif action == "FIRE" and self.turn == "player":
            self._player_fire()
        elif action == "HEATMAP":
            self.show_ai_heat = not self.show_ai_heat
        elif action == "HINT":
            self.show_hint = not self.show_hint
        elif action == "BACK":
            self.state = "MENU"

    def _player_fire(self):
        r, c = self.cursor
        name = coord_name(r, c)
        result = self.enemy_board.receive_shot(r, c)
        if result.kind == "repeat":
            self.add_msg(f"YOU ALREADY FIRED AT {name}.", LAVENDER)
            return
        self.advisor.notify(r, c, result)
        self.player_shots += 1
        self.effects.append(["enemy", r, c, 0.0, result.kind])
        if result.kind == "miss":
            self.add_msg(f"YOU FIRE AT {name}... MISS.", BLUE)
        else:
            self.player_hits += 1
            if result.kind == "hit":
                self.add_msg(f"YOU FIRE AT {name}... HIT!", ORANGE)
            else:
                self.add_msg(f"YOU SUNK THEIR {result.ship.name}!", YELLOW)
        if self.enemy_board.all_sunk:
            self._end("player")
        else:
            self.turn = "ai"
            self.ai_timer = SPEEDS[self.speed_index][1]

    def _ai_fire(self, cell=None):
        r, c = self.ai.choose() if cell is None else cell
        result = self.player_board.receive_shot(r, c)
        if result.kind == "repeat":   # defensive: never expected
            r, c = self.rng.choice([(rr, cc) for rr in range(GRID) for cc in range(GRID)
                                    if (rr, cc) not in self.player_board.shots])
            result = self.player_board.receive_shot(r, c)
        self.ai.notify(r, c, result)
        self.effects.append(["player", r, c, 0.0, result.kind])
        name = coord_name(r, c)
        if result.kind == "miss":
            self.add_msg(f"ENEMY FIRES AT {name}... MISS.", LGRAY)
        elif result.kind == "hit":
            self.add_msg(f"ENEMY FIRES AT {name}... HIT!", RED)
            self.shake = 0.25
        else:
            self.add_msg(f"THE ENEMY SUNK YOUR {result.ship.name}!", RED)
            self.shake = 0.4
        if self.player_board.all_sunk:
            self._end("ai")
        else:
            self.turn = "player"

    def _end(self, winner):
        self.winner = winner
        self.turn = "over"
        self.state = "GAMEOVER"

    def _on_gameover(self, action):
        if action == "FIRE" or action == "BACK":
            self.state = "MENU"
        elif action == "ROTATE":       # R = rematch
            self.start_placement()
        elif action == "HEATMAP":      # post-mortem: inspect the final beliefs
            self.show_ai_heat = not self.show_ai_heat
        elif action == "HINT":
            self.show_hint = not self.show_hint

    # -- per-frame update ------------------------------------------------------
    def update(self, dt, *, advance_ai=True):
        self.t += dt
        for fx in self.effects:
            fx[3] += dt
        self.effects = [fx for fx in self.effects if fx[3] < 0.45]
        self.shake = max(0.0, self.shake - dt)
        if advance_ai and self.state == "BATTLE" and self.turn == "ai":
            self.ai_timer -= dt
            if self.ai_timer <= 0:
                self._ai_fire()
