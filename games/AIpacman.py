import pygame
import heapq
import random
import math
from array import array
from collections import deque

# --- CONFIGURATION ---
TILE_SIZE = 26
RENDER_FPS = 60
PACMAN_MOVE_MS = 190
GHOST_MOVE_MS = 250
FRIGHTENED_DURATION_MS = 7000
READY_DURATION_MS = 3100  # 3.1-second "READY!" intro delay matching the jingle

# Colors
BLACK = (15, 15, 20)
BLUE = (33, 33, 222)
GATE_PINK = (255, 180, 220)
YELLOW = (255, 220, 0)
WHITE = (240, 240, 240)
GRAY = (165, 165, 175)
GREEN = (80, 230, 120)
FRIGHTENED_BLUE = (40, 65, 245)
FRIGHTENED_FLASH = (235, 235, 250)

RED = (255, 50, 50)      # Blinky (A*)
PINK = (255, 140, 210)   # Pinky (Greedy Best-First)
CYAN = (50, 220, 255)    # Inky (BFS)
ORANGE = (255, 165, 0)   # Clyde (DFS)

# Legend: '#' = Wall (1), '.' = Pellet (2), ' ' = Empty (0), '-' = Ghost Gate (3), 'o' = Power Pellet (4)
RAW_MAZE = [
    "###########################",
    "#............#............#",
    "#.####.#####.#.#####.####.#",
    "#o####.#####.#.#####.####o#",
    "#.........................#",
    "#.####.##.#######.##.####.#",
    "#......##....#....##......#",
    "######.##### # #####.######",
    "######.##### # #####.######",
    "######.##         ##.######",
    "######.## ###-### ##.######",
    "######.## #     # ##.######",
    "      .   #     #   .      ",  # Row 12: Wrap-Around Tunnel & Ghost Pen
    "######.## #     # ##.######",
    "######.## ####### ##.######",
    "######.##         ##.######",  # Row 15: "READY!" Banner Corridor
    "######.## ####### ##.######",
    "#............#............#",
    "#.####.#####.#.#####.####.#",
    "#o..##....... .......##..o#",  # Row 19: Lower Power Pellets & Pac-Man Spawn
    "###.##.##.#######.##.##.###",
    "#......##....#....##......#",
    "#.##########.#.##########.#",
    "#.........................#",
    "###########################",
]

TUNNEL_ROW = 12
GATE_EXIT = (9, 13)
GHOST_HOME = (12, 13)
PACMAN_START = (19, 13)

ROWS = len(RAW_MAZE)
COLS = len(RAW_MAZE[0])
WIDTH = COLS * TILE_SIZE
HEIGHT = ROWS * TILE_SIZE + 82

CORNERS = [(1, 1), (1, COLS - 2), (ROWS - 2, 1), (ROWS - 2, COLS - 2)]
DIRECTIONS = [(-1, 0), (0, -1), (1, 0), (0, 1)]


def parse_maze():
    char_map = {'#': 1, '.': 2, ' ': 0, '-': 3, 'o': 4}
    return [[char_map[ch] for ch in row] for row in RAW_MAZE]

def is_in_ghost_house(pos):
    r, c = pos
    return 10 <= r <= 13 and 11 <= c <= 15


# =====================================================================
# 0. NAMCO WSG 8-BIT AUDIO SYNTHESIZER (Original Intro + Waka-Waka)
# =====================================================================

class RetroSoundBank:
    def __init__(self):
        self.enabled = False
        self.muted = False
        self.waka_toggle = False
        try:
            pygame.mixer.init(frequency=22050, size=-16, channels=1, buffer=512)
            # Authentic Namco triangular two-stroke Waka-Waka sweep
            self.waka_down = self._make_waka_stroke(520, 175, 0.068, volume=0.28)
            self.waka_up = self._make_waka_stroke(175, 520, 0.068, volume=0.28)
            self.intro_sfx = self._make_pacman_intro(volume=0.32)
            self.power_sfx = self._make_arpeggio([330, 440, 554, 660], 0.06, volume=0.3)
            self.eat_ghost_sfx = self._make_waka_stroke(200, 920, 0.28, volume=0.35)
            self.death_sfx = self._make_waka_stroke(540, 95, 0.55, volume=0.35)
            self.win_sfx = self._make_arpeggio([262, 330, 392, 523, 659, 784], 0.08, volume=0.35)
            self.enabled = True
        except Exception:
            self.enabled = False

    def _namco_wave(self, phase):
        """Blends a triangle wave with a light pulse harmonic to match the 1980 Namco WSG chip."""
        tri = (2.0 / math.pi) * math.asin(math.sin(phase))
        sqr = 1.0 if math.sin(phase) >= 0 else -1.0
        return 0.78 * tri + 0.22 * sqr

    def _make_waka_stroke(self, f_start, f_end, duration, volume=0.28):
        sample_rate = 22050
        n_samples = int(sample_rate * duration)
        buf = array('h')
        phase = 0.0
        for i in range(n_samples):
            t = i / n_samples
            freq = f_start + (f_end - f_start) * t
            phase += 2.0 * math.pi * freq / sample_rate
            # Crisp attack/release envelope
            env = math.sin(math.pi * t) ** 0.35
            val = self._namco_wave(phase)
            buf.append(int(val * env * volume * 32767))
        return pygame.mixer.Sound(buffer=buf)

    def _make_pacman_intro(self, volume=0.32):
        """Synthesizes Toshio Kai's original 1980 Pac-Man startup jingle (melody + bassline)."""
        sample_rate = 22050
        unit = 0.095  # 1 sixteenth-note (~3.04 seconds total for 32 sixteenth notes)

        # Note frequency table (Hz)
        N = {
            'R': 0.0,
            'B2': 123.47, 'C3': 130.81, 'F#3': 185.00, 'G3': 196.00,
            'G#3': 207.65, 'A3': 220.00, 'B3': 246.94,
            'B4': 493.88, 'C5': 523.25, 'D#5': 622.25, 'E5': 659.25,
            'F5': 698.46, 'F#5': 739.99, 'G5': 783.99, 'G#5': 830.61,
            'A5': 880.00, 'B5': 987.77, 'C6': 1046.50,
        }

        # Lead Melody: (Note, duration in 16th-note units) -> sums to 32.0 units
        melody_score = [
            # Bar 1 (B Major)
            ('B4', 1.0), ('B5', 1.0), ('F#5', 1.0), ('D#5', 1.0),
            ('B5', 0.5), ('F#5', 1.5), ('D#5', 2.0),
            # Bar 2 (C Major)
            ('C5', 1.0), ('C6', 1.0), ('G5', 1.0), ('E5', 1.0),
            ('C6', 0.5), ('G5', 1.5), ('E5', 2.0),
            # Bar 3 (B Major)
            ('B4', 1.0), ('B5', 1.0), ('F#5', 1.0), ('D#5', 1.0),
            ('B5', 0.5), ('F#5', 1.5), ('D#5', 2.0),
            # Bar 4 (Chromatic Turnaround)
            ('D#5', 0.5), ('E5', 0.5), ('F5', 1.0),
            ('F5', 0.5), ('F#5', 0.5), ('G5', 1.0),
            ('G5', 0.5), ('G#5', 0.5), ('A5', 1.0),
            ('B5', 2.0),
        ]

        # Bassline: (Note, duration in 16th-note units) -> sums to 32.0 units
        bass_score = [
            ('B2', 3.0), ('F#3', 1.0), ('B2', 3.0), ('F#3', 1.0),
            ('C3', 3.0), ('G3', 1.0),  ('C3', 3.0), ('G3', 1.0),
            ('B2', 3.0), ('F#3', 1.0), ('B2', 3.0), ('F#3', 1.0),
            ('F#3', 2.0), ('G3', 2.0), ('G#3', 2.0), ('B3', 1.5), ('R', 0.5),
        ]

        def render_track(score, is_bass=False):
            samples = []
            phase = 0.0
            for note, units in score:
                freq = N[note]
                n_samp = int(sample_rate * (units * unit))
                for i in range(n_samp):
                    t = i / n_samp
                    # Staccato articulation gap at the very end of each note
                    if freq == 0.0 or t > 0.90:
                        samples.append(0.0)
                    else:
                        phase += 2.0 * math.pi * freq / sample_rate
                        env = min(1.0, i / 80.0) * (1.0 - 0.35 * t)
                        wave = math.sin(phase) if is_bass else self._namco_wave(phase)
                        samples.append(wave * env)
            return samples

        mel_pcm = render_track(melody_score, is_bass=False)
        bass_pcm = render_track(bass_score, is_bass=True)
        total_len = min(len(mel_pcm), len(bass_pcm))

        buf = array('h')
        for i in range(total_len):
            mixed = 0.68 * mel_pcm[i] + 0.32 * bass_pcm[i]
            buf.append(int(max(-1.0, min(1.0, mixed)) * volume * 32767))
        return pygame.mixer.Sound(buffer=buf)

    def _make_arpeggio(self, freqs, note_len, volume=0.3):
        sample_rate = 22050
        buf = array('h')
        phase = 0.0
        for freq in freqs:
            n_samples = int(sample_rate * note_len)
            for i in range(n_samples):
                env = 1.0 - (i / n_samples) * 0.4
                phase += 2.0 * math.pi * freq / sample_rate
                val = self._namco_wave(phase)
                buf.append(int(val * env * volume * 32767))
        return pygame.mixer.Sound(buffer=buf)

    def play_intro(self):
        if not self.enabled or self.muted:
            return
        pygame.mixer.stop()
        self.intro_sfx.play()

    def play_waka(self):
        if not self.enabled or self.muted:
            return
        (self.waka_up if self.waka_toggle else self.waka_down).play()
        self.waka_toggle = not self.waka_toggle

    def play(self, sound_name):
        if not self.enabled or self.muted:
            return
        sfx = getattr(self, f"{sound_name}_sfx", None)
        if sfx:
            sfx.play()


# =====================================================================
# 1. TOROIDAL / WRAP-AROUND SEARCH ALGORITHMS MODULE
# =====================================================================

def is_walkable(grid, r, c, allow_gate=False):
    if not (0 <= r < ROWS and 0 <= c < COLS):
        return False
    cell = grid[r][c]
    if cell == 1:
        return False
    if not allow_gate and (cell == 3 or is_in_ghost_house((r, c))):
        return False
    return True

def get_neighbors(grid, node, start=None, blocked_first_steps=None, avoided_nodes=None, allow_gate=False):
    r, c = node
    all_valid = []
    for dr, dc in DIRECTIONS:
        nr = r + dr
        nc = (c + dc) % COLS
        if is_walkable(grid, nr, nc, allow_gate):
            all_valid.append((nr, nc))

    if node == start and blocked_first_steps:
        filtered = [n for n in all_valid if n not in blocked_first_steps]
        if filtered:
            all_valid = filtered
    if avoided_nodes:
        filtered = [n for n in all_valid if n not in avoided_nodes]
        if filtered:
            all_valid = filtered
    return all_valid

def reconstruct_path(came_from, start, goal):
    if goal not in came_from:
        return []
    curr = goal
    path = []
    while curr != start:
        path.append(curr)
        curr = came_from[curr]
    path.reverse()
    return path

def heuristic(a, b):
    r1, c1 = a
    r2, c2 = b
    direct = abs(r1 - r2) + abs(c1 - c2)
    wrap_dx = COLS - abs(c1 - c2)
    via_tunnel = abs(r1 - TUNNEL_ROW) + abs(r2 - TUNNEL_ROW) + wrap_dx
    return min(direct, via_tunnel)

def bfs(grid, start, goal, blocked_first_steps=None, avoided_nodes=None, allow_gate=False):
    queue = deque([start])
    came_from = {start: None}
    visited = {start}

    while queue:
        curr = queue.popleft()
        if curr == goal:
            break
        for nxt in get_neighbors(grid, curr, start, blocked_first_steps, avoided_nodes, allow_gate):
            if nxt not in visited:
                visited.add(nxt)
                came_from[nxt] = curr
                queue.append(nxt)

    return reconstruct_path(came_from, start, goal), visited

def dfs(grid, start, goal, blocked_first_steps=None, avoided_nodes=None, allow_gate=False):
    stack = [(start, None)]
    came_from = {}
    visited = set()

    while stack:
        curr, parent = stack.pop()
        if curr in visited:
            continue
        visited.add(curr)
        came_from[curr] = parent
        if curr == goal:
            break

        nbrs = get_neighbors(grid, curr, start, blocked_first_steps, avoided_nodes, allow_gate)
        random.shuffle(nbrs)
        for nxt in nbrs:
            if nxt not in visited:
                stack.append((nxt, curr))

    return reconstruct_path(came_from, start, goal), visited

def greedy_best_first(grid, start, goal, blocked_first_steps=None, avoided_nodes=None, allow_gate=False):
    pq = [(heuristic(start, goal), 0, start)]
    came_from = {start: None}
    visited = {start}
    counter = 1

    while pq:
        _, _, curr = heapq.heappop(pq)
        if curr == goal:
            break
        for nxt in get_neighbors(grid, curr, start, blocked_first_steps, avoided_nodes, allow_gate):
            if nxt not in visited:
                visited.add(nxt)
                came_from[nxt] = curr
                heapq.heappush(pq, (heuristic(nxt, goal), counter, nxt))
                counter += 1

    return reconstruct_path(came_from, start, goal), visited

def astar(grid, start, goal, blocked_first_steps=None, avoided_nodes=None, allow_gate=False):
    pq = [(heuristic(start, goal), 0, start)]
    came_from = {start: None}
    g_score = {start: 0}
    visited = set()
    counter = 1

    while pq:
        _, _, curr = heapq.heappop(pq)
        visited.add(curr)
        if curr == goal:
            break
        for nxt in get_neighbors(grid, curr, start, blocked_first_steps, avoided_nodes, allow_gate):
            tentative_g = g_score[curr] + 1
            if nxt not in g_score or tentative_g < g_score[nxt]:
                g_score[nxt] = tentative_g
                f_score = tentative_g + heuristic(nxt, goal)
                came_from[nxt] = curr
                heapq.heappush(pq, (f_score, counter, nxt))
                counter += 1

    return reconstruct_path(came_from, start, goal), visited


# =====================================================================
# 2. PAC-MAN AI AUTOPILOT AGENT
# =====================================================================

def compute_multi_source_distances(grid, positions):
    dist = {}
    queue = deque()
    for pos in positions:
        dist[pos] = 0
        queue.append(pos)

    while queue:
        curr = queue.popleft()
        for nxt in get_neighbors(grid, curr, allow_gate=False):
            if nxt not in dist:
                dist[nxt] = dist[curr] + 1
                queue.append(nxt)
    return dist

def find_nearest_safe_target(grid, start, danger_dist, target_set):
    queue = deque([start])
    came_from = {start: None}
    while queue:
        curr = queue.popleft()
        if curr in target_set or grid[curr[0]][curr[1]] in (2, 4):
            path = reconstruct_path(came_from, start, curr)
            return len(path), [start] + path, grid[curr[0]][curr[1]] == 4
        for nxt in get_neighbors(grid, curr, allow_gate=False):
            if nxt not in came_from and danger_dist.get(nxt, 999) > 1:
                came_from[nxt] = curr
                queue.append(nxt)
    return 999, [start], False

def choose_autopilot_move(grid, pacman_pos, pacman_dir, ghosts, now):
    dangerous_ghosts = [
        g.pos for g in ghosts
        if not is_in_ghost_house(g.pos) and g.state == "CHASE"
    ]
    edible_ghosts = {
        g.pos for g in ghosts
        if not is_in_ghost_house(g.pos)
        and g.state == "FRIGHTENED"
        and (g.frightened_until - now) > 1200
    }

    danger_dist = compute_multi_source_distances(grid, dangerous_ghosts)
    edible_dist = compute_multi_source_distances(grid, edible_ghosts)

    candidates = get_neighbors(grid, pacman_pos, allow_gate=False)
    if not candidates:
        return (0, 0), []

    best_score = -float("inf")
    best_move = (0, 0)
    best_path = []
    rev_dir = (-pacman_dir[0], -pacman_dir[1])

    for nxt in candidates:
        dr = nxt[0] - pacman_pos[0]
        dc = nxt[1] - pacman_pos[1]
        if dc > 1: dc = -1
        elif dc < -1: dc = 1
        move_dir = (dr, dc)

        d_dist = danger_dist.get(nxt, 999)
        e_dist = edible_dist.get(nxt, 999)
        escape_exits = len(get_neighbors(grid, nxt, allow_gate=False))
        target_dist, target_path, is_power = find_nearest_safe_target(grid, nxt, danger_dist, edible_ghosts)

        score = 0.0
        if d_dist == 0:
            score -= 100000
        elif d_dist == 1:
            score -= 50000
        elif d_dist <= 5:
            score += d_dist * 650 + escape_exits * 85 - target_dist * 5
            if grid[nxt[0]][nxt[1]] == 4:
                score += 2500
            elif is_power and target_dist <= 4:
                score += (5 - target_dist) * 300
        else:
            score += min(d_dist, 8) * 20
            if e_dist <= 10:
                score += (12 - e_dist) * 180
            if grid[nxt[0]][nxt[1]] == 4:
                score += 120
            elif grid[nxt[0]][nxt[1]] == 2:
                score += 60
            score -= target_dist * 15
            if move_dir == rev_dir:
                score -= 12

        if score > best_score:
            best_score = score
            best_move = move_dir
            best_path = target_path

    return best_move, best_path


# =====================================================================
# 3. GHOST ENTITIES & STATE MACHINE
# =====================================================================

def get_pinky_target(grid, pacman_pos, pacman_dir):
    r, c = pacman_pos
    dr, dc = pacman_dir
    if (dr, dc) == (0, 0):
        return pacman_pos
    target = pacman_pos
    for step in range(1, 5):
        nr = r + dr * step
        nc = (c + dc * step) % COLS
        if is_walkable(grid, nr, nc, allow_gate=False):
            target = (nr, nc)
        else:
            break
    return target

class Ghost:
    def __init__(self, name, pos, color, algorithm, role, release_delay):
        self.name = name
        self.pos = pos
        self.render_prev_pos = pos
        self.prev_pos = None
        self.facing = (0, -1)
        self.color = color
        self.algorithm = algorithm
        self.role = role
        self.release_delay = release_delay
        self.bob_dir = -1
        self.path = []
        self.visited = set()
        self.dfs_commit_steps = 0
        self.recent_trail = deque(maxlen=10)
        self.state = "CHASE"
        self.frightened_until = 0

    def trigger_frightened(self, now):
        if self.state != "EATEN":
            self.state = "FRIGHTENED"
            self.frightened_until = now + FRIGHTENED_DURATION_MS
            self.prev_pos = None
            self.dfs_commit_steps = 0

    def choose_flee_corner(self, pacman_pos):
        ranked = sorted(CORNERS, key=lambda c: heuristic(c, pacman_pos), reverse=True)
        if heuristic(self.pos, ranked[0]) <= 2:
            return ranked[1]
        return ranked[0]

    def choose_target(self, grid, pacman_pos, pacman_dir):
        if self.state == "FRIGHTENED":
            return self.choose_flee_corner(pacman_pos)
        if self.role == "pinky":
            return get_pinky_target(grid, pacman_pos, pacman_dir)
        return pacman_pos

    def _record_step(self, next_pos):
        dr = next_pos[0] - self.pos[0]
        dc = next_pos[1] - self.pos[1]
        if dc > 1: dc = -1
        elif dc < -1: dc = 1
        if (dr, dc) != (0, 0):
            self.facing = (dr, dc)
        self.render_prev_pos = self.pos
        self.prev_pos = self.pos
        self.pos = next_pos

    def update(self, grid, pacman_pos, pacman_dir, other_ghost_positions, elapsed_sec, now):
        self.render_prev_pos = self.pos

        if self.state == "FRIGHTENED" and now >= self.frightened_until:
            self.state = "CHASE"

        # 1. EATEN State: Eyes return rapidly to Ghost House
        if self.state == "EATEN":
            for _ in range(2):
                if self.pos == GHOST_HOME:
                    self.state = "CHASE"
                    self.prev_pos = None
                    break
                self.path, self.visited = bfs(grid, self.pos, GHOST_HOME, allow_gate=True)
                if self.path:
                    self._record_step(self.path.pop(0))
            return

        # 2. Waiting inside Ghost House
        if elapsed_sec < self.release_delay:
            self.path = []
            self.visited = set()
            r, c = self.pos
            nr = r + self.bob_dir
            if not (11 <= nr <= 13):
                self.bob_dir *= -1
                nr = r + self.bob_dir
            self._record_step((nr, c))
            return

        # 3. Route out of Ghost House
        if is_in_ghost_house(self.pos):
            self.path, self.visited = bfs(grid, self.pos, GATE_EXIT, allow_gate=True)
            if self.path:
                self._record_step(self.path.pop(0))
            return

        # 4. Immediate adjacent capture in CHASE state
        if self.state == "CHASE" and heuristic(self.pos, pacman_pos) == 1:
            self.path = [pacman_pos]
            self.visited = {self.pos, pacman_pos}
            self.recent_trail.append(self.pos)
            self._record_step(pacman_pos)
            return

        # 5. Active Maze Search
        target = self.choose_target(grid, pacman_pos, pacman_dir)
        blocked = set(other_ghost_positions)
        if self.prev_pos is not None:
            blocked.add(self.prev_pos)

        avoided = set()
        if self.state == "FRIGHTENED":
            avoided.add(pacman_pos)
            avoided.update(get_neighbors(grid, pacman_pos, allow_gate=False))
            blocked.add(pacman_pos)
        else:
            blocked.discard(pacman_pos)
            if self.role == "clyde":
                avoided.update(set(self.recent_trail) - {target})

        if (
            self.role == "clyde"
            and self.state == "CHASE"
            and self.dfs_commit_steps > 0
            and len(self.path) > 0
            and self.path[0] not in other_ghost_positions
        ):
            self.dfs_commit_steps -= 1
        else:
            self.path, self.visited = self.algorithm(
                grid, self.pos, target, blocked, avoided if avoided else None, False
            )
            if not self.path:
                fallback_blocked = {self.prev_pos} if self.prev_pos else set()
                self.path, self.visited = self.algorithm(
                    grid, self.pos, target, fallback_blocked, None, False
                )
            if self.role == "clyde":
                self.dfs_commit_steps = 8

        if self.path:
            next_step = self.path.pop(0)
            self.recent_trail.append(self.pos)
            self._record_step(next_step)


# =====================================================================
# 4. INTERPOLATION & ANIMATED VECTOR SPRITES
# =====================================================================

def get_interpolated_px(prev_rc, curr_rc, alpha):
    r1, c1 = prev_rc
    r2, c2 = curr_rc
    alpha = max(0.0, min(1.0, alpha))
    if abs(c1 - c2) > 1 or abs(r1 - r2) > 1:
        r, c = r2, c2
    else:
        r = r1 + (r2 - r1) * alpha
        c = c1 + (c2 - c1) * alpha
    return int(c * TILE_SIZE + TILE_SIZE // 2), int(r * TILE_SIZE + TILE_SIZE // 2)

def draw_wrapped_path(screen, color, points_rc, width=2):
    if len(points_rc) < 2:
        return
    segment = [points_rc[0]]
    for r, c in points_rc[1:]:
        pr, pc = segment[-1]
        if abs(c - pc) > 1:
            if len(segment) >= 2:
                pts = [(col * TILE_SIZE + TILE_SIZE // 2, row * TILE_SIZE + TILE_SIZE // 2) for row, col in segment]
                pygame.draw.lines(screen, color, False, pts, width)
            segment = [(r, c)]
        else:
            segment.append((r, c))
    if len(segment) >= 2:
        pts = [(col * TILE_SIZE + TILE_SIZE // 2, row * TILE_SIZE + TILE_SIZE // 2) for row, col in segment]
        pygame.draw.lines(screen, color, False, pts, width)

def draw_animated_pacman(screen, px, py, direction, now, is_ready_freeze=False):
    radius = TILE_SIZE // 2 - 2
    pygame.draw.circle(screen, YELLOW, (px, py), radius)

    if is_ready_freeze or direction == (0, 0):
        mouth_deg = 14
    else:
        mouth_deg = 4 + 38 * abs(math.sin(now * 0.018))

    dir_angles = {
        (0, 1): 0.0,
        (-1, 0): 90.0,
        (0, -1): 180.0,
        (1, 0): 270.0,
    }
    base_deg = dir_angles.get(direction, 180.0)
    rad1 = math.radians(base_deg - mouth_deg)
    rad2 = math.radians(base_deg + mouth_deg)

    p1 = (px + (radius + 2) * math.cos(rad1), py - (radius + 2) * math.sin(rad1))
    p2 = (px + (radius + 2) * math.cos(rad2), py - (radius + 2) * math.sin(rad2))
    pygame.draw.polygon(screen, BLACK, [(px, py), p1, p2])

def draw_animated_ghost(screen, ghost, px, py, now):
    r = TILE_SIZE // 2 - 2
    dr, dc = ghost.facing

    if ghost.state == "EATEN":
        pygame.draw.circle(screen, WHITE, (px - 4, py - 2), 4)
        pygame.draw.circle(screen, WHITE, (px + 4, py - 2), 4)
        pygame.draw.circle(screen, BLUE,  (px - 4 + dc * 2, py - 2 + dr * 2), 2)
        pygame.draw.circle(screen, BLUE,  (px + 4 + dc * 2, py - 2 + dr * 2), 2)
        return

    if ghost.state == "FRIGHTENED":
        rem = ghost.frightened_until - now
        if rem < 2000 and (now // 180) % 2 == 0:
            body_color = FRIGHTENED_FLASH
        else:
            body_color = FRIGHTENED_BLUE
    else:
        body_color = ghost.color

    pygame.draw.circle(screen, body_color, (px, py - 2), r)
    pygame.draw.rect(screen, body_color, (px - r, py - 2, r * 2, r - 1))

    wave_shift = 1 if (now // 140) % 2 == 0 else -1
    skirt_w = (r * 2) // 3
    for i in range(3):
        wx = px - r + i * skirt_w + skirt_w // 2
        wy = py + r - 3 + (wave_shift if i % 2 == 0 else -wave_shift)
        pygame.draw.circle(screen, body_color, (wx, wy), skirt_w // 2 + 1)

    if ghost.state == "FRIGHTENED":
        pygame.draw.circle(screen, WHITE, (px - 4, py - 3), 2)
        pygame.draw.circle(screen, WHITE, (px + 4, py - 3), 2)
        mouth_pts = [
            (px - 6, py + 4), (px - 3, py + 2), (px, py + 4),
            (px + 3, py + 2), (px + 6, py + 4)
        ]
        pygame.draw.lines(screen, WHITE, False, mouth_pts, 1)
    else:
        pygame.draw.circle(screen, WHITE, (px - 4, py - 3), 4)
        pygame.draw.circle(screen, WHITE, (px + 4, py - 3), 4)
        pygame.draw.circle(screen, BLACK, (px - 4 + dc * 2, py - 3 + dr * 2), 2)
        pygame.draw.circle(screen, BLACK, (px + 4 + dc * 2, py - 3 + dr * 2), 2)


# =====================================================================
# 5. COLLISION & GAME LOOP
# =====================================================================

def resolve_collisions(pacman_pos, ghosts, score, frightened_combo, popups, sound_bank, now):
    game_over = False
    for ghost in ghosts:
        if ghost.pos == pacman_pos:
            if ghost.state == "FRIGHTENED":
                ghost.state = "EATEN"
                ghost.frightened_until = 0
                pts = 200 * (2 ** frightened_combo)
                score += pts
                frightened_combo += 1
                popups.append((pacman_pos, f"+{pts}", now + 900))
                sound_bank.play("eat_ghost")
            elif ghost.state == "CHASE":
                game_over = True
                sound_bank.play("death")
    return score, frightened_combo, game_over

def reset_game(sound_bank):
    now = pygame.time.get_ticks()
    grid = parse_maze()
    pellets = sum(row.count(2) + row.count(4) for row in grid)
    ghosts = [
        Ghost("Blinky(A*)",    GATE_EXIT, RED,    astar,             "blinky", release_delay=0.0),
        Ghost("Pinky(Greedy)", (12, 13),  PINK,   greedy_best_first, "pinky",  release_delay=3.0),
        Ghost("Inky(BFS)",     (12, 11),  CYAN,   bfs,               "inky",   release_delay=6.0),
        Ghost("Clyde(DFS)",    (12, 15),  ORANGE, dfs,               "clyde",  release_delay=9.0),
    ]
    sound_bank.play_intro()
    ready_until = now + READY_DURATION_MS
    return grid, PACMAN_START, PACMAN_START, (0, 0), (0, 0), ghosts, 0, 0, pellets, False, False, ready_until

def main():
    pygame.init()
    sound_bank = RetroSoundBank()
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("AI Pac-Man: Search Algorithms")
    clock = pygame.time.Clock()
    font = pygame.font.SysFont("consolas", 13)
    popup_font = pygame.font.SysFont("consolas", 14, bold=True)
    ready_font = pygame.font.SysFont("consolas", 20, bold=True)
    big_font = pygame.font.SysFont("consolas", 22, bold=True)

    (
        grid, pacman_pos, pacman_prev_pos, pacman_dir, queued_dir,
        ghosts, score, frightened_combo, pellets_left, game_over, game_won, ready_until
    ) = reset_game(sound_bank)

    show_debug = True
    autopilot = False
    autopilot_path = []
    popups = []
    speed_scale = 1.0

    last_pacman_move = ready_until
    last_ghost_move = ready_until

    running = True
    while running:
        now = pygame.time.get_ticks()
        in_ready_phase = (now < ready_until) and not (game_over or game_won)
        # Ghost release countdown only starts ticking after the 3-second "READY!" phase ends
        elapsed_sec = max(0.0, (now - ready_until) / 1000.0)

        # 1. Input Handling
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                    break
                if event.key in (pygame.K_UP, pygame.K_w):
                    queued_dir = (-1, 0); autopilot = False
                elif event.key in (pygame.K_DOWN, pygame.K_s):
                    queued_dir = (1, 0); autopilot = False
                elif event.key in (pygame.K_LEFT, pygame.K_a):
                    queued_dir = (0, -1); autopilot = False
                elif event.key in (pygame.K_RIGHT, pygame.K_d):
                    queued_dir = (0, 1); autopilot = False
                elif event.key == pygame.K_p:
                    autopilot = not autopilot
                    if not autopilot:
                        autopilot_path = []
                elif event.key == pygame.K_v:
                    show_debug = not show_debug
                elif event.key == pygame.K_m:
                    sound_bank.muted = not sound_bank.muted
                    if sound_bank.muted:
                        pygame.mixer.stop()
                elif event.key == pygame.K_r:
                    (
                        grid, pacman_pos, pacman_prev_pos, pacman_dir, queued_dir,
                        ghosts, score, frightened_combo, pellets_left, game_over, game_won, ready_until
                    ) = reset_game(sound_bank)
                    last_pacman_move = ready_until
                    last_ghost_move = ready_until
                    autopilot_path = []
                    popups.clear()
                elif event.key == pygame.K_MINUS:
                    speed_scale = min(2.5, speed_scale + 0.25)
                elif event.key == pygame.K_EQUALS:
                    speed_scale = max(0.4, speed_scale - 0.25)

        if not game_over and not game_won and not in_ready_phase:
            # 2. Pac-Man Step Timer
            if now - last_pacman_move >= PACMAN_MOVE_MS * speed_scale:
                last_pacman_move = now
                pacman_prev_pos = pacman_pos

                if autopilot:
                    pacman_dir, autopilot_path = choose_autopilot_move(grid, pacman_pos, pacman_dir, ghosts, now)
                    queued_dir = pacman_dir
                else:
                    qr = pacman_pos[0] + queued_dir[0]
                    qc = (pacman_pos[1] + queued_dir[1]) % COLS
                    if queued_dir != (0, 0) and is_walkable(grid, qr, qc, allow_gate=False):
                        pacman_dir = queued_dir

                nr = pacman_pos[0] + pacman_dir[0]
                nc = (pacman_pos[1] + pacman_dir[1]) % COLS
                if is_walkable(grid, nr, nc, allow_gate=False):
                    pacman_pos = (nr, nc)
                    cell = grid[nr][nc]
                    if cell in (2, 4):
                        grid[nr][nc] = 0
                        pellets_left -= 1
                        if cell == 2:
                            score += 10
                            sound_bank.play_waka()
                        else:
                            score += 50
                            frightened_combo = 0
                            sound_bank.play("power")
                            for g in ghosts:
                                g.trigger_frightened(now)
                        if pellets_left == 0:
                            game_won = True
                            sound_bank.play("win")

                score, frightened_combo, game_over = resolve_collisions(
                    pacman_pos, ghosts, score, frightened_combo, popups, sound_bank, now
                )

            # 3. Ghost Step Timer
            if not game_over and now - last_ghost_move >= GHOST_MOVE_MS * speed_scale:
                last_ghost_move = now
                for i, ghost in enumerate(ghosts):
                    other_positions = {
                        g.pos for j, g in enumerate(ghosts)
                        if i != j and not is_in_ghost_house(g.pos) and g.state != "EATEN"
                    }
                    ghost.update(grid, pacman_pos, pacman_dir, other_positions, elapsed_sec, now)

                score, frightened_combo, game_over = resolve_collisions(
                    pacman_pos, ghosts, score, frightened_combo, popups, sound_bank, now
                )

        # 4. Render Maze
        screen.fill(BLACK)
        pulse_radius = int(6 + 2.5 * abs(math.sin(now * 0.008)))

        for r in range(ROWS):
            for c in range(COLS):
                rect = pygame.Rect(c * TILE_SIZE, r * TILE_SIZE, TILE_SIZE, TILE_SIZE)
                cell = grid[r][c]
                if cell == 1:
                    pygame.draw.rect(screen, BLUE, rect, border_radius=4)
                elif cell == 2:
                    pygame.draw.circle(screen, WHITE, rect.center, 3)
                elif cell == 4:
                    pygame.draw.circle(screen, YELLOW, rect.center, pulse_radius)
                elif cell == 3:
                    gate_rect = pygame.Rect(c * TILE_SIZE, r * TILE_SIZE + TILE_SIZE // 2 - 2, TILE_SIZE, 5)
                    pygame.draw.rect(screen, GATE_PINK, gate_rect)

        # 5. Render Search Debug Visualizations
        if show_debug and not in_ready_phase:
            for ghost in ghosts:
                overlay = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
                overlay.fill((*ghost.color, 35))
                for vr, vc in ghost.visited:
                    screen.blit(overlay, (vc * TILE_SIZE, vr * TILE_SIZE))

                if len(ghost.path) >= 1:
                    draw_wrapped_path(screen, ghost.color, [ghost.pos] + ghost.path, 2)

            if autopilot and len(autopilot_path) >= 2:
                draw_wrapped_path(screen, YELLOW, autopilot_path, 2)

        # 6. Draw Smoothly Interpolated Entities
        if in_ready_phase or game_over or game_won:
            pac_alpha = 1.0
            ghost_alpha = 1.0
        else:
            pac_alpha = (now - last_pacman_move) / (PACMAN_MOVE_MS * speed_scale)
            ghost_alpha = (now - last_ghost_move) / (GHOST_MOVE_MS * speed_scale)

        px, py = get_interpolated_px(pacman_prev_pos, pacman_pos, pac_alpha)
        draw_animated_pacman(screen, px, py, pacman_dir, now, is_ready_freeze=in_ready_phase)

        for ghost in ghosts:
            gx, gy = get_interpolated_px(ghost.render_prev_pos, ghost.pos, ghost_alpha)
            draw_animated_ghost(screen, ghost, gx, gy, now)

        # 7. Draw Classic "READY!" Text Under Ghost House During Intro Jingle
        if in_ready_phase:
            ready_surf = ready_font.render("READY!", True, YELLOW)
            ready_rect = ready_surf.get_rect(
                center=(13 * TILE_SIZE + TILE_SIZE // 2, 15 * TILE_SIZE + TILE_SIZE // 2)
            )
            screen.blit(ready_surf, ready_rect)

        # 8. Draw Floating Combo Score Popups
        popups = [p for p in popups if p[2] > now]
        for (pr, pc), text, exp in popups:
            float_offset = int((900 - (exp - now)) * 0.015)
            surf = popup_font.render(text, True, CYAN)
            screen.blit(surf, (pc * TILE_SIZE, pr * TILE_SIZE - float_offset))

        # 9. 2-Line HUD
        hud_y = ROWS * TILE_SIZE + 8
        auto_str = "ON" if autopilot else "OFF"
        dbg_str = "ON" if show_debug else "OFF"
        snd_str = "MUTE" if sound_bank.muted else "ON"
        line1 = (
            f"Score:{score} | [P]Auto:{auto_str} | [V]Debug:{dbg_str} "
            f"| [M]Sound:{snd_str} | [-/=]Spd:{1/speed_scale:.1f}x | [R]Reset"
        )

        status_parts = []
        for g in ghosts:
            if in_ready_phase:
                status_parts.append(f"{g.name}:READY")
            else:
                rem = max(0.0, g.release_delay - elapsed_sec)
                if rem > 0:
                    status_parts.append(f"{g.name}:Wait {rem:.1f}s")
                elif g.state == "EATEN":
                    status_parts.append(f"{g.name}:EYES")
                elif g.state == "FRIGHTENED":
                    f_rem = max(0.0, (g.frightened_until - now) / 1000.0)
                    status_parts.append(f"{g.name}:FLEE({f_rem:.1f}s)")
                else:
                    status_parts.append(f"{g.name}:{len(g.visited)}n")
        line2 = "  ".join(status_parts)

        screen.blit(font.render(line1, True, GREEN if autopilot else WHITE), (10, hud_y))
        screen.blit(font.render(line2, True, GRAY), (10, hud_y + 24))

        if game_over or game_won:
            msg = "YOU WIN! ALL PELLETS CLEARED! [R] Restart" if game_won else "GAME OVER! Press [R] to Restart"
            border_col = GREEN if game_won else RED
            banner = big_font.render(msg, True, YELLOW)
            bg_rect = banner.get_rect(center=(WIDTH // 2, (ROWS * TILE_SIZE) // 2))
            pygame.draw.rect(screen, BLACK, bg_rect.inflate(24, 14))
            pygame.draw.rect(screen, border_col, bg_rect.inflate(24, 14), 2)
            screen.blit(banner, bg_rect)

        pygame.display.flip()
        clock.tick(RENDER_FPS)

    pygame.quit()

if __name__ == "__main__":
    main()